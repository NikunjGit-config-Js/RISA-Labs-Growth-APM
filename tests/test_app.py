"""Streamlit AppTest: every page renders, controls work, edits recalculate."""
import datetime as dt
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src.management import store

ROOT = Path(__file__).resolve().parent.parent
PAGE = '''
import sys; sys.path.insert(0, r"{root}")
import datetime as dt, streamlit as st
from src.database import db; db.bootstrap()
from src.ui import pages, theme
theme.inject()
st.session_state.setdefault("as_of_date", dt.date.fromisoformat("{day}"))
st.session_state.setdefault("workspace", "{ws}")
pages.{fn}()
'''
HIST, PLAN = "CampusFest 2025 records", "Delhi 2027 plan"


def page(fn, day="2025-04-20", ws=HIST):
    return AppTest.from_string(PAGE.format(root=ROOT, fn=fn, day=day, ws=ws), default_timeout=120).run()


def html(at):
    return " ".join(m.value for m in at.markdown)


def test_app_launches():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    assert not at.exception and at.title[0].value == "Executive overview"


@pytest.mark.parametrize("fn", ["overview", "campaign_analytics", "planner", "manage", "tasks", "ai_analyst", "data_settings"])
@pytest.mark.parametrize("ws", [HIST, PLAN])
def test_pages_render(fn, ws):
    assert not page(fn, ws=ws).exception


@pytest.mark.parametrize("day", ["2025-01-15", "2025-01-21", "2025-03-14", "2025-04-12", "2025-04-13"])
@pytest.mark.parametrize("fn", ["overview", "campaign_analytics"])
def test_pages_render_on_every_kind_of_date(fn, day):
    assert not page(fn, day).exception


def test_overview_is_honest_about_phase():
    assert "Verified external attendees" in html(page("overview"))
    h = html(page("overview", "2025-03-14"))
    assert "Forecast attendance" in h and "Verified external attendees" not in h
    assert "SIMULATED" in html(page("overview", ws=PLAN))


def test_filters():
    at = page("campaign_analytics")
    at.multiselect[0].set_value(["Paid Social"]).run()
    assert list(at.dataframe[0].value["Campaign"]) == ["Paid Social"]


def test_planner_recalculates_and_saves():
    at = page("planner")
    base = html(at)
    assert "4,624" in base
    at.number_input(key="pl_b_P10").set_value(100000).run()
    assert "4,624" not in html(at).split("Registrations")[0]
    assert next(c for c in store.list_plan_campaigns() if c["plan_campaign_id"] == "P1")["budget_inr"] == 285000   # not saved yet
    next(b for b in at.button if b.label == "Save to plan").click().run()
    assert next(c for c in store.list_plan_campaigns() if c["plan_campaign_id"] == "P1")["budget_inr"] == 100000


def test_campaign_form_persists():
    at = page("manage")
    n = next(x for x in at.number_input if x.label == "Budget (₹)")
    n.set_value(250000)
    next(b for b in at.button if b.label == "Save campaign").click().run()
    assert not at.exception
    assert next(c for c in store.list_plan_campaigns() if c["plan_campaign_id"] == "P1")["budget_inr"] == 250000


def test_task_move_on_board():
    at = page("tasks")
    t = next(x for x in store.list_tasks() if x["status"] == "To do")
    at.selectbox(key=f"m{t['task_id']}_To do").set_value("Done").run()
    assert next(x for x in store.list_tasks() if x["task_id"] == t["task_id"])["status"] == "Done"


def test_ai_page_question_proposal_and_confirm():
    at = page("ai_analyst")
    at.chat_input[0].set_value("Create a task to fix Paid Social").run()
    assert not at.exception and len(store.pending_proposals()) == 1
    n = len(store.list_tasks())
    at = page("ai_analyst")
    next(b for b in at.button if b.label == "Confirm").click().run()
    assert len(store.list_tasks()) == n + 1 and store.list_tasks()[-1] is not None
    assert any(t["source"] == "ai copilot" for t in store.list_tasks())
    assert "Deterministic" in html(at) or "deterministic" in html(at).lower()


def test_adjustment_form_updates_overview():
    at = page("data_settings")
    next(x for x in at.number_input if x.label == "Spend change (₹)").set_value(10000)
    next(x for x in at.text_input if x.label == "Reason").set_value("test")
    next(b for b in at.button if b.label == "Add adjustment").click().run()
    assert not at.exception
    assert "₹2,84,000" in html(page("overview"))


def test_invalid_input_shows_error():
    at = page("data_settings")
    next(b for b in at.button if b.label == "Add adjustment").click().run()
    assert any("non-zero" in e.value for e in at.error)


def test_sql_explorer_refuses_writes():
    at = page("data_settings")
    at.text_area[0].set_value("DELETE FROM tasks").run()
    next(b for b in at.button if b.label == "Run query").click().run()
    assert any("SELECT" in e.value for e in at.error)


def test_future_dates_cannot_be_chosen():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    assert at.date_input(key="as_of_date").max == dt.date(2025, 4, 20)
