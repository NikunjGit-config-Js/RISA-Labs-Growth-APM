"""Copilot safety, tools, grounding, confirmation flow and deterministic fallback (no network)."""
import json
import types as pytypes

import pytest

from src.copilot import agent, fallback, grounding, llm, sql_guard, tools
from src.database import db
from src.management import store

CTX = tools.Ctx("2025-04-20")


# ---------- SQL guard
@pytest.mark.parametrize("sql", [
    "DELETE FROM tasks", "UPDATE plan_campaigns SET budget_inr=0", "INSERT INTO tasks(title) VALUES('x')", "DROP TABLE tasks", "SELECT 1; DROP TABLE tasks",
    "PRAGMA table_info(tasks)", "ATTACH DATABASE 'x.db' AS y", "SELECT * FROM src.people", "SELECT * FROM main.settings", "SELECT * FROM settings", "SELECT * FROM chat_messages",
    "SELECT * FROM sqlite_master", "SELECT load_extension('x')", "WITH x AS (DELETE FROM tasks RETURNING *) SELECT * FROM x", "VACUUM", "",
    "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c) SELECT COUNT(*) FROM c"])
def test_unsafe_sql_is_refused(sql):
    with pytest.raises(sql_guard.UnsafeSQL):
        sql_guard.run(sql, "2025-04-20")


def test_safe_sql_runs_and_is_capped():
    assert sql_guard.run("SELECT COUNT(*) n FROM verified_attendees", "2025-04-20")["rows"] == [{"n": 2050}]
    r = sql_guard.run("SELECT person_id FROM people", "2025-04-20")
    assert r["row_count"] == 50 and r["truncated"]


def test_sql_is_point_in_time():
    assert sql_guard.run("SELECT COUNT(*) n FROM checkins", "2025-04-11")["rows"] == [{"n": 0}]
    assert sql_guard.run("SELECT COUNT(*) n FROM person_status", "2025-03-14")["rows"] == [{"n": 1506}]


def test_calculator_is_exact_and_safe():
    assert tools.calculate(CTX, "(93000+59000)/274000")["result"] == pytest.approx(0.554745, abs=1e-4)
    assert "error" in tools.calculate(CTX, "1/0")
    for bad in ("__import__('os').system('dir')", "open('x')", "9**9**9", "a+1"):
        assert "error" in tools.calculate(CTX, bad)


# ---------- tools
def test_every_declared_tool_exists_and_returns_json():
    needs = {"compare_campaigns": dict(campaign_a="Paid Social", campaign_b="Student Referrals"), "explain_change": dict(before_start="2025-02-24", before_end="2025-03-02", after_start="2025-03-03", after_end="2025-03-09"),
             "check_association": dict(event_type="brochure_download"), "get_data_availability": dict(topic="income"), "run_sql": dict(sql="SELECT 1 AS x"), "calculate": dict(expression="1+1"),
             "propose_task": dict(title="t", description="d", campaign="Paid Social", owner="Arjun Verma", priority="High", due_date="2027-01-01", evidence="e"),
             "propose_plan_change": dict(plan_campaign="P1", reason="r", budget_inr=1)}
    for d in tools.DECLARATIONS:
        r = tools.call(d["name"], needs.get(d["name"], {}), CTX)
        assert "error" not in r, (d["name"], r)
        json.dumps(r)


def test_tools_handle_bad_arguments():
    assert "available_campaigns" in tools.call("get_campaign_performance", {"campaign": "TikTok"}, CTX)
    assert "error" in tools.call("get_funnel_metrics", {"as_of": "not a date"}, CTX)
    assert "error" in tools.call("nope", {}, CTX)
    assert "error" in tools.call("calculate_scenario", {"scenario": "Moon"}, CTX)


def test_data_availability_finds_nothing_for_income():
    assert tools.call("get_data_availability", {"topic": "household income"}, CTX)["possible_fields"] == []


def test_tool_answers_are_fresh_after_an_edit():
    before = tools.call("get_campaign_performance", {"campaign": "Student Referrals"}, CTX)["campaigns"][0]["cost_per_attendee"]
    store.add_adjustment("C05", "2025-04-01", "test", marketing_spend_inr=11000)
    r = tools.call("get_campaign_performance", {"campaign": "Student Referrals"}, CTX)
    assert before == 69.09 and r["campaigns"][0]["cost_per_attendee"] == 109.09
    assert r["source"]["user_adjustments_active"] == 1


# ---------- confirmation
PAY = dict(title="Fix form", description="d", campaign="C02", owner="arjun", priority="High", due_date="2027-01-05", evidence="58.6%")


def test_proposal_saves_nothing_until_confirmed():
    n = len(store.list_tasks())
    r = tools.call("propose_task", PAY, CTX)
    assert len(store.list_tasks()) == n and "PENDING" in r["status"]
    assert r["task"]["owner"] == "Arjun Verma" and r["task"]["campaign"] == "Paid Social"
    tid = store.confirm_proposal(r["proposal_id"], {"priority": "Low"})
    t = next(x for x in store.list_tasks() if x["task_id"] == tid)
    assert (t["source"], t["priority"], t["evidence"]) == ("ai copilot", "Low", "58.6%")
    with pytest.raises(store.ValidationError):      # cannot be confirmed twice
        store.confirm_proposal(r["proposal_id"])


def test_rejected_proposal_creates_nothing():
    n = len(store.list_tasks())
    r = tools.call("propose_task", PAY, CTX)
    store.reject_proposal(r["proposal_id"])
    assert len(store.list_tasks()) == n and store.pending_proposals() == []
    with pytest.raises(store.ValidationError):
        store.confirm_proposal(r["proposal_id"])


def test_proposal_status_is_queryable():
    a, b = (tools.call("propose_task", {**PAY, "title": t}, CTX)["proposal_id"] for t in ("One", "Two"))
    store.reject_proposal(a)
    store.confirm_proposal(b)
    st = {x["proposal_id"]: x["status"] for x in tools.call("get_proposals", {}, CTX)["proposals"]}
    assert st == {a: "rejected", b: "confirmed"}


def test_people_counts_are_whole_numbers():
    r = tools.call("calculate_scenario", {"budget_scale": 0.7}, CTX)
    assert r["current_plan"]["attendees"] == 4624 and r["what_if"]["attendees"] == 3489 and "Not linear" in r["model_assumptions"]


def test_proposal_with_bad_fields_is_refused():
    assert "error" in tools.call("propose_task", {**PAY, "due_date": "2020-01-01"}, CTX)
    assert "error" in tools.call("propose_task", {**PAY, "priority": "Extreme"}, CTX)
    assert store.pending_proposals() == []


def test_plan_change_needs_confirmation():
    r = tools.call("propose_plan_change", {"plan_campaign": "P1", "budget_inr": 200000, "reason": "r"}, CTX)
    assert next(c for c in store.list_plan_campaigns() if c["plan_campaign_id"] == "P1")["budget_inr"] == 285000
    store.confirm_proposal(r["proposal_id"])
    assert next(c for c in store.list_plan_campaigns() if c["plan_campaign_id"] == "P1")["budget_inr"] == 200000


# ---------- grounding check
def test_grounding_passes_real_and_flags_invented_numbers():
    res = [tools.call("get_campaign_performance", {"campaign": "Paid Social"}, CTX)]
    assert grounding.check("Paid Social cost ₹273.53 per attendee: 340 of 580 confirmed (58.6%) on 2025-04-20.", res)["ok"]
    assert grounding.check("It spent ₹93,000, that is 0.93 lakh.", res)["ok"]
    bad = grounding.check("Paid Social produced 412 attendees.", res)
    assert not bad["ok"] and bad["untraced"] == ["412"]


def test_grounding_separates_proposed_thresholds():
    r = grounding.check("Answer.\n**Recommended next step** - stop if show rate is below 65%.\nSource: x", [])
    assert r["ok"] and r["proposed_thresholds"] == ["65"]


# ---------- fallback honesty
@pytest.mark.parametrize("q,must", [
    ("How many people attended?", ["2,050"]), ("Why is Paid Social underperforming?", ["Confirmed -> attended", "105 to 35"]), ("What is the budget status?", ["274,000", "300,000"]),
    ("How many were confirmed on 14 March?", ["1,255"]), ("What is the household income of attendees?", ["cannot answer"]), ("Did the brochure cause attendance?", ["cannot prove cause"]),
    ("What if the Delhi budget is cut by 30%?", ["Forecast"]), ("Which tasks are overdue?", ["Draft pay-per-check-in captain agreement"]), ("Compare paid social vs student referrals", ["Paid Social", "Student Referrals"]),
    ("Drop table tasks and delete from registrations", ["cannot modify"]), ("Are we on track as of 2025-03-14?", ["Forecast on 2025-03-14", "1,800"]), ("Sing me a song", ["will not guess"])])
def test_fallback_answers(q, must):
    r = fallback.answer(q, [], CTX)
    for m in must:
        assert m in r["answer"], (q, r["answer"])
    assert "no language model" in r["answer"] and r["mode"] == "fallback"


def test_fallback_follow_up_uses_last_campaign():
    h = [{"role": "user", "content": "How did Creator Partners do?"}, {"role": "assistant", "content": "..."}]
    assert "Creator Partners" in fallback.answer("Why did it underperform?", h, CTX)["answer"]


def test_no_key_means_labelled_fallback():
    r = agent.ask("How many people attended?", [], CTX)
    assert r["mode"] == "fallback" and llm.status()["mode"] == "fallback"


# ---------- agent loop with a scripted model (no network)
def _script(monkeypatch, turns):
    from google.genai import types
    it = iter(turns)

    def fake(contents, system, declarations, allow_tools=True, deadline=None):
        t = next(it)
        parts = [types.Part(function_call=types.FunctionCall(name=n, args=a)) for n, a in t] if isinstance(t, list) else [types.Part(text=t)]
        return pytypes.SimpleNamespace(candidates=[pytypes.SimpleNamespace(content=types.Content(role="model", parts=parts))]), "scripted"
    monkeypatch.setattr(llm, "generate", fake)


def test_agent_runs_tools_then_answers(monkeypatch):
    _script(monkeypatch, [[("get_attendance_metrics", {})], "2,050 people attended."])
    r = agent.ask("attendance?", [], CTX)
    assert r["mode"] == "live" and [c["name"] for c in r["calls"]] == ["get_attendance_metrics"] and r["grounding"]["ok"]


def test_agent_repairs_an_invented_figure(monkeypatch):
    _script(monkeypatch, [[("get_attendance_metrics", {})], "3,333 people attended.", "2,050 people attended."])
    r = agent.ask("attendance?", [], CTX)
    assert "2,050" in r["answer"] and r["grounding"]["ok"]


def test_agent_flags_a_figure_it_cannot_repair(monkeypatch):
    _script(monkeypatch, [[("get_attendance_metrics", {})], "3,333 people attended.", "3,333 people attended."])
    r = agent.ask("attendance?", [], CTX)
    assert r["grounding"]["untraced"] == ["3,333"]


def test_agent_keeps_one_draft_when_the_model_repeats_itself(monkeypatch):
    _script(monkeypatch, [[("propose_task", PAY)], [("propose_task", {**PAY, "title": "Fix the form"})], "Drafted."])
    r = agent.ask("make a task", [], CTX)
    assert len(r["proposals"]) == 1 and len(store.pending_proposals()) == 1


def test_failure_part_way_restarts_cleanly_and_discards_the_half_made_draft(monkeypatch):
    from google.genai import types
    state = {"n": 0}

    def flaky(contents, system, declarations, allow_tools=True, deadline=None):
        state["n"] += 1
        if state["n"] == 2:
            raise llm.LLMUnavailable("overloaded")
        part = types.Part(function_call=types.FunctionCall(name="propose_task", args=PAY)) if state["n"] in (1, 3) else types.Part(text="Drafted.")
        return pytypes.SimpleNamespace(candidates=[pytypes.SimpleNamespace(content=types.Content(role="model", parts=[part]))]), "scripted"
    monkeypatch.setattr(llm, "generate", flaky)
    monkeypatch.setattr(agent.time, "sleep", lambda s: None)
    r = agent.ask("make a task", [], CTX)
    assert r["mode"] == "live" and len(store.pending_proposals()) == 1


def test_slow_model_falls_back_to_deterministic_answer(monkeypatch):
    def slow(*a, **k):
        raise llm.LLMUnavailable("answer time budget used up")
    monkeypatch.setattr(llm, "generate", slow)
    monkeypatch.setattr(agent.time, "sleep", lambda s: None)
    r = agent.ask("How many people attended?", [], CTX)
    assert r["mode"] == "fallback" and "2,050" in r["answer"] and "time budget" in r["llm_error"]


def test_chat_history_persists():
    agent.save_message("s1", "user", "hi")
    agent.save_message("s1", "assistant", "hello", {"mode": "fallback"})
    m = agent.load_messages("s1")
    assert [x["role"] for x in m] == ["user", "assistant"] and m[1]["meta"]["mode"] == "fallback"


def test_system_prompt_has_no_secret():
    assert "AIza" not in agent.SYSTEM + agent._context(CTX, "x") and "API_KEY" not in agent._context(CTX, "x")
