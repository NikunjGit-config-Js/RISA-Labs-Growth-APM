"""Delhi 2027 plan tracking: pace against the 2025 registration curve, forecast and verdicts."""
from __future__ import annotations

import datetime as dt

from src import config
from src.analytics import metrics
from src.database import db
from src.forecasting import growth_model as gm

RULES = {"scale_pace": 1.0, "stop_pace": 0.5, "stop_cost": 1.5, "min_regs": 50, "min_regs_to_stop": 100, "min_weeks_to_stop": 3}


def pacing_curve(con=None) -> list[float]:
    """Cumulative share of 2025 registrations by campaign week (weeks 1-12, Mon-Sun)."""
    if con is None:
        with db.snapshot(config.HISTORY_END) as c:
            return pacing_curve(c)
    wk = [w["registrations"] for w in metrics.timeseries(con, "week") if w["registrations"]]
    total, run, out = sum(wk), 0, []
    for v in wk:
        run += v
        out.append(run / total if total else 0)
    return out


def track(scenario="Base") -> dict:
    cfg, bench = gm.effective_config(), gm.benchmarks()
    model = gm.run(scenario, cfg, bench)
    rows = {r["id"]: r for r in model["channels"]}
    curve = pacing_curve()
    with db.app() as con:
        camps = db.rows(con, "SELECT * FROM plan_campaigns ORDER BY plan_campaign_id")
        agg = {r["plan_campaign_id"]: r for r in db.rows(con, """SELECT plan_campaign_id, SUM(spend_inr) spend, SUM(registrations) regs,
            SUM(confirmed) confirmed, SUM(cancelled) cancelled, SUM(reported_reach) reach, MAX(week_start) last_week,
            COUNT(DISTINCT week_start) weeks FROM plan_updates GROUP BY 1""")}
        sim = con.execute("SELECT COUNT(*) FROM plan_updates WHERE source='simulated'").fetchone()[0]
        real = con.execute("SELECT COUNT(*) FROM plan_updates WHERE source<>'simulated'").fetchone()[0]
    start = dt.date.fromisoformat(cfg["event"]["campaign_start"])
    last = max((a["last_week"] for a in agg.values()), default=None)
    week_no = min(max((dt.date.fromisoformat(last) - start).days // 7 + 1, 1), len(curve)) if last else 0
    share = curve[week_no - 1] if week_no else 0.0
    goal, cap = cfg["targets"]["base_attendees"], cfg["budget_cap"]["value"]
    allowable = cap / goal
    out, proj_att, proj_regs = [], 0.0, 0.0
    for c in camps:
        pid = c["plan_campaign_id"]
        a, r = agg.get(pid), rows.get(pid)
        conf_rate = r["confirm_rate"] if r else None
        show = r["show_rate"] if r else None
        unique = (1 - model["drivers"]["overlap"]) if r and r["campus_channel"] else 1.0
        allowed_conf = allowable * show * unique if show else None
        lines = next((x.get("cost_lines") for x in cfg["channels"] if x["id"] == pid), None)
        d = {"plan_campaign_id": pid, "name": c["name"], "kind": c["kind"], "owner": c["owner"], "status": c["status"], "decision": c["decision"],
             "budget_inr": c["budget_inr"], "target_registrations": c["target_registrations"], "target_attendees": c["target_attendees"],
             "spend_inr": a["spend"] if a else 0, "registrations": a["regs"] if a else 0, "confirmed": a["confirmed"] if a else 0,
             "cancelled": a["cancelled"] if a else 0, "reported_reach": a["reach"] if a else 0}
        d["budget_utilisation"] = metrics.div(d["spend_inr"], d["budget_inr"])
        d["cost_per_confirmed"] = metrics.div(d["spend_inr"], d["confirmed"])
        d["confirm_rate"] = metrics.div(d["confirmed"], d["registrations"])
        d["allowable_cost_per_confirmed"] = allowed_conf
        d["cost_ratio"] = metrics.div(d["cost_per_confirmed"], allowed_conf) if d["cost_per_confirmed"] is not None and allowed_conf else None
        d["scale_line"] = lines["scale"] if lines else allowed_conf
        d["stop_line"] = lines["stop"] if lines else (allowed_conf * RULES["stop_cost"] if allowed_conf else None)
        d["cost_alone_can_stop"] = bool(lines)
        d["expected_registrations_to_date"] = (c["target_registrations"] or 0) * share
        d["pace"] = metrics.div(d["registrations"], d["expected_registrations_to_date"])
        active = c["status"] in ("planned", "live", "completed") and c["kind"] != "conversion"
        if active and r:
            if a and share and a["regs"]:
                p_regs = a["regs"] / share
                cr = d["confirm_rate"] if d["registrations"] >= RULES["min_regs"] else conf_rate
                d["projected_registrations"], d["projected_attendees"] = p_regs, p_regs * (cr or conf_rate) * show * unique
            else:
                d["projected_registrations"], d["projected_attendees"] = r["registrations"], r["attended"]
            proj_regs += d["projected_registrations"]
            proj_att += d["projected_attendees"]
        d["verdict"], d["reasons"] = _verdict(d, a, conf_rate, week_no)
        out.append(d)
    showup = model["showup_attendees"] * (proj_att / max(sum(x["attended"] for x in model["channels"]), 1e-9))
    projected = min(proj_att + showup + model["walk_ins"], model["capacity"]["unique_external_cap"])
    tot_spend = sum(d["spend_inr"] for d in out)
    return {"scenario": scenario, "campaigns": out, "week_no": week_no, "expected_share": share, "curve": curve,
            "has_updates": bool(agg), "simulated_rows": sim, "recorded_rows": real,
            "data_label": "SIMULATED" if sim and not real else "MIXED: simulated + recorded" if sim else "RECORDED" if real else "NO UPDATES YET",
            "model_attendees": model["attendees"], "projected_attendees": projected, "projected_registrations": proj_regs,
            "goal": goal, "stretch_goal": cfg["targets"]["stretch_attendees"], "gap_to_goal": goal - projected,
            "registrations": sum(d["registrations"] for d in out), "confirmed": sum(d["confirmed"] for d in out),
            "spend_inr": tot_spend, "budget_cap": cap, "planned_budget": model["total_budget"], "remaining_budget": cap - tot_spend,
            "allowable_cpa": allowable, "capacity": model["capacity"], "walk_ins": model["walk_ins"], "model": model, "rules": RULES,
            "note": "Projection = registrations to date divided by the 2025 cumulative registration curve, then confirm and show rates. "
                    "It is a forecast. No 2027 attendance exists."}


def _verdict(d, a, conf_rate, week_no):
    if d["status"] in ("rejected", "stopped"):
        return "STOP", [f"Status is {d['status']}; contributes nothing to the plan"]
    if d["kind"] == "conversion":
        return "N/A", ["Judged by experiment E4 (confirmed-to-attended), not by registrations"]
    if not a or d["registrations"] == 0:
        return "NO DATA", ["No performance update recorded yet"]
    why = []
    if d["pace"] is not None:
        why.append(f"{d['pace']:.0%} of the registrations expected by week {week_no}")
    if d["cost_ratio"] is not None:
        why.append(f"INR {d['cost_per_confirmed']:,.0f} per confirmed vs INR {d['allowable_cost_per_confirmed']:,.0f} allowed at full budget; scale line INR {d['scale_line']:.0f}")
    if conf_rate and d["confirm_rate"] is not None and d["registrations"] >= RULES["min_regs"] and d["confirm_rate"] < conf_rate - 0.08:
        why.append(f"Confirm rate {d['confirm_rate']:.0%} is below the 2025 benchmark {conf_rate:.0%}")
    if d["registrations"] < RULES["min_regs"]:
        return "CHANGE", why + [f"Insufficient evidence: fewer than {RULES['min_regs']} registrations"]
    weak_confirm = conf_rate and d["confirm_rate"] is not None and d["confirm_rate"] < conf_rate - 0.08
    cost = d["cost_per_confirmed"]
    if d["pace"] >= RULES["scale_pace"] and cost is not None and d["scale_line"] and cost <= d["scale_line"] and not weak_confirm:
        return "SCALE", why
    if d["cost_alone_can_stop"] and cost is not None and cost > d["stop_line"] and week_no >= RULES["min_weeks_to_stop"] and d["registrations"] >= RULES["min_regs_to_stop"]:
        return "STOP", why + [f"Above the stop line of INR {d['stop_line']:.0f}: already over the full-budget allowance, and cost only rises with scale"]
    if week_no >= RULES["min_weeks_to_stop"] and d["pace"] < RULES["stop_pace"] and (d["cost_ratio"] or 0) >= RULES["stop_cost"]:
        return "STOP", why
    return "CHANGE", why
