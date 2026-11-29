"""Page 1 - Executive overview for both workspaces."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src import config
from src.analytics import decisions, metrics
from src.database import db
from src.forecasting import attendance_forecast, plan_tracker
from src.ui import common, theme as T


def overview():
    st.title("Executive overview")
    common.show_flash()
    _plan() if common.is_plan() else _history()


def _history():
    d = common.as_of()
    with db.snapshot(d) as con:
        f, tgt, fc = metrics.funnel(con), metrics.target_status(con, d), attendance_forecast.forecast(con, d)
        dec, top = decisions.campaign_decisions(con, d), decisions.top_action(con, d)
        weeks = metrics.timeseries(con, "week")
        bud = metrics.budget_status(con, d)
    done = d >= config.EVENT_END
    live = config.EVENT_START <= d < config.EVENT_END
    phase = "Event finished: verified attendance" if done else "Event day 1: attendance so far" if live else "Before the event: attendance is a forecast"
    adj, ovr = common.overlays()
    T.caption(f"CampusFest 2025 (fictional, synthetic records). Snapshot: end of {d} IST. {phase}." +
              (f" Includes {adj} user adjustment(s) and {ovr} user target version(s)." if adj or ovr else ""))
    if not tgt["available"]:
        T.note("No target version is effective on this date. Choose 15 January 2025 or later.", warn=True)
        return
    goal = tgt["goals"]["attendees"]["goal"]
    if done:
        first = ("Verified external attendees", T.num(f["attendees"]), f"{T.pct(f['attendees'] / goal)} of goal {goal:,}")
        cost = ("Cost per verified attendee", T.inr(f["cost_per_attendee"]), "Net spend / attendees, incl. walk-ins")
    elif fc["kind"] == "forecast":
        first = ("Forecast attendance", T.num(fc["mid"]), f"Range {fc['low']:,.0f} to {fc['high']:,.0f} · goal {goal:,}")
        cost = ("Projected cost per attendee", T.inr(fc["projected_cost_per_attendee"]), "Spend to date / forecast")
    else:
        first = ("Forecast attendance", "n/a", "No registrations yet")
        cost = ("Projected cost per attendee", "n/a", "Nothing to project from")
    if live:
        first = ("Verified attendees so far", T.num(f["attendees"]), f"Day 1 only · goal {goal:,}")
        cost = ("Cost per attendee so far", T.inr(f["cost_per_attendee"]), "Day 1 only")
    T.cards([first,
             ("Registrations", T.num(f["registrations"]), f"{T.pct(tgt['goals']['registrations']['achievement'])} of goal {tgt['goals']['registrations']['goal']:,}"),
             ("Confirmed", T.num(f["confirmed"]), f"{f['cancelled']:,} cancelled · {f['waitlisted']:,} waitlisted"),
             ("Confirmed to attended", T.pct(f["show_rate"]) if done else "not known yet", f"{f['confirmed_no_shows']:,} confirmed no-shows" if done else "Observable only after the event"),
             ("Net marketing spend", T.inr(f["spend_inr"]), f"{T.pct(bud['budget_utilisation'])} of {T.inr(bud['approved_budget_inr'])}"),
             ("Remaining budget", T.inr(bud["remaining_inr"]), tgt["target_version"]),
             cost])
    c1, c2 = st.columns([2.4, 1])
    with c1:
        T.action("Highest-priority action", top["title"], top["detail"])
    with c2:
        T.ask_ai(f"Why is {top.get('campaign_name', 'the weakest campaign')} underperforming as of {d}?", "Ask AI why", key="ov_why")
        T.ask_ai(f"Given the data as of {d}, what should we scale, change and stop, and what is the first action?", "Ask AI what to do", key="ov_do")
    c1, c2 = st.columns(2)
    with c1:
        stages = [("Identified people", f["identified_people"]), ("Registrations", f["registrations"]), ("Confirmed", f["confirmed"])]
        if d >= config.EVENT_START:
            stages.append(("Attended (registered)", f["registered_attendees"]))
        T.show(T.funnel_chart(stages, f"Identified-person funnel (reported reach {f['reported_reach']:,}, not unique people)", 290), key="ov_f")
        T.caption(f"Plus {f['walk_in_attendees']} verified walk-ins with no registration." if f["walk_in_attendees"] else "Reach, clicks and sessions are anonymous event counts, so they sit outside this funnel.")
    with c2:
        w = [x for x in weeks if x["registrations"] or x["spend_inr"] > 0]
        fig = go.Figure(go.Bar(x=[T.day_label(x["period"]) for x in w], y=[x["registrations"] for x in w], marker=dict(color=T.BLUE, cornerradius=4),
                               hovertemplate="Week of %{x}<br>%{y} registrations<extra></extra>"))
        T.show(T.style(fig, 290, "New registrations by week (Monday start)"), key="ov_w")
        T.caption("Hover for values. Full table on Campaign analytics.")
    c1, c2 = st.columns([1, 1.5])
    with c1:
        st.subheader("Targets versus actuals")
        T.table(pd.DataFrame([{"Measure": k.replace("_", " ").capitalize(), "Actual": v["actual"], "Goal": v["goal"],
                                    "Achieved": "event not started" if k == "attendees" and d < config.EVENT_START else T.pct(v["achievement"]), "Gap": v["gap"]} for k, v in tgt["goals"].items()]),
                     hide_index=True, width="stretch")
        if fc["kind"] == "forecast" and fc.get("registrations_per_day_needed") is not None:
            T.caption(f"Pace: {fc['run_rate_per_day_last_14d']:.1f} registrations a day over 14 days. Goal needs {fc['registrations_per_day_needed']:.1f} a day for {fc['days_to_event']} days.")
        if fc.get("note"):
            T.caption(fc["note"])
    with c2:
        st.subheader("Campaign verdicts")
        T.table(pd.DataFrame([{"Campaign": x["campaign_name"], "Verdict": x["verdict"], "Spend": T.inr(x["spend_inr"]),
                                    f"Cost per {dec['outcome_unit']}": T.inr(x["cost_per_outcome"]),
                                    "× allowable": f"{x['ratio_to_allowable']:.2f}" if x["ratio_to_allowable"] is not None else "n/a"}
                                   for x in dec["decisions"]]), hide_index=True, width="stretch")
        T.caption(f"Allowable: {T.inr(dec['allowable_cost_per_outcome'])} per {dec['outcome_unit']}. {dec['definition']}")


def _plan():
    t = plan_tracker.track()
    m = t["model"]
    T.caption("Delhi 2027 proposal (2-4 April 2027). Everything here is a plan or a forecast. No 2027 attendance exists.")
    if t["simulated_rows"]:
        T.note(f"{t['data_label']}: {t['simulated_rows']} weekly rows are simulated rehearsal data, so the tracking logic can be seen working. "
               "Clear them in Campaigns & experiments > Performance updates.", warn=True)
    T.cards([("Forecast attendance (at current pace)", T.num(t["projected_attendees"]), f"Plan model: {t['model_attendees']:,.0f}"),
             ("Base goal", T.num(t["goal"]), f"Gap {t['gap_to_goal']:,.0f} · stretch {t['stretch_goal']:,}"),
             ("Registrations to date", T.num(t["registrations"]), f"Week {t['week_no']} of 12 · {T.pct(t['expected_share'], 0)} expected by now"),
             ("Confirmed to date", T.num(t["confirmed"]), f"of {t['registrations']:,} registrations"),
             ("Spend to date", T.inr(t["spend_inr"]), f"{T.pct(t['spend_inr'] / t['budget_cap'])} of cap {T.inr(t['budget_cap'])}"),
             ("Remaining budget", T.inr(t["remaining_budget"]), f"Planned total {T.inr(t['planned_budget'])}"),
             ("Planned cost per attendee", T.inr(m["cpa_total"]), f"Allowable {T.inr(t['allowable_cpa'])} (cap / goal)"),
             ("Safe-capacity use (plan)", T.pct(m["capacity_used"], 0), f"Ceiling {m['capacity']['unique_external_cap']:,.0f} unique people")])
    live = [c for c in t["campaigns"] if c["verdict"] in ("CHANGE", "STOP") and c["kind"] != "rejected" and c["registrations"]]
    worst = min(live, key=lambda c: (c["pace"] or 9) / max(c["cost_ratio"] or 1, 0.1), default=None)
    c1, c2 = st.columns([2.4, 1])
    with c1:
        if worst:
            T.action(f"Highest-priority action ({t['data_label'].lower()} data)", f"Fix {worst['name']} (owner {worst['owner']})", ". ".join(worst["reasons"]))
        else:
            T.action("Highest-priority action", "Record the first performance update", "No campaign is below its thresholds.")
    with c2:
        T.ask_ai("For the Delhi 2027 plan, which campaign is furthest behind and what should we do this week?", "Ask AI what to fix", key="pv_fix")
        T.ask_ai("If the Delhi 2027 budget is cut by 30%, what happens to projected attendance?", "Ask AI: budget -30%", key="pv_cut")
    c1, c2 = st.columns(2)
    with c1:
        rows = sorted(m["contributions"], key=lambda r: -r["attendees"])
        labels = [r["name"] for r in rows if r["kind"] != "rejected"] + ["Walk-ins"]
        vals = [r["attendees"] for r in rows if r["kind"] != "rejected"] + [m["walk_ins"]]
        T.show(T.hbar(labels, vals, [f"{v:,.0f}" for v in vals], title=f"Base plan: unique attendees by source (total {m['attendees']:,.0f})", height=310), key="pv_c")
        T.caption(f"After removing {m['overlap_removed']:,.0f} overlapping attendees. Show-Up Engine adds people who already registered, so it is not new acquisition.")
    with c2:
        exp = [c for c in t["campaigns"] if c["target_registrations"]]
        fig = go.Figure()
        fig.add_bar(name="Expected by now (2025 curve)", y=[c["name"] for c in exp], x=[c["expected_registrations_to_date"] for c in exp], orientation="h",
                    marker=dict(color=T.GREY, cornerradius=4), text=[f"{c['expected_registrations_to_date']:,.0f}" for c in exp], textposition="outside")
        fig.add_bar(name="Recorded", y=[c["name"] for c in exp], x=[c["registrations"] for c in exp], orientation="h", marker=dict(color=T.BLUE, cornerradius=4),
                    text=[f"{c['registrations']:,}" for c in exp], textposition="outside")
        fig.update_layout(barmode="group")
        fig.update_yaxes(autorange="reversed", showgrid=False)
        fig.update_xaxes(showticklabels=False, showgrid=False, range=[0, max([c["expected_registrations_to_date"] for c in exp] + [c["registrations"] for c in exp] + [1]) * 1.2])
        T.show(T.style(fig, 310, "Registrations to date versus pace", legend=True), key="pv_p")
    st.subheader("Plan verdicts")
    T.table(pd.DataFrame([{"ID": c["plan_campaign_id"], "Campaign": c["name"], "Verdict": c["verdict"], "Bet": c["decision"], "Owner": c["owner"],
                                "Budget": T.inr(c["budget_inr"]), "Spend": T.inr(c["spend_inr"]), "Pace": T.pct(c["pace"], 0) if c["pace"] is not None else "n/a",
                                "Cost per confirmed": T.inr(c["cost_per_confirmed"]), "Why": "; ".join(c["reasons"])} for c in t["campaigns"]]),
                 hide_index=True, width="stretch")
    T.caption(t["note"])
