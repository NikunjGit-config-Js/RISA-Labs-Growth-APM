"""Page 4 - Campaign, performance-update and experiment management."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

from src.forecasting import growth_model as gm
from src.management import seed, store
from src.ui import common, theme as T


def _guard(fn, ok):
    try:
        fn()
        common.flash(ok)
        st.rerun()
    except (store.ValidationError, ValueError) as exc:
        st.error(str(exc))


def manage():
    st.title("Campaigns and experiments")
    common.show_flash()
    T.caption("Delhi 2027 planning records, saved to the application database. 2025 source records stay read-only.")
    t1, t2, t3, t4 = st.tabs(["Campaigns", "Performance updates", "Experiments", "Decision history"])
    with t1:
        _campaigns()
    with t2:
        _updates()
    with t3:
        _experiments()
    with t4:
        _history()


def _campaigns():
    cs = store.list_plan_campaigns()
    T.table(pd.DataFrame([{"ID": c["plan_campaign_id"], "Campaign": c["name"], "Owner": c["owner"], "Status": c["status"], "Decision": c["decision"],
                                "Budget ₹": c["budget_inr"], "Target regs": c["target_registrations"], "Target attendees": c["target_attendees"],
                                "Start": c["start_date"], "End": c["end_date"], "Updated": c["updated_at"]} for c in cs]), hide_index=True, width="stretch")
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Edit a campaign")
        pid = st.selectbox("Campaign", [c["plan_campaign_id"] for c in cs], format_func=lambda p: f"{p} · {next(c['name'] for c in cs if c['plan_campaign_id'] == p)}", key="mg_pick")
        c = next(x for x in cs if x["plan_campaign_id"] == pid)
        with st.form(f"edit_{pid}_{c['updated_at']}"):
            name = st.text_input("Name", c["name"])
            owner = st.selectbox("Owner", store.OWNERS, index=store.OWNERS.index(c["owner"]) if c["owner"] in store.OWNERS else 0)
            status = st.selectbox("Status", store.CAMPAIGN_STATUSES, index=store.CAMPAIGN_STATUSES.index(c["status"]))
            a, b = st.columns(2)
            budget = a.number_input("Budget (₹)", 0, 5_000_000, c["budget_inr"], 1000)
            decision = b.text_input("Decision label", c["decision"] or "")
            regs = a.number_input("Target registrations", 0, 100_000, c["target_registrations"] or 0)
            att = b.number_input("Target attendees", 0, 100_000, c["target_attendees"] or 0)
            start = a.date_input("Start", dt.date.fromisoformat(c["start_date"]))
            end = b.date_input("Deadline", dt.date.fromisoformat(c["end_date"]))
            aud = st.text_input("Audience", c["audience"] or "")
            obj = st.text_area("Objective", c["objective"] or "", height=70)
            notes = st.text_area("Notes", c["notes"] or "", height=70)
            reason = st.text_input("Reason for this change (kept in the decision history)")
            if st.form_submit_button("Save campaign", type="primary"):
                _guard(lambda: store.update_plan_campaign(pid, reason, name=name, owner=owner, status=status, budget_inr=budget, decision=decision, target_registrations=regs,
                                                          target_attendees=att, start_date=start, end_date=end, audience=aud, objective=obj, notes=notes), f"{name} saved. Forecasts and AI answers now use it.")
        if pid.startswith("U") and st.button(f"Delete {c['name']}", key=f"del_{pid}"):
            _guard(lambda: store.delete_plan_campaign(pid), f"{c['name']} deleted.")
    with c2:
        st.subheader("Add a campaign")
        bench = gm.benchmarks()
        with st.form("new_campaign", clear_on_submit=True):
            name = st.text_input("Name", placeholder="e.g. Metro station pop-ups")
            owner = st.selectbox("Owner", store.OWNERS)
            a, b = st.columns(2)
            budget = a.number_input("Budget (₹)", 0, 5_000_000, 20000, 1000)
            bm = b.selectbox("2025 benchmark for its rates", list(bench), format_func=lambda k: bench[k]["name"])
            regs = a.number_input("Target registrations", 0, 100_000, 100)
            att = b.number_input("Target attendees", 0, 100_000, 75)
            start = a.date_input("Start", dt.date(2027, 1, 11))
            end = b.date_input("Deadline", dt.date(2027, 4, 4))
            aud = st.text_input("Audience")
            obj = st.text_area("Objective", height=70)
            if st.form_submit_button("Create campaign", type="primary"):
                _guard(lambda: store.create_plan_campaign(name, owner, budget, regs, att, start, end, aud, obj, bm), f"{name} created. It is now in the forecast.")
        T.caption("A new campaign enters the forecast with its 2025 benchmark's rates and a cautious response elasticity of 0.70.")


def _updates():
    cs = [c for c in store.list_plan_campaigns() if c["kind"] != "conversion"]
    ups = store.fetch("SELECT u.*, p.name FROM plan_updates u JOIN plan_campaigns p USING(plan_campaign_id) ORDER BY week_start DESC, plan_campaign_id")
    n_sim = sum(u["source"] == "simulated" for u in ups)
    if n_sim:
        T.note(f"{n_sim} rows are SIMULATED rehearsal data. They are never mixed into 2025 records.", warn=True)
    c1, c2 = st.columns(2)
    if n_sim and c1.button("Clear simulated rows", width="stretch"):
        _guard(seed.clear_simulation, "Simulated rows cleared. The dashboard now shows only recorded updates.")
    if not n_sim and c1.button("Load simulated rehearsal weeks", width="stretch"):
        _guard(seed.load_simulation, "Simulated rows loaded.")
    a, b = st.columns(2)
    with a:
        st.subheader("Record a weekly update")
        with st.form("upd", clear_on_submit=True):
            pid = st.selectbox("Campaign", [c["plan_campaign_id"] for c in cs], format_func=lambda p: f"{p} · {next(c['name'] for c in cs if c['plan_campaign_id'] == p)}")
            week = st.date_input("Week starting (Monday)", dt.date(2027, 2, 8))
            x, y = st.columns(2)
            spend = x.number_input("Net spend (₹, credits negative)", -1_000_000, 5_000_000, 0, 500)
            reach = y.number_input("Reported reach", 0, 10_000_000, 0, 100)
            regs = x.number_input("Registrations", 0, 100_000, 0)
            conf = y.number_input("Confirmed", 0, 100_000, 0)
            canc = x.number_input("Cancelled", 0, 100_000, 0)
            note = y.text_input("Note")
            if st.form_submit_button("Save update", type="primary"):
                _guard(lambda: store.add_update(pid, week, spend, reach, regs, conf, canc, note=note), "Update saved. Pace, verdicts and forecast recalculated.")
    with b:
        st.subheader("Import a CSV")
        T.caption("Columns: plan_campaign_id, week_start, spend_inr, registrations, confirmed. Optional: reported_reach, cancelled.")
        f = st.file_uploader("CSV file", type="csv", key="csv_up")
        if f and st.button("Import rows"):
            _guard(lambda: store.import_updates_csv(f), "CSV imported.")
        st.download_button("Download a template", "plan_campaign_id,week_start,spend_inr,reported_reach,registrations,confirmed,cancelled\nP1,2027-02-08,22000,46000,210,190,5\n", "updates_template.csv")
    st.subheader("Recorded updates")
    if ups:
        T.table(pd.DataFrame([{"#": u["update_id"], "Week": u["week_start"], "Campaign": u["name"], "Spend ₹": u["spend_inr"], "Reach": u["reported_reach"], "Registrations": u["registrations"],
                                    "Confirmed": u["confirmed"], "Cancelled": u["cancelled"], "Source": u["source"], "Note": u["note"]} for u in ups]), hide_index=True, width="stretch")
        c1, c2 = st.columns([1, 2])
        rid = c1.selectbox("Delete update #", [u["update_id"] for u in ups])
        if c2.button("Delete this update"):
            _guard(lambda: store.delete_update(rid), f"Update {rid} deleted.")
    else:
        T.caption("No updates yet. The tracker shows the plan model until the first one is recorded.")


def _experiments():
    es = store.list_experiments()
    for e in es:
        r = store.experiment_readout(e)
        with st.expander(f"{e['experiment_id']} · {e['name']} · {e['status']} · {r['verdict']}", expanded=e["status"] == "running"):
            st.markdown(f"{T.tag(r['verdict'], r['verdict'])} {T.tag(e['design'])} {T.tag('SIMULATED result', 'CHANGE') if e['result_source'] == 'simulated' else ''} **{e['campaign_name']}**", unsafe_allow_html=True)
            st.write(f"**Hypothesis.** {e['hypothesis']}")
            c1, c2 = st.columns(2)
            c1.markdown(f"Population: {e['population'] or 'n/a'}  \nUnit: {e['unit'] or 'n/a'}  \nControl: {e['control'] or 'n/a'}  \nTreatment: {e['treatment'] or 'n/a'}  \n"
                        f"Primary metric: {e['primary_metric']}  \nGuardrail: {e['guardrail'] or 'n/a'}  \nMinimum: {e['min_days']} days and {e['min_sample_per_arm']:,} per arm")
            c2.markdown(f"{T.tag('SCALE', 'SCALE')} {e['scale_rule'] or 'n/a'}  \n{T.tag('CHANGE', 'CHANGE')} {e['change_rule'] or 'n/a'}  \n{T.tag('STOP', 'STOP')} {e['stop_rule'] or 'n/a'}", unsafe_allow_html=True)
            if r["verdict"] != "NOT STARTED":
                T.cards([("Control", T.pct(r["control_rate"]), f"{e['control_x']:,} of {e['control_n']:,}"), ("Treatment", T.pct(r["treatment_rate"]), f"{e['treatment_x']:,} of {e['treatment_n']:,}"),
                         ("Difference", f"{r['diff_pp']:+.1f} pp", f"95% interval {r['ci_low_pp']:+.1f} to {r['ci_high_pp']:+.1f} pp"), ("Sample", "enough" if r["sample_ok"] else "not enough", f"needs {e['min_sample_per_arm']:,} per arm")])
                st.write(r["detail"])
            with st.form(f"res_{e['experiment_id']}"):
                a, b, c, d = st.columns(4)
                cn = a.number_input("Control sample", 0, 1_000_000, e["control_n"] or 0)
                cx = b.number_input("Control successes", 0, 1_000_000, e["control_x"] or 0)
                tn = c.number_input("Treatment sample", 0, 1_000_000, e["treatment_n"] or 0)
                tx = d.number_input("Treatment successes", 0, 1_000_000, e["treatment_x"] or 0)
                stat = a.selectbox("Status", store.EXPERIMENT_STATUSES, index=store.EXPERIMENT_STATUSES.index(e["status"]))
                concl = st.text_input("Conclusion or action taken", e["conclusion"] or "")
                if st.form_submit_button("Record result"):
                    _guard(lambda: store.record_result(e["experiment_id"], cn, cx, tn, tx, stat, concl), "Result recorded.")
    st.subheader("Add an experiment")
    cs = store.list_plan_campaigns()
    with st.form("new_exp", clear_on_submit=True):
        a, b = st.columns(2)
        pid = a.selectbox("Campaign", [c["plan_campaign_id"] for c in cs], format_func=lambda p: f"{p} · {next(c['name'] for c in cs if c['plan_campaign_id'] == p)}")
        name = b.text_input("Name")
        hyp = st.text_area("Hypothesis", height=70)
        metric = a.text_input("Primary metric")
        design = b.selectbox("Design", ["randomized", "observational pilot"])
        ctrl, treat = a.text_input("Control"), b.text_input("Treatment")
        guardrail, pop = a.text_input("Guardrail"), b.text_input("Population")
        days = a.number_input("Minimum days", 1, 365, 14)
        n = b.number_input("Minimum sample per arm", 1, 100_000, 300)
        lift = a.number_input("Minimum useful lift (pp)", 0.0, 100.0, 5.0)
        if st.form_submit_button("Create experiment", type="primary"):
            _guard(lambda: store.create_experiment(pid, name, hyp, metric, design, days, n, lift, control=ctrl, treatment=treat, guardrail=guardrail, population=pop,
                                                   scale_rule=f"Lift of at least {lift}pp and 95% interval above zero", change_rule="Inconclusive or too small a sample", stop_rule=f"Top of the 95% interval below {lift}pp"), "Experiment created.")


def _history():
    log = store.fetch("SELECT ts, actor, entity, entity_id, action, detail, reason FROM decision_log ORDER BY log_id DESC LIMIT 300")
    if log:
        T.table(pd.DataFrame(log), hide_index=True, width="stretch")
    else:
        T.caption("No changes recorded yet.")
