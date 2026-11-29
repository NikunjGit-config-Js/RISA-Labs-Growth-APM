"""Page 6 - Embedded AI Growth Analyst."""
from __future__ import annotations

import datetime as dt
import uuid

import pandas as pd
import streamlit as st

from src.copilot import agent, llm, tools
from src.database import db
from src.management import store
from src.ui import common, theme as T

SUGGEST = [
    "Why is Paid Social underperforming, and when did it break?",
    "Are we on track for the attendance goal on this date?",
    "Which two campaigns should we stop, and what does the evidence say?",
    "Does downloading the brochure cause people to attend?",
    "What happens to Delhi 2027 attendance if show rates fall 10%?",
    "Which tasks are overdue, and who owns them?",
]


def _session() -> str:
    """One persistent conversation per database, so history survives refresh and restart."""
    s = db.get_setting("chat_session")
    if not s:
        s = uuid.uuid4().hex[:12]
        db.set_setting("chat_session", s)
    return s


def _md(text: str) -> str:
    return text.replace("$", "\\$").replace("~", "\\~")


def _evidence(meta: dict, idx: int) -> None:
    calls = meta.get("calls") or []
    g = meta.get("grounding")
    bits = [f"as of {meta.get('as_of')}"]
    if meta.get("mode") == "live":
        bits.append(meta.get("model") or "")
    else:
        bits.append("deterministic mode")
    if g:
        bits.append(f"{g['figures_checked']} figures traced to tool results" if g["ok"] else f"not traced: {', '.join(g['untraced'][:6])}")
    st.caption(" · ".join(b for b in bits if b))
    if g and not g["ok"]:
        T.note("Some figures above could not be matched to a tool result. Treat them as unverified.", warn=True)
    if meta.get("llm_error"):
        st.caption(f"Language model unavailable for this answer ({meta['llm_error'][:120]}).")
    if not calls:
        return
    with st.expander(f"Evidence: {len(calls)} data call(s)"):
        for i, c in enumerate(calls):
            st.markdown(f"**{c['name']}** `{c['args']}`")
            res = c["result"]
            if c["name"] == "run_sql" and "rows" in res:
                st.code(res["sql"], language="sql")
                T.table(pd.DataFrame(res["rows"]), hide_index=True, key=f"sql_{idx}_{i}")
            else:
                st.json(res, expanded=False)


def _proposal_cards() -> None:
    pend = store.pending_proposals()
    if not pend:
        return
    st.subheader("Waiting for your decision")
    T.caption("Nothing below is saved until you press Confirm. You can edit before confirming.")
    for p in pend:
        x = p["payload"]
        with st.container(border=True):
            if p["kind"] == "task":
                st.markdown(f"**Proposed task #{p['proposal_id']}**")
                k = p["proposal_id"]
                title = st.text_input("Title", x["title"], key=f"pt{k}")
                desc = st.text_area("Description", x.get("description", ""), key=f"pd{k}", height=80)
                a, b, c, d = st.columns(4)
                owners = store.OWNERS + ([x["owner"]] if x["owner"] not in store.OWNERS else [])
                owner = a.selectbox("Owner", owners, index=owners.index(x["owner"]), key=f"po{k}")
                pri = b.selectbox("Priority", store.PRIORITIES, index=store.PRIORITIES.index(x["priority"]), key=f"pp{k}")
                due = c.date_input("Deadline", dt.date.fromisoformat(x["due_date"]), key=f"pu{k}")
                camp = d.text_input("Campaign", x.get("campaign", ""), key=f"pc{k}")
                st.caption(f"Evidence: {x.get('evidence', '')}")
                edits = dict(title=title, description=desc, owner=owner, priority=pri, due_date=due.isoformat(), campaign=camp)
            else:
                st.markdown(f"**Proposed plan change #{p['proposal_id']}: {x['name']}**")
                st.write("; ".join(f"{k}: {x['current'][k]} → {v}" for k, v in x["changes"].items()))
                st.caption(f"Reason: {x['reason']}")
                edits = {}
            y, n, _ = st.columns([1, 1, 3])
            if y.button("Confirm", type="primary", key=f"ok{p['proposal_id']}", width="stretch"):
                try:
                    rid = store.confirm_proposal(p["proposal_id"], edits)
                    msg = f"Task #{rid} saved. It is on the Tasks page." if p["kind"] == "task" else f"{x['name']} updated. Forecasts recalculated."
                    agent.save_message(_session(), "note", msg)
                    common.flash(msg)
                    st.rerun()
                except store.ValidationError as exc:
                    st.error(str(exc))
            if n.button("Reject", key=f"no{p['proposal_id']}", width="stretch"):
                store.reject_proposal(p["proposal_id"])
                agent.save_message(_session(), "note", f"Proposal #{p['proposal_id']} rejected. Nothing was saved.")
                st.rerun()


def ai_analyst():
    st.title("AI growth analyst")
    common.show_flash()
    s = llm.status()
    d = common.as_of()
    scope = "Delhi 2027 plan" if common.is_plan() else "CampusFest 2025 records"
    T.caption(f"Answers come from live queries on the {scope} workspace, 2025 snapshot {d}. Task and plan drafts need your confirmation.")
    if s["mode"] != "live":
        T.note(s["detail"] + " Figures stay current; wording is templated and question coverage is narrower.", warn=True)
    sess = _session()
    msgs = agent.load_messages(sess)
    c1, c2 = st.columns([5, 1])
    if c2.button("Clear chat", width="stretch", disabled=not msgs):
        agent.clear_messages(sess)
        st.rerun()
    if not msgs:
        st.markdown("Ask about the data, or start with one of these.")
        cols = st.columns(2)
        for i, q in enumerate(SUGGEST):
            if cols[i % 2].button(q, key=f"sg{i}", width="stretch"):
                st.session_state["pending_question"] = q
                st.rerun()
    for i, m in enumerate(msgs):
        if m["role"] == "note":
            st.caption(f":material/check_circle: {m['content']}")
            continue
        with st.chat_message(m["role"], avatar=":material/person:" if m["role"] == "user" else ":material/insights:"):
            st.markdown(_md(m["content"]))
            if m["meta"]:
                _evidence(m["meta"], i)
    q = st.chat_input("Ask about campaigns, budgets, targets, tasks or the 2027 plan") or st.session_state.pop("pending_question", None)
    if q:
        with st.chat_message("user", avatar=":material/person:"):
            st.markdown(_md(q))
        with st.chat_message("assistant", avatar=":material/insights:"):
            with st.spinner("Querying the data"):
                r = agent.ask(q, msgs, tools.Ctx(d), scope)
        agent.save_message(sess, "user", q)
        agent.save_message(sess, "assistant", r["answer"], {"calls": r["calls"], "mode": r["mode"], "model": r["model"], "grounding": r["grounding"],
                                                             "llm_error": r.get("llm_error"), "as_of": d})
        st.rerun()
    _proposal_cards()
