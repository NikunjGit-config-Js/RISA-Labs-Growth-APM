"""Data handling: de-duplication, identity, snapshots, leakage and protection."""
import sqlite3

import pandas as pd
import pytest

from src import config
from src.analytics import metrics
from src.database import db
from src.ingestion import loader


def _people(raw, *types):
    p = raw["People"]
    return set(p[p.person_type.isin(types)].person_id)


# ---------- original workbook versus an independent pandas calculation
def test_row_counts_and_duplicates():
    r = loader.load_report("original")["sheets"]
    got = {k: (v["raw_rows"], v["exact_duplicate_rows"], v["conflicting_id_rows"], v["clean_rows"]) for k, v in r.items()}
    assert got["daily_marketing"] == (483, 2, 0, 481)
    assert got["registration_history"] == (5911, 4, 0, 5907)
    assert got["checkins"] == (3390, 20, 0, 3370)
    assert got["people"] == (3685, 0, 0, 3685)
    assert got["registrations"] == (2840, 0, 0, 2840)
    assert got["interactions"] == (11650, 0, 0, 11650)


def test_no_orphans_or_conflicts():
    r = loader.load_report("original")
    assert all(x["orphans"] == 0 for x in r["relationships"])
    assert r["conflicts"] == [] and r["issues"] == []
    assert r["shared_display_names"] == 3


@pytest.mark.parametrize("day", ["2025-01-25", "2025-02-15", "2025-03-14", "2025-03-15", "2025-04-01", "2025-04-12", "2025-04-13", "2025-04-20"])
def test_snapshot_matches_independent_pandas(raw, day):
    end = pd.Timestamp(day) + pd.Timedelta(days=1)
    ext = _people(raw, "external")
    reg = raw["Registrations"]
    reg = reg[(reg.registered_at < end) & reg.person_id.isin(ext)]
    h = raw["Registration History"]
    last = h[h.effective_at < end].sort_values(["effective_at", "history_id"]).groupby("registration_id").status.last()
    status = reg.registration_id.map(last).value_counts()
    c = raw["Check-ins"]
    att = c[(c.occurred_at < end) & (c.result == "admitted") & (c.verification == "verified") & c.person_id.isin(ext)].person_id.nunique()
    m = raw["Daily Marketing"]
    with db.snapshot(day) as con:
        f = metrics.funnel(con)
    assert f["registrations"] == reg.person_id.nunique()
    for s in ("confirmed", "cancelled", "waitlisted", "interested"):
        assert f[s] == int(status.get(s, 0)), s
    assert f["attendees"] == att
    assert f["spend_inr"] == int(m[m.activity_date < end].marketing_spend_inr.sum())
    assert f["identified_people"] == int((raw["People"][raw["People"].person_type == "external"].first_seen_at < end).sum())


def test_final_numbers_hand_checked():
    with db.snapshot("2025-04-20") as con:
        f = metrics.funnel(con)
    assert (f["registrations"], f["confirmed"], f["registered_attendees"], f["walk_in_attendees"], f["attendees"]) == (2800, 2500, 1925, 125, 2050)
    assert f["spend_inr"] == 274000
    assert f["cost_per_attendee"] == pytest.approx(133.658, abs=0.001)


def test_target_versions_switch_on_effective_date():
    for day, goal, budget in (("2025-03-14", 1800, 240000), ("2025-03-15", 2200, 300000)):
        with db.snapshot(day) as con:
            t = metrics.target_status(con, day)
        assert t["goals"]["attendees"]["goal"] == goal and t["budget_inr"] == budget


def test_vendor_credits_post_on_their_own_date():
    spend = {}
    for day in ("2025-04-15", "2025-04-16", "2025-04-18"):
        with db.snapshot(day) as con:
            spend[day] = metrics.funnel(con)["spend_inr"]
    assert spend == {"2025-04-15": 276500, "2025-04-16": 274500, "2025-04-18": 274000}


def test_daily_counts_reconcile_with_unique_total():
    with db.snapshot("2025-04-20") as con:
        a = metrics.attendance(con, "2025-04-20")
    assert sum(d["unique_external_present"] for d in a["by_day"]) - a["people_present_on_more_than_one_day"] == 2050
    assert a["registered"] + a["walk_ins"] == 2050


def test_no_attendance_before_event_and_day1_only():
    with db.snapshot("2025-04-11") as con:
        assert metrics.funnel(con)["attendees"] == 0
    with db.snapshot("2025-04-12") as con:
        assert metrics.funnel(con)["attendees"] == 1430


def test_every_view_is_free_of_future_rows():
    cols = {"people": "first_seen_at", "interactions": "occurred_at", "registrations": "registered_at", "registration_history": "effective_at",
            "checkins": "occurred_at", "daily_marketing": "activity_date", "targets": "effective_at", "registration_status": "status_since"}
    with db.snapshot("2025-03-14") as con:
        for v, c in cols.items():
            assert (con.execute(f"SELECT MAX({c}) FROM {v}").fetchone()[0] or "") < "2025-03-15", v


# ---------- trap workbook, expectations derived by hand
def test_trap_duplicates_and_conflicts(trap):
    s = trap["sheets"]
    assert s["daily_marketing"]["exact_duplicate_rows"] == 1 and s["checkins"]["exact_duplicate_rows"] == 1
    assert s["registration_history"]["exact_duplicate_rows"] == 1
    assert trap["conflicts"] == [{"table": "registration_history", "id": "HX", "variants": 2, "differs_in": ["status"]}]


def test_trap_attendance_rules(trap):
    """P1 (3 admissions), P3 (denied then admitted), P5 (walk-in). Not P2 unverified, P4 internal, P6 staff, P7 pending, P8 denied."""
    with db.snapshot("2025-04-20") as con:
        ids = {r["person_id"] for r in db.rows(con, "SELECT person_id FROM verified_attendees")}
        f = metrics.funnel(con)
    assert ids == {"P1", "P3", "P5"}
    assert f["attendees"] == 3 and f["walk_in_attendees"] == 1
    with db.snapshot("2025-04-12") as con:
        assert {r["person_id"] for r in db.rows(con, "SELECT person_id FROM verified_attendees")} == {"P1", "P5"}


def test_trap_people_not_registrations(trap):
    with db.snapshot("2025-04-20") as con:
        f = metrics.funnel(con)
    assert f["registrations"] == 6          # P1 registered twice; P4 is internal
    with db.snapshot("2025-04-20") as con:  # same display name, two identities
        assert con.execute("SELECT COUNT(DISTINCT person_id) FROM people WHERE person_name='Asha Rao'").fetchone()[0] == 2


def test_trap_cancel_and_reconfirm(trap):
    def status(day, pid):
        with db.snapshot(day) as con:
            return db.one(con, "SELECT status FROM person_status WHERE person_id=?", (pid,)).get("status")
    assert status("2025-02-05", "P1") == "confirmed"
    assert status("2025-02-25", "P1") == "interested"   # R1 cancelled, R2 still interested
    assert status("2025-03-20", "P1") == "confirmed"    # reconfirmed


def test_trap_end_of_day_and_timezone(trap):
    def regs(day):
        with db.snapshot(day) as con:
            return {r["person_id"] for r in db.rows(con, "SELECT person_id FROM registrations")}
    assert "P3" not in regs("2025-03-13") and "P3" in regs("2025-03-14")   # 23:59:59 counts on the 14th
    assert "P9" not in regs("2025-03-14") and "P9" in regs("2025-03-15")   # 18:45 UTC is 00:15 IST next day
    with db.snapshot("2025-03-14") as con:
        assert db.one(con, "SELECT status FROM person_status WHERE person_id='P2'")["status"] == "confirmed"
    with db.snapshot("2025-03-15") as con:
        assert db.one(con, "SELECT status FROM person_status WHERE person_id='P2'")["status"] == "cancelled"


def test_trap_spend_credits_zero_denominators(trap):
    with db.snapshot("2025-04-15") as con:
        t = {r["campaign_id"]: r for r in metrics.campaign_table(con)}
    assert t["C01"]["spend_inr"] == 800 and t["C02"]["spend_inr"] == 0
    assert t["C03"]["cost_per_registration"] is None and t["C03"]["show_rate"] is None   # no division by zero
    with db.snapshot("2025-04-16") as con:
        assert metrics.funnel(con)["spend_inr"] == 750


# ---------- protection and bad input
def test_source_tables_refuse_writes():
    con = sqlite3.connect(config.source_db_path("original"))
    for sql in ("DELETE FROM people", "UPDATE campaigns SET campaign_name='x'", "INSERT INTO targets DEFAULT VALUES"):
        with pytest.raises(sqlite3.DatabaseError, match="immutable"):
            con.execute(sql)
    con.close()


def test_snapshot_connection_is_read_only():
    with db.snapshot("2025-04-20") as con:
        with pytest.raises(sqlite3.OperationalError):
            con.execute("DELETE FROM main.tasks")


def test_bad_workbook_is_rejected(tmp_path):
    p = tmp_path / "bad.xlsx"
    pd.DataFrame({"a": [1]}).to_excel(p, index=False)
    with pytest.raises(loader.WorkbookError, match="missing sheet"):
        loader.read_workbook(p)


def test_bad_dates_are_rejected():
    for bad in ("2025-13-01", "'; DROP TABLE people;--", "yesterday"):
        with pytest.raises(ValueError):
            db.parse_day(bad)


def test_original_workbook_unchanged():
    assert loader.file_hash(config.ORIGINAL_XLSX) == "d63f3e013e9a823e28ab0a0587703b2ed4344e443ade185606c2ce3427203469"
