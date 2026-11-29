# Tool and decision log

## Tools actually used

| Tool | Used for | Why | Verified how |
|---|---|---|---|
| Claude Code (Opus 5.5) | Code, analysis, documents | Candidate's chosen agent | Automated tests, manual review of outputs |
| Python 3.12, Pandas, OpenPyXL | Reading and checking the workbook | Standard, explainable | Independent checks in `tests/test_data.py` |
| SQLite | Source and planning databases | File-based, read-only mode, window functions, authorizer | Trap workbook, write-refusal tests |
| Streamlit 1.67, Plotly 7.2 | Interface and charts | Requested stack | AppTest on every page and date type; screenshots in Chrome |
| google-genai 3.6.1 | Gemini function calling | Key available | Live evaluation; scripted-model tests |
| sqlglot 30.35 | Parsing SQL before it runs | Reject anything but one SELECT | 17 unsafe statements refused in tests |
| pytest 9.2 | Tests | Standard | `docs/TEST_REPORT.md` |
| Playwright 1.65 with installed Chrome | Real-browser workflow, screenshots, video | No extra browser download | `demo/` |
| python-pptx, Microsoft PowerPoint (COM) | Deck and PDF export | Node.js not installed, so pptxgenjs was not possible | pypdf page count, rendered images inspected |
| PyMuPDF | Reading the AISHE PDF and rendering pages | Table rows by position | Delhi rows quoted in README with page numbers |
| Web search and page fetch | Research | Source check | Read status stated per source in README section 9 |

Guidance read: the data-visualisation and PowerPoint skills (colour-blind-checked palette, no dual axes, no text-only slides).
Not used: vector database, RAG framework, MCP servers, hosted deployment, paid services. Installed plugins for other products (Vercel, Atlassian, Output.ai and so on) did not fit the task.
Four short web-fetch agents read public pages. No other subagent was used.

## Decisions

| # | Decision | Alternative | Reason |
|---|---|---|---|
| 1 | Separate read-only source DB per workbook | One mutable DB | Original stays safe; evaluator can load a changed copy and switch back |
| 2 | TEMP views per snapshot date | Filter in each query | One place to get time right, and the AI cannot bypass it |
| 3 | No caching of query results | st.cache_data | Queries take under 0.3 s; stale answers would be worse |
| 4 | North Star = unique verified external people | Registrations | Assignment goal; field guide definition |
| 5 | Pre-event forecast uses an external 72% prior | 2025's own 77% | 77% is not known before the event |
| 6 | STOP needs 10% of budget and 14 bad days | Cost only | Cost only would have stopped College Partnerships on 14 Mar 2025. In-sample, stated |
| 7 | Delhi base = regular-mode students | Headline enrolment | Distance learners are not on a Delhi campus |
| 8 | Elasticity curve anchored at 2025 | Constant cost per registration | Shows diminishing returns; parameter is visible and editable |
| 9 | Squad driven by k-factor, not spend | Spend curve | Referrals cannot outgrow their seeds |
| 10 | Overlap 8% assumed | Ignore | Not observable in 2025; ignoring it would double count |
| 11 | Reject creator and paid-social reach | Small always-on budget | ₹329 vs ₹163 allowed; team would exceed 96 person-weeks |
| 12 | Goals rounded below the model | Use the model figure | Honest headroom; stretch stays under capacity |
| 13 | Simulated 2027 weeks, labelled, one-click clear | Empty tracker | Shows the loop working without pretending it is real |
| 14 | Two lite models first | Larger Flash models | Fast and steady; larger ones allow 20 free requests a day and returned 503/504 in testing |
| 15 | AI can only write pending proposals | AI writes directly | User confirmation is an assignment requirement |
| 16 | Local demo | Free hosting | Free hosts reset SQLite; persistence is required |

## Problems found and fixed

| Problem | Found by | Fix |
|---|---|---|
| Planner crashed on a workbook without benchmark campaigns | Trap-workbook test | Zero benchmark instead of error |
| Stretch case spent contingency twice | Reading the model output | Single 65/35 split; test that budget stays at ₹7,50,000 |
| Show-Up Engine above the cost gate | Prioritisation table | Budget cut from ₹45,000 to ₹30,000 |
| First AI answer took 127 s; one took 211 s | Timing in evaluation | Model order, 30 s call limit, 80 s total, then fallback |
| AI drafted the same task twice | Manual run | Duplicate drafts in one turn are superseded |
| AI said the model was "linear" | Reading answers, not just pass marks | Assumptions returned by the tool; regression check |
| AI re-drafted a rejected task when asked if it was saved | Reading answers | `get_proposals` tool, app events in context, draft only on request |
| AI advised scaling a campaign above its cost limit after data changed | Reading answers | Advice must match the verdict tool; regression check |
| Daily free quota of the main model ran out after four evaluation runs | Live failure, 30 Nov 00:45 IST | Daily limits recognised, second lite model next, overloaded models last; limits documented |
| A second model could not always continue a question the first had started | Live failure, 30 Nov | Question restarts once on a healthy model; half-made drafts discarded; regression test |
| `pip` failed when the ZIP was extracted to a deep Windows folder | Clean-room test | Launcher checks path length; README says to use a short path |
| Scale lines were looser than the cost gate (League ₹125 would pass a campaign heading for ₹237 per attendee), and slide and tracker disagreed (₹125 vs ₹142) | Preparing the League defence | Lines derived by `gate_line`, one config, tests tie slide, product and model |
| AI said the total "comprises" two overlapping day counts | Reading the final run | Attendance tool states which counts must not be added |
| Evaluation question 12 was ambiguous | Independent recalculation | Reworded; 163 (no scanner record at all) and 165 (no verified scanner record) are both right for different readings |
