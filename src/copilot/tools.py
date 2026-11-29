"""Analytical tools the copilot can call. Every number is computed here, not by the LLM."""
from __future__ import annotations

import ast
import json
import operator
import re

from src import config
from src.analytics import decisions, metrics
from src.copilot import sql_guard
from src.database import db
from src.forecasting import attendance_forecast, growth_model, plan_tracker
from src.ingestion import loader
from src.management import store

RATE_WORDS = ("_rate", "achievement", "utilisation", "share", "_to_registration", "_to_attendance", "error_vs", "conversion", "capacity_used", "pace",
              "confirm_rate_mature")
NOT_RATES = ("cost_", "registrations_to", "share_of_students")
COUNT_WORDS = ("attendees", "registrations", "confirmed", "demand", "turned_away", "capacity", "cap", "low", "mid", "high", "gap_to_goal")
NOT_COUNTS = ("per_", "cost", "cpa", "cpr", "marginal", "_ratio", "ratio_", "_rate", "_pp", "allow")


class Ctx:
    """What the tools need to know about the current screen."""

    def __init__(self, as_of: str | None = None):
        self.as_of = db.parse_day(as_of or config.HISTORY_END)

    def day(self, value=None) -> str:
        return db.parse_day(value) if value else self.as_of


def present(obj, key=""):
    """Round numbers and turn fractions into explicit percentages so the model copies, not computes."""
    if isinstance(obj, dict):
        return {k: present(v, k) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [present(v, key) for v in obj]
    if isinstance(obj, bool) or obj is None:
        return obj
    k = key.lower()
    if isinstance(obj, float):
        if any(w in k for w in RATE_WORDS) and not any(w in k for w in NOT_RATES) and abs(obj) < 20:
            return f"{obj * 100:.1f}%"
        if abs(obj) >= 20 and any(w in k for w in COUNT_WORDS) and not any(w in k for w in NOT_COUNTS):
            return int(round(obj))
        return round(obj, 4 if k == "result" else 2)
    return obj


def find_campaign(text: str, con=None) -> dict | None:
    """Match a campaign by id or name, tolerant of partial wording."""
    if not text:
        return None
    if con is None:
        with db.snapshot(config.HISTORY_END) as c:
            return find_campaign(text, c)
    t = re.sub(r"[^a-z0-9 ]", " ", text.lower())
    cs = db.rows(con, "SELECT campaign_id, campaign_name, channel FROM campaigns")
    for c in cs:
        if c["campaign_id"].lower() == t.strip() or c["campaign_name"].lower() in t:
            return c
    words = {w for w in t.split() if len(w) > 3}
    best = [(len({w.rstrip("s") for w in c["campaign_name"].lower().split()} & {w.rstrip("s") for w in words}), c) for c in cs]
    best.sort(key=lambda x: -x[0])
    if best and best[0][0] > 0 and (len(best) < 2 or best[0][0] > best[1][0]):
        return best[0][1]
    return None


def _unknown(text):
    with db.snapshot(config.HISTORY_END) as con:
        names = [r["campaign_name"] for r in db.rows(con, "SELECT campaign_name FROM campaigns")]
    return {"error": f"No historical campaign matches '{text}'.", "available_campaigns": names}


def _hist(as_of, tables, **extra):
    ds = db.active_dataset()
    label = next((d["label"] for d in store.list_datasets() if d["dataset_id"] == ds), ds)
    with db.app() as con:
        adj = con.execute("SELECT COUNT(*) FROM hist_adjustments WHERE active=1").fetchone()[0]
        ovr = con.execute("SELECT COUNT(*) FROM target_overrides WHERE active=1").fetchone()[0]
    return {"kind": "verified observation (historical records)", "dataset": label, "tables": tables, "as_of": f"{as_of} end of day IST",
            "user_adjustments_active": adj, "user_target_versions_active": ovr, **extra}


def _defs(*keys):
    return {k: metrics.DEFINITIONS[k] for k in keys if k in metrics.DEFINITIONS}


# ---------------------------------------------------------------- tools
def get_funnel_metrics(ctx, as_of=None):
    d = ctx.day(as_of)
    with db.snapshot(d) as con:
        f = metrics.funnel(con)
    return {"funnel": f, "source": _hist(d, ["daily_marketing", "people", "registration_status", "verified_attendees"]),
            "definitions": _defs("reported_reach", "identified_people", "registrations", "confirmed", "attendees", "spend_inr")}


def get_campaign_performance(ctx, campaign=None, as_of=None):
    d = ctx.day(as_of)
    with db.snapshot(d) as con:
        t = metrics.campaign_table(con)
        if campaign:
            c = find_campaign(campaign, con)
            if not c:
                return _unknown(campaign)
            t = [r for r in t if r["campaign_id"] == c["campaign_id"]]
    return {"campaigns": t, "source": _hist(d, ["campaign_metrics", "interactions"]),
            "definitions": _defs("registrations", "attendees", "cost_per_attendee", "show_rate", "registration_to_attendance", "opt_out_rate"),
            "caveat": "Campaign attribution is a recorded source relationship, not proof of incremental effect."}


def compare_campaigns(ctx, campaign_a, campaign_b, as_of=None):
    d = ctx.day(as_of)
    with db.snapshot(d) as con:
        a, b = find_campaign(campaign_a, con), find_campaign(campaign_b, con)
        if not a or not b:
            return _unknown(campaign_a if not a else campaign_b)
        t = {r["campaign_id"]: r for r in metrics.campaign_table(con)}
    x, y = t[a["campaign_id"]], t[b["campaign_id"]]
    diff = {}
    for k in ("spend_inr", "identified_people", "registrations", "confirmed", "cancelled", "attendees", "cost_per_registration", "cost_per_attendee"):
        if x[k] is not None and y[k] is not None:
            diff[k] = {"a": x[k], "b": y[k], "a_minus_b": x[k] - y[k], "a_divided_by_b": metrics.div(x[k], y[k])}
    for k in ("people_to_registration", "confirm_rate", "show_rate", "registration_to_attendance", "opt_out_rate"):
        if x[k] is not None and y[k] is not None:
            diff[k] = {"a_rate": x[k], "b_rate": y[k], "a_minus_b_percentage_points": (x[k] - y[k]) * 100}
    return {"a": x["campaign_name"], "b": y["campaign_name"], "comparison": diff, "source": _hist(d, ["campaign_metrics"]),
            "caveat": "Different audiences, so this is a comparison and not a controlled test."}


def get_budget_status(ctx, as_of=None):
    d = ctx.day(as_of)
    with db.snapshot(d) as con:
        return {**metrics.budget_status(con, d), "source": _hist(d, ["daily_marketing", "targets"]),
                "definitions": _defs("spend_inr", "budget_utilisation")}


def get_target_status(ctx, as_of=None):
    d = ctx.day(as_of)
    with db.snapshot(d) as con:
        return {**metrics.target_status(con, d), "all_versions_to_date": db.rows(con, "SELECT * FROM targets ORDER BY effective_at"),
                "source": _hist(d, ["targets", "person_status", "verified_attendees"])}


def get_registration_status(ctx, as_of=None):
    d = ctx.day(as_of)
    with db.snapshot(d) as con:
        return {**metrics.registration_status(con, d), "source": _hist(d, ["registration_history", "registration_status", "person_status"]),
                "definitions": _defs("registrations", "confirmed", "cancelled")}


def get_attendance_metrics(ctx, as_of=None):
    d = ctx.day(as_of)
    with db.snapshot(d) as con:
        return {**metrics.attendance(con, d), "drop_off_by_campaign": metrics.drop_off(con),
                "source": _hist(d, ["checkins", "verified_attendees", "people"]), "definitions": _defs("attendees", "show_rate")}


def get_attendance_forecast(ctx, as_of=None):
    d = ctx.day(as_of)
    with db.snapshot(d) as con:
        r = attendance_forecast.forecast(con, d)
    kind = "verified observation" if r["kind"] == "actual" else "prediction (point-in-time, no future data)"
    return {**r, "source": {**_hist(d, ["person_status", "targets"]), "kind": kind}}


def get_trend(ctx, campaign=None, grain="week", as_of=None):
    d = ctx.day(as_of)
    with db.snapshot(d) as con:
        cid = None
        if campaign:
            c = find_campaign(campaign, con)
            if not c:
                return _unknown(campaign)
            cid = c["campaign_id"]
        s = metrics.timeseries(con, "day" if grain == "day" else "week", cid)
    return {"campaign": campaign or "all campaigns", "grain": grain, "series": s[-40:], "week_starts_on": "Monday",
            "source": _hist(d, ["daily_marketing", "people", "person_status", "verified_attendees"])}


def explain_change(ctx, before_start, before_end, after_start, after_end, as_of=None):
    d = ctx.day(as_of)
    with db.snapshot(d) as con:
        return {**metrics.explain_change(con, before_start, before_end, after_start, after_end),
                "source": _hist(d, ["daily_marketing", "person_status"])}


def diagnose_bottleneck(ctx, campaign=None, as_of=None):
    d = ctx.day(as_of)
    with db.snapshot(d) as con:
        if campaign:
            c = find_campaign(campaign, con)
            if not c:
                return _unknown(campaign)
            r = metrics.bottleneck(con, c["campaign_id"], d)
            # Find the weekly break: biggest fall in registrations between consecutive Monday weeks, with clicks beside it.
            wk = r["weekly"]
            falls = [{"week": b["period"], "registrations_before": a["registrations"], "registrations_after": b["registrations"],
                      "clicks_before": a["clicks"], "clicks_after": b["clicks"], "spend_before": a["spend_inr"], "spend_after": b["spend_inr"],
                      "registrations_change_rate": metrics.div(b["registrations"] - a["registrations"], a["registrations"]),
                      "clicks_change_rate": metrics.div(b["clicks"] - a["clicks"], a["clicks"])}
                     for a, b in zip(wk, wk[1:]) if a["registrations"] >= 10 and b["period"] < config.EVENT_START[:8] + "07"]
            r["largest_weekly_fall"] = min(falls, key=lambda x: x["registrations_after"] - x["registrations_before"], default=None)
        else:
            rows = []
            for x in metrics.campaign_table(con):
                b = metrics.bottleneck(con, x["campaign_id"], d)
                rows.append({"campaign_name": x["campaign_name"], "biggest_bottleneck": b["biggest_bottleneck"], "unit_of_loss": b["unit_of_loss"],
                             "stages": b["stages"]})
            r = {"as_of": d, "campaigns": rows, "portfolio_drop_off": metrics.drop_off(con)}
    return {**r, "source": _hist(d, ["campaign_metrics", "daily_marketing", "person_status"]),
            "evidence_note": "Rates and counts are observed. Any reason WHY is a hypothesis that needs a test."}


def check_association(ctx, event_type, as_of=None):
    d = ctx.day(as_of)
    allowed = ["page_visit", "registration_start", "brochure_download", "nurture_email_sent", "nurture_email_opened", "nurture_email_clicked",
               "opted_out", "event_question_submitted"]
    if event_type not in allowed:
        return {"error": f"Unknown event_type. Available: {allowed}"}
    with db.snapshot(d) as con:
        return {**metrics.engagement_association(con, event_type), "source": _hist(d, ["interactions", "person_status", "verified_attendees"])}


def recommend_growth_action(ctx, as_of=None):
    d = ctx.day(as_of)
    with db.snapshot(d) as con:
        dec = decisions.campaign_decisions(con, d)
        top = decisions.top_action(con, d)
    return {"historical_verdicts": dec, "top_action": top, "kind_of_statement": "recommendation from fixed rules applied to observed data",
            "source": _hist(d, ["campaign_metrics", "current_target"])}


def get_plan_status(ctx, scenario="Base"):
    t = plan_tracker.track(scenario if scenario in growth_model.SCENARIOS else "Base")
    keep = {k: v for k, v in t.items() if k not in ("model", "curve", "capacity", "rules")}
    keep["safe_capacity_unique_external"] = t["capacity"]["unique_external_cap"]
    return {**keep, "source": {"kind": "plan + forecast (Delhi 2027)", "tables": ["plan_campaigns", "plan_updates"],
                               "updates_label": t["data_label"], "note": t["note"]}}


def calculate_scenario(ctx, scenario="Base", budget_scale=1.0, channel_budgets=None, k_factor=None, overlap=None, show_rate_change_pct=None,
                       simultaneous_occupancy=None, walk_ins=None, cost_inflation=None, rescue_rate=None):
    if scenario not in growth_model.SCENARIOS:
        return {"error": f"scenario must be one of {growth_model.SCENARIOS}"}
    cfg, bench = growth_model.effective_config(), growth_model.benchmarks()
    base = growth_model.run(scenario, cfg, bench)
    import copy
    c2 = copy.deepcopy(cfg)
    unknown = []
    for pid, amount in (channel_budgets or {}).items():
        hit = next((c for c in c2["channels"] if c["id"].lower() == str(pid).lower() or c["name"].lower() == str(pid).lower()), None)
        if hit and float(amount) >= 0:
            hit["budget"] = float(amount)
        else:
            unknown.append(pid)
    ov = {k: v for k, v in dict(k_factor=k_factor, overlap=overlap, simultaneous_occupancy=simultaneous_occupancy, walk_ins=walk_ins,
                                cost_inflation=cost_inflation, rescue_rate=rescue_rate).items() if v is not None}
    if show_rate_change_pct is not None:
        # -10 means every confirmed-to-attended rate is 10% lower (relative).
        h = base["drivers"]["transfer_haircut"]
        ov["transfer_haircut"] = 1 - (1 - h) * (1 + float(show_rate_change_pct) / 100)
    new = growth_model.run(scenario, c2, bench, ov, float(budget_scale or 1))

    def slim(r):
        return {k: r[k] for k in ("attendees", "registrations", "confirmed", "total_budget", "cpa_total", "demand", "capacity_limited", "turned_away")} | {
            "safe_capacity_unique_external": r["capacity"]["unique_external_cap"], "capacity_binding": r["capacity"]["binding"]}
    return {"scenario": scenario, "current_plan": slim(base), "what_if": slim(new), "change_in_attendees": new["attendees"] - base["attendees"],
            "change_rate": metrics.div(new["attendees"] - base["attendees"], base["attendees"]), "inputs_changed": {
                "budget_scale": budget_scale, "channel_budgets": channel_budgets, "show_rate_change_pct": show_rate_change_pct, **ov},
            "unknown_channels": unknown, "channel_ids": {c["id"]: c["name"] for c in cfg["channels"]},
            "model_assumptions": "Not linear: registrations = 2025 registrations x (budget / inflated 2025 spend) ^ elasticity (0.85 campus, 0.70 community, 0.50 search). "
                                 "Squad registrations = k-factor x other registrations. Confirm and show rates come from 2025 with a haircut. Attendance is capped by safe capacity.",
            "source": {"kind": "prediction (scenario model, not saved)", "tables": ["plan_campaigns", "scenario config"],
                       "note": "Delhi 2027 growth model. Assumptions, not observations."}}


def get_tasks(ctx, status=None, owner=None, campaign=None):
    t = store.list_tasks(status, owner, campaign)
    return {"count": len(t), "tasks": t[:40], "today": db.today(), "source": {"kind": "application records", "tables": ["tasks"]}}


def get_overdue_tasks(ctx):
    t = store.list_tasks(overdue=True)
    return {"count": len(t), "tasks": t, "today": db.today(), "source": {"kind": "application records", "tables": ["tasks"],
            "definition": "due_date before today and status not Done"}}


def get_proposals(ctx):
    out = [{"proposal_id": r["proposal_id"], "kind": r["kind"], "status": r["status"], "title": json.loads(r["payload"]).get("title") or json.loads(r["payload"]).get("name"),
            "saved_task_id": r["result_id"], "resolved_at": r["resolved_at"]}
           for r in store.fetch("SELECT * FROM proposals ORDER BY proposal_id DESC LIMIT 10")]
    return {"proposals": out, "meaning": "pending = waiting for the user; confirmed = saved; rejected = discarded, nothing saved",
            "source": {"kind": "application records", "tables": ["proposals"]}}


def get_experiments(ctx):
    out = []
    for e in store.list_experiments():
        out.append({**{k: e[k] for k in ("experiment_id", "name", "campaign_name", "design", "hypothesis", "primary_metric", "guardrail",
                    "min_sample_per_arm", "min_days", "scale_rule", "change_rule", "stop_rule", "status", "result_source")},
                    "readout": store.experiment_readout(e)})
    return {"experiments": out, "source": {"kind": "application records", "tables": ["experiments"],
            "note": "result_source = simulated means rehearsal data, not a real test."}}


def get_priorities(ctx):
    return {"ranking": growth_model.prioritise(), "marginal_cost_of_next_10000_inr": growth_model.marginal_cost(),
            "rejected_what_if": growth_model.rejected_what_if(),
            "source": {"kind": "prediction + judgement", "tables": ["scenario config", "plan_campaigns"],
                       "formula": "score = incremental attendees x confidence / (person-weeks + budget/10,000)"}}


def _resolve_owner(owner):
    if not owner:
        return None
    for o in store.OWNERS:
        if owner.lower() in o.lower() or o.lower() in owner.lower():
            return o
    return owner


def propose_task(ctx, title, description, campaign, owner, priority, due_date, evidence):
    owner = _resolve_owner(owner)
    problems = []
    if priority not in store.PRIORITIES:
        problems.append(f"priority must be one of {store.PRIORITIES}")
    try:
        due = db.parse_day(due_date)
    except Exception:
        due = None
        problems.append("due_date must be YYYY-MM-DD")
    if not owner:
        problems.append("owner is required")
    if due and due < db.today():
        problems.append(f"due_date is in the past (today is {db.today()})")
    if problems:
        return {"error": "; ".join(problems), "valid_owners": store.OWNERS}
    names = {c["plan_campaign_id"].lower(): c["name"] for c in store.list_plan_campaigns()}
    with db.snapshot(config.HISTORY_END) as con:
        names.update({r["campaign_id"].lower(): r["campaign_name"] for r in db.rows(con, "SELECT campaign_id, campaign_name FROM campaigns")})
    campaign = names.get(str(campaign or "").strip().lower(), campaign)
    payload = dict(title=str(title)[:160], description=str(description)[:2000], campaign=campaign or "", owner=owner, priority=priority,
                   due_date=due, evidence=str(evidence)[:2000])
    pid = store.create_proposal("task", payload)
    return {"proposal_id": pid, "status": "PENDING. Not saved. The user must press Confirm in the interface.", "task": payload,
            "source": {"kind": "recommendation", "tables": ["proposals"]}}


def propose_plan_change(ctx, plan_campaign, reason, budget_inr=None, status=None, owner=None):
    cs = store.list_plan_campaigns()
    hit = next((c for c in cs if c["plan_campaign_id"].lower() == str(plan_campaign).lower() or str(plan_campaign).lower() in c["name"].lower()), None)
    if not hit:
        return {"error": "Unknown plan campaign", "available": {c["plan_campaign_id"]: c["name"] for c in cs}}
    ch = {}
    if budget_inr is not None:
        if float(budget_inr) < 0:
            return {"error": "budget_inr cannot be negative"}
        ch["budget_inr"] = int(float(budget_inr))
    if status:
        if status not in store.CAMPAIGN_STATUSES:
            return {"error": f"status must be one of {store.CAMPAIGN_STATUSES}"}
        ch["status"] = status
    if owner:
        ch["owner"] = _resolve_owner(owner)
    if not ch:
        return {"error": "Nothing to change"}
    payload = {"plan_campaign_id": hit["plan_campaign_id"], "name": hit["name"], "changes": ch, "reason": str(reason)[:300],
               "current": {k: hit[k] for k in ch}}
    pid = store.create_proposal("plan_change", payload)
    return {"proposal_id": pid, "status": "PENDING. Nothing has changed. The user must press Confirm in the interface.", "change": payload,
            "source": {"kind": "recommendation", "tables": ["proposals"]}}


def get_data_availability(ctx, topic):
    """Is there any field that could answer a question about `topic`?"""
    stop = {"data", "about", "what", "the", "of", "for", "attendee", "attendees", "people", "person", "average", "number", "each", "by", "per", "and", "in"}
    words = [w.rstrip("s") for w in re.findall(r"[a-z]+", str(topic).lower()) if w not in stop and len(w) > 2]
    hits = []
    for f in loader.field_guide(db.active_dataset()):
        text = f"{f.get('field', '')} {f.get('meaning', '')}".lower()
        m = [w for w in words if w in text]
        if m:
            hits.append({"table": f.get("source_table"), "field": f.get("field"), "meaning": f.get("meaning"), "matched": m,
                         "in_field_name": any(w in str(f.get("field", "")).lower() for w in words)})
    hits.sort(key=lambda h: (-h["in_field_name"], -len(h["matched"])))
    tables = {k: v["columns"] for k, v in sql_guard.schema().items()}
    return {"topic": topic, "search_terms": words, "possible_fields": hits[:10], "every_available_column": tables,
            "guidance": "If no listed field actually measures the topic, say the data cannot answer it and name the missing field. "
                        "Text matches above can be coincidental, so read the meaning.",
            "source": {"kind": "data dictionary", "tables": ["Field guide sheet", "approved views"]}}


def run_sql(ctx, sql, as_of=None):
    d = ctx.day(as_of)
    try:
        r = sql_guard.run(sql, d)
    except sql_guard.UnsafeSQL as exc:
        return {"error": f"Query refused: {exc}"}
    tables = sorted({t for t in sql_guard.ALLOWED if re.search(rf"\b{t}\b", sql, re.I)})
    plan = [t for t in tables if t in db.APP_TABLES_FOR_AI]
    src = _hist(d, tables) if not plan or len(plan) < len(tables) else {"kind": "application records", "tables": tables}
    return {**r, "source": src}


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        a, b = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and (abs(b) > 10 or abs(a) > 1e6):
            raise ValueError("exponent too large")
        return _OPS[type(node.op)](a, b)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("round", "min", "max", "abs", "sum"):
        return {"round": round, "min": min, "max": max, "abs": abs, "sum": lambda *a: sum(a)}[node.func.id](*[_eval(a) for a in node.args])
    raise ValueError("only + - * / ** and round/min/max/abs/sum on numbers are allowed")


def calculate(ctx, expression, label="result"):
    try:
        expr = str(expression).replace(",", "") if "(" not in str(expression) else str(expression)
        v = _eval(ast.parse(expr, mode="eval"))
        return {"label": label, "expression": expression, "result": round(float(v), 4), "result_as_percent_if_ratio": f"{float(v) * 100:.1f}%",
                "source": {"kind": "derived calculation", "tables": []}}
    except ZeroDivisionError:
        return {"error": "Division by zero: the denominator is zero, so this metric is undefined."}
    except Exception as exc:
        return {"error": f"Cannot calculate: {exc}"}


# ---------------------------------------------------------------- declarations
_D = {"as_of": {"type": "string", "description": "Snapshot date YYYY-MM-DD, end of day IST. Omit to use the date selected on screen. Historical records cover 2025-01-15 to 2025-04-20."}}
_C = {"campaign": {"type": "string", "description": "Historical campaign name or id (C01-C07)."}}


def _decl(name, desc, props=None, req=()):
    return {"name": name, "description": desc, "parameters": {"type": "object", "properties": props or {}, "required": list(req)}}


DECLARATIONS = [
    _decl("get_funnel_metrics", "Historical portfolio funnel: reach, clicks, identified people, registrations, confirmed, attendees, spend, cost and conversion rates at a date.", _D),
    _decl("get_campaign_performance", "Historical KPIs for one or all seven campaigns at a date.", {**_C, **_D}),
    _decl("compare_campaigns", "Side-by-side comparison of two historical campaigns with differences and ratios already calculated.",
          {"campaign_a": {"type": "string"}, "campaign_b": {"type": "string"}, **_D}, ("campaign_a", "campaign_b")),
    _decl("get_budget_status", "Historical approved budget, net spend, remaining, utilisation, credits and spend by campaign at a date.", _D),
    _decl("get_target_status", "Historical goals versus actuals at a date, plus every target version in force so far.", _D),
    _decl("get_registration_status", "Latest registration status counts (confirmed, cancelled, waitlisted, interested) at a date.", _D),
    _decl("get_attendance_metrics", "Verified external attendance, by day, walk-ins, excluded records and drop-off by campaign.", _D),
    _decl("get_attendance_forecast", "Point-in-time attendance forecast before the 2025 event, or the actual after it.", _D),
    _decl("get_trend", "Weekly or daily series of spend, reach, clicks, people, registrations, cost per registration.",
          {**_C, "grain": {"type": "string", "enum": ["week", "day"]}, **_D}),
    _decl("explain_change", "Split the change in registrations between two date windows by campaign.",
          {"before_start": {"type": "string"}, "before_end": {"type": "string"}, "after_start": {"type": "string"}, "after_end": {"type": "string"}, **_D},
          ("before_start", "before_end", "after_start", "after_end")),
    _decl("diagnose_bottleneck", "Find the funnel stage where a campaign (or every campaign) loses most versus the others, with weekly breaks.", {**_C, **_D}),
    _decl("check_association", "Attendance of registrants with/without an identified action, overall and within campaign. Use for 'does X increase attendance' questions.",
          {"event_type": {"type": "string"}, **_D}, ("event_type",)),
    _decl("recommend_growth_action", "SCALE/CHANGE/STOP verdict for every historical campaign with reasons, and the top action.", _D),
    _decl("get_plan_status", "Delhi 2027 plan: campaigns, budgets, targets, weekly updates, pace, verdicts, projected attendance. Use for any question on 2027, Delhi, the plan, or plan campaigns such as League, Squad, Ambassadors pay-per-check-in.",
          {"scenario": {"type": "string", "enum": list(growth_model.SCENARIOS)}}),
    _decl("calculate_scenario", "What-if on the Delhi 2027 model without saving. Returns current plan versus what-if.",
          {"scenario": {"type": "string", "enum": list(growth_model.SCENARIOS)},
           "budget_scale": {"type": "number", "description": "0.7 = cut every budget by 30%"},
           "channel_budgets": {"type": "object", "description": "New INR budget by plan campaign id, e.g. {\"P1\": 300000}"},
           "k_factor": {"type": "number"}, "overlap": {"type": "number"},
           "show_rate_change_pct": {"type": "number", "description": "-10 = all confirmed-to-attended rates fall 10% relative"},
           "simultaneous_occupancy": {"type": "number"}, "walk_ins": {"type": "number"}, "cost_inflation": {"type": "number"},
           "rescue_rate": {"type": "number"}}),
    _decl("get_priorities", "Delhi 2027 strategy ranking (RICE), marginal cost of the next INR 10,000 per channel, and what the rejected idea would have bought."),
    _decl("get_experiments", "Delhi 2027 experiment register with thresholds and statistical readouts."),
    _decl("get_tasks", "Execution tasks, optionally filtered.", {"status": {"type": "string"}, "owner": {"type": "string"}, "campaign": {"type": "string"}}),
    _decl("get_overdue_tasks", "Tasks past their due date and not Done."),
    _decl("get_proposals", "Status of the latest drafts (pending, confirmed, rejected). Use for questions like 'was that saved?'."),
    _decl("propose_task", "ONLY when the user explicitly asks to create, draft or assign a task. Draft a task for the user to confirm. Does not save anything.",
          {"title": {"type": "string"}, "description": {"type": "string"}, "campaign": {"type": "string"},
           "owner": {"type": "string", "description": "One of: " + ", ".join(store.OWNERS)}, "priority": {"type": "string", "enum": store.PRIORITIES},
           "due_date": {"type": "string", "description": "YYYY-MM-DD, today or later"},
           "evidence": {"type": "string", "description": "The exact figures that justify the task"}},
          ("title", "description", "campaign", "owner", "priority", "due_date", "evidence")),
    _decl("propose_plan_change", "ONLY when the user explicitly asks to change a plan campaign. Draft a change to a Delhi 2027 plan campaign (budget, status or owner) for the user to confirm. Does not change anything.",
          {"plan_campaign": {"type": "string"}, "budget_inr": {"type": "number"}, "status": {"type": "string"}, "owner": {"type": "string"},
           "reason": {"type": "string"}}, ("plan_campaign", "reason")),
    _decl("get_data_availability", "Check whether the data contains a field for a topic. Call this before saying data is missing.",
          {"topic": {"type": "string"}}, ("topic",)),
    _decl("get_schema", "List approved SQL views and their columns."),
    _decl("run_sql", "One read-only SELECT (SQLite) on approved views for questions no other tool covers. All views are already filtered to the snapshot date.",
          {"sql": {"type": "string"}, **_D}, ("sql",)),
    _decl("calculate", "Exact arithmetic. Use for every sum, difference, ratio or percentage not already returned by a tool.",
          {"expression": {"type": "string", "description": "Numbers and + - * / only, e.g. (93000+59000)/274000"}, "label": {"type": "string"}}, ("expression",)),
]


def get_schema(ctx):
    return {"views": sql_guard.schema(), "source": {"kind": "data dictionary", "tables": []}}


REGISTRY = {d["name"]: globals()[d["name"]] for d in DECLARATIONS}


def call(name: str, args: dict, ctx: Ctx) -> dict:
    fn = REGISTRY.get(name)
    if not fn:
        return {"error": f"Unknown tool {name}"}
    try:
        return present(fn(ctx, **{k: v for k, v in (args or {}).items() if v is not None and v != ""}))
    except TypeError as exc:
        return {"error": f"Invalid arguments: {exc}"}
    except ValueError as exc:
        return {"error": str(exc)[:200]}
