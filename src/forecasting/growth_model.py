"""Delhi 2027 growth model: deterministic, explainable, one config.

For an acquisition channel c (2025 benchmark: spend h, registrations r):

    registrations = r * (budget / (h * (1 + inflation))) ** elasticity
    confirmed     = registrations * observed confirm rate
    attended      = confirmed * observed show rate * (1 - transfer haircut)

Referral:   squad registrations = k_factor * all non-referred registrations
Overlap:    campus channels' registrations * (1 - overlap)         (never double count)
Conversion: Show-Up Engine adds released waitlist + rescued no-shows to people
            already registered, so it is downstream, not new acquisition
Capacity:   total is limited by the lower of the cumulative and peak-day caps
"""
from __future__ import annotations

import copy
import json

from src import config
from src.database import db

SCENARIOS = ("Conservative", "Base", "Stretch")


def load_config() -> dict:
    return json.loads(config.PLAN_CONFIG.read_text(encoding="utf-8"))


def effective_config() -> dict:
    """Config file + edits saved in the app (channel budgets, drivers, capacity)."""
    cfg = load_config()
    with db.app() as con:
        overrides = {r["path"]: r["value"] for r in con.execute("SELECT path, value FROM scenario_overrides")}
        plan = {r["plan_campaign_id"]: dict(r) for r in con.execute("SELECT * FROM plan_campaigns")}
    for path, value in overrides.items():
        section, _, key = path.partition(".")
        if section in ("drivers", "capacity", "reserves", "market") and key in cfg[section]:
            cfg[section][key]["value"] = value
        elif path == "budget_cap":
            cfg["budget_cap"]["value"] = value
        elif section == "channel":
            cid, _, field = key.partition(".")
            for ch in cfg["channels"]:
                if ch["id"] == cid and field in ("elasticity", "reward_per_attendee", "fixed_cost"):
                    ch[field] = value
    # Campaign Manager is the owner of budgets and status, so edits there flow into the forecast.
    known = {ch["id"] for ch in cfg["channels"]}
    for ch in cfg["channels"]:
        p = plan.get(ch["id"])
        if p:
            active = p["status"] in ("planned", "live", "completed")
            ch["budget"] = p["budget_inr"] if active else 0
            ch["owner"], ch["name"], ch["status"] = p["owner"], p["name"], p["status"]
            if ch["kind"] == "rejected" and active and p["budget_inr"] > 0:
                ch["kind"] = "acquisition"   # the team reopened the rejected idea, so it now counts
    for pid, p in plan.items():
        if pid not in known and p["benchmark_campaign_id"] and p["status"] in ("planned", "live", "completed"):
            cfg["channels"].append({
                "id": pid, "name": p["name"], "kind": "acquisition", "benchmark": p["benchmark_campaign_id"],
                "budget": p["budget_inr"], "elasticity": 0.70, "campus_channel": False, "owner": p["owner"],
                "person_weeks": 6, "cap_budget": None, "status": p["status"], "user_added": True})
    return cfg


def benchmarks(con=None) -> dict:
    """2025 rates per campaign, measured at the end of history in the active dataset."""
    if con is None:
        with db.snapshot(config.HISTORY_END) as c:
            return benchmarks(c)
    out = {}
    data = db.rows(con, "SELECT * FROM campaign_metrics")
    combo = {k: sum(r[k] for r in data if r["campaign_id"] in ("C02", "C03")) for k in
             ("spend_inr", "registrations", "confirmed", "attendees", "identified_people", "waitlisted", "reported_reach")}
    for r in data + [{**combo, "campaign_id": "C02+C03", "campaign_name": "Paid Social + Creator Partners"}]:
        out[r["campaign_id"]] = {
            "name": r["campaign_name"], "spend": r["spend_inr"], "registrations": r["registrations"],
            "confirmed": r["confirmed"], "attendees": r["attendees"], "people": r["identified_people"],
            "confirm_rate": _div(r["confirmed"], r["registrations"]), "show_rate": _div(r["attendees"], r["confirmed"]),
            "waitlist_rate": _div(r["waitlisted"], r["registrations"]),
            "people_to_reg": _div(r["registrations"], r["identified_people"]),
            "cpa": _div(r["spend_inr"], r["attendees"]), "cpr": _div(r["spend_inr"], r["registrations"])}
    return out


def _div(a, b):
    return a / b if b else 0.0


def drivers_for(cfg: dict, scenario: str) -> dict:
    d = {k: v["value"] for k, v in cfg["drivers"].items()}
    d.update({k: v["value"] for k, v in cfg["capacity"].items()})
    d["elasticity_delta"] = 0.0
    d.update(cfg["scenarios"].get(scenario, {}))
    return d


def capacity(cfg: dict, d: dict) -> dict:
    daily = d["simultaneous_occupancy"] * d["turns_per_day"] * d["safety_utilisation"] * (1 - d["internal_share"])
    cumulative = daily * cfg["event"]["days"] / max(d["visit_days_per_person"], 0.01)
    peak = daily / max(d["peak_day_share"], 0.01)
    return {"daily_external_admissions": daily, "cumulative_unique_cap": cumulative, "peak_day_unique_cap": peak,
            "unique_external_cap": min(cumulative, peak),
            "binding": "peak day" if peak < cumulative else "cumulative visits"}


EMPTY_BENCH = {"name": "no benchmark in this dataset", "spend": 0, "registrations": 0, "confirmed": 0, "attendees": 0, "people": 0,
               "confirm_rate": 0.0, "show_rate": 0.0, "waitlist_rate": 0.0, "people_to_reg": 0.0, "cpa": 0.0, "cpr": 0.0}


def channel_registrations(budget: float, bench: dict, elasticity: float, inflation: float) -> float:
    if budget <= 0 or bench["spend"] <= 0:   # no usable 2025 anchor (for example a workbook without this campaign)
        return 0.0
    return bench["registrations"] * (budget / (bench["spend"] * (1 + inflation))) ** elasticity


def run(scenario: str = "Base", cfg: dict | None = None, bench: dict | None = None,
        driver_overrides: dict | None = None, budget_scale: float = 1.0) -> dict:
    cfg = copy.deepcopy(cfg) if cfg else effective_config()
    bench = bench or benchmarks()
    d = drivers_for(cfg, scenario)
    d.update(driver_overrides or {})
    for ch in cfg["channels"]:
        ch["budget"] = ch["budget"] * budget_scale
    reserves = {k: v["value"] * budget_scale for k, v in cfg["reserves"].items()}
    if d.get("contingency_deployed"):
        # Released at a gate: 35% tops up squad rewards, 65% goes pro rata to acquisition channels.
        extra = reserves["contingency"]
        acq = [c for c in cfg["channels"] if c["kind"] == "acquisition" and c["budget"] > 0]
        ref = [c for c in cfg["channels"] if c["kind"] == "referral" and c["budget"] > 0]
        to_acq = extra * (0.65 if ref else 1.0) if acq else 0.0
        total = sum(c["budget"] for c in acq) or 1
        for c in acq:
            c["budget"] += to_acq * c["budget"] / total
        for c in ref:
            c["budget"] += extra * 0.35 / len(ref)
        reserves["contingency"] = extra - to_acq - (extra * 0.35 if ref else 0.0)

    res, seeds = [], 0.0
    for ch in cfg["channels"]:
        if ch["kind"] in ("acquisition", "baseline"):
            b = bench.get(ch["benchmark"], EMPTY_BENCH)
            e = min(max(ch["elasticity"] + d["elasticity_delta"], 0.05), 1.0)
            regs = channel_registrations(ch["budget"], b, e, d["cost_inflation"])
            seeds += regs
            res.append(_row(ch, b, regs, d, e))
    for ch in cfg["channels"]:
        if ch["kind"] == "referral":
            b = bench.get(ch["benchmark"], EMPTY_BENCH)
            regs = d["k_factor"] * seeds if ch["budget"] > 0 else 0.0
            # Rewards are paid per verified attendee: the budget caps how many squads can be rewarded.
            show = min(b["show_rate"] * (1 - d["transfer_haircut"]), 1.0)
            payout = ch.get("fixed_cost", 0) + ch.get("reward_per_attendee", 0) * regs * b["confirm_rate"] * show
            limited = False
            if payout > ch["budget"]:
                allowed = max(ch["budget"] - ch.get("fixed_cost", 0), 0)
                regs = allowed / (ch["reward_per_attendee"] * b["confirm_rate"] * show) if ch.get("reward_per_attendee") else regs
                limited = True
            row = _row(ch, b, regs, d, None)
            row["payout_inr"], row["reward_budget_limited"] = payout, limited
            res.append(row)

    gross_att = sum(r["attended_gross"] for r in res)
    for r in res:
        f = 1 - d["overlap"] if r["campus_channel"] else 1.0
        for k in ("registrations", "confirmed", "attended", "waitlisted", "identified"):
            r[k] = r[k + "_gross"] * f
    overlap_removed = gross_att - sum(r["attended"] for r in res)

    showup = next((c for c in cfg["channels"] if c["kind"] == "conversion"), None)
    active = bool(showup and showup["budget"] > 0)
    noshow = sum(r["confirmed"] - r["attended"] for r in res)
    waitl = sum(r["waitlisted"] * d["waitlist_release"] * r["show_rate"] for r in res) if active else 0.0
    released = sum(r["waitlisted"] for r in res) * d["waitlist_release"] if active else 0.0
    rescued = noshow * d["rescue_rate"] if active else 0.0
    showup_att = waitl + rescued

    regs, conf = sum(r["registrations"] for r in res), sum(r["confirmed"] for r in res)
    demand = sum(r["attended"] for r in res) + showup_att + d["walk_ins"]
    cap = capacity(cfg, d)
    total = min(demand, cap["unique_external_cap"])
    spend = sum(c["budget"] for c in cfg["channels"]) + sum(reserves.values())
    active_spend = spend - reserves["contingency"]
    m = {k: v["value"] for k, v in cfg["market"].items()}
    reach = m["priority_campuses"] * m["avg_students_per_college"] * m["campus_reach_share"]
    contributions = [{"id": r["id"], "name": r["name"], "kind": r["kind"], "attendees": r["attended"],
                      "gross_attendees": r["attended_gross"], "budget": r["budget"],
                      "cost_per_attendee": _div(r["budget"], r["attended"])} for r in res]
    if showup:
        contributions.append({"id": showup["id"], "name": showup["name"], "kind": "conversion", "attendees": showup_att,
                              "gross_attendees": showup_att, "budget": showup["budget"],
                              "cost_per_attendee": _div(showup["budget"], showup_att),
                              "rescued_no_shows": rescued, "released_waitlist_attendees": waitl})
    return {
        "scenario": scenario, "channels": res, "contributions": contributions, "drivers": d, "capacity": cap,
        "reserves": reserves, "reach_unique_estimate": reach,
        "identified": sum(r["identified"] for r in res), "registrations": regs,
        "confirmed": conf + released, "confirmed_before_showup": conf, "waitlist_released": released,
        "walk_ins": d["walk_ins"], "showup_attendees": showup_att, "rescued": rescued, "waitlist_attendees": waitl,
        "overlap_removed": overlap_removed, "demand": demand, "attendees": total,
        "capacity_limited": demand > cap["unique_external_cap"], "turned_away": max(demand - total, 0),
        "total_budget": spend, "budget_cap": cfg["budget_cap"]["value"], "over_cap": max(spend - cfg["budget_cap"]["value"], 0),
        "cpa_total": _div(spend, total), "cpa_excl_contingency": _div(active_spend, total),
        "cpr": _div(active_spend, regs),
        "reg_to_attend": _div(total - d["walk_ins"], regs), "capacity_used": _div(total, cap["unique_external_cap"]),
    }


def _row(ch, b, regs, d, elasticity):
    show = min(b["show_rate"] * (1 - d["transfer_haircut"]), 1.0)
    confirmed = regs * b["confirm_rate"]
    return {"id": ch["id"], "name": ch["name"], "kind": ch["kind"], "benchmark": ch["benchmark"],
            "benchmark_name": b["name"], "budget": ch["budget"], "elasticity": elasticity,
            "campus_channel": bool(ch.get("campus_channel")), "confirm_rate": b["confirm_rate"], "show_rate": show,
            "spend_multiple_vs_2025": _div(ch["budget"], b["spend"]),
            "registrations_gross": regs, "confirmed_gross": confirmed, "attended_gross": confirmed * show,
            "waitlisted_gross": regs * b["waitlist_rate"], "identified_gross": _div(regs, b["people_to_reg"]),
            "cpr": _div(ch["budget"], regs), "cpa": _div(ch["budget"], confirmed * show)}


def all_scenarios(cfg=None, bench=None) -> dict:
    cfg, bench = cfg or effective_config(), bench or benchmarks()
    return {s: run(s, cfg, bench) for s in SCENARIOS}


def sensitivity(cfg=None, bench=None, scenario="Base") -> list[dict]:
    """One-at-a-time swings around the chosen scenario, sorted by impact."""
    cfg, bench = cfg or effective_config(), bench or benchmarks()
    d = drivers_for(cfg, scenario)
    base = run(scenario, cfg, bench)["attendees"]
    tests = [
        ("Total budget -30% / +30%", {"_scale": 0.7}, {"_scale": 1.3}),
        ("Show rate -10% / +5% (relative)", {"transfer_haircut": 1 - (1 - d["transfer_haircut"]) * 0.90},
         {"transfer_haircut": 1 - (1 - d["transfer_haircut"]) * 1.05}),
        ("Response elasticity -0.10 / +0.10", {"elasticity_delta": d["elasticity_delta"] - 0.10},
         {"elasticity_delta": d["elasticity_delta"] + 0.10}),
        ("Squad k-factor 0.143 (2025) / 0.30", {"k_factor": 0.143}, {"k_factor": 0.30}),
        ("Channel overlap 16% / 4%", {"overlap": 0.16}, {"overlap": 0.04}),
        ("Cost inflation 20% / 5%", {"cost_inflation": 0.20}, {"cost_inflation": 0.05}),
        ("No-show rescue 0% / 30%", {"rescue_rate": 0.0}, {"rescue_rate": 0.30}),
        ("Venue occupancy -30% / +30%", {"simultaneous_occupancy": d["simultaneous_occupancy"] * 0.7},
         {"simultaneous_occupancy": d["simultaneous_occupancy"] * 1.3}),
        ("Walk-ins 0 / 250", {"walk_ins": 0}, {"walk_ins": 250}),
    ]
    out = []
    for name, lo, hi in tests:
        vals = []
        for o in (lo, hi):
            o = dict(o)
            scale = o.pop("_scale", 1.0)
            vals.append(run(scenario, cfg, bench, o, scale)["attendees"])
        out.append({"driver": name, "low": vals[0], "high": vals[1], "base": base,
                    "low_delta": vals[0] - base, "high_delta": vals[1] - base, "swing": abs(vals[1] - vals[0])})
    return sorted(out, key=lambda r: -r["swing"])


def marginal_cost(cfg=None, bench=None, scenario="Base", step=10000) -> list[dict]:
    """Extra unique attendees if INR `step` is added to one channel, through the whole model."""
    cfg, bench = cfg or effective_config(), bench or benchmarks()
    base = run(scenario, cfg, bench)
    out = []
    for i, ch in enumerate(cfg["channels"]):
        if ch["kind"] in ("rejected", "conversion"):
            continue
        c2 = copy.deepcopy(cfg)
        c2["channels"][i]["budget"] += step
        gain = run(scenario, c2, bench)["demand"] - base["demand"]
        out.append({"id": ch["id"], "name": ch["name"], "budget": ch["budget"], "marginal_attendees": gain,
                    "marginal_cpa": step / gain if gain > 0.01 else None})
    return sorted(out, key=lambda r: r["marginal_cpa"] or 1e12)


def rejected_what_if(cfg=None, bench=None, budget: float | None = None) -> dict:
    """What strategy 5 would have bought at its 2025 spend. Excluded from every total."""
    cfg, bench = cfg or effective_config(), bench or benchmarks()
    d = drivers_for(cfg, "Base")
    ch = next(c for c in cfg["channels"] if c["id"] == "P5")
    b = bench.get("C02+C03", EMPTY_BENCH)
    budget = b["spend"] if budget is None else budget
    regs = channel_registrations(budget, b, ch["elasticity"], d["cost_inflation"])
    att = regs * b["confirm_rate"] * b["show_rate"] * (1 - d["transfer_haircut"])
    return {"budget": budget, "registrations": regs, "attendees": att, "cpa": _div(budget, att)}


def reallocate(cfg=None, bench=None, scenario="Base", step=5000, min_share=0.5) -> dict:
    """Greedy equal-marginal-return allocation of the same acquisition money.

    Each channel keeps at least `min_share` of today's budget (learning floor) and never exceeds its
    operating cap. It only moves money between the acquisition and baseline channels."""
    cfg, bench = cfg or effective_config(), bench or benchmarks()
    before = run(scenario, cfg, bench)
    c = copy.deepcopy(cfg)
    pool = [x for x in c["channels"] if x["kind"] in ("acquisition", "baseline") and x["budget"] > 0]
    total = sum(x["budget"] for x in pool)
    for x in pool:
        x["budget"] = round(x["budget"] * min_share)
    left = total - sum(x["budget"] for x in pool)
    while left >= 1:
        s = min(step, left)
        best, gain = None, 0.0
        cur = run(scenario, c, bench)["demand"]
        for x in pool:
            if x.get("cap_budget") and x["budget"] + s > x["cap_budget"]:
                continue
            x["budget"] += s
            g = run(scenario, c, bench)["demand"] - cur
            x["budget"] -= s
            if g > gain:
                best, gain = x, g
        if best is None:
            break
        best["budget"] += s
        left -= s
    after = run(scenario, c, bench)
    now_b = {x["id"]: x["budget"] for x in cfg["channels"]}
    moves = [{"id": x["id"], "name": x["name"], "current": now_b[x["id"]], "suggested": x["budget"],
              "change": x["budget"] - now_b[x["id"]]} for x in pool]
    return {"moves": moves, "before": before["demand"], "after": after["demand"], "unallocated": left,
            "gain": after["demand"] - before["demand"]}


def gate_line(cfg: dict, bench: dict, channel_id: str, tranche: float) -> dict:
    """Cost per confirmed at `tranche` that still meets the cost gate once the whole budget is spent.

    Average cost rises with scale, so a test tranche must be cheaper than the full-budget allowance. Solve for the
    elasticity at which the full budget lands exactly on the gate, then read the cost at the tranche on that curve."""
    d = drivers_for(cfg, "Base")
    ch = next(c for c in cfg["channels"] if c["id"] == channel_id)
    b = bench[ch["benchmark"]]
    gate = cfg["budget_cap"]["value"] / cfg["targets"]["base_attendees"]
    unique = (1 - d["overlap"]) if ch.get("campus_channel") else 1.0
    show = b["show_rate"] * (1 - d["transfer_haircut"])
    lo, hi = 0.05, 1.0
    for _ in range(80):
        mid = (lo + hi) / 2
        cpa = ch["budget"] / (channel_registrations(ch["budget"], b, mid, d["cost_inflation"]) * b["confirm_rate"] * show * unique)
        lo, hi = (mid, hi) if cpa > gate else (lo, mid)
    return {"break_even_elasticity": hi, "full_budget_allowance": gate * show * unique,
            "cost_per_confirmed_at_tranche": tranche / (channel_registrations(tranche, b, hi, d["cost_inflation"]) * b["confirm_rate"]),
            "planned_cost_at_tranche": tranche / (channel_registrations(tranche, b, ch["elasticity"], d["cost_inflation"]) * b["confirm_rate"])}


CONFIDENCE = {"P1": 0.80, "P2": 0.65, "P3": 0.65, "P4": 0.55, "P5": 0.60}


def prioritise(cfg=None, bench=None) -> list[dict]:
    """RICE adapted to one outcome. Reach x Impact = incremental verified attendees;
    Effort = person-weeks + INR 10,000 units, so money and time are both scarce."""
    cfg, bench = cfg or effective_config(), bench or benchmarks()
    base = run("Base", cfg, bench)
    contrib = {c["id"]: c for c in base["contributions"]}
    rej = rejected_what_if(cfg, bench)
    out = []
    for ch in cfg["channels"]:
        if not ch["id"].startswith("P") or ch["id"] not in CONFIDENCE:
            continue
        if ch["id"] == "P5" and ch["kind"] == "rejected":
            att, bud, cpa = rej["attendees"], rej["budget"], rej["cpa"]
        else:
            c = contrib.get(ch["id"], {"attendees": 0, "budget": ch["budget"]})
            att, bud, cpa = c["attendees"], ch["budget"], _div(ch["budget"], c["attendees"])
        effort = ch["person_weeks"] + bud / 10000
        out.append({"id": ch["id"], "name": ch["name"], "incremental_attendees": att, "confidence": CONFIDENCE[ch["id"]],
                    "person_weeks": ch["person_weeks"], "budget": bud, "effort_points": effort,
                    "score": att * CONFIDENCE[ch["id"]] / effort if effort else 0, "cost_per_attendee": cpa,
                    "in_plan": ch["kind"] != "rejected"})
    return sorted(out, key=lambda r: -r["score"])


def set_override(path: str, value: float) -> None:
    with db.app() as con:
        con.execute("INSERT INTO scenario_overrides VALUES (?,?,?) ON CONFLICT(path) DO UPDATE SET value=excluded.value, "
                    "updated_at=excluded.updated_at", (path, float(value), db.now()))


def clear_overrides() -> None:
    with db.app() as con:
        con.execute("DELETE FROM scenario_overrides")
