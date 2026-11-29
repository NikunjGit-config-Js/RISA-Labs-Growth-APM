"""SCALE / CHANGE / STOP rules.

Historical rule: compare a campaign's downstream cost with what the approved
budget can afford per goal attendee. Impressions and clicks never trigger SCALE.
"""
from __future__ import annotations

from src import config
from src.analytics import metrics
from src.database import db

RULES = {"scale_at": 0.75, "stop_at": 1.50, "min_sample_decide": 100, "min_sample_signal": 50, "opt_out_guardrail": 0.08,
         "show_prior": 0.72, "recent_days": 14, "min_budget_share_to_stop": 0.10}
SHOW_PRIOR_SOURCE = "PheedLoop Event Data Lab #05 (Apr 2026): free events have a median no-show of about 28%, so 72% show."


def campaign_decisions(con, as_of: str) -> dict:
    t = db.one(con, "SELECT * FROM current_target")
    if not t or not t["unique_external_visitors_goal"]:
        return {"as_of": as_of, "available": False, "decisions": []}
    allowable_cpa = t["marketing_budget_inr"] / t["unique_external_visitors_goal"]
    post = as_of >= config.EVENT_END
    allowable = allowable_cpa if post else allowable_cpa * RULES["show_prior"]
    unit = "verified attendee" if post else "confirmed registration"
    # Before the event a STOP must be (a) material: 10%+ of the approved budget is already spent, and
    # (b) sustained: the last 14 days are bad as well. Small bets get time. Without (a) the 2025 data would have
    # stopped College Partnerships on 14 March, days before it became the best-converting volume channel.
    recent = {} if post else {w["campaign_id"]: w for w in metrics.window_metrics(
        con, metrics.day_add(as_of, 1 - RULES["recent_days"]), as_of)}
    out = []
    for r in metrics.campaign_table(con):
        n = r["attendees"] if post else r["confirmed"]
        sample = r["registrations"]
        cost = metrics.div(r["spend_inr"], n)
        ratio = metrics.div(cost, allowable) if cost is not None else None
        why, verdict = [], "CHANGE"
        if sample < RULES["min_sample_signal"]:
            why.append(f"Insufficient evidence: {sample} registrations, below the {RULES['min_sample_signal']}-registration minimum")
        elif ratio is None:
            why.append(f"Spend recorded but no {unit} yet")
        elif ratio <= RULES["scale_at"]:
            verdict = "SCALE"
        elif ratio >= RULES["stop_at"]:
            recent_ratio = None
            if not post:
                w = recent[r["campaign_id"]]
                exp_conf = w["registrations"] * (r["confirm_rate"] or 0)
                recent_ratio = (w["spend_inr"] / exp_conf / allowable) if exp_conf else (9.99 if w["spend_inr"] > 0 else 0.0)
            if sample < RULES["min_sample_decide"]:
                why.append(f"Cost is above the stop line, but only {sample} registrations (need {RULES['min_sample_decide']})")
            elif not post and r["spend_inr"] < RULES["min_budget_share_to_stop"] * t["marketing_budget_inr"]:
                why.append(f"Cost is above the stop line, but only INR {r['spend_inr']:,} "
                           f"({r['spend_inr'] / t['marketing_budget_inr']:.0%} of budget) is at risk, so it keeps its test budget")
            elif post or recent_ratio >= RULES["stop_at"]:
                verdict = "STOP"
            else:
                why.append(f"Cumulative cost is above the stop line, but the last 14 days run at {recent_ratio:.2f}x, so it is recovering")
        if ratio is not None:
            why.append(f"INR {cost:,.0f} per {unit} is {ratio:.2f}x the INR {allowable:,.0f} the budget allows")
        guard = r["opt_out_rate"] is not None and r["opt_out_rate"] > RULES["opt_out_guardrail"]
        if guard:
            why.append(f"Guardrail breach: opt-out rate {r['opt_out_rate']:.1%} is above {RULES['opt_out_guardrail']:.0%}")
            if verdict == "SCALE":
                verdict = "CHANGE"
        if post and r["show_rate"] is not None:
            why.append(f"Confirmed-to-attended {r['show_rate']:.1%}")
        out.append({"campaign_id": r["campaign_id"], "campaign_name": r["campaign_name"], "owner_name": r["owner_name"],
                    "verdict": verdict, "spend_inr": r["spend_inr"], "registrations": sample, "outcome_count": n,
                    "cost_per_outcome": cost, "allowable_cost": allowable, "ratio_to_allowable": ratio,
                    "opt_out_rate": r["opt_out_rate"], "guardrail_breached": guard, "reasons": why})
    order = {"STOP": 0, "CHANGE": 1, "SCALE": 2}
    out.sort(key=lambda d: (order[d["verdict"]], -(d["ratio_to_allowable"] or 0)))
    return {"as_of": as_of, "available": True, "basis": "post-event actual attendance" if post else "pre-event: cost per confirmed registration",
            "outcome_unit": unit, "allowable_cost_per_attendee": allowable_cpa, "allowable_cost_per_outcome": allowable,
            "rules": RULES, "show_prior_source": None if post else SHOW_PRIOR_SOURCE, "decisions": out,
            "definition": "SCALE <= 0.75x allowable cost with guardrails met; STOP >= 1.5x with 100+ registrations (before the event also: 10%+ of budget spent and the last 14 days >= 1.5x); otherwise CHANGE."}


def top_action(con, as_of: str) -> dict:
    """The single highest-value next move, from current data."""
    dec = campaign_decisions(con, as_of)
    if not dec.get("available") or not dec["decisions"]:
        return {"title": "No target version is effective yet", "detail": "Choose a later date."}
    stops = [d for d in dec["decisions"] if d["verdict"] == "STOP"]
    scales = sorted([d for d in dec["decisions"] if d["verdict"] == "SCALE"], key=lambda d: d["ratio_to_allowable"])
    if stops and scales:
        s, g = max(stops, key=lambda d: d["spend_inr"]), scales[0]
        return {"title": f"Move budget from {s['campaign_name']} to {g['campaign_name']}",
                "detail": f"{s['campaign_name']} costs INR {s['cost_per_outcome']:,.0f} per {dec['outcome_unit']} against an allowable "
                          f"INR {s['allowable_cost']:,.0f}. {g['campaign_name']} costs INR {g['cost_per_outcome']:,.0f}.",
                "campaign_id": s["campaign_id"], "campaign_name": s["campaign_name"]}
    worst = dec["decisions"][0]
    return {"title": f"Review {worst['campaign_name']}", "detail": "; ".join(worst["reasons"]),
            "campaign_id": worst["campaign_id"], "campaign_name": worst["campaign_name"]}
