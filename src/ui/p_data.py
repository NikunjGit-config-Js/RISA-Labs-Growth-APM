"""Page 7 - Data provenance, changed-data testing, definitions and reset."""
from __future__ import annotations

import datetime as dt
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

from src import config
from src.analytics import metrics
from src.copilot import sql_guard
from src.database import db
from src.forecasting import attendance_forecast
from src.ingestion import loader
from src.management import seed, store
from src.ui import common, theme as T


def _guard(fn, ok):
    try:
        fn()
        common.flash(ok)
        st.rerun()
    except (store.ValidationError, loader.WorkbookError, ValueError) as exc:
        st.error(str(exc))


def data_settings():
    st.title("Data and settings")
    common.show_flash()
    t1, t2, t3, t4, t5 = st.tabs(["Change data", "Validation", "Definitions", "SQL explorer", "Forecast backtest and reset"])
    with t1:
        _change()
    with t2:
        _validation()
    with t3:
        T.table(pd.DataFrame([{"Metric": k, "Definition": v} for k, v in metrics.DEFINITIONS.items()]), hide_index=True, width="stretch")
        with st.expander("Field guide from the workbook"):
            T.table(pd.DataFrame(loader.field_guide(db.active_dataset())), hide_index=True, width="stretch")
    with t4:
        T.caption("The same guarded, read-only, date-filtered views the AI uses. SELECT only, 50 rows.")
        q = st.text_area("Query", "SELECT campaign_name, spend_inr, registrations, attendees FROM campaign_metrics ORDER BY attendees DESC", height=90)
        if st.button("Run query"):
            try:
                r = sql_guard.run(q, common.as_of())
                T.table(pd.DataFrame(r["rows"], columns=r["columns"]), hide_index=True, width="stretch")
                if r["truncated"]:
                    T.caption("Truncated to 50 rows.")
            except sql_guard.UnsafeSQL as exc:
                st.error(str(exc))
        with st.expander("Approved views"):
            st.json(sql_guard.schema(), expanded=False)
    with t5:
        st.subheader("Was the pre-event forecast any good?")
        bt = attendance_forecast.backtest()
        T.table(pd.DataFrame([{"Forecast made on": b["as_of"], "Low": round(b["low"]), "Forecast": round(b["forecast"]), "High": round(b["high"]), "Actual (registered)": b["actual_registered_attendees"],
                                    "Error %": round(b["error_vs_registered"] * 100, 1), "Actual inside range": b["actual_inside_range"]} for b in bt]), hide_index=True, width="stretch")
        T.caption("Each row uses only records known on that date, plus the external 72% show-rate prior. The mid-March miss came before registrations accelerated.")
        st.subheader("Reset")
        ok = st.checkbox("I understand this deletes edits, tasks, chat and overlays in the planning database. Source data is not touched.")
        if st.button("Reset planning database to first-run state", disabled=not ok):
            def go():
                seed.reset_plan()
                db.set_setting("active_dataset", "original")
            _guard(go, "Planning database reset.")


def _change():
    T.note("The original workbook is never modified. Each option below is an overlay or a separate dataset. Dashboard and AI recalculate at once, and every change can be undone.")
    ds = store.list_datasets()
    cur = db.active_dataset()
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Load a changed workbook")
        T.caption("Same sheets and columns as Attendee Dataset.xlsx. It is validated, de-duplicated and stored beside the original.")
        st.download_button("Download the base workbook", config.base_workbook().read_bytes(), config.base_workbook().name)
        f = st.file_uploader("Workbook (.xlsx)", type="xlsx", key="wb")
        label = st.text_input("Label", "Changed workbook")
        if f and st.button("Validate and load", type="primary"):
            with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
                tmp.write(f.getvalue())
            try:
                with st.spinner("Validating"):
                    new, rep = store.import_dataset(tmp.name, label)
                store.activate_dataset(new)
                common.flash(f"Loaded and activated '{label}'. {len(rep['issues'])} issue(s), {len(rep['conflicts'])} conflicting ID(s). See Validation.")
                st.rerun()
            except (loader.WorkbookError, store.ValidationError) as exc:
                st.error(f"Not loaded. {exc}")
            finally:
                Path(tmp.name).unlink(missing_ok=True)
        st.subheader("Active dataset")
        ids = [d["dataset_id"] for d in ds]
        pick = st.selectbox("Dataset", ids, index=ids.index(cur) if cur in ids else 0, format_func=lambda i: next(d["label"] for d in ds if d["dataset_id"] == i))
        if pick != cur and st.button("Switch to this dataset"):
            _guard(lambda: store.activate_dataset(pick), "Dataset switched.")
    with c2:
        st.subheader("Adjust a 2025 campaign day")
        with db.snapshot() as con:
            camps = db.rows(con, "SELECT campaign_id, campaign_name FROM campaigns")
        with st.form("adj", clear_on_submit=True):
            cid = st.selectbox("Campaign", [c["campaign_id"] for c in camps], format_func=lambda i: next(c["campaign_name"] for c in camps if c["campaign_id"] == i))
            day = st.date_input("Date", dt.date(2025, 4, 1), min_value=dt.date(2025, 1, 15), max_value=dt.date(2025, 4, 20))
            a, b = st.columns(2)
            sp = a.number_input("Spend change (₹)", -1_000_000, 1_000_000, 0, 500)
            cl = b.number_input("Clicks change", -1_000_000, 1_000_000, 0)
            rc = a.number_input("Reach change", -10_000_000, 10_000_000, 0)
            im = b.number_input("Impressions change", -10_000_000, 10_000_000, 0)
            why = st.text_input("Reason")
            if st.form_submit_button("Add adjustment", type="primary"):
                _guard(lambda: store.add_adjustment(cid, day, why, marketing_spend_inr=sp, clicks=cl, reported_reach=rc, impressions=im), "Adjustment added. All 2025 analytics now include it.")
        st.subheader("Add a target or budget version")
        with st.form("tgt", clear_on_submit=True):
            eff = st.date_input("Effective from", dt.date(2025, 4, 1), min_value=dt.date(2025, 1, 15), max_value=dt.date(2025, 4, 20))
            a, b = st.columns(2)
            pg = a.number_input("People goal", 1, 100_000, 3600)
            rg = b.number_input("Registration goal", 1, 100_000, 3200)
            ag = a.number_input("Attendee goal", 1, 100_000, 2200)
            bg = b.number_input("Budget (₹)", 1, 10_000_000, 300000, 5000)
            lb = st.text_input("Label", "User revision")
            if st.form_submit_button("Add version"):
                _guard(lambda: store.add_target_override(eff, pg, rg, ag, bg, lb), "Target version added.")
    adj = store.fetch("SELECT * FROM hist_adjustments WHERE active=1")
    ovr = store.fetch("SELECT * FROM target_overrides WHERE active=1")
    if adj:
        st.subheader("Active adjustments")
        T.table(pd.DataFrame(adj).drop(columns=["active"]), hide_index=True, width="stretch")
        c1, c2 = st.columns([1, 3])
        i = c1.selectbox("Adjustment", [a["adj_id"] for a in adj])
        if c2.button("Remove adjustment"):
            _guard(lambda: store.remove_adjustment(i), "Adjustment removed.")
    if ovr:
        st.subheader("Active user target versions")
        T.table(pd.DataFrame(ovr).drop(columns=["active"]), hide_index=True, width="stretch")
        c1, c2 = st.columns([1, 3])
        i = c1.selectbox("Version", [o["override_id"] for o in ovr])
        if c2.button("Remove version"):
            _guard(lambda: store.remove_target_override(i), "Version removed.")


def _validation():
    r = loader.load_report(db.active_dataset())
    T.cards([("Sheets loaded", len(r["sheets"]), "Event to Check-ins"), ("Exact duplicate rows removed", sum(s["exact_duplicate_rows"] for s in r["sheets"].values()), "Import retries"),
             ("Conflicting IDs", len(r["conflicts"]), "Same ID, different content"), ("Orphan keys", sum(x["orphans"] for x in r["relationships"]), f"{len(r['relationships'])} relationships checked"),
             ("Shared display names", r["shared_display_names"], "Kept apart by person_id")])
    T.table(pd.DataFrame([{"Table": k, "Raw rows": s["raw_rows"], "Exact duplicates": s["exact_duplicate_rows"], "Conflicting ID rows": s["conflicting_id_rows"], "Clean rows": s["clean_rows"],
                                "Primary key": s["primary_key"], "Missing values": "; ".join(f"{c}: {n}" for c, n in s["nulls"].items()) or "none"} for k, s in r["sheets"].items()]), hide_index=True, width="stretch")
    if r["issues"]:
        T.note("Issues: " + "; ".join(r["issues"]), warn=True)
    if r["conflicts"]:
        st.subheader("Conflicting records (first kept, all listed for review)")
        T.table(pd.DataFrame(r["conflicts"]), hide_index=True, width="stretch")
    with st.expander("Relationship checks"):
        T.table(pd.DataFrame(r["relationships"]), hide_index=True, width="stretch")
    T.caption(f"Source file SHA-256: {r['file_sha256']}")
