# LLM-Assisted Development — Prompt and Traceability Report

## Tools and responsibility

ChatGPT/Codex was used as an AI-assisted programming tool for planning, code review, debugging and implementation. The student remains responsible for the submitted source code, project behavior and defense. The prompts below are quoted from the visible project conversation; no missing prompt history or model output is reconstructed. File references and test names identify the resulting work.

## Significant prompts and outcomes

| Actual prompt (verbatim) | AI-assisted action and output reference | Student direction and verification |
|---|---|---|
| “please forget about the streamlit app or other projects completly we are having a fresh start and work with fastapi instead of flask” | Continued on the clean `PyBi-Project` FastAPI app with an HTML/CSS/JavaScript interface. See `app/main.py`, `app/templates/`, and `requirements.txt`. | Accepted; the implementation uses FastAPI and does not use Streamlit or Flask. |
| “for the web interfaces dont possed in data set merging do only loading , multiple load, and versioning (the first version isnt destroyed or overwriiten during processing), and they can be exported” | Kept merge out of scope and retained queued imports, immutable original versions, processing into new versions, and export. See `app/main.py` and `app/services/project_archive.py`. | Accepted; `test_profile_and_type_correction_round_trip` checks version 1 remains present after type correction. |
| “i should be able to inspect code also” | Added generated pandas code inspection for the current preparation pipeline. See `app/static/js/preparation-ui.js`. | Accepted; generated code is informational and is not executed by the browser. |
| “i prefer this design for data prep” followed by “it seems a little bit crowded and i need visualisations” | Kept the requested preparation workflow and added before/after numeric and category visual previews. See `app/static/js/preparation-ui.js` and the preparation preview endpoint in `app/main.py`. | Adapted to the follow-up visual feedback and spacing direction. |
| “do they work properly” | Ran feature checks and identified that several visible modules needed end-to-end validation. The current verification is recorded in `docs/TECHNICAL_REPORT.md`; tests are under `tests/`. | Tested; later rubric review found missing synchronized filters/KPIs and multi-chart reports, which were then implemented and covered. |
| “do whats missing” | Connected login to account-scoped workspace APIs, then added a local test mode after Supabase email verification blocked feature testing. See `app/auth_scope.py`, `app/main.py` and `app/static/auth/workspace.js`. | Adapted after the email delivery issue. At the user's latest request, login was repaired and `AUTH_REQUIRED = True` restored by default; local test mode remains an explicit switch. |
| “this is what im gonna be graded on finich whats missing” | Compared the rubric with the app; implemented shared categorical/numeric/date filters, selectable KPI calculations, filtered CSV export and multi-panel reports with edit/reorder/remove. See `app/services/filtering.py`, `app/api/analysis.py`, `app/static/js/analysis-ui.js`, `app/static/js/dashboard-ui.js` and `tests/test_visualizations.py`. | Accepted the rubric scope; 17 automated tests passed after these changes. |

## Debugging, limitations and verification

An earlier signup attempt reached Supabase but the built-in email service hit its project email rate limit; the UI's resend confirmation message did not guarantee inbox delivery. The response was adapted to enable temporary local test mode, not to fabricate successful email delivery. The user should configure custom SMTP before presenting sign-up.

During verification, the profile/type-correction regression test also exposed that CSV reloads did not restore recorded semantic data types and the profiler omitted some expected statistics. The code now reapplies version schema metadata in `app/main.py`; `tests/test_exploration_schema.py` verifies the corrected type and profile round trip.

The documented checks for the previous revision are the automated pytest suite and `node --check` for the EDA, dashboard and app JavaScript. The demonstration sources have since been replaced with Olist, UCI Bank Marketing, and UCI AI4I files. Current dataset attribution and integrity details are in `examples/datasets/README.md`; verification results for this replacement are recorded in the completion summary after the dedicated tests run.
