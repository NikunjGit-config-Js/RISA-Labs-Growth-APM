"""CRUD, persistence, recalculation, overlays and changed workbooks."""
import io
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from src.analytics import metrics
from src.database import db
from src.forecasting import growth_model as gm, plan_tracker
from src.management import seed, store

ROOT = Path(__file__).resolve().parent.parent


# ---------- tasks
def test_task_crud_and_audit():
    tid = store.create_task("Call 5 colleges", "Meera Iyer", "High", "2027-01-20", campaign="Road-to-Fest League")
    store.update_task(tid, status="In progress", owner="Nisha Rao")
    t = next(x for x in store.list_tasks() if x["task_id"] == tid)
    assert (t["status"], t["owner"], t["source"]) == ("In progress", "Nisha Rao", "manual")
    store.delete_task(tid)
    assert all(x["task_id"] != tid for x in store.list_tasks())
    acts = [r["action"] for r in store.fetch("SELECT action FROM decision_log WHERE entity='task' AND entity_id=?", (str(tid),))]
    assert acts == ["created", "updated", "deleted"]


def test_task_overdue_and_filters():
    store.create_task("Late", "Dev Malhotra", "Low", "2020-01-01")
    done = store.create_task("Late but done", "Dev Malhotra", "Low", "2020-01-01", status="Done")
    ids = {t["task_id"] for t in store.list_tasks(overdue=True)}
    assert done not in ids and any(t["title"] == "Late" for t in store.list_tasks(overdue=True))
    assert all(t["owner"] == "Meera Iyer" for t in store.list_tasks(owner="meera iyer"))


@pytest.mark.parametrize("kw", [dict(title=""), dict(title="x" * 200), dict(priority="Urgent"), dict(due_date="soon"), dict(owner=" ")])
def test_task_validation(kw):
    base = dict(title="t", owner="Meera Iyer", priority="High", due_date="2027-01-01")
    with pytest.raises(store.ValidationError):
        store.create_task(**{**base, **kw})


# ---------- campaigns
def test_budget_edit_flows_to_forecast():
    before = gm.run("Base")["attendees"]
    store.update_plan_campaign("P1", "test", budget_inr=100000)
    after = gm.run("Base")["attendees"]
    assert after < before - 300
    log = store.fetch("SELECT * FROM decision_log WHERE entity='campaign' ORDER BY log_id DESC LIMIT 1")[0]
    assert "budget_inr: 285000 -> 100000" in log["detail"] and log["reason"] == "test"


def test_pausing_a_campaign_removes_it_from_the_forecast():
    store.update_plan_campaign("P3", status="paused")
    r = gm.run("Base")
    assert next(c for c in r["contributions"] if c["id"] == "P3")["attendees"] == 0
    assert r["total_budget"] == pytest.approx(750000 - 170000)


def test_new_campaign_enters_forecast_and_can_be_deleted():
    before = gm.run("Base")["attendees"]
    pid = store.create_plan_campaign("Metro pop-ups", "Nisha Rao", 20000, 100, 75, "2027-01-11", "2027-04-04", benchmark_campaign_id="C06")
    assert gm.run("Base")["attendees"] > before
    store.delete_plan_campaign(pid)
    assert gm.run("Base")["attendees"] == pytest.approx(before)


def test_reopening_the_rejected_idea_makes_it_count():
    before = gm.run("Base")["attendees"]
    store.update_plan_campaign("P5", status="live", budget_inr=152000)
    r = gm.run("Base")
    assert r["attendees"] > before and r["over_cap"] == pytest.approx(152000)


def test_campaign_validation():
    with pytest.raises(store.ValidationError):
        store.update_plan_campaign("P1", budget_inr=-5)
    with pytest.raises(store.ValidationError):
        store.update_plan_campaign("P1", start_date="2027-05-01", end_date="2027-04-01")
    with pytest.raises(store.ValidationError):
        store.create_plan_campaign("Road-to-Fest League", "x", 1, 1, 1, "2027-01-01", "2027-01-02")
    with pytest.raises(store.ValidationError):
        store.delete_plan_campaign("P1")


# ---------- performance updates
def test_update_changes_pace_and_projection():
    a = plan_tracker.track()
    store.add_update("P2", "2027-02-01", 2000, 5000, 120, 100, 2)
    b = plan_tracker.track()
    pa, pb = (next(c for c in t["campaigns"] if c["plan_campaign_id"] == "P2") for t in (a, b))
    assert pb["registrations"] == pa["registrations"] + 120 and pb["pace"] > pa["pace"]
    assert b["projected_attendees"] > a["projected_attendees"] and b["data_label"].startswith("MIXED")


def test_update_validation():
    with pytest.raises(store.ValidationError):
        store.add_update("P1", "2027-02-08", 0, 0, 10, 9, 5)
    with pytest.raises(store.ValidationError):
        store.add_update("NOPE", "2027-02-08", 0, 0, 1, 1, 0)


def test_csv_import_and_bad_csv():
    n = store.import_updates_csv(io.StringIO("plan_campaign_id,week_start,spend_inr,registrations,confirmed\nP1,2027-02-08,1000,20,18\nB1,2027-02-08,500,5,4\n"))
    assert n == 2
    with pytest.raises(store.ValidationError):
        store.import_updates_csv(io.StringIO("a,b\n1,2\n"))


def test_clearing_simulation_leaves_no_simulated_rows():
    seed.clear_simulation()
    t = plan_tracker.track()
    assert t["data_label"] == "NO UPDATES YET" and t["registrations"] == 0
    assert t["projected_attendees"] == pytest.approx(t["model_attendees"], rel=0.01)


# ---------- experiments
def test_experiment_verdicts():
    e = dict(design="randomized", min_sample_per_arm=500, min_lift_pp=5.0)
    r = store.experiment_readout({**e, "control_n": 100, "control_x": 10, "treatment_n": 100, "treatment_x": 40})
    assert r["verdict"] == "CHANGE" and "Insufficient" in r["detail"]                     # huge lift, tiny sample
    r = store.experiment_readout({**e, "control_n": 1000, "control_x": 140, "treatment_n": 1000, "treatment_x": 200})
    assert r["verdict"] == "SCALE" and r["diff_pp"] == pytest.approx(6.0)
    se = (0.14 * 0.86 / 1000 + 0.20 * 0.80 / 1000) ** 0.5
    assert r["ci_low_pp"] == pytest.approx((0.06 - 1.96 * se) * 100)
    r = store.experiment_readout({**e, "control_n": 2000, "control_x": 280, "treatment_n": 2000, "treatment_x": 290})
    assert r["verdict"] == "STOP"
    r = store.experiment_readout({**e, "design": "observational pilot", "control_n": 1000, "control_x": 140, "treatment_n": 1000, "treatment_x": 200})
    assert "Observational" in r["detail"]


def test_experiment_result_validation_and_persistence():
    with pytest.raises(store.ValidationError):
        store.record_result("E1", 10, 11, 10, 5)
    store.record_result("E4", 1100, 850, 1100, 930, "concluded", "Roll out")
    e = next(x for x in store.list_experiments() if x["experiment_id"] == "E4")
    assert e["status"] == "concluded" and e["treatment_x"] == 930


# ---------- historical overlays
def test_adjustment_changes_every_related_metric_and_is_reversible():
    def cpa():
        with db.snapshot("2025-04-20") as con:
            return {r["campaign_id"]: r["cost_per_attendee"] for r in metrics.campaign_table(con)}["C05"], metrics_spend()

    def metrics_spend():
        with db.snapshot("2025-04-20") as con:
            return metrics.budget_status(con, "2025-04-20")["net_spend_inr"]
    a = cpa()
    aid = store.add_adjustment("C05", "2025-04-01", "late invoice", marketing_spend_inr=11000)
    b = cpa()
    assert a == (pytest.approx(19000 / 275), 274000) and b == (pytest.approx(30000 / 275), 285000)
    with db.snapshot("2025-03-31") as con:           # dated 1 April, so invisible on 31 March
        assert con.execute("SELECT COUNT(*) FROM daily_marketing WHERE origin='user adjustment'").fetchone()[0] == 0
    store.remove_adjustment(aid)
    assert cpa() == a


def test_target_override_respects_effective_date():
    store.add_target_override("2025-04-01", 4000, 3500, 2600, 350000, "Board revision")
    for day, goal in (("2025-03-31", 2200), ("2025-04-01", 2600)):
        with db.snapshot(day) as con:
            assert metrics.target_status(con, day)["goals"]["attendees"]["goal"] == goal


def test_changed_workbook_recalculates_and_original_is_safe(tmp_path, raw):
    """Delete 100 verified Paid Social attendees' check-ins from a copy; only the copy changes."""
    x = pd.read_excel(ROOT / "data" / "original" / "Attendee Dataset.xlsx", sheet_name=None)
    c = x["Check-ins"]
    drop = set(c[(c.campaign_id == "C02") & (c.result == "admitted") & (c.verification == "verified")].person_id.drop_duplicates().head(100))
    x["Check-ins"] = c[~c.person_id.isin(drop)]
    p = tmp_path / "changed.xlsx"
    with pd.ExcelWriter(p) as w:
        for n, d in x.items():
            d.to_excel(w, sheet_name=n, index=False)
    ds, _ = store.import_dataset(p, "minus 100")
    store.activate_dataset(ds)
    with db.snapshot("2025-04-20") as con:
        assert metrics.funnel(con)["attendees"] == 2050 - len(drop)
    store.activate_dataset("original")
    with db.snapshot("2025-04-20") as con:
        assert metrics.funnel(con)["attendees"] == 2050


# ---------- restart
def test_changes_survive_a_new_process():
    store.create_task("Survives restart", "Meera Iyer", "High", "2027-02-01")
    store.update_plan_campaign("P1", budget_inr=123000)
    code = ("from src.database import db; db.bootstrap(); from src.management import store;"
            "print([t['title'] for t in store.list_tasks()]); print([c['budget_inr'] for c in store.list_plan_campaigns() if c['plan_campaign_id']=='P1'])")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=os.environ, capture_output=True, text=True, timeout=120).stdout
    assert "Survives restart" in out and "[123000]" in out


def test_planner_survives_a_workbook_without_benchmark_campaigns(trap):
    """The trap workbook has no C04-C07, so those channels forecast zero instead of crashing."""
    r = gm.run("Base")
    assert next(c for c in r["contributions"] if c["id"] == "P1")["attendees"] == 0
    assert plan_tracker.track()["goal"] == 4600 and gm.sensitivity() and gm.prioritise()
