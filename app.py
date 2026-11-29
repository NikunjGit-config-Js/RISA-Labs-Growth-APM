"""CampusPulse AI - Festival Growth Command Center. Run: streamlit run app.py"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))

from src import config  # noqa: E402
from src.copilot import llm  # noqa: E402
from src.database import db  # noqa: E402
from src.management import store  # noqa: E402
from src.ui import pages, theme  # noqa: E402

st.set_page_config(page_title="CampusPulse AI", page_icon=":material/insights:", layout="wide")
db.bootstrap()
theme.inject()

nav = {
    "overview": st.Page(pages.overview, title="Executive overview", icon=":material/dashboard:", default=True),
    "campaigns": st.Page(pages.campaign_analytics, title="Campaign analytics", icon=":material/monitoring:", url_path="campaign-analytics"),
    "planner": st.Page(pages.planner, title="Growth planner", icon=":material/tune:", url_path="growth-planner"),
    "manage": st.Page(pages.manage, title="Campaigns & experiments", icon=":material/science:", url_path="manage"),
    "tasks": st.Page(pages.tasks, title="Tasks", icon=":material/checklist:", url_path="tasks"),
    "ai": st.Page(pages.ai_analyst, title="AI growth analyst", icon=":material/forum:", url_path="ai-analyst"),
    "data": st.Page(pages.data_settings, title="Data & settings", icon=":material/database:", url_path="data"),
}
st.session_state["_pages"] = nav

page = st.navigation(list(nav.values()))
with st.sidebar:
    st.divider()
    st.radio("Workspace", ["CampusFest 2025 records", "Delhi 2027 plan"], key="workspace",
             help="Records are real rows from the assignment workbook. The plan holds forecasts and labelled simulated updates.")
    lo, hi = dt.date.fromisoformat(config.HISTORY_START), dt.date.fromisoformat(config.HISTORY_END)
    if "as_of_date" not in st.session_state:
        st.session_state["as_of_date"] = hi
    st.date_input("2025 snapshot (end of day, IST)", min_value=lo, max_value=hi, key="as_of_date",
                  help="Every 2025 figure, and the AI, only sees records dated on or before this day.")
    if not config.has_original():
        st.warning("Synthetic sample data. Figures will not match the README or slides. Add the supplied workbook to data/original and restart.")
    ds = db.active_dataset()
    label = next((d["label"] for d in store.list_datasets() if d["dataset_id"] == ds), ds)
    s = llm.status()
    st.caption(f"Dataset: {label}")
    st.caption({"live": "AI: " + s["detail"], "cooling": "AI: rate-limited, deterministic mode", "fallback": "AI: deterministic mode (no key)"}[s["mode"]])
page.run()
