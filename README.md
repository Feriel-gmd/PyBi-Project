# PyBI Studio

PyBI Studio is a local-first business intelligence and data exploration app. Its frontend uses HTML, CSS, and JavaScript; its API uses FastAPI with Pandas and Plotly. Dataset merging is intentionally outside the project scope.

## Repository layout

- `app/api/` — analysis, model, and project archive routes.
- `app/copilot/` — Ollama Copilot API, context checks, and model client.
- `app/services/` — data preparation, profiling, visualization, filtering, and storage services.
- `app/static/` and `app/templates/` — browser styles/scripts and server-rendered pages.
- `docs/` — project documentation; `docs/reference/pybi_auth_starter/` is a preserved reference scaffold and is not part of the running app.
- `examples/` — deterministic demo datasets and their generator.
- `tests/` — automated checks. `storage/` is runtime data and stays local.

## Run locally

Use the `work313` environment or another Python 3.11+ environment.

```powershell
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000>. Stop the server with `Ctrl+C`. The app stores its SQLite catalog and project files under `storage/`; that working data is not committed to Git.

## Try the supplied datasets

Three deterministic synthetic CSV files are included under `examples/datasets/`:

- `retail_sales.csv` — retail transactions, dates, categories, regions, missing sales and a duplicate row.
- `student_performance.csv` — student/program data, scores, a missing value, an invalid date and a duplicate.
- `industrial_sensors.csv` — timestamped machine readings, sites, sensor values, missing data, outliers and a duplicate.

Regenerate them with `python examples/generate_datasets.py`. These small datasets contain no real personal or operational data.

On account creation, PyBI creates three editable, account-owned demo projects from these files. Each project includes the untouched source as version 1, a prepared version 2, a two-chart dashboard, and saved correlation, PCA, K-means, and outlier-analysis runs. Signup opens the **Sample Projects** gallery; after a regular sign-in, click the PyBI-Studio logo at the top-left to open it. Open a sample's profiler or full workspace to explore the workflows. Changes are saved only in your account's project copies; the packaged CSV templates remain unchanged.

## Included workflows

- Import multiple CSV and Excel files with a staged preview, inferred field types and safe version-one storage.
- Profile dimensions, completeness, missing values, duplicates, numeric statistics, categorical summaries and invalid dates; correct inferred types.
- Clean data with selectable missing-value, duplicate, outlier, type-conversion, text, row and column operations. Preview the result, inspect generated pandas code, and commit an immutable new version or export CSV.
- Build interactive bar, line, pie, scatter, histogram, box and correlation heatmap visualizations with field compatibility checks and display settings.
- Filter by categorical selections, numeric ranges and date ranges. The chart, KPI cards, correlation matrix, table preview and filtered CSV export use the same selected rows. KPI calculations include sum, mean, count, minimum, maximum and standard deviation.
- Save charts under a report name. Saving another chart with the same report name adds a panel. Dashboard Studio can reopen, edit, reorder and remove panels; export report settings as JSON and filtered data as CSV.
- Compare dataset versions, run supported analytics, inspect lineage and export project archives.

## Accounts and Supabase Auth

Sign-in is enabled by default (`AUTH_REQUIRED = True`). Create `.env` from `.env.example` and set `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY`. In Supabase URL Configuration, use your local app URL as the Site URL and allow both callback URLs for the host you use:

- `http://127.0.0.1:8000/auth/callback` and `http://127.0.0.1:8000/reset-password`
- `http://localhost:8000/auth/callback` and `http://localhost:8000/reset-password`

Successful password sign-in validates the session with the API before opening the user's Project Hub (`/`). Signup also validates the session, creates the user's three editable sample-project copies, and opens the Sample Projects gallery. If email confirmation is enabled, this happens after the confirmation callback validates the session. Configure custom SMTP for reliable delivery. Some Supabase email templates must use `{{ .RedirectTo }}` so the configured callback URL is preserved. Never put a Supabase secret or service-role key in the frontend.

To bypass login temporarily for a local feature demo, set `AUTH_REQUIRED = False` in `app/main.py` and restart. This uses one fixed local testing identity; set it back to `True` to restore account-scoped workspaces.

Work created in demo mode belongs to the fixed `local-test-user` identity and is not automatically transferred to a Supabase account when authentication is re-enabled. Projects that have no owner yet are claimed by the first authenticated user who accesses the app, so migrate or back up local data deliberately before changing modes or sharing a database.

## Ollama Copilot

The circular chat button at the bottom-left opens PyBI Copilot. It can answer general questions or use the currently selected project and dataset. Dataset context is resolved server-side after ownership checks and includes project/dataset names, aggregate profile/quality/EDA summaries and recent preparation metrics; raw records and file paths are not sent. With the default local setup, prompts and that context are processed by the Ollama service on this computer. Copilot is advisory and read-only.

To use the local Ollama desktop app:

1. Install a local model in Ollama. The configured default is `qwen2.5:3b` (about 1.9 GB); use `ollama pull qwen2.5:3b` if it is not installed.
2. Keep Ollama Desktop running. Its local API should be available at `http://127.0.0.1:11434`.
3. The `.env` settings are `OLLAMA_BASE_URL=http://127.0.0.1:11434/api` and `OLLAMA_MODEL=qwen2.5:3b`; local models do not need an API key.
4. In the project environment, install the app dependencies with `python -m pip install -r requirements.txt`.
5. Restart the FastAPI server, sign in to PyBI, choose a project/dataset if you want data context, and open the bottom-left Copilot button.

If you choose an Ollama Cloud model instead, configure a private `OLLAMA_API_KEY` and cloud model/API endpoint. Prompts and any included aggregate dataset context are then sent to that cloud service; review its data-handling terms before using sensitive information. Ollama's current Cloud setup is described in its [Cloud model guide](https://ollama.com/blog/cloud-models).

If Ollama is not configured, Copilot displays a setup message. Provider errors are returned without exposing the API key or Ollama response body.

## Verification

```powershell
python -m pytest -q
```

The test suite covers imports, profiling and type correction, immutable versions, supported chart types and validation, synchronized filtering/KPIs/export, dashboard panel management, archive handling and ownership behavior.

## Project reports

- [Features, acceptance criteria, and constraints](docs/FEATURES_AND_CONSTRAINTS.md)
- [Technical report](docs/TECHNICAL_REPORT.md)
- [LLM prompt and development traceability report](docs/LLM_PROMPT_REPORT.md)
