# PyBI Studio

PyBI Studio is a local-first business intelligence and data exploration app. Its frontend uses HTML, CSS, and JavaScript; its API uses FastAPI with Pandas and Plotly. Dataset merging is intentionally outside the project scope.

## Repository layout

- `app/api/` — analysis, model, and project archive routes.
- `app/copilot/` — Ollama Copilot API, context checks, and model client.
- `app/services/` — data preparation, profiling, visualization, filtering, and storage services.
- `app/static/` and `app/templates/` — browser styles/scripts and server-rendered pages.
- `docs/` — project documentation; `docs/reference/pybi_auth_starter/` is a preserved reference scaffold and is not part of the running app.
- `examples/` — source demonstration datasets and schema/provenance notes.
- `tests/` — automated checks. `storage/` is runtime data and stays local.

## Run locally

Use the `work313` environment or another Python 3.11+ environment.

```powershell
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000>. Stop the server with `Ctrl+C`. The app stores its SQLite catalog and project files under `storage/`; that working data is not committed to Git.

## Try the supplied datasets

The **Sample Projects** gallery uses the original Olist Brazilian E-Commerce, UCI Bank Marketing, and UCI AI4I 2020 datasets. Retail & Customer Analytics contains eight related source tables; Bank Marketing is a binary classification example; AI4I is a synthetic predictive-maintenance example. Schemas, keys, data-quality characteristics, attribution, license notes, and file checksums are documented in [the dataset guide](examples/datasets/README.md).

The gallery reads packaged examples without creating projects in an account. Users can preview a sample in read-only mode. Choosing **Edit a copy** creates an account-owned project with immutable v1 source versions, prepared v2 versions, saved charts, dashboards, and analysis runs. The packaged source files stay unchanged.

## Included workflows

- Import multiple CSV and Excel files with a staged preview, inferred field types and safe version-one storage.
- Profile dimensions, completeness, missing values, duplicates, numeric statistics, categorical summaries and invalid dates; correct inferred types.
- Clean data with selectable missing-value, duplicate, outlier, type-conversion, text, row and column operations. Preview the result, inspect generated pandas code, and commit an immutable new version or export CSV.
- Build interactive bar, line, pie, scatter, histogram, box and correlation heatmap visualizations with field compatibility checks and display settings.
- Filter by categorical selections, numeric ranges and date ranges. The chart, KPI cards, correlation matrix, table preview and filtered CSV export use the same selected rows. KPI calculations include sum, mean, count, minimum, maximum and standard deviation.
- Save charts under a report name. Saving another chart with the same report name adds a panel. Dashboard Studio can reopen, edit, reorder and remove panels, then build PDF or PowerPoint reports by adding slides and selecting charts, KPI cards, dataset details, titles, and notes for each slide. Report settings can also be exported as JSON and filtered data as CSV.
- Compare dataset versions, run supported analytics, inspect lineage and export project archives.

## Accounts and Supabase Auth

Sign-in is enabled by default (`AUTH_REQUIRED = True`). Create `.env` from `.env.example` and set `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY`. In Supabase URL Configuration, use your local app URL as the Site URL and allow both callback URLs for the host you use:

- `http://127.0.0.1:8000/auth/callback` and `http://127.0.0.1:8000/reset-password`
- `http://localhost:8000/auth/callback` and `http://localhost:8000/reset-password`

Successful password sign-in validates the session with the API before opening the user's Project Hub (`/`). Signup also validates the session and opens the user's Project Hub. If email confirmation is enabled, this happens after the confirmation callback validates the session. Samples are copied into the hub only when a user chooses **Edit a copy**. Configure custom SMTP for reliable delivery. Some Supabase email templates must use `{{ .RedirectTo }}` so the configured callback URL is preserved. Never put a Supabase secret or service-role key in the frontend.

To bypass login temporarily for a local feature demo, set `AUTH_REQUIRED = False` in `app/main.py` and restart. This uses one fixed local testing identity; set it back to `True` to restore account-scoped workspaces.

Work created in demo mode belongs to the fixed `local-test-user` identity and is not automatically transferred to a Supabase account when authentication is re-enabled. Projects that have no owner yet are claimed by the first authenticated user who accesses the app, so migrate or back up local data deliberately before changing modes or sharing a database.

## Ollama Copilot

The circular chat button at the bottom-right opens PyBI Copilot. It can answer general questions or use the currently selected project and dataset. Dataset context is resolved server-side after ownership checks and includes project/dataset names, aggregate profile/quality/EDA summaries, recent preparation metrics, and recent analysis/model summaries; raw records and file paths are not sent. The default configuration targets Ollama Cloud (`https://ollama.com/api`, model `gemma4:31b`). Copilot is advisory and read-only.

To use the default Ollama Cloud configuration, copy `.env.example` to `.env` and set `OLLAMA_API_KEY` to your private cloud key. Keep this key on the server; do not place it in frontend configuration. Prompts and authorized aggregate dataset context are sent to Ollama Cloud, so review its data-handling terms before using sensitive information. Ollama's setup is described in its [Cloud model guide](https://ollama.com/blog/cloud-models).

To use the local Ollama desktop app instead, set `OLLAMA_BASE_URL=http://127.0.0.1:11434/api` and `OLLAMA_MODEL` to a model installed locally, such as `qwen2.5:3b`. Pull it with `ollama pull qwen2.5:3b` if needed. Keep Ollama Desktop running; the local API should be available at `http://127.0.0.1:11434`. Local models do not need an API key.

For either provider, install the app dependencies with `python -m pip install -r requirements.txt`, restart the FastAPI server, sign in, and open the bottom-right Copilot button. Choose a project/dataset if you want PyBI context.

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
