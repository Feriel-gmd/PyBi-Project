# PyBI Studio — Technical Report

## Purpose and architecture

PyBI Studio is a local web application for generic dataset import, quality inspection, cleaning, charting and reporting. FastAPI serves the REST API and Jinja-rendered application shell. The user interface is plain HTML, CSS and JavaScript; the analytical backend uses Pandas/NumPy and Plotly. SQLite stores project, dataset, version and report metadata. Dataset artifacts are kept as files below each project's local storage directory.

The app is dataset-independent: the interface builds field choices from the imported schema and semantic type inference. It does not need a Python code change when the input dataset or field names change. The app uses local SQLite and project files; it does not provide cloud dataset storage.

## Data handling and safety

1. CSV and Excel files are staged for validation and preview before import. Multiple files can be queued in one import.
2. Each import is kept as immutable version 1. A cleaning commit writes a new version with a parent-version link, checksum, schema and preparation history. The source version is not overwritten.
3. Preview, profile, chart and filter operations work on in-memory DataFrames. A save creates a separate output artifact. Export creates a sanitized CSV response and does not rewrite the stored source.
4. Formula-like text is neutralized when exported to CSV. Project archives are validated before import.
5. Supabase login and per-account ownership are enabled by default. For local feature testing without accounts, `AUTH_REQUIRED` can be changed to `False`, which associates all local work with a fixed test identity. Confirmation emails depend on Supabase and a configured SMTP provider.

## Implemented analytical functions

- Data dimensions, field types, semantic type inference, completeness, missing values, duplicates, descriptive numeric statistics, date validity and categorical frequency summaries.
- User-directed type correction and cleaning operations, including missing-value handling, duplicate removal, outlier handling, text cleanup, row/column changes and type conversion.
- A before/after cleaning preview, quality metrics, visual summaries and generated pandas code inspection.
- Seven visualization types: bar, line, pie, scatter, histogram, box and correlation heatmap. The chart service validates input fields and returns user-facing errors for incompatible selections.
- Categorical, numeric range and date range filters. A single filtered selection drives the chart, KPI calculations, correlation matrix, preview rows and filtered CSV export. KPI functions include sum, mean, count, minimum, maximum and standard deviation.
- Dataset merge and row append previews, schema alignment, validation feedback, and saving results as derived dataset versions.
- Saved multi-panel reports with chart configuration persistence, re-open, edit, remove and reorder functions. User-configured slides can be exported as PDF or PowerPoint; report settings export as JSON.
- Ollama Copilot uses ownership-checked aggregate dataset and project context. It stores per-user conversations and does not execute generated code or apply transformations.
- Classification/regression experiments and advanced analysis runs are associated with dataset versions and recorded in project history.

## Demonstration data

The packaged gallery contains the original Olist Brazilian E-Commerce tables, UCI Bank Marketing full dataset, and UCI AI4I 2020 Predictive Maintenance dataset. Olist's eight included tables preserve their source grains and shared keys; its larger geolocation table is documented but omitted from copies. Bank Marketing supports subscription classification, with `duration` and `campaign` called out for leakage review. AI4I is synthetic and its failure-mode fields are identified as outcome leakage for machine-failure prediction. Sources, schemas, dimensions, licenses, quality facts, and SHA-256 checksums are recorded in `examples/datasets/README.md`. Gallery copies preserve exact source bytes as v1 and create a separate processed v2.

## Verification performed

The project test suite passed **17 tests** after adding the filter/KPI/export and dashboard panel workflows. Coverage includes chart generation and compatibility errors, consistent filtering and calculations, empty filtered results, date/numeric/category filters, report append/edit/reorder/remove, original-version preservation, type correction, project ownership, and loading/charting all three domain demo datasets without per-dataset code changes. JavaScript files for the EDA, dashboard and application workflows also passed `node --check` at that time. These are historical checks for the previous dataset revision; the replacement source data has separate integrity, relationship, gallery-copy and saved-chart tests.

During the code cleanup, the full current test suite passed **26 tests**. A separate startup smoke check returned HTTP 200 for `/api/health` and `/openapi.json` and registered 40 FastAPI routes. The smoke check used a temporary `PYBI_HOME`, so it did not open the normal project catalog. These checks do not establish live Supabase email delivery or a real Ollama Cloud request; those depend on external account configuration.

The tests use the `work313` environment. The run emitted a Starlette test-client deprecation warning and scikit-learn KMeans/Windows MKL warnings; none failed the tests. The application uses FastAPI's lifespan startup hook.

## Known limitations

- The categorical filter menu shows up to 100 frequent values for a field. The server can evaluate larger categorical selections submitted through the API, but the current UI does not paginate high-cardinality value lists.
- The filter panel exposes one filter per category, numeric and date field at a time. The backend supports composing multiple filter rules.
- The app is local-first. It does not provide cloud storage, collaborative editing or production deployment hardening.
- Import previews are held in process memory and are not durable across app restarts or shared between multiple workers.
- Supabase's built-in email sender is not reliable for repeated testing. Enable custom SMTP before testing sign-up and recovery flows. Local test mode remains available for feature demonstrations without email delivery.
- Live Supabase and Ollama Cloud behavior requires separately configured external credentials and was not verified by the local test suite.
