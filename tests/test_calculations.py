"""Metrics, verdict rules, forecasts and the growth model, against hand-derived values."""
import pytest

from src.analytics import decisions, metrics
from src.database import db
from src.forecasting import attendance_forecast, growth_model as gm, plan_tracker


@pytest.fixture(scope="module")
def hist():
    with db.snapshot("2025-04-20") as con:
        return {r["campaign_name"]: r for r in metrics.campaign_table(con)}


@pytest.mark.parametrize("name,spend,regs,conf,att,cpa", [
    ("Campus Ambassadors", 42000, 520, 480, 390, 107.69), ("Paid Social", 93000, 680, 580, 340, 273.53), ("Creator Partners", 59000, 350, 290, 175, 337.14),
    ("College Partnerships", 31000, 450, 420, 385, 80.52), ("Student Referrals", 19000, 350, 320, 275, 69.09), ("Organic Search", 14000, 250, 225, 195, 71.79),
    ("Community Groups", 16000, 200, 185, 165, 96.97)])
def test_campaign_numbers(hist, name, spend, regs, conf, att, cpa):
    r = hist[name]
    assert (r["spend_inr"], r["registrations"], r["confirmed"], r["attendees"]) == (spend, regs, conf, att)
    assert r["cost_per_attendee"] == pytest.approx(cpa, abs=0.01)
    assert r["show_rate"] == pytest.approx(att / conf)


def test_campaigns_sum_to_portfolio(hist):
    assert sum(r["attendees"] for r in hist.values()) == 1925          # walk-ins are unattributed
    assert sum(r["spend_inr"] for r in hist.values()) == 274000


def test_bottleneck_of_paid_social():
    with db.snapshot("2025-04-20") as con:
        b = metrics.bottleneck(con, "C02", "2025-04-20")
    assert b["biggest_bottleneck"] == "Confirmed -> attended"
    s = next(x for x in b["stages"] if x["stage"] == "Confirmed -> attended")
    assert s["campaign_rate"] == pytest.approx(340 / 580) and s["other_campaigns_rate"] == pytest.approx(1585 / 1920)
    assert b["share_of_all_confirmed_no_shows"] == pytest.approx(240 / 575)


def test_explain_change_accounts_for_everything():
    with db.snapshot("2025-04-20") as con:
        x = metrics.explain_change(con, "2025-02-24", "2025-03-02", "2025-03-03", "2025-03-09")
    assert (x["registrations_before"], x["registrations_after"], x["change"]) == (249, 174, -75)
    assert sum(r["change"] for r in x["by_campaign"]) == -75
    ps = next(r for r in x["by_campaign"] if r["campaign_name"] == "Paid Social")
    assert (ps["registrations_before"], ps["registrations_after"], ps["clicks_before"], ps["clicks_after"], ps["spend_after"]) == (105, 35, 988, 871, 14400)


def test_association_exposes_confounding():
    with db.snapshot("2025-04-20") as con:
        a = metrics.engagement_association(con, "brochure_download")
    assert a["overall_gap_pp"] == pytest.approx(12.84, abs=0.02)
    assert abs(a["within_campaign_gap_pp"]) < 3          # most of the raw gap is campaign mix


def test_verdicts_final():
    with db.snapshot("2025-04-20") as con:
        v = {d["campaign_name"]: d["verdict"] for d in decisions.campaign_decisions(con, "2025-04-20")["decisions"]}
    assert {k for k, x in v.items() if x == "STOP"} == {"Paid Social", "Creator Partners"}
    assert {k for k, x in v.items() if x == "CHANGE"} == {"Campus Ambassadors"}


def test_verdicts_on_14_march_flag_the_same_two_and_spare_college():
    with db.snapshot("2025-03-14") as con:
        v = {d["campaign_name"]: d["verdict"] for d in decisions.campaign_decisions(con, "2025-03-14")["decisions"]}
    assert {k for k, x in v.items() if x == "STOP"} == {"Paid Social", "Creator Partners"}


def test_small_samples_never_trigger_stop_or_scale():
    with db.snapshot("2025-01-30") as con:
        for d in decisions.campaign_decisions(con, "2025-01-30")["decisions"]:
            if d["registrations"] < 50:
                assert d["verdict"] == "CHANGE"


def test_forecast_has_no_leakage():
    """The 14 March forecast must be identical whether or not later records exist."""
    with db.snapshot("2025-03-14") as con:
        f = attendance_forecast.forecast(con, "2025-03-14")
        regs = con.execute("SELECT COUNT(*) FROM person_status").fetchone()[0]
        recent = con.execute("SELECT COUNT(*) FROM person_status WHERE registered_at >= '2025-03-01'").fetchone()[0]
    assert f["kind"] == "forecast" and f["registrations_to_date"] == regs == 1506
    expect = (1506 + recent / 14 * 28) * f["confirm_rate_mature"] * 0.72
    assert f["mid"] == pytest.approx(expect)
    assert f["goal"] == 1800                               # the 2,200 goal did not exist yet


def test_forecast_becomes_actual_after_event():
    with db.snapshot("2025-04-13") as con:
        f = attendance_forecast.forecast(con, "2025-04-13")
    assert f["kind"] == "actual" and f["attendees"] == 2050


# ---------- growth model
CFG = gm.load_config()


def _independent_base():
    """Re-implementation of the documented equations, sharing no code with the model."""
    infl, ov, hc, k, res, rel, walk = 1.10, 0.08, 0.95, 0.20, 0.20, 0.80, 125
    H = {"P1": (31000, 450, 420, 385, 9), "P3": (42000, 520, 480, 390, 13), "B1": (14000, 250, 225, 195, 6), "B2": (16000, 200, 185, 165, 3)}
    B = {"P1": (285000, .85), "P3": (170000, .85), "B1": (25000, .50), "B2": (35000, .70)}
    regs = {c: H[c][1] * (B[c][0] / (H[c][0] * infl)) ** B[c][1] for c in H}
    H["P2"] = (19000, 350, 320, 275, 9)
    regs["P2"] = k * sum(regs.values())
    tot_att = tot_conf = wl = 0
    for c, r in regs.items():
        u = r * (1 - ov) if c in ("P1", "P2", "P3") else r
        _, hr, hc_, ha, hw = H[c]
        show = ha / hc_ * hc
        tot_conf += u * hc_ / hr
        tot_att += u * hc_ / hr * show
        wl += u * hw / hr * rel * show
    return tot_att + (tot_conf - tot_att) * res + wl + walk, regs


def test_base_case_matches_independent_reimplementation():
    expect, regs = _independent_base()
    r = gm.run("Base", CFG)
    assert r["attendees"] == pytest.approx(expect, rel=1e-9)
    got = {x["id"]: x["registrations_gross"] for x in r["channels"]}
    for c, v in regs.items():
        assert got[c] == pytest.approx(v)


def test_contributions_reconcile_to_total():
    for s in gm.SCENARIOS:
        r = gm.run(s, CFG)
        assert sum(c["attendees"] for c in r["contributions"]) + r["walk_ins"] == pytest.approx(r["demand"])
        assert r["total_budget"] == pytest.approx(750000)
        assert r["attendees"] <= r["capacity"]["unique_external_cap"] + 1e-6


def test_targets_are_not_above_the_model():
    t = CFG["targets"]
    assert t["base_attendees"] <= gm.run("Base", CFG)["attendees"]
    assert t["stretch_attendees"] <= gm.run("Stretch", CFG)["attendees"]


def test_rejected_idea_contributes_nothing():
    r = gm.run("Base", CFG)
    assert all(c["id"] != "P5" for c in r["contributions"])
    assert next(c for c in CFG["channels"] if c["id"] == "P5")["budget"] == 0


def test_capacity_by_hand():
    r = gm.run("Base", CFG)["capacity"]
    daily = 3000 * 1.5 * 0.9 * 0.85
    assert r["daily_external_admissions"] == pytest.approx(daily)
    assert r["cumulative_unique_cap"] == pytest.approx(daily * 3 / 1.55)
    assert r["peak_day_unique_cap"] == pytest.approx(daily / 0.60)


def test_capacity_constraint_binds():
    r = gm.run("Base", CFG, driver_overrides={"simultaneous_occupancy": 1500})
    assert r["capacity_limited"] and r["attendees"] == pytest.approx(r["capacity"]["unique_external_cap"])
    assert r["turned_away"] == pytest.approx(r["demand"] - r["attendees"])


def test_scenarios_are_ordered_and_monotone():
    a = {s: gm.run(s, CFG)["attendees"] for s in gm.SCENARIOS}
    assert a["Conservative"] < a["Base"] < a["Stretch"]
    assert gm.run("Base", CFG, budget_scale=0.7)["attendees"] < a["Base"]
    assert gm.run("Base", CFG, driver_overrides={"overlap": 0.3})["attendees"] < a["Base"]


def test_diminishing_returns():
    b = gm.benchmarks()["C04"]
    one, two = (gm.channel_registrations(x, b, 0.85, 0.1) for x in (100000, 200000))
    assert two / one == pytest.approx(2 ** 0.85)
    assert gm.channel_registrations(0, b, 0.85, 0.1) == 0
    assert gm.channel_registrations(b["spend"] * 1.1, b, 0.85, 0.1) == pytest.approx(b["registrations"])   # anchored on 2025


def test_squad_rewards_cannot_exceed_budget():
    cfg = gm.load_config()
    next(c for c in cfg["channels"] if c["id"] == "P2")["budget"] = 30000
    row = next(x for x in gm.run("Base", cfg)["channels"] if x["id"] == "P2")
    assert row["reward_budget_limited"]
    paid = 15000 + 90 * row["attended_gross"]
    assert paid == pytest.approx(30000)


def test_overlap_is_not_double_counted():
    r = gm.run("Base", CFG)
    gross = sum(c["gross_attendees"] for c in r["contributions"] if c["kind"] != "conversion")
    net = sum(c["attendees"] for c in r["contributions"] if c["kind"] != "conversion")
    assert gross - net == pytest.approx(r["overlap_removed"]) and r["overlap_removed"] > 0


def test_priority_scores_by_hand():
    p = {x["id"]: x for x in gm.prioritise(CFG)}
    x = p["P1"]
    assert x["score"] == pytest.approx(x["incremental_attendees"] * 0.8 / (34 + 28.5))
    assert [y["id"] for y in gm.prioritise(CFG)] == ["P1", "P2", "P3", "P4", "P5"]


def test_reallocation_preserves_money_and_caps():
    r = gm.reallocate(CFG)
    assert sum(m["suggested"] for m in r["moves"]) + r["unallocated"] == pytest.approx(sum(m["current"] for m in r["moves"]))
    assert r["gain"] >= 0
    assert all(m["suggested"] <= next(c["cap_budget"] for c in CFG["channels"] if c["id"] == m["id"]) for m in r["moves"])


def test_plan_pace_by_hand():
    t = plan_tracker.track()
    assert t["expected_share"] == pytest.approx((36 + 110 + 200 + 279) / 2800)      # first four 2025 weeks
    p1 = next(c for c in t["campaigns"] if c["plan_campaign_id"] == "P1")
    assert p1["registrations"] == 62 + 148 + 186 + 205
    assert p1["pace"] == pytest.approx(601 / (p1["target_registrations"] * 625 / 2800))
    assert t["data_label"] == "SIMULATED"


# ---------- gate lines: slide, product and model must agree
def test_gate_lines_come_from_the_cost_gate():
    with db.snapshot("2025-04-20", "original") as con:
        b = gm.benchmarks(con)
    lines = {c["id"]: c["cost_lines"] for c in CFG["channels"] if "cost_lines" in c}
    for pid, tranche, key in (("P1", 90000, "scale"), ("P1", 185000, "gate2"), ("P3", 60000, "scale")):
        g = gm.gate_line(CFG, b, pid, tranche)
        assert 0 <= g["cost_per_confirmed_at_tranche"] - lines[pid][key] < 1.5, (pid, tranche)      # rounded down, never up
        assert abs(g["full_budget_allowance"] - lines[pid]["stop"]) < 1
    # independent check of the League break-even: at that elasticity the full budget costs exactly the gate
    e = gm.gate_line(CFG, b, "P1", 90000)["break_even_elasticity"]
    att = 450 * (285000 / 34100) ** e * (420 / 450) * (385 / 420) * 0.95 * 0.92
    assert 285000 / att == pytest.approx(750000 / 4600, rel=1e-4)


def test_old_loose_line_would_have_passed_a_failing_league():
    regs = lambda s, e: 450 * (s / 34100) ** e
    assert 90000 / (regs(90000, 0.60) * 420 / 450) < 125                                   # passes the old line
    assert 285000 / (regs(285000, 0.60) * 385 / 450 * 0.95 * 0.92) > 2 * 100               # but far over the gate at full scale
    assert 90000 / (regs(90000, 0.60) * 420 / 450) > 100                                   # caught by the new line


def test_tracker_uses_the_same_lines():
    from src.management import store
    t = {c["plan_campaign_id"]: c for c in plan_tracker.track()["campaigns"]}
    assert (t["P1"]["scale_line"], t["P1"]["stop_line"]) == (100, 130) and (t["P3"]["scale_line"], t["P3"]["stop_line"]) == (99, 116)
    assert t["P1"]["verdict"] == "SCALE" and t["P3"]["verdict"] == "STOP"                  # simulated rehearsal rows
    store.add_update("P1", "2027-02-01", 9000, 0, 0, 0, 0)                                 # cost rises to about 108
    assert next(c for c in plan_tracker.track()["campaigns"] if c["plan_campaign_id"] == "P1")["verdict"] == "CHANGE"
    store.add_update("P1", "2027-02-01", 20000, 0, 0, 0, 0)                                # and to about 146
    assert next(c for c in plan_tracker.track()["campaigns"] if c["plan_campaign_id"] == "P1")["verdict"] == "STOP"
