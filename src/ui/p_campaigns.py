"""Page 2 - Campaign analytics: performance, bottlenecks, verdicts."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src import config
from src.analytics import decisions, metrics
from src.database import db
from src.forecasting import plan_tracker
from src.ui import common, theme as T


def campaign_analytics():
    st.title("Campaign analytics")
    common.show_flash()
    _plan() if common.is_plan() else _history()


def _history():
    d = common.as_of()
    done = d >= config.EVENT_END
    with db.snapshot(d) as con:
        table, dec = metrics.campaign_table(con), decisions.campaign_decisions(con, d)
    verdicts = {x["campaign_id"]: x for x in dec["decisions"]}
    T.caption(f"CampusFest 2025, end of {d} IST. Campaign = recorded acquisition source, an association and not proof of incremental effect.")
    c1, c2, c3 = st.columns(3)
    pick = c1.multiselect("Campaign", [r["campaign_name"] for r in table], placeholder="All campaigns")
    own = c2.multiselect("Owner", sorted({r["owner_name"] for r in table}), placeholder="All owners")
    vd = c3.multiselect("Verdict", ["SCALE", "CHANGE", "STOP"], placeholder="All verdicts")
    rows = [r for r in table if (not pick or r["campaign_name"] in pick) and (not own or r["owner_name"] in own)
            and (not vd or verdicts.get(r["campaign_id"], {}).get("verdict") in vd)]
    if not rows:
        T.note("No campaign matches these filters.", warn=True)
        return
    t1, t2, t3, t4 = st.tabs(["Performance", "Bottlenecks", "Trends and windows", "Verdicts"])
    with t1:
        df = pd.DataFrame([{
            "Campaign": r["campaign_name"], "Owner": r["owner_name"], "Verdict": verdicts[r["campaign_id"]]["verdict"] if r["campaign_id"] in verdicts else "n/a",
            "Reach (not unique)": r["reported_reach"], "Impressions": r["impressions"], "Clicks": r["clicks"], "Sessions": r["landing_page_sessions"],
            "Identified": r["identified_people"], "Registrations": r["registrations"], "Confirmed": r["confirmed"], "Cancelled": r["cancelled"],
            "Attendees": r["attendees"] if d >= config.EVENT_START else None, "Spend ₹": r["spend_inr"],
            "₹ / registration": _r(r["cost_per_registration"]), "₹ / attendee": _r(r["cost_per_attendee"]),
            "Identified→reg %": _p(r["people_to_registration"]), "Reg→confirmed %": _p(r["confirm_rate"]),
            "Confirmed→attended %": _p(r["show_rate"]) if done else None, "Opt-out %": _p(r["opt_out_rate"])} for r in rows])
        T.table(df, hide_index=True, width="stretch")
        c1, c2 = st.columns(2)
        key, unit = ("cost_per_attendee", "verified attendee") if done else ("cost_per_confirmed", "confirmed registration")
        s = sorted([r for r in rows if r[key] is not None], key=lambda r: r[key])
        with c1:
            if s:
                col = [T.STATUS[verdicts[r["campaign_id"]]["verdict"]][0] for r in s]
                fig = T.hbar([f"{r['campaign_name']} {T.STATUS[verdicts[r['campaign_id']]['verdict']][2]} {verdicts[r['campaign_id']]['verdict']}" for r in s],
                             [r[key] for r in s], [T.inr(r[key]) for r in s], col, f"Cost per {unit}", 310)
                fig.update_traces(textposition="inside", insidetextanchor="end", textfont=dict(color="#fff"))
                fig.add_vline(x=dec["allowable_cost_per_outcome"], line=dict(color=T.INK, width=1.5, dash="dot"),
                              annotation_text=f"allowable {T.inr(dec['allowable_cost_per_outcome'])}", annotation_position="top right")
                T.show(fig, key="ca_cost")
            else:
                T.note(f"No cost per {unit} yet on this date.")
        with c2:
            tot_s, tot_o = sum(r["spend_inr"] for r in table), sum((r["attendees"] if done else r["confirmed"]) for r in table)
            o = sorted(rows, key=lambda r: -r["spend_inr"])
            fig = go.Figure()
            fig.add_bar(name="Share of spend", y=[r["campaign_name"] for r in o], x=[r["spend_inr"] / tot_s if tot_s else 0 for r in o], orientation="h",
                        marker=dict(color=T.GREY, cornerradius=4), text=[T.pct(r["spend_inr"] / tot_s, 0) if tot_s else "" for r in o], textposition="outside")
            vals = [(r["attendees"] if done else r["confirmed"]) / tot_o if tot_o else 0 for r in o]
            fig.add_bar(name=f"Share of {'attendees' if done else 'confirmed'}", y=[r["campaign_name"] for r in o], x=vals, orientation="h",
                        marker=dict(color=T.BLUE, cornerradius=4), text=[T.pct(v, 0) for v in vals], textposition="outside")
            fig.update_layout(barmode="group")
            fig.update_yaxes(autorange="reversed", showgrid=False)
            fig.update_xaxes(showticklabels=False, showgrid=False, range=[0, 0.46])
            T.show(T.style(fig, 310, "Where money went versus what came back", legend=True), key="ca_share")
    with t2:
        c1, c2 = st.columns([1, 2])
        name = c1.selectbox("Campaign to diagnose", [r["campaign_name"] for r in rows],
                            index=max([i for i, r in enumerate(rows) if verdicts.get(r["campaign_id"], {}).get("verdict") == "STOP"] or [0]))
        cid = next(r["campaign_id"] for r in rows if r["campaign_name"] == name)
        with db.snapshot(d) as con:
            b, drop = metrics.bottleneck(con, cid, d), metrics.drop_off(con)
        with c1:
            T.action("Biggest bottleneck", b["biggest_bottleneck"], f"Loss measured in {b['unit_of_loss']} versus all other campaigns combined.")
            T.ask_ai(f"Why did {name} underperform as of {d}? Where exactly did it break?", key="ca_ask")
        with c2:
            T.table(pd.DataFrame([{"Stage": s["stage"], "This campaign %": _p(s.get("campaign_rate")), "Other campaigns %": _p(s.get("other_campaigns_rate")),
                                        "Gap (pp)": round(s["gap_pp"], 1) if "gap_pp" in s else None,
                                        f"Lost {b['unit_of_loss']}": round(s["outcome_lost_vs_others"]) if "outcome_lost_vs_others" in s else None,
                                        "Note": s.get("status", "")} for s in b["stages"]]), hide_index=True, width="stretch")
            T.caption(b["caveat"])
        if done:
            fig = go.Figure()
            for k, lab, col in [("attended", "Attended", T.BLUE), ("confirmed_not_attended", "Confirmed, did not attend", T.ORANGE),
                                ("cancelled", "Cancelled", T.AQUA), ("waitlisted", "Waitlisted", "#f2a600"), ("never_confirmed", "Never confirmed", T.GREY)]:
                fig.add_bar(name=lab, y=[r["campaign_name"] for r in drop], x=[r[k] for r in drop], orientation="h",
                            marker=dict(color=col, line=dict(color="#fff", width=2)), text=[r[k] if r[k] > 25 else "" for r in drop], textposition="inside",
                            insidetextanchor="middle", textfont=dict(color=T.INK if col != T.BLUE else "#fff"))
            fig.update_layout(barmode="stack")
            fig.update_yaxes(autorange="reversed", showgrid=False)
            T.show(T.style(fig, 340, "What happened to every external registrant", legend=True), key="ca_drop")
            with st.expander("Table view"):
                T.table(pd.DataFrame(drop), hide_index=True, width="stretch")
        st.subheader("Does an action go with higher attendance?")
        ev = st.selectbox("Identified action", ["brochure_download", "nurture_email_opened", "nurture_email_clicked", "event_question_submitted", "opted_out"])
        with db.snapshot(d) as con:
            a = metrics.engagement_association(con, ev)
        if done and a["overall_gap_pp"] is not None:
            T.cards([("Overall gap (with minus without)", f"{a['overall_gap_pp']:+.1f} pp", f"{a['overall']['n_with']:,} with, {a['overall']['n_without']:,} without"),
                     ("Within-campaign gap", f"{a['within_campaign_gap_pp']:+.1f} pp" if a["within_campaign_gap_pp"] is not None else "n/a", "Compares like with like"),
                     ("Reading", "Mostly campaign mix" if a["within_campaign_gap_pp"] is not None and abs(a["overall_gap_pp"]) > 2 * abs(a["within_campaign_gap_pp"]) + 1 else "Little or no gap" if abs(a["overall_gap_pp"]) < 2 else "Needs a test", "Observational, not causal")])
            T.table(pd.DataFrame([{"Campaign": r["campaign_name"], "Attended with action %": _p(r["attendance_rate_with"]), "Attended without %": _p(r["attendance_rate_without"]),
                                        "Gap (pp)": round(r["gap_pp"], 1) if r["gap_pp"] is not None else None, "n with": r["n_with"], "n without": r["n_without"]} for r in a["by_campaign"]]),
                         hide_index=True, width="stretch")
        else:
            T.note("Attendance is not observable before the event ends. Choose a snapshot on or after 13 April 2025.")
    with t3:
        c1, c2 = st.columns([1, 1])
        sel = c1.selectbox("Trend for", ["All campaigns"] + [r["campaign_name"] for r in rows], key="ca_trend")
        grain = c2.radio("Grain", ["week", "day"], horizontal=True)
        cid2 = next((r["campaign_id"] for r in rows if r["campaign_name"] == sel), None)
        with db.snapshot(d) as con:
            ts = metrics.timeseries(con, grain, cid2)
        c1, c2, c3 = st.columns(3)
        for col, k, lab in ((c1, "registrations", "Registrations"), (c2, "clicks", "Clicks"), (c3, "spend_inr", "Net spend (₹)")):
            fig = go.Figure(go.Bar(x=[T.day_label(x["period"]) for x in ts], y=[x[k] for x in ts], marker=dict(color=T.BLUE, cornerradius=3),
                                   hovertemplate="%{x}<br>%{y:,}<extra></extra>"))
            with col:
                T.show(T.style(fig, 250, lab), key=f"ca_ts_{k}")
        with st.expander("Table view"):
            T.table(pd.DataFrame(ts), hide_index=True, width="stretch")
        st.subheader("What changed between two windows")
        end = dt.date.fromisoformat(d)
        lo = dt.date.fromisoformat(config.HISTORY_START)
        c1, c2 = st.columns(2)
        wa = c1.date_input("Before window", (dt.date(2025, 2, 24), dt.date(2025, 3, 2)), min_value=lo, max_value=dt.date(2025, 4, 20), key="ca_wa")
        wb = c2.date_input("After window", (dt.date(2025, 3, 3), dt.date(2025, 3, 9)), min_value=lo, max_value=dt.date(2025, 4, 20), key="ca_wb")
        if len(wa) == 2 and len(wb) == 2:
            if wb[1] > end:
                T.note("The after window runs past the snapshot date, so later records are excluded.", warn=True)
            with db.snapshot(d) as con:
                x = metrics.explain_change(con, wa[0].isoformat(), wa[1].isoformat(), wb[0].isoformat(), wb[1].isoformat())
            st.write(f"Registrations went from **{x['registrations_before']}** to **{x['registrations_after']}** ({x['change']:+d}); spend {T.inr(x['spend_before'])} to {T.inr(x['spend_after'])}.")
            T.table(pd.DataFrame([{"Campaign": r["campaign_name"], "Before": r["registrations_before"], "After": r["registrations_after"], "Change": r["change"],
                                        "Clicks before": r["clicks_before"], "Clicks after": r["clicks_after"], "Spend before ₹": r["spend_before"], "Spend after ₹": r["spend_after"],
                                        "₹/reg before": _r(r["cpr_before"]), "₹/reg after": _r(r["cpr_after"])} for r in x["by_campaign"]]), hide_index=True, width="stretch")
            T.caption(x["caveat"])
        else:
            T.note("Choose a start and an end date for both windows.")
    with t4:
        T.caption(f"Basis: {dec['basis']}. {dec['definition']}")
        for x in dec["decisions"]:
            if x["campaign_id"] in {r["campaign_id"] for r in rows}:
                st.markdown(f"{T.tag(x['verdict'], x['verdict'])} **{x['campaign_name']}** · {x['owner_name']} · spend {T.inr(x['spend_inr'])}  \n{'; '.join(x['reasons'])}", unsafe_allow_html=True)
        T.caption("Impressions and clicks never trigger SCALE. The 72% show-rate prior used before the event comes from PheedLoop Event Data Lab #05 (2026), because the 2025 show rate is not known yet at that date.")


def _plan():
    t = plan_tracker.track()
    T.caption("Delhi 2027 plan. Targets and updates are planning records. " + t["data_label"] + ".")
    own = st.multiselect("Owner", sorted({c["owner"] for c in t["campaigns"]}), placeholder="All owners")
    rows = [c for c in t["campaigns"] if not own or c["owner"] in own]
    T.table(pd.DataFrame([{"ID": c["plan_campaign_id"], "Campaign": c["name"], "Owner": c["owner"], "Status": c["status"], "Verdict": c["verdict"],
                                "Reach (not unique)": c["reported_reach"], "Registrations": c["registrations"], "Target regs": c["target_registrations"],
                                "Pace %": _p(c["pace"]), "Confirmed": c["confirmed"], "Confirm %": _p(c["confirm_rate"]), "Spend ₹": c["spend_inr"], "Budget ₹": c["budget_inr"],
                                "Budget used %": _p(c["budget_utilisation"]), "₹ / confirmed": _r(c["cost_per_confirmed"]), "Allowed ₹": _r(c["allowable_cost_per_confirmed"]),
                                "Projected attendees": _r(c.get("projected_attendees")), "Target attendees": c["target_attendees"]} for c in rows]), hide_index=True, width="stretch")
    for c in rows:
        st.markdown(f"{T.tag(c['verdict'], c['verdict'])} **{c['name']}**  \n{'; '.join(c['reasons'])}", unsafe_allow_html=True)
    T.caption("SCALE: pace at or above 100%, cost at or below allowable, confirm rate healthy. STOP: week 3+, pace below 50% and cost 1.5x allowable. Otherwise CHANGE.")
    T.ask_ai("Compare the Delhi 2027 plan campaigns on pace and cost per confirmed. Which should we scale, change or stop?", key="cp_ask")


def _r(v):
    return None if v is None else round(v)


def _p(v):
    return None if v is None else round(v * 100, 1)
