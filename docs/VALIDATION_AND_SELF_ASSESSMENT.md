# Self-assessment against the official rubric

Written as a critical outside evaluator would. This is our own view, **not** an official RISA Labs result.

## Scores

| Category | Weight | Our score | One-line reason |
|---|---|---|---|
| Ambition and quantitative reasoning | 20 | 16 | Transparent, tested model; but the key parameter is an assumption |
| Creative ideas, prioritisation, trade-offs | 20 | 16 | Clear bets and a real reject; ideas are sharp versions of known plays |
| Experimentation and adaptability | 15 | 12 | Lines for every idea and a backtest; small cluster tests |
| Dashboard and management | 20 | 17 | Complete and tested; local and single-user |
| Embedded AI chatbot | 20 | 16 | Grounded, safe, confirmed actions; small model varies |
| Ownership and communication | 5 | 4 | Open about limits; long documentation |
| **Total** | **100** | **81** | |

## 1. Ambition and quantitative reasoning: 16/20

**Met.** City, audiences, full funnel, costs, capacity, base, stretch, conservative and sensitivity; independent re-implementation; regular-mode student count instead of the headline.
**Weak.** Elasticity of 0.85 drives the result and cannot be estimated from the data. The League extrapolates 9.2x. Unique reach is a rough estimate. Budget cap and venue are ours, not given. An evaluator may say 2.2x on 2.5x budget is not bold; our answer is inflation, diminishing returns and safe capacity.
**Would improve it.** A real spend-response test; a named venue.

## 2. Creative ideas, prioritisation, trade-offs: 16/20

**Met.** Five ideas, one rejected at ₹0 with its cost shown, one piloted, score plus cost gate, overlap removed, team limit, a worked example of what rejecting costs or saves.
**Weak.** League, squad passes and ambassadors exist elsewhere; the new parts are check-in scoring, pay per check-in, and waitlist release into expected no-shows. Confidence weights are judgement. The League holds 38% of the budget.
**Would improve it.** Ten interviews with Delhi society heads.

## 3. Experimentation and adaptability: 12/15

**Met.** Hypothesis, unit, sample, guardrails, scale/change/stop and next move for all five; read-outs with intervals; no verdict under the minimum sample; Show-Up tested early at prelims.
**Weak.** League test has 18 clusters a side, so it can only be directional. The stop guard was added after seeing 2025, so its success is in-sample. Pace uses one 2025 curve for every channel.
**Would improve it.** A second historical event for an out-of-sample test.

## 4. Dashboard and management: 17/20

**Met.** Point-in-time funnel, verdicts, bottlenecks, change analysis, planner, campaigns, updates, experiments, tasks, audit log, overlays, changed workbooks; everything persists and recalculates; browser run of 16 steps.
**Weak.** Not hosted. No login or concurrent editing. Historical registrations can only be changed by loading a workbook. Wide tables scroll sideways. No mobile test.
**Would improve it.** Hosted Postgres with users.

## 5. Embedded AI chatbot: 16/20

**Met.** Live tool use, follow-ups, changed data, unseen SQL questions, refuses unsafe requests, says when data is missing, drafts with confirmation, figure tracing, honest fallback. Every run and reply is logged.
**Weak.** A small model: tool choice and wording vary (automatic pass rates 38/39, 39/40, 37/40, then 40/40 on the final code, with real faults found only by reading; one 73 s answer in the browser run). Grounding checks numbers, not meaning. Free-tier limits can push a question to fallback. Not fine-tuned; an evaluator who reads "trained" literally may object.
**Would improve it.** A larger model for diagnosis, human-graded test set.

## 6. Ownership and communication: 4/5

**Met.** Decisions, tools, reuse, tests, failures and limits are written down.
**Weak.** The code was written with an AI coding agent, so the test of ownership is whether the candidate can explain and change it. The documentation is long.

## Highest-value faults found and fixed during testing

Zero-benchmark crash, double-spent contingency, Show-Up budget above the cost gate, workspace confusion in the AI, missing experiment in advice, clipped labels.
