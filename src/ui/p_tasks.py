"""Page 5 - Execution board."""
from __future__ import annotations

import datetime as dt
from html import escape

import streamlit as st

from src.database import db
from src.management import store
from src.ui import common, theme as T


def _campaign_options():
    with db.snapshot() as con:
        hist = [r["campaign_name"] for r in db.rows(con, "SELECT campaign_name FROM campaigns")]
    return [""] + [c["name"] for c in store.list_plan_campaigns()] + hist


@st.dialog("Edit task")
def _edit(task):
    opts = _campaign_options()
    title = st.text_input("Title", task["title"])
    desc = st.text_area("Description", task["description"] or "")
    a, b = st.columns(2)
    owner = a.selectbox("Owner", store.OWNERS, index=store.OWNERS.index(task["owner"]) if task["owner"] in store.OWNERS else 0)
    pri = b.selectbox("Priority", store.PRIORITIES, index=store.PRIORITIES.index(task["priority"]))
    stat = a.selectbox("Status", store.TASK_STATUSES, index=store.TASK_STATUSES.index(task["status"]))
    due = b.date_input("Due date", dt.date.fromisoformat(task["due_date"]))
    camp = st.selectbox("Campaign", opts, index=opts.index(task["campaign"]) if task["campaign"] in opts else 0)
    if task["evidence"]:
        st.caption(f"Evidence: {task['evidence']}")
    st.caption(f"Created {task['created_at']} · source: {task['source']}")
    x, y = st.columns(2)
    if x.button("Save", type="primary", width="stretch"):
        try:
            store.update_task(task["task_id"], title=title, description=desc, owner=owner, priority=pri, status=stat, due_date=due, campaign=camp)
            common.flash("Task saved.")
            st.rerun()
        except store.ValidationError as exc:
            st.error(str(exc))
    if y.button("Delete", width="stretch"):
        store.delete_task(task["task_id"])
        common.flash("Task deleted.")
        st.rerun()


@st.dialog("New task")
def _new():
    title = st.text_input("Title")
    desc = st.text_area("Description")
    a, b = st.columns(2)
    owner = a.selectbox("Owner", store.OWNERS)
    pri = b.selectbox("Priority", store.PRIORITIES, index=1)
    due = a.date_input("Due date", dt.date.fromisoformat(db.today()) + dt.timedelta(days=7))
    camp = b.selectbox("Campaign", _campaign_options())
    if st.button("Create task", type="primary", width="stretch"):
        try:
            store.create_task(title, owner, pri, due, desc, camp)
            common.flash("Task created.")
            st.rerun()
        except store.ValidationError as exc:
            st.error(str(exc))


def tasks():
    st.title("Tasks")
    common.show_flash()
    every = store.list_tasks()
    overdue = sum(t["overdue"] for t in every)
    T.cards([("Open", sum(t["status"] != "Done" for t in every), f"{len(every)} in total"), ("Overdue", overdue, f"Due before {db.today()}"),
             ("High priority open", sum(t["priority"] == "High" and t["status"] != "Done" for t in every), ""), ("From the AI analyst", sum(t["source"] == "ai copilot" for t in every), "User confirmed")])
    c0, c1, c2, c3, c4, c5 = st.columns([1, 1.2, 1.3, 1.1, 1.1, 1])
    if c0.button("New task", type="primary", width="stretch"):
        _new()
    owner = c1.selectbox("Owner", ["All owners"] + sorted({t["owner"] for t in every}), label_visibility="collapsed")
    camp = c2.selectbox("Campaign", ["All campaigns"] + sorted({t["campaign"] for t in every if t["campaign"]}), label_visibility="collapsed")
    pri = c3.selectbox("Priority", ["All priorities"] + store.PRIORITIES, label_visibility="collapsed")
    src = c4.selectbox("Source", ["All sources", "manual", "ai copilot", "seed plan"], label_visibility="collapsed")
    od = c5.checkbox("Overdue only")
    rows = [t for t in every if (owner == "All owners" or t["owner"] == owner) and (camp == "All campaigns" or t["campaign"] == camp)
            and (pri == "All priorities" or t["priority"] == pri) and (src == "All sources" or t["source"] == src) and (not od or t["overdue"])]
    cols = st.columns(4)
    for col, status in zip(cols, store.TASK_STATUSES):
        mine = [t for t in rows if t["status"] == status]
        with col:
            st.subheader(f"{status} ({len(mine)})")
            for t in mine:
                late = T.tag("Overdue", "STOP") if t["overdue"] else ""
                prio = T.tag(t["priority"], "CHANGE" if t["priority"] == "High" else "N/A")
                ai = T.tag("AI analyst", "SCALE") if t["source"] == "ai copilot" else ""
                st.markdown(f'<div class="cp-task"><b>{escape(t["title"])}</b><div class="m">{prio}{late}{ai}</div>'
                            f'<div class="m">{escape(t["owner"])} · due {t["due_date"]}{" · " + escape(t["campaign"]) if t["campaign"] else ""}</div></div>', unsafe_allow_html=True)
                a, b = st.columns([1, 1.6])
                if a.button("Edit", key=f"e{t['task_id']}", width="stretch"):
                    _edit(t)
                new = b.selectbox("Move", store.TASK_STATUSES, index=store.TASK_STATUSES.index(status), key=f"m{t['task_id']}_{status}", label_visibility="collapsed")
                if new != status:
                    store.update_task(t["task_id"], status=new)
                    st.rerun()
            if not mine:
                T.caption("Nothing here.")
