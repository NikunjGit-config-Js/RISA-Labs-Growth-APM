"""Pre-event attendance forecast for the historical snapshots.

Uses only information available at the snapshot date. The 2025 show rate is not
known before the event, so an external prior (72%) is used instead.
"""
from __future__ import annotations

import datetime as dt

from src import config
from src.analytics import metrics
from src.analytics.decisions import RULES, SHOW_PRIOR_SOURCE
from src.database import db

SHOW = {"low": 0.60, "mid": RULES["show_prior"], "high": 0.80}
MATURE_DAYS = 5


def forecast(con, as_of: str) -> dict:
    f = metrics.funnel(con)
    goal = db.one(con, "SELECT unique_external_visitors_goal g FROM current_target").get("g")
    base = {"as_of": as_of, "goal": goal}
    if as_of >= config.EVENT_END:
        return {**base, "kind": "actual", "attendees": f["attendees"], "achievement": metrics.div(f["attendees"], goal),
                "note": "Event finished. This is verified attendance, not a forecast."}
    if f["registrations"] == 0:
        return {**base, "kind": "unavailable", "note": "No registrations yet, so there is nothing to project from."}
    days_left = (dt.date.fromisoformat(config.EVENT_START) - dt.date.fromisoformat(as_of)).days - 1
    days_left = max(days_left, 0)
    since = metrics.day_add(as_of, -13)
    recent = con.execute("SELECT COUNT(*) FROM person_status WHERE registered_at >= ?", (since,)).fetchone()[0]
    run_rate = recent / 14
    cutoff = metrics.day_add(as_of, -MATURE_DAYS + 1)
    m = db.one(con, "SELECT COUNT(*) n, SUM(status='confirmed') c FROM person_status WHERE registered_at < ?", (cutoff,))
    confirm = metrics.div(m["c"] or 0, m["n"]) or f["confirm_rate"] or 0
    res = {}
    for k, rr in (("low", 0.75), ("mid", 1.0), ("high", 1.25)):
        regs = f["registrations"] + run_rate * rr * days_left
        res[k] = regs * confirm * SHOW[k]
    out = {**base, "kind": "forecast", "days_to_event": days_left, "registrations_to_date": f["registrations"],
           "run_rate_per_day_last_14d": run_rate, "projected_registrations": f["registrations"] + run_rate * days_left,
           "confirm_rate_mature": confirm, "show_rate_prior": SHOW, "show_rate_source": SHOW_PRIOR_SOURCE,
           "low": res["low"], "mid": res["mid"], "high": res["high"], "attendees": res["mid"],
           "achievement": metrics.div(res["mid"], goal), "gap_to_goal": (goal - res["mid"]) if goal else None,
           "projected_cost_per_attendee": metrics.div(f["spend_inr"], res["mid"]),
           "note": "Excludes walk-ins because no earlier event is available to estimate them. Uses no information dated after the snapshot."}
    if goal and run_rate > 0 and days_left > 0:
        need_regs = goal / (confirm * SHOW["mid"]) - f["registrations"] if confirm else None
        out["registrations_per_day_needed"] = need_regs / days_left if need_regs is not None else None
    return out


def backtest(dates=("2025-02-15", "2025-03-01", "2025-03-15", "2025-04-01", "2025-04-11")) -> list[dict]:
    """Forecast made on each date versus the attendance later observed."""
    with db.snapshot(config.HISTORY_END) as con:
        f = metrics.funnel(con)
    out = []
    for d in dates:
        with db.snapshot(d) as con:
            r = forecast(con, d)
        if r["kind"] != "forecast":
            continue
        out.append({"as_of": d, "low": r["low"], "forecast": r["mid"], "high": r["high"],
                    "actual_registered_attendees": f["registered_attendees"], "actual_all": f["attendees"],
                    "error_vs_registered": metrics.div(r["mid"] - f["registered_attendees"], f["registered_attendees"]),
                    "actual_inside_range": r["low"] <= f["registered_attendees"] <= r["high"]})
    return out
