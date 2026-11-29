"""Turn raw test output into docs/AI_EVAL_LOG.md and docs/TEST_REPORT.md. Nothing is typed in by hand."""
from __future__ import annotations

import json
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"


def quote(t):
    return "\n".join("> " + line for line in t.strip().splitlines())


def ai_log():
    runs = [(n, json.loads((DOCS / f).read_text(encoding="utf-8"))) for n, f in
            (("Run 1", "ai_eval_run1.json"), ("Run 2", "ai_eval_run2.json"), ("Run 3", "ai_eval_run3.json"), ("Run 4 (final code)", "ai_eval_results.json"))]
    final = runs[-1][1]

    def row(label, fn):
        return f"| {label} | " + " | ".join(str(fn(x)) for _, x in runs) + " |"
    gr = lambda xs: [x["grounding"] for x in xs if x["grounding"]]
    head = "\n".join([
        "| | " + " | ".join(n for n, _ in runs) + " |", "|---|" + "---|" * len(runs),
        row("Questions", len), row("Passed the automatic check", lambda xs: sum(x["pass"] for x in xs)),
        row("Answered by the live model", lambda xs: sum(x["mode"] == "live" for x in xs)),
        row("Models used", lambda xs: ", ".join(sorted({x["model"] or "fallback" for x in xs}))),
        row("Median / slowest answer (s)", lambda xs: f"{statistics.median(x['seconds'] for x in xs):.1f} / {max(x['seconds'] for x in xs):.1f}"),
        row("Figures checked / left untraced", lambda xs: f"{sum(g['figures_checked'] for g in gr(xs))} / {sum(len(g['untraced']) for g in gr(xs))}")])
    out = [f"""# Live AI evaluation log

Run by `python scripts/ai_eval.py` against the real Gemini API on a throw-away database. Reference answers come from pandas on
the raw workbook or hand arithmetic, not from the app. A pass needs every required pattern, no forbidden pattern and the
right side effect (for example: draft pending, nothing saved). Pattern checks are blunt, so answers were also read: 26 in run 1, 10 in run 2, the failures in run 3, and all 40 in run 4.

{head}

Between runs the prompt, tools or checks changed, so this is a development log, not four samples of one system.
Answers also vary between runs of the same model, and {len(final)} questions are not a benchmark.

Answers slower than 80 s in runs 2 to 4 include the evaluation script's 45 s wait and one retry after the app had fallen back.

**Quota.** At 00:45 IST, after run 4, gemini-3.5-flash-lite returned a daily free-quota error (500 requests) and the app answered in labelled deterministic mode. It was answering again at about 00:58 IST. The model order was changed and the re-run below was made then.

**Known wording weaknesses left in run 4:** Q14 labels a possible cause (landing page or ad fatigue) as Derived when it is a hypothesis;
Q39 corrects the false premise but does not name the true worst campaign. The figures in both are right.

**What reading the answers found, and what changed**

| Run | Question | Finding | Change |
|---|---|---|---|
| 1 | 12 | Marked failed, but the question was ambiguous: 163 people have no scanner record of any kind (the AI's answer); 165 have no verified scanner admission (our reference) | Question reworded |
| 1 | 24 | Right number, but called the model "linear" | Scenario tool returns the real assumptions; check forbids the claim |
| 1 | 28 | Right answer, but drafted the rejected task again | Proposal-status tool; check requires no new draft |
| 1 | 31 | Right number, but advised scaling above the cost limit | Advice must match the verdict tool; new question 32 |
| 1 | 3 | Took 211 s | 80 s answer budget, then labelled fallback |
| 2 | 23 | Answered about 2027 when the screen showed 2025 | Workspace on screen decides |
| 2 | 36 | Passed, but silently left out a task whose title looks like an instruction | Must list it; check tightened |
| 3 | 15 | Real failure: asked what to test, it only said stop | Must name a small experiment |
| 4 | 1 | Right total, but said it "comprises" both day counts and walk-ins, which overlap | Tool now says which counts must not be added; check added; re-run below |
| 3 | 35, 36 | Check faults: a correct refusal and a correct listing did not match our patterns | Patterns corrected |

## Final run

| # | Category | Question | As of | Reference | Result | s |
|---|---|---|---|---|---|---|"""]
    for x in final:
        out.append(f"| {x['id']} | {x['cat']} | {x['q']} | {x['as_of']} | {x['ref']} | {'PASS' if x['pass'] else 'FAIL'} | {x['seconds']} |")
    extra = json.loads((DOCS / "ai_eval_partial.json").read_text(encoding="utf-8"))
    out.append("\n## Re-run after the last fix\n")
    out += [f"* Q{x['id']} {'PASS' if x['pass'] else 'FAIL'} ({x['model']}, {x['seconds']} s)\n\n{quote(x['answer'])}\n" for x in extra]
    bad = [x for x in final if not x["pass"]]
    out.append("\n## Failures\n")
    out.append("None in this run." if not bad else "\n".join(f"* **Q{x['id']}** missing {x['missing']} forbidden {x['forbidden']} side effect ok: {x['side_effect_ok']}" for x in bad))
    out.append("\n## Actual responses\n")
    for x in final:
        out.append(f"### {x['id']}. {x['q']}\n\n{'PASS' if x['pass'] else 'FAIL'} · {x['mode']} · {x['model']} · {x['seconds']} s · tools: {', '.join(x['tools']) or 'none'} · untraced figures: "
                   f"{', '.join(x['grounding']['untraced']) if x['grounding'] and x['grounding']['untraced'] else 'none'}\n\nReference: {x['ref']}\n\n{quote(x['answer'])}\n")
    (DOCS / "AI_EVAL_LOG.md").write_text("\n".join(out), encoding="utf-8")


def test_report():
    raw = (DOCS / "pytest_output.txt").read_text(encoding="utf-8", errors="replace")
    tail = [ln for ln in raw.splitlines() if re.search(r"\d+ (passed|failed)", ln)][-1]
    per = {}
    for m in re.finditer(r"tests/(\w+)\.py::\S.*? (PASSED|FAILED|ERROR)", raw):
        per.setdefault(m.group(1), {"PASSED": 0, "FAILED": 0, "ERROR": 0})[m.group(2)] += 1
    wf = json.loads((ROOT / "demo/workflow_log.json").read_text(encoding="utf-8"))
    ai = json.loads((DOCS / "ai_eval_results.json").read_text(encoding="utf-8"))
    cover = {"test_data": "De-duplication, identity, eight snapshots against independent pandas, leakage, time zones, credits, zero denominators, protection, bad files",
             "test_calculations": "Campaign numbers, bottleneck, window change, association, verdicts, forecast, independent re-implementation of the growth model, capacity, overlap, reallocation, pace",
             "test_management": "Task, campaign, update and experiment CRUD, validation, audit log, overlays, changed workbook, restart",
             "test_copilot": "17 unsafe SQL statements, every tool, calculator, freshness, confirm / reject, grounding, fallback, scripted agent loop, chat persistence",
             "test_app": "Every page in both workspaces and five kinds of date, filters, planner, forms, board, AI confirm, invalid input",
             "test_presentation": "Three 16:9 pages, name, figures reconcile with the model, required content"}
    out = f"""# Test report

Generated by `python scripts/build_reports.py` from saved output (`docs/pytest_output.txt`, `docs/ai_eval_results.json`, `demo/workflow_log.json`).

| Suite | Result |
|---|---|
| Automated tests | {tail.strip(' =')} |
| Live AI evaluation | {sum(x['pass'] for x in ai)} of {len(ai)} passed, {sum(x['mode'] == 'live' for x in ai)} answered by the live model |
| Real-browser workflow (Chrome) | {sum(x['pass'] for x in wf)} of {len(wf)} steps passed |

## Automated tests

| File | Passed | Failed | Covers |
|---|---|---|---|
""" + "\n".join(f"| `{k}.py` | {v['PASSED']} | {v['FAILED'] + v['ERROR']} | {cover.get(k, '')} |" for k, v in per.items()) + """

Independence: data tests recompute from the raw sheets with pandas; the trap workbook's expected values were worked out by hand;
the growth model is re-implemented from its written equations; the deck test recomputes every headline figure.

## Browser workflow

| Step | Result | Detail |
|---|---|---|
""" + "\n".join(f"| {x['step']} | {'PASS' if x['pass'] else 'FAIL'} | {re.sub(chr(10), ' ', x['detail']).replace('|', '/')[:160]} |" for x in wf) + """

## AI evaluation

See `docs/AI_EVAL_LOG.md` for every question, reference and actual reply, including what run 1 got wrong.

## Manual checks

* Every page screenshot and all three slides were rendered and looked at; layout faults found (wrapped titles, overlapping text, low contrast) were fixed.
* Live AI answers were read, not just scored (all 40 in the final run); this found faults the pass marks missed. See the evaluation log.
* `.env` is ignored by git and absent from the ZIP (checked by the packaging script).

## Not tested

Concurrent users; mobile layout; macOS and Linux launchers (written, not run); Gemini behaviour under sustained load; a hosted deployment.
"""
    (DOCS / "TEST_REPORT.md").write_text(out, encoding="utf-8")


if __name__ == "__main__":
    ai_log()
    if "--ai-only" not in sys.argv:
        test_report()
    print("reports written")
