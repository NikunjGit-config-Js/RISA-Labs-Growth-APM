"""Page 3 - Growth planner: live scenarios, sensitivity and reallocation for Delhi 2027."""
from __future__ import annotations

import copy
import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.database import db
from src.forecasting import growth_model as gm
from src.management import store
from src.ui import common, theme as T

DRIVERS = [("transfer_haircut", "Show-rate discount vs 2025", 0.0, 0.5, 0.01), ("k_factor", "Squad k-factor", 0.0, 0.8, 0.01),
           ("overlap", "Campus channel overlap", 0.0, 0.5, 0.01), ("rescue_rate", "No-show rescue", 0.0, 0.6, 0.01),
           ("waitlist_release", "Waitlist released", 0.0, 1.0, 0.05), ("cost_inflation", "Cost inflation since 2025", 0.0, 0.6, 0.01),
           ("walk_ins", "Walk-ins", 0.0, 2000.0, 5.0)]
CAPACITY = [("simultaneous_occupancy", "Safe occupancy at one moment", 200.0, 20000.0, 100.0), ("turns_per_day", "Venue turns per day", 1.0, 4.0, 0.1),
            ("safety_utilisation", "Safe share of capacity used", 0.5, 1.0, 0.01), ("internal_share", "Host and crew share", 0.0, 0.6, 0.01),
            ("visit_days_per_person", "Days per attendee", 1.0, 3.0, 0.05), ("peak_day_share", "Peak-day share", 0.34, 1.0, 0.01)]


def planner():
    st.title("Growth planner")
    common.show_flash()
    T.caption("Delhi 2027 scenario model. All outputs are forecasts from editable assumptions, kept separate from 2025 records. Nothing is saved until you press Save.")
    saved, bench = gm.effective_config(), gm.benchmarks()
    cfg = copy.deepcopy(saved)
    v = st.session_state.setdefault("planner_v", 0)   # bump to reset widgets to the saved plan
    left, right = st.columns([1.05, 1.6])
    with left:
        st.subheader("Inputs")
        scen = st.segmented_control("Scenario", gm.SCENARIOS, default="Base", key=f"pl_s{v}") or "Base"
        if scen != "Base":
            over = ", ".join(f"{k} = {x}" for k, x in cfg["scenarios"][scen].items())
            T.caption(f"{scen} overrides: {over}. Drivers listed here take the scenario value.")
        with st.expander("Channel budgets (₹)", expanded=True):
            for ch in cfg["channels"]:
                if ch["kind"] == "rejected":
                    T.caption(f"{ch['name']}: rejected, ₹0 and 0 attendees. Reopen it in Campaigns & experiments.")
                    continue
                if ch.get("status") in ("paused", "stopped", "rejected"):
                    T.caption(f"{ch['name']}: {ch['status']}, so ₹0 in the forecast.")
                    continue
                ch["budget"] = st.number_input(f"{ch['id']} {ch['name']}", 0, 2_000_000, int(ch["budget"]), 5000, key=f"pl_b_{ch['id']}{v}")
            for k in cfg["reserves"]:
                cfg["reserves"][k]["value"] = st.number_input(k.replace("_", " ").capitalize(), 0, 1_000_000, int(cfg["reserves"][k]["value"]), 5000, key=f"pl_r_{k}{v}")
        with st.expander("Conversion, overlap and cost drivers"):
            for k, lab, lo, hi, step in DRIVERS:
                x = cfg["drivers"][k]
                x["value"] = st.number_input(lab, lo, hi, float(x["value"]), step, key=f"pl_d_{k}{v}", help=f"[{x['basis']}] {x['note']}")
            for ch in cfg["channels"]:
                if ch["kind"] in ("acquisition", "baseline") and not ch.get("user_added"):
                    ch["elasticity"] = st.number_input(f"Response elasticity: {ch['name']}", 0.1, 1.0, float(ch["elasticity"]), 0.01, key=f"pl_e_{ch['id']}{v}",
                                                       help="1.0 = registrations grow in line with money. Lower = faster diminishing returns. Assumption.")
        with st.expander("Audience reach (consistency check)"):
            for k in ("priority_campuses", "avg_students_per_college", "campus_reach_share"):
                x = cfg["market"][k]
                x["value"] = st.number_input(k.replace("_", " ").capitalize(), 0.0, 100000.0, float(x["value"]), 0.05 if k == "campus_reach_share" else 1.0, key=f"pl_m_{k}{v}", help=f"[{x['basis']}] {x['note']}")
        with st.expander("Venue and capacity"):
            for k, lab, lo, hi, step in CAPACITY:
                x = cfg["capacity"][k]
                x["value"] = st.number_input(lab, lo, hi, float(x["value"]), step, key=f"pl_c_{k}{v}", help=f"[{x['basis']}] {x['note']}")
        c1, c2 = st.columns(2)
        if c1.button("Save to plan", type="primary", width="stretch", help="Writes budgets to the campaign manager and drivers to the saved scenario"):
            n = _save(saved, cfg)
            common.flash(f"Saved {n} change(s). Dashboard, tracker and AI now use them." if n else "Nothing changed.")
            st.session_state["planner_v"] += 1
            st.rerun()
        if c2.button("Reset inputs", width="stretch", help="Back to the saved plan"):
            st.session_state["planner_v"] += 1
            st.rerun()
        if st.button("Restore original assumptions", width="stretch", help="Clears saved drivers and returns the seven seed budgets to the config file"):
            gm.clear_overrides()
            for ch in gm.load_config()["channels"]:
                store.update_plan_campaign(ch["id"], "restored original assumptions", budget_inr=ch["budget"])
            st.session_state["planner_v"] += 1
            common.flash("Original assumptions restored.")
            st.rerun()
    r = gm.run(scen, cfg, bench)
    ref = gm.run(scen, saved, bench)
    with right:
        st.subheader("Forecast")
        delta = r["attendees"] - ref["attendees"]
        T.cards([(f"{scen} attendance forecast", T.num(r["attendees"]), f"{delta:+,.0f} vs saved plan" if abs(delta) >= 0.5 else "Same as saved plan"),
                 ("Registrations", T.num(r["registrations"]), f"{T.inr(r['cpr'])} each"), ("Cost per attendee", T.inr(r["cpa_total"]), f"{T.inr(r['cpa_excl_contingency'])} excluding contingency"),
                 ("Total budget", T.inr(r["total_budget"]), f"Cap {T.inr(r['budget_cap'])}"),
                 ("Safe capacity", T.num(r["capacity"]["unique_external_cap"]), f"Binding: {r['capacity']['binding']}"),
                 ("Overlap removed", T.num(r["overlap_removed"]), "Attendees not double counted")])
        if r["over_cap"] > 0:
            T.note(f"Budget is {T.inr(r['over_cap'])} over the cap.", warn=True)
        if r["capacity_limited"]:
            T.note(f"Demand of {r['demand']:,.0f} exceeds safe capacity. {r['turned_away']:,.0f} people would be turned away, so more marketing money buys nothing. Spread days or find a larger venue.", warn=True)
        for x in r["channels"]:
            if x.get("reward_budget_limited"):
                T.note(f"{x['name']}: reward payouts would reach {T.inr(x['payout_inr'])}, above its budget, so registrations are capped.", warn=True)
        T.show(T.funnel_chart([("Identified interest", r["identified"]), ("Registrations", r["registrations"]),
                               ("Confirmed (incl. released waitlist)", r["confirmed"]), ("Attendance (incl. walk-ins)", r["attendees"])], f"{scen} funnel, from an estimated {r['reach_unique_estimate']:,.0f} unique students reached ({r['registrations'] / max(r['reach_unique_estimate'], 1):.1%} register)", 260), key="pl_f")
        three = {s: gm.run(s, cfg, bench) for s in gm.SCENARIOS}
        T.table(pd.DataFrame([{"Scenario": s, "Attendees": round(x["attendees"]), "Registrations": round(x["registrations"]), "Demand": round(x["demand"]),
                                    "Safe capacity": round(x["capacity"]["unique_external_cap"]), "₹ / attendee": round(x["cpa_total"]), "Reg→attend %": round(x["reg_to_attend"] * 100, 1)} for s, x in three.items()]),
                     hide_index=True, width="stretch")
        t1, t2, t3, t4, t5 = st.tabs(["Channel detail", "Sensitivity", "Reallocate", "Priorities", "Saved scenarios"])
        with t1:
            T.table(pd.DataFrame([{"Channel": x["name"], "2025 benchmark": x["benchmark_name"], "Budget ₹": round(x["budget"]), "× 2025 spend": round(x["spend_multiple_vs_2025"], 1),
                                        "Registrations": round(x["registrations"]), "Confirm %": round(x["confirm_rate"] * 100, 1), "Show %": round(x["show_rate"] * 100, 1),
                                        "Unique attendees": round(x["attended"]), "₹ / attendee": round(x["budget"] / x["attended"]) if x["attended"] else None} for x in r["channels"]]), hide_index=True, width="stretch")
            T.caption("registrations = 2025 registrations × (budget / (2025 spend × (1 + inflation))) ^ elasticity. A multiple far above 1 is extrapolation, which Gate 1 exists to test.")
        with t2:
            s = gm.sensitivity(cfg, bench, scen)
            fig = go.Figure()
            fig.add_bar(name="Downside", y=[x["driver"] for x in s], x=[x["low_delta"] for x in s], orientation="h", marker=dict(color=T.ORANGE, cornerradius=4),
                        text=[f"{x['low']:,.0f}" for x in s], textposition="outside", hovertemplate="%{y}<br>%{text} attendees<extra></extra>")
            fig.add_bar(name="Upside", y=[x["driver"] for x in s], x=[x["high_delta"] for x in s], orientation="h", marker=dict(color=T.BLUE, cornerradius=4),
                        text=[f"{x['high']:,.0f}" for x in s], textposition="outside", hovertemplate="%{y}<br>%{text} attendees<extra></extra>")
            fig.update_layout(barmode="overlay")
            fig.update_yaxes(autorange="reversed", showgrid=False)
            m = max(abs(x[k]) for x in s for k in ("low_delta", "high_delta")) or 1
            fig.update_xaxes(range=[-m * 1.35, m * 1.35], title="Change in attendees")
            T.show(T.style(fig, 360, f"One change at a time around {r['attendees']:,.0f}", legend=True), key="pl_t")
        with t3:
            re = gm.reallocate(cfg, bench, scen)
            st.write(f"Moving the same money by marginal return changes demand from **{re['before']:,.0f}** to **{re['after']:,.0f}** ({re['gain']:+,.0f}).")
            T.table(pd.DataFrame([{"Channel": x["name"], "Current ₹": round(x["current"]), "Suggested ₹": round(x["suggested"]), "Change ₹": round(x["change"])} for x in re["moves"]]), hide_index=True, width="stretch")
            T.caption("Each channel keeps at least half its budget (learning floor) and stays under its operating cap. A small gain means the plan is close to balanced, so diversification is worth more than the last few attendees.")
            if st.button("Apply to saved plan", key="pl_apply", disabled=re["gain"] <= 0.5):
                for x in re["moves"]:
                    store.update_plan_campaign(x["id"], "planner reallocation", budget_inr=int(round(x["suggested"])))
                st.session_state["planner_v"] += 1
                common.flash("Reallocation saved. Check Campaigns & experiments > Decision history.")
                st.rerun()
            T.table(pd.DataFrame([{"Next ₹10,000 in": x["name"], "Extra attendees": round(x["marginal_attendees"], 1), "Marginal ₹ / attendee": str(round(x["marginal_cpa"])) if x["marginal_cpa"] else "budget not the constraint"} for x in gm.marginal_cost(cfg, bench, scen)]),
                         hide_index=True, width="stretch", column_config={"Marginal ₹ / attendee": st.column_config.TextColumn()})
        with t4:
            T.table(pd.DataFrame([{"Rank": i, "Idea": x["name"], "Score": round(x["score"], 1), "Incremental attendees": round(x["incremental_attendees"]), "Confidence %": round(x["confidence"] * 100),
                                        "Person-weeks": x["person_weeks"], "Budget ₹": round(x["budget"]), "₹ / attendee": round(x["cost_per_attendee"]), "In plan": "yes" if x["in_plan"] else "no (what-if at 2025 spend)"} for i, x in enumerate(gm.prioritise(cfg, bench), 1)]), hide_index=True, width="stretch")
            T.caption("Score = incremental attendees × confidence / (person-weeks + budget/₹10,000). Confidence is judgement. An idea must also pass the cost gate (budget cap / base goal).")
        with t5:
            nm = st.text_input("Scenario name", placeholder="e.g. Smaller venue", key="pl_name")
            if st.button("Save this scenario", disabled=not nm.strip()):
                with db.app() as con:
                    con.execute("INSERT OR REPLACE INTO saved_scenarios VALUES (?,?,?,?)", (nm.strip()[:60], json.dumps({"scenario": scen, "channels": {c["id"]: c["budget"] for c in cfg["channels"]}, "drivers": {k: x["value"] for k, x in cfg["drivers"].items()}, "capacity": {k: x["value"] for k, x in cfg["capacity"].items()}}), r["attendees"], db.now()))
                st.rerun()
            sv = store.fetch("SELECT name, projected_attendees, created_at, payload FROM saved_scenarios ORDER BY created_at DESC")
            if sv:
                T.table(pd.DataFrame([{"Name": x["name"], "Scenario": json.loads(x["payload"])["scenario"], "Attendees": round(x["projected_attendees"]), "Saved": x["created_at"]} for x in sv]), hide_index=True, width="stretch")
            else:
                T.caption("No saved scenarios yet.")


def _save(saved, cfg) -> int:
    n = 0
    for a, b in zip(saved["channels"], cfg["channels"]):
        if b["kind"] != "rejected" and a["budget"] != b["budget"]:
            store.update_plan_campaign(b["id"], "growth planner", budget_inr=int(b["budget"]))
            n += 1
        if a.get("elasticity") != b.get("elasticity"):
            gm.set_override(f"channel.{b['id']}.elasticity", b["elasticity"])
            n += 1
    for sec in ("drivers", "capacity", "reserves", "market"):
        for k in cfg[sec]:
            if abs(float(saved[sec][k]["value"]) - float(cfg[sec][k]["value"])) > 1e-9:
                gm.set_override(f"{sec}.{k}", cfg[sec][k]["value"])
                n += 1
    if n:
        with db.app() as con:
            store.log(con, "scenario", "delhi_2027", "saved", f"{n} input(s) changed in the growth planner")
    return n
