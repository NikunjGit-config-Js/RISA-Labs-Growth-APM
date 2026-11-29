# Requirement traceability

Source: *IIT BHU - RISA Labs Growth APM Assignment.pdf* (4 pages, read in full, pages rendered to check for images; there is none under "Demonstrate one complete workflow").

| # | Requirement | Weight | Implementation | Evidence | Status |
|---|---|---|---|---|---|
| 1 | Choose a Tier 1 city and justify | 20% (ambition) | Delhi NCR | Slide 1; README 4; sources R1-R4 | Done |
| 2 | Choose one challenge | | A only | All files | Done |
| 3 | Audiences, size, why prioritised | 20% | Five segments, one left unsized on purpose | Slide 1 table | Done |
| 4 | Funnel reach → registrations → attendance | 20% | Growth model | Slide 1; `GROWTH_MODEL.md`; `test_calculations.py` | Done, tested |
| 5 | Conversions, acquisition costs, capacity | 20% | Model and capacity module | Slide 1; README 11-12 | Done, tested |
| 6 | Realistic base and ambitious stretch | 20% | 4,600 and 6,000, under model and ceiling | `test_targets_are_not_above_the_model` | Done, tested |
| 7 | Five distinct ranked strategies | 20% (ideas) | P1-P5 | Slide 2 | Done |
| 8 | Concept, incremental contribution, budget, resources, timeline, test, KPIs | 20% | Each idea row | Slide 2 | Done |
| 9 | Prioritisation framework, constraints, dependencies, risk, overlap | 20% | Outcome RICE + cost gate; 8% overlap; team limit | Slide 2; planner > Priorities | Done, tested |
| 10 | Explicit double down / reject | 20% | Two double down, one always on, one pilot, one reject at ₹0 | Slide 2; `test_rejected_idea_contributes_nothing` | Done, tested |
| 11 | Critical variables and biggest risks | 15% (experiments) | Per idea | Slide 3 | Done |
| 12 | Early signals; scale / change / stop; actions | 15% | Per idea, also in the product | Slide 3; Experiments page | Done |
| 13 | Show how dashboard and AI help decide | 15% | See-Ask-Decide-Act-Learn, two checks on 2025 data | Slide 3 | Done |
| 14 | Exactly 3 slides, name on slide 1, PDF | required | PowerPoint export | `test_presentation.py` | Done, tested |
| 15 | Measure: funnel, campaign KPIs, targets vs actuals, conversion, budgets, projections | 20% (dashboard) | Overview, Campaign analytics, forecast, pace | Screenshots 01-03, 14, 17 | Done, tested |
| 16 | Diagnose: well / under-performing, bottlenecks, drivers of change | 20% | Verdicts, bottleneck, window change, association | Screenshot 03 | Done, tested |
| 17 | Support decisions: prioritise, allocate, scale/change/stop | 20% | Planner, reallocation, marginal cost, verdicts | Screenshots 12-13 | Done, tested |
| 18 | Manage campaigns, tasks, owners, deadlines; changes update analytics | 20% | CRUD + audit log; budgets feed the forecast | `test_management.py`; screenshots 07, 16 | Done, tested |
| 19 | Saved changes persist | 20% | SQLite | `test_changes_survive_a_new_process`; workflow steps 13-14 | Done, tested |
| 20 | AI answers from current data, goals, budgets, tasks | 20% (AI) | 26 tools, no cache | `AI_EVAL_LOG.md` | Done, tested live |
| 21 | AI compares, finds bottlenecks, separates evidence from assumption | 20% | Labels Observed / Derived / Assumption / Forecast / Hypothesis | `AI_EVAL_LOG.md` | Done, tested live |
| 22 | AI recommends with reasoning | 20% | Must match verdict tool | Evaluation "Advice consistency" | Done, tested live |
| 23 | AI turns insight into tasks with confirmation | 20% | Pending proposals | `test_copilot.py`; screenshots 06-07 | Done, tested live |
| 24 | AI references data, admits missing data | 20% | Source line; `get_data_availability` | Evaluation "Missing data"; screenshot 11 | Done, tested live |
| 25 | One complete workflow; follow-ups; cannot-answer | 20% | 16-step browser run | `demo/workflow_log.json` | Done, see log |
| 26 | Unfamiliar questions, changed data, calculations | 20% | Guarded SQL, calculator, overlays, workbook import | Evaluation; `test_changed_workbook_recalculates_and_original_is_safe` | Done, tested |
| 27 | Original data kept for testing | required | `data/original/`, download button, read-only DB | `test_original_workbook_unchanged` | Done, tested |
| 28 | Facts separated from assumptions | | [O] [A] [R] on slides; `basis` in config; workspaces | Slide 1; planner tooltips | Done |
| 29 | README: research, assumptions, calculations, sources, framework, setup, tools, limits | 5% + brownie | README | README | Done |
| 30 | Working link or demo | required | Local demo, one-click launcher, 2-minute video, screenshots | `run_app.bat`; `demo/` | Local demo; not hosted |

"Trained on the dataset" (page 3) is implemented as grounding, not fine-tuning. See README 20.
