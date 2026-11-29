# CampusPulse AI

**A festival growth command center: campaign analytics, growth experiments, scenario forecasting and an embedded AI analyst on one database.**

RISA Labs Growth APM assignment · Challenge A, Attendee Growth · Nikunj Mathur, IIT (BHU) Varanasi

![Executive overview with verified attendance, spend, top action, funnel and campaign verdicts](demo/screenshots/01_overview_2025.png)

| Start here | |
|---|---|
| Strategy, exactly three slides | [presentation/RISA_Growth_Strategy.pdf](presentation/RISA_Growth_Strategy.pdf) |
| Two-minute video with live AI (no install, no key) | [demo/demo_video.mp4](demo/demo_video.mp4) |
| Demo script | [demo/DEMO_GUIDE.md](demo/DEMO_GUIDE.md) |
| Growth model and equations | [docs/GROWTH_MODEL.md](docs/GROWTH_MODEL.md) |
| Data validation | [docs/DATA_VALIDATION_REPORT.md](docs/DATA_VALIDATION_REPORT.md) |
| Tests and real AI answers | [docs/TEST_REPORT.md](docs/TEST_REPORT.md), [docs/AI_EVAL_LOG.md](docs/AI_EVAL_LOG.md) |
| Requirement traceability | [docs/ASSIGNMENT_REQUIREMENTS.md](docs/ASSIGNMENT_REQUIREMENTS.md) |

| At a glance | |
|---|---|
| City | Delhi NCR (Tier 1), proposed 2-4 April 2027 |
| North Star | Unique, verified, external attendees |
| 2025 baseline (fictional, synthetic data) | 2,050 of 2,200 goal, ₹133.66 each |
| Base target / stretch target | **4,600 / 6,000** |
| Marketing budget | **₹7.5 lakh** cap (an assumption) |
| Biggest risk | One channel scaled 9.2x, so it is released in three gated steps |

**Quick start:** Windows `run_app.bat`, macOS/Linux `sh run_app.sh`, then http://localhost:8501. Details in [section 21](#21-installation).

> **Data in this copy.** The workbook supplied by RISA Labs is *not* redistributed on GitHub, because no redistribution permission was given. Without it the app
> starts on a randomly generated, clearly labelled **synthetic sample** (`data/sample/`), whose figures do not match this README. Evaluators:
> place the supplied workbook at `data/original/Attendee Dataset.xlsx` and restart. The evaluator ZIP already contains it.

| Ask, with evidence | Draft, then confirm | Earlier date: forecast only |
|---|---|---|
| ![AI diagnosis of Paid Social](demo/screenshots/04_ai_diagnosis.png) | ![AI task draft waiting for confirmation](demo/screenshots/06_ai_task_proposal.png) | ![14 March 2025 snapshot showing a forecast](demo/screenshots/17_snapshot_14_march.png) |

| Scenario planner | Plan tracking on labelled simulated weeks | Bottleneck |
|---|---|---|
| ![Planner](demo/screenshots/12_planner_scenario.png) | ![Plan overview](demo/screenshots/14_plan_overview.png) | ![Bottleneck](demo/screenshots/03_bottleneck.png) |

## 1. Executive summary

* **Goal:** 4,600 unique, verified, external attendees at a proposed Delhi festival (2-4 April 2027) on ₹7.5 lakh. That is 2.2x CampusFest 2025. Safe stretch: 6,000.
* **Why believe it:** 2025's waste was channel mix. Paid Social and Creator Partners took 55% of spend, gave 25% of attendees, and half their registrants never came. The channels we keep already turned 1,410 of 1,770 registrants (79.7%) into attendees.
* **Bets:** double down on the Road-to-Fest League and Bring Your Squad, run the Show-Up Engine throughout, pilot pay-per-check-in ambassadors, and give creator and paid-social reach ₹0.
* **Product:** a dashboard, campaign and task manager, scenario planner and AI analyst on one database. Every number is computed in SQL or Python. The AI explains and drafts; it cannot save anything without a user's Confirm.
* **Biggest risk:** the League runs at 9.2x its 2025 spend. It is released in three steps (₹90,000, ₹1,85,000, ₹2,85,000). Stuck at step one we land near 3,036, or about 4,079 if the money is moved; with no League at all, about 2,082. It meets the cost gate while response elasticity is at least 0.78 (plan 0.85). See `docs/GROWTH_MODEL.md` 7a.

## 2. Business problem

A festival has limited time, money and people. Registrations, reach and clicks can all rise while attendance does not. The team needs to see which money becomes people at the gate, early enough to move it.

**North Star:** unique external people with at least one *admitted and verified* check-in.

## 3. Why Challenge A

Attendance is directly observable, the funnel has clean stages, and campaigns link to people. In the sponsorship data, confirmed partnership value is explicitly *not* cash collected, so the Challenge B outcome would rest on an unobserved step.

## 4. Why Delhi

| Reason | Evidence |
|---|---|
| Large, dense student base | 4,78,736 students in **regular mode** and 325 institutions (30 universities, 188 colleges, 107 standalone); 1,752 students per college; GER 49.0 [R1] |
| We use the smaller number | The 11,45,390 headline includes 6,61,913 distance learners who are not on a Delhi campus [R1] |
| One network reaches the campuses | Delhi-NCR metro: about 416 km, 303 stations [R2] |
| Demand must be managed, not just raised | Delhi University's 17-point advisory asks for pre-registration and outside registrations below venue capacity [R3]; IIT Bombay cancelled Mood Indigo pre-registrations and announced it would bar outsiders, except registered participants, in December 2025 after crowding at the gate [R4] |

Trade-off: Delhi is crowded with fests and needs police permission. That is why capacity and slot booking are in the model.
CampusFest 2025 is fictional and synthetic. It is a benchmark, **not** evidence about Delhi.

## 5. Dataset understanding

Nine data sheets, plus Read me and Field guide, 15 January to 20 April 2025. Key facts: history is full-state versions; targets change on 15 March; spend is net of credits on posting date; check-ins include denied, pending, internal, staff and test records; reach is not unique people. Full schema, row counts, ranges and relationships: `docs/DATA_VALIDATION_REPORT.md`.

## 6. Cleaning

Exact repeats of the same stable ID are removed (2 daily marketing, 4 history, 20 check-ins). Same ID with different content is **not** silently dropped: the first row is kept and every conflict is listed. Nothing is joined on names (3 names are shared). Dates are normalised to IST. Bad dates or numbers become NULL and are reported. The workbook is copied, never written; SHA-256 is checked on start-up.

## 7. Metric definitions

| Metric | Definition |
|---|---|
| Verified attendees | Distinct external `person_id` with an admitted + verified check-in by the snapshot date |
| Registrations | Distinct external people with a registration |
| Confirmed, cancelled, ... | Latest eligible status per registration, then one best status per person |
| Net spend | Debits minus credits up to the date |
| Cost per attendee | Net spend / verified attendees (portfolio figure includes walk-ins) |
| Show rate | Attendees with a registration / confirmed |
| Opt-out rate | Identified people who opted out / identified people |

Every metric is point in time: end of the selected day, Asia/Kolkata. The same definitions appear in the app (Data & settings > Definitions).

## 8. Historical performance

2,050 attendees against 2,200 (93.2%); 2,800 registrations against 3,200; ₹2,74,000 of ₹3,00,000 spent; ₹133.66 per attendee.

| Campaign | Spend | Registrations | Attended | ₹/attendee | Confirmed → attended | Final verdict |
|---|---|---|---|---|---|---|
| Student Referrals | ₹19,000 | 350 | 275 | 69 | 85.9% | SCALE |
| Organic Search | ₹14,000 | 250 | 195 | 72 | 86.7% | SCALE |
| College Partnerships | ₹31,000 | 450 | 385 | 81 | 91.7% | SCALE |
| Community Groups | ₹16,000 | 200 | 165 | 97 | 89.2% | SCALE |
| Campus Ambassadors | ₹42,000 | 520 | 390 | 108 | 81.3% | CHANGE |
| Paid Social | ₹93,000 | 680 | 340 | 274 | 58.6% | STOP |
| Creator Partners | ₹59,000 | 350 | 175 | 337 | 60.3% | STOP |

Allowable cost = ₹3,00,000 / 2,200 = ₹136. Six findings with evidence are in `docs/DATA_VALIDATION_REPORT.md` section 6. Campaign attribution is a recorded source, not causal uplift.

## 9. Research and sources

| ID | Source | Used for | How it was read |
|---|---|---|---|
| R1 | [AISHE 2021-22, Ministry of Education](https://educationforallinindia.com/wp-content/uploads/2024/04/AISHE_Report_2021-22_Ministry_of_Education.pdf) (mirror), PDF pp. 78, 82, 91, 94, 97, 159 | Delhi enrolment, institutions, students per college | Table rows extracted from the PDF |
| R2 | [Millennium Post, 16 Mar 2026](https://www.millenniumpost.in/delhi/delhi-metro-ridership-rises-to-2358-crore-in-2025-network-remains-largest-in-india-651962) | Metro network | Page read |
| R3 | [Careers360 / PTI, 17 Apr 2023](https://news.careers360.com/du-advisory-colleges-allow-only-pre-registered-students-at-fests-get-door-frame-metal-detectors/amp) | DU fest advisory | Page read |
| R4 | [Careers360, 17 Dec 2025](https://news.careers360.com/iit-bombay-cancels-mood-indigo-pre-registrations-stops-entry-outsiders-crowd-chaos-seedhe-maut-concert-sonu-nigam-vicky-kaushal) | Crowding risk | Page read |
| R5 | [PheedLoop Event Data Lab #05, 29 Apr 2026](https://pheedloop.com/blog/event-data-lab-report-5) and [#06](https://pheedloop.com/blog/event-data-lab-report-06) | Free-event no-show about 28% (N=389); prior for pre-event forecasts | Pages read. Vendor data; #06's September 2026 addendum softens the payment claim |
| R6 | [Digital notifications meta-analysis, PubMed 27798006](https://pubmed.ncbi.nlm.nih.gov/27798006/) | 25% fewer clinic no-shows; we assume 20% | **Search summary only**; the page refused automated reading. Different domain |

Not used: fest "footfall" listicles (self-reported, not unique people), ad-price blogs (no method), DU enrolment pages (could not be read).

## 10. Assumptions

All are in `data/scenarios/delhi_2027.json` with value, basis (observed, research, assumption) and reason, and all are editable in the Growth planner. The ones that matter most:

| Assumption | Value | If wrong |
|---|---|---|
| Campus response elasticity | 0.85 | 0.75 gives 3,939 |
| New-city haircut on show rate | 5% | 10% lower show rate gives 4,276 |
| Campus overlap | 8% | 16% gives 4,278 |
| Squad k-factor | 0.20 (2025: 0.143) | 0.143 gives 4,417 |
| Safe occupancy at one moment | 3,000 | -30% caps attendance at 4,016 |
| Budget cap | ₹7,50,000 | -30% gives 3,489 |

Simulated data: 20 weekly rows and one experiment result for January-February 2027. They carry `source = simulated`, a banner, and a Clear button. They are never mixed with 2025 records and no slide uses them.

## 11. Base and stretch calculations

Equations, inputs, the step-by-step base case, all three scenarios, capacity arithmetic, sensitivity and backtest are in `docs/GROWTH_MODEL.md`, generated from the model. Summary:

| | 2025 actual | Conservative | Base | Stretch |
|---|---|---|---|---|
| Registrations | 2,800 | 4,160 | 5,517 | 7,137 |
| Attendees | 2,050 | 3,139 | 4,624 | 6,239 |
| ₹ per attendee, all-in | 134 | 239 | 162 | 120 |
| Goal | | | 4,600 | 6,000 |

## 12. Budget and capacity

₹7,50,000: League 2,85,000; Ambassadors 1,70,000; Squad 95,000; Show-Up 30,000; always-on 60,000; measurement and fraud 35,000; contingency 75,000. Team: 8 people x 12 weeks = 96 person-weeks, plan uses 88.

Safe capacity is the lower of a cumulative cap (6,663) and a peak-day cap (5,738). Simultaneous occupancy (3,000) and unique people over three days are different limits. Stretch needs slot booking to bring peak-day share from 60% to 55% (cap 6,259).

## 13. Five strategies

| # | Idea | Mechanism | 2025 evidence | Extra attendees | Budget | Decision |
|---|---|---|---|---|---|---|
| 1 | Road-to-Fest League | Prelims on 36 campuses; finals only at the fest; leaderboard on check-ins | Partnerships: best show rate, 11% of spend | +2,045 | ₹2,85,000 | Double down |
| 2 | Bring Your Squad | Perks unlock when 3 of 4 friends check in | Referrals: cheapest, ₹69 | +680 | ₹95,000 | Double down |
| 3 | Pay-per-Check-in Ambassadors | Captains paid on verified check-in | Most attendees (390), 25% of registrants lost | +1,032 | ₹1,70,000 | Pilot ₹60,000, then scale |
| 4 | Show-Up Engine | Reconfirm, slot, metro plan, waitlist release | 575 confirmed no-shows; 88 left waitlisted; email had no link | +253 | ₹30,000 | Always on (conversion only) |
| 5 | Creator + Paid-Social Reach | Flat-fee creators, broad ads | ₹1,52,000 for 515 people; 50% show-up | 0 (462 if funded) | ₹0 | Reject |

## 14. Prioritisation

Score = incremental attendees x confidence / (person-weeks + budget/₹10,000), an outcome-based RICE. Then a cost gate of ₹163 (cap / goal). Confidence is judgement and is shown. Ideas overlap, so the plan removes 8% of campus registrations before counting, and Show-Up is applied after acquisition. The rejected idea contributes nothing to any total.

## 15. Experimentation

Each idea has a hypothesis, unit, control, treatment, metric, guardrail, minimum sample and days, and SCALE / CHANGE / STOP lines (slide 3; Campaigns & experiments > Experiments). Sample sizes: 5pp lift on 14% needs about 610 per arm; 5pp on 77% about 1,020; 8pp with a design effect of 1.8 about 440. Read-outs use a 95% interval for a difference in proportions, and no verdict is given below the minimum sample. College-level randomisation has few clusters, so it is directional.

Cost lines are derived from the cost gate at **full** budget, because cost rises with scale: League ≤ ₹100 per confirmed at Gate 1 and ≤ ₹118 at Gate 2, stop above ₹130; ambassadors ≤ ₹99 (its plan is ₹100, so it must beat its own plan), stop above ₹116; reach test ≤ ₹90, stop above ₹135. The slide, the product and the tests read the same config.

Show-Up is tested at the February League prelims, where real check-ins happen six weeks before the fest.

**Rule backtest.** On the 14 March 2025 snapshot, using nothing later, the rules stop Paid Social and Creator Partners, the two worst by final cost per attendee. A simpler cost-only rule would also have stopped College Partnerships, so a stop now needs 10% of budget spent and 14 bad days. That guard was added after seeing this data, so it is in-sample.

## 16. Architecture

```mermaid
flowchart TB
    X["Attendee Dataset.xlsx<br/>(read, never written)"] -->|validate, de-duplicate, report conflicts| SRC[("source_id.db<br/>read-only + write-blocking triggers")]
    APP[("campuspulse_app.db<br/>plan, tasks, experiments, overlays, log, chat")]
    SRC --> SNAP["snapshot(as_of)<br/>read-only views, end of day IST"]
    APP --> SNAP
    SNAP --> AN["Analytics and verdicts"]
    SNAP --> FC["Forecast and growth model"]
    AN --> UI["Streamlit dashboard"]
    FC --> UI
    UI <-->|question / answer + evidence| AG["AI analyst loop"]
    AG <-->|tool choice| LLM["Gemini"]
    AG --> T["26 typed tools + guarded SQL"]
    T --> SNAP
    T --> AN
    T --> FC
    AG --> GR["Figure tracing check"]
    AG -->|draft only| PR["Pending proposal"]
    PR -->|user presses Confirm| APP
    AG -.->|no model available| FB["Labelled deterministic analyst"]
    FB --> T
```

Python, Streamlit, SQLite, Pandas, Plotly. One process, no servers to set up. Streamlit and SQLite were chosen because the data is small, the app must run on an evaluator's laptop, and every line can be explained.

## 17. Database

* **Source DB** per workbook: nine tables from the workbook plus load metadata. Opened `mode=ro`.
* **App DB:** `plan_campaigns`, `plan_updates` (source simulated / manual / import), `experiments`, `tasks`, `decision_log`, `proposals`, `hist_adjustments`, `target_overrides`, `scenario_overrides`, `saved_scenarios`, `chat_messages`, `settings`, `datasets`.
* **Views** (14): `campaign_metrics`, `verified_attendees`, `person_status`, `current_target`, ... A new connection per request means no cached, stale figures.

## 18. Dashboard

Executive overview · Campaign analytics (performance, bottlenecks, trends, change between windows, verdicts) · Growth planner (live scenarios, sensitivity, reallocation, priorities) · Campaigns & experiments (create, edit, updates, CSV import, results, history) · Tasks (board, filters, overdue) · AI growth analyst · Data & settings (changed workbooks, adjustments, new targets, validation, SQL explorer, reset).

Two workspaces never mix: **CampusFest 2025 records** (observed) and **Delhi 2027 plan** (forecast). Before the event date the dashboard shows a forecast, not attendance.

## 19. AI analyst

Question → Gemini chooses tools → deterministic SQL/Python → evidence → answer → optional draft → user Confirm.

* 26 tools: funnel, campaigns, comparison, budget, targets, status, attendance, forecast, trend, change, bottleneck, association, recommendations, plan, scenario, priorities, experiments, tasks, proposals, data availability, schema, guarded SQL, calculator.
* **Follow-ups:** recent turns are sent as context; facts are always re-queried.
* **Grounding check:** each figure in the reply must match a tool result or the question. If not, the model is asked once to re-derive or remove it; anything left is flagged to the user. Thresholds the AI proposes are marked as judgement.
* **SQL guard:** one SELECT, parsed; approved views only; SQLite authorizer; read-only file; time limit; 50 rows.
* **Actions:** `propose_task` and `propose_plan_change` write a pending draft. Only the Confirm button saves. The model has no save tool.
* **Models:** `gemini-3.5-flash-lite`, then `gemini-3.1-flash-lite`, then larger Flash models. 429/404/503/504 put a model on a cool-down. An answer gets 80 seconds in total; typical is 5-15 s, but a busy API can take longer.
* **Fallback:** with no key or no available model, a keyword router uses the same live tools and says so on every answer. It is narrower and not a language model.

## 20. Grounding, or "trained on the dataset"

The model is **not fine-tuned**. "Trained on the dataset" is implemented as grounding: the whole workbook is queryable through typed tools and SQL, plus the Field guide for "is this in the data?" questions. SQL rather than vector search because the questions are counts, rates and dates: retrieval returns similar text, SQL returns the right number. Changing the data changes the next answer, with no retraining. Limits: tool choice is made by a small model and can be wrong; phrasing varies; meaning of ambiguous questions is stated, not guessed perfectly.

## 21. Installation

Python 3.12+. **Windows: extract to a short path such as `C:\RISA`** (the 260-character path limit breaks `pip` in deep folders), then double-click `run_app.bat`. macOS/Linux: `sh run_app.sh`. Manual:

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt      (Linux/macOS: .venv/bin/pip)
copy .env.example .env                              and add a key (optional)
```

## 22. Run

`.venv\Scripts\python -m streamlit run app.py`. First start builds the databases from the workbook (about 10 seconds).

## 23. API configuration

`GEMINI_API_KEY` in `.env` (from https://aistudio.google.com/apikey). Optional `GEMINI_MODELS` sets the order. No key is in the repository or the ZIP. Questions, tool results (synthetic records) and plan data go to Google when live mode is used; no credentials or personal details are sent.

## 24. Tests

| Check | Result | Limits |
|---|---|---|
| Automated tests | 177 passed with the supplied workbook | On the synthetic sample: 122 passed, 55 skipped, because they check figures from the supplied workbook (listed in `tests/needs_original_workbook.txt`) |
| Live AI, four full runs | 38/39, 39/40, 37/40, 40/40 | Prompt, tools or checks changed between runs, so it is a development log, not a benchmark. Later reliability and threshold changes were checked on single questions, not a fifth run |
| Real-browser workflow in Chrome | 16/16 steps | Run before the last AI retry fix and the threshold change; the video was recorded after both |
| Clean install from the ZIP | Worked in about 2.5 minutes | Run before the threshold change; later builds were re-tested from a fresh extraction without a second full install |


`.venv\Scripts\python -m pytest tests` (no network, throw-away database, about 5 minutes). Live AI evaluation: `python scripts/ai_eval.py`. Results: `docs/TEST_REPORT.md`, `docs/AI_EVAL_LOG.md`.

### Changed-data testing

1. **Change the workbook:** Data & settings > download the base workbook, edit any sheet, load it back. It is validated and stored beside the original; switch back any time.
2. **Adjust a campaign day:** Data & settings > spend, clicks, reach or impressions. Dated, reversible overlay.
3. **New goal or budget:** add a target version with an effective date, then move the snapshot date across it.
4. **New constraint:** Growth planner > budgets, conversion, overlap, venue. Save to make the dashboard and AI use it.
5. **New results:** Campaigns & experiments > Performance updates (form or CSV).
6. Ask the AI the same question before and after. It re-queries every time.

## 25. Demo and deployment

Local demo plus a 2-minute recorded video with the live AI (`demo/demo_video.mp4`), not hosted. A free host would reset SQLite and expose one shared key, so the assignment's "persistent changes" would not hold. See `demo/DEMO_GUIDE.md`.

## 26. Tools and plans used

**AI-assisted development disclosure.** The code, tests, documents and slides were produced with Claude Code (Anthropic; Opus 5.5) as coding agent, under the candidate's direction on challenge, city, stack and scope. The product itself calls Google Gemini. Other tools: Google Gemini API, free tier (the API's own quota messages showed 500 requests a day for 3.5-flash-lite and 20 a day for 3.5-flash and 3.6-flash; no paid service was enabled); Python libraries in `requirements.txt` (open source); Microsoft PowerPoint for PDF export; Google Chrome with Playwright for UI checks. Detail: `docs/TOOL_AND_DECISION_LOG.md`.

## 27. Reused and modified

Open-source libraries used unmodified. Chart colours start from a published colour-blind-checked palette. No template, starter app or prior project code was used. Strategy 1-5 started from the candidate's ideas and were changed by the data: ambassadors became a pilot, nurture email was dropped, waitlist release and capacity limits were added.

## 28. Known limitations

* Elasticity, overlap, k-factor, occupancy and budget cap are assumptions. The League extrapolates 9.2x.
* 2025 data is synthetic and observational; no causal claim is made.
* The STOP guard was tuned on the same data it is tested on.
* The pre-event forecast ran 4-22% low in backtest; one of five ranges missed.
* Single user, no login, no concurrent-edit protection.
* Historical adjustments cover daily marketing and targets. To change registrations or check-ins, load a changed workbook.
* Free-tier Gemini has daily limits. One question uses about 3-4 requests, so roughly 120-160 questions a day per lite model; then the app uses the next model, then the labelled deterministic mode. Larger models also returned 503/504 during testing. A key with billing removes this.
* The grounding check traces figures, not words: it can miss a right number used in a wrong sentence (it happened once in the final evaluation; see the log).
* No venue, sponsor, college or vendor has been contacted.

## 29. Next

Venue letter and real occupancy; college-level data to measure overlap; a spend-response test in the first three weeks to replace the elasticity guess; WhatsApp and QR check-in integration; login and Postgres for several users; a larger AI test set with human grading.
