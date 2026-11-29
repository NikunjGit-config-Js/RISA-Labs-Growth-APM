"""Small helpers shared by the pages."""
from __future__ import annotations

import datetime as dt

import streamlit as st

from src import config
from src.database import db


def as_of() -> str:
    v = st.session_state.get("as_of_date")
    if isinstance(v, (list, tuple)):
        v = v[0] if v else None
    return v.isoformat() if isinstance(v, dt.date) else config.HISTORY_END


def is_plan() -> bool:
    return st.session_state.get("workspace") == "Delhi 2027 plan"


def overlays() -> tuple[int, int]:
    with db.app() as con:
        a = con.execute("SELECT COUNT(*) FROM hist_adjustments WHERE active=1").fetchone()[0]
        t = con.execute("SELECT COUNT(*) FROM target_overrides WHERE active=1").fetchone()[0]
    return a, t


def flash(msg: str) -> None:
    st.session_state["_flash"] = msg


def show_flash() -> None:
    if m := st.session_state.pop("_flash", None):
        st.success(m, icon=":material/check_circle:")
