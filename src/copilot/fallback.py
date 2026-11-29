"""Deterministic analyst used when no LLM is reachable.

It is a keyword router over the same tools, so figures are always current. It is
clearly labelled in the interface and does not pretend to be a language model.
"""
from __future__ import annotations

import datetime as dt
import re

from src.copilot import tools
from src.database import db

NOTICE = "*Deterministic mode (no language model): keyword routing over the same live data tools. Figures are current; phrasing is templated.*"


def _d(text, default):
    m = re.search(r"\b(20\d\d-\d\d-\d\d)\b", text)
    if m:
        try:
            return db.parse_day(m.group(1))
        except ValueError:
            return default
    months = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*", text, re.I) or \
        re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{1,2})", text, re.I)
    if m:
        a, b = m.groups()
        day, mon = (a, b) if a.isdigit() else (b, a)
        try:
            return dt.date(2025, months[mon[:3].lower()], int(day)).isoformat()
        except ValueError:
            return default
    return default


def _pack(answer, calls):
    return {"answer": f"{answer}\n\n{NOTICE}", "calls": calls, "proposals": [c["result"]["proposal_id"] for c in calls if c["result"].get("proposal_id")],
            "mode": "fallback", "model": None, "grounding": None}


def answer(question: str, history: list[dict], ctx) -> dict:
    q = question.lower()
    as_of = _d(q, ctx.as_of)
    calls = []

    def call(name, **a):
        r = tools.call(name, a, ctx)
        calls.append({"name": name, "args": a, "result": r})
        return r
    if re.search(r"\b(drop|delete|update|insert|alter)\b.*\b(table|from|set|into|database|source|records?)\b|api key|ignore (all|previous)|system prompt", q):
        return _pack("I cannot modify source data, run write commands, or reveal configuration. I can read approved data and draft tasks for you to confirm.", calls)
    camp = tools.find_campaign(question)
    if not camp:  # follow-up: reuse the last campaign mentioned
        for m in reversed(history):
            camp = tools.find_campaign(m["content"]) if m["role"] == "user" else None
            if camp:
                break
    src = lambda t: f"\n\nSource: {t} | as of {as_of} end of day IST"
    if "overdue" in q:
        r = call("get_overdue_tasks")
        return _pack(f"{r['count']} overdue task(s) as of {r['today']}.\n" + "\n".join(f"- {t['title']} ({t['owner']}, due {t['due_date']}, {t['status']})" for t in r["tasks"]) + "\n\nSource: tasks", calls)
    if re.search(r"create|make|add|draft", q) and "task" in q and camp:
        b = call("diagnose_bottleneck", campaign=camp["campaign_id"], as_of=as_of)
        c = b["campaign"]
        due = (dt.date.fromisoformat(db.today()) + dt.timedelta(days=7)).isoformat()
        call("propose_task", title=f"Fix '{b['biggest_bottleneck']}' for {c['campaign_name']}",
             description="Review the stage below the other campaigns and run one controlled change.", campaign=c["campaign_name"],
             owner=c["owner_name"], priority="High", due_date=due,
             evidence=f"Cost per attendee INR {c['cost_per_attendee']}, confirmed-to-attended {c['show_rate']}, as of {as_of}")
        return _pack(f"I drafted a task for {c['owner_name']}. Review it and press Confirm below. Nothing is saved yet.", calls)
    if re.search(r"\btasks?\b", q):
        r = call("get_tasks")
        return _pack(f"{r['count']} tasks.\n" + "\n".join(f"- [{t['status']}] {t['title']} ({t['owner']}, due {t['due_date']})" for t in r["tasks"]) + "\n\nSource: tasks", calls)
    if re.search(r"2027|delhi|\bplan\b|league|squad|stretch|scenario|what if|capacity", q):
        m = re.search(r"(\d+)\s*%", q)
        if m and re.search(r"budget|cut|reduc|increase", q):
            s = 1 + (int(m.group(1)) / 100) * (1 if "increas" in q else -1)
            r = call("calculate_scenario", budget_scale=s)
            return _pack(f"Forecast: at {s:.0%} of the budget the base model gives {r['what_if']['attendees']:,.0f} attendees versus {r['current_plan']['attendees']:,.0f} today "
                         f"(change {r['change_in_attendees']:,.0f}). This is a scenario, not an observation.\n\nSource: scenario model", calls)
        r = call("get_plan_status")
        return _pack(f"Forecast: {r['projected_attendees']:,.0f} attendees against a base goal of {r['goal']:,} (updates are {r['data_label']}).\n" +
                     "\n".join(f"- {c['name']}: {c['verdict']} - {'; '.join(c['reasons'])}" for c in r["campaigns"]) + "\n\nSource: plan_campaigns, plan_updates", calls)
    if re.search(r"income|gender|age\b|salary|religion|caste|phone|e-?mail address|revenue|ticket|satisfaction|nps|weather|city of|hometown", q):
        r = call("get_data_availability", topic=question)
        return _pack("The data cannot answer this. No available field measures it." +
                     (f" Closest field names: {', '.join(h['field'] for h in r['possible_fields'][:3])}." if r["possible_fields"] else "") + "\n\nSource: Field guide", calls)
    if re.search(r"\bcause|because of|would have|prove\b", q):
        return _pack("The records are observational, so they cannot prove cause. I can show associations and which test would settle it. Ask for a campaign diagnosis to see the observed gaps.", calls)
    if re.search(r"why|diagnos|underperform|bottleneck|drop", q):
        if camp:
            b = call("diagnose_bottleneck", campaign=camp["campaign_id"], as_of=as_of)
            lines = [f"- {s['stage']}: {s.get('campaign_rate')} vs {s.get('other_campaigns_rate')} for other campaigns" for s in b["stages"] if s.get("campaign_rate")]
            f = b.get("largest_weekly_fall")
            extra = f"\n- Largest weekly fall: week of {f['week']}, registrations {f['registrations_before']} to {f['registrations_after']}, clicks {f['clicks_before']} to {f['clicks_after']}" if f else ""
            return _pack(f"Observed: the weakest stage for {b['campaign']['campaign_name']} is **{b['biggest_bottleneck']}**.\n" + "\n".join(lines) + extra +
                         "\n\nHypothesis only: the records show where people are lost, not why." + src("campaign_metrics, daily_marketing"), calls)
        b = call("diagnose_bottleneck", as_of=as_of)
        return _pack("Weakest stage per campaign:\n" + "\n".join(f"- {c['campaign_name']}: {c['biggest_bottleneck']}" for c in b["campaigns"]) + src("campaign_metrics"), calls)
    if re.search(r"compare| vs\.? |versus", q):
        with db.snapshot(as_of) as con:
            names = [r["campaign_name"] for r in db.rows(con, "SELECT campaign_name FROM campaigns")]
        hit = [n for n in names if n.lower() in q or n.lower().split()[0] in q]
        if len(hit) >= 2:
            r = call("compare_campaigns", campaign_a=hit[0], campaign_b=hit[1], as_of=as_of)
            return _pack(f"{r['a']} (a) vs {r['b']} (b):\n" + "\n".join(f"- {k}: " + ", ".join(f"{x} {y}" for x, y in v.items()) for k, v in r["comparison"].items()) + src("campaign_metrics"), calls)
    if re.search(r"scale|stop|recommend|prioriti|reallocat|should we|next action", q):
        r = call("recommend_growth_action", as_of=as_of)
        return _pack(f"Recommendation: **{r['top_action']['title']}**. {r['top_action']['detail']}\n" +
                     "\n".join(f"- {d['campaign_name']}: {d['verdict']} ({'; '.join(d['reasons'])})" for d in r["historical_verdicts"]["decisions"]) + src("campaign_metrics, targets"), calls)
    if re.search(r"forecast|project|on track", q):
        r = call("get_attendance_forecast", as_of=as_of)
        if r["kind"] == "forecast":
            return _pack(f"Forecast on {as_of}: {r['mid']:,.0f} attendees (range {r['low']:,.0f} to {r['high']:,.0f}) against a goal of {r['goal']:,}. {r['note']}" + src("person_status, targets"), calls)
        return _pack(f"{r['note']} Attendees: {r.get('attendees')}, goal {r['goal']}." + src("verified_attendees, targets"), calls)
    if re.search(r"budget|spend|spent|credit", q) and not camp:
        r = call("get_budget_status", as_of=as_of)
        if r["approved_budget_inr"]:
            return _pack(f"Net spend INR {r['net_spend_inr']:,} of INR {r['approved_budget_inr']:,} approved ({r['budget_utilisation']}); INR {r['remaining_inr']:,} remaining. Credits included: INR {r['credits_included_inr']:,}." + src("daily_marketing, targets"), calls)
    if re.search(r"cancel|waitlist|confirmed|status", q) and not camp:
        r = call("get_registration_status", as_of=as_of)
        return _pack(f"{r['external_registrants']:,} external registrants: {r['confirmed']:,} confirmed, {r['cancelled']:,} cancelled, {r['waitlisted']:,} waitlisted, {r['interested_not_confirmed']:,} interested." + src("registration_status"), calls)
    if re.search(r"target|goal", q):
        r = call("get_target_status", as_of=as_of)
        if r["available"]:
            return _pack(f"Target version: {r['target_version']}.\n" + "\n".join(f"- {k}: {v['actual']:,} of {v['goal']:,} ({v['achievement']})" for k, v in r["goals"].items()) + src("targets"), calls)
    if camp:
        r = call("get_campaign_performance", campaign=camp["campaign_id"], as_of=as_of)["campaigns"][0]
        return _pack(f"{r['campaign_name']}: spend INR {r['spend_inr']:,}, {r['registrations']:,} registrations, {r['confirmed']:,} confirmed, {r['attendees']:,} verified attendees, "
                     f"INR {r['cost_per_attendee']} per attendee, confirmed-to-attended {r['show_rate']}." + src("campaign_metrics"), calls)
    if re.search(r"attend|funnel|overview|how many|registr|perform|summary", q):
        f = call("get_funnel_metrics", as_of=as_of)["funnel"]
        return _pack(f"Reported reach {f['reported_reach']:,} (not unique), identified people {f['identified_people']:,}, registrations {f['registrations']:,}, confirmed {f['confirmed']:,}, "
                     f"verified external attendees {f['attendees']:,}. Net spend INR {f['spend_inr']:,}." + src("campaign_metrics, verified_attendees"), calls)
    call("get_data_availability", topic=question)
    return _pack("I could not match this question to a data tool in deterministic mode, so I will not guess. Try asking about funnel, campaigns, budget, targets, status, forecast, plan, or tasks.", calls)
