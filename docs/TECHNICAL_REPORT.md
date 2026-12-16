# PyBI Studio — Technical Report

## Purpose and architecture

PyBI Studio is a local web application for generic dataset import, quality inspection, cleaning, charting and reporting. FastAPI serves the REST API and Jinja-rendered application shell. The user interface is plain HTML, CSS and JavaScript; the analytical backend uses Pandas/NumPy and Plotly. SQLite stores project, dataset, version and report metadata. Dataset artifacts are kept as files below each project's local storage directory.

The app is dataset-independent: the interface builds field choices from the imported schema and semantic type inference. It does not need a Python code change when the input dataset or field names change. Dataset merging was explicitly excluded from this implementation.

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
- Saved multi-panel reports with chart configuration persistence, re-open, edit, remove and reorder functions. Report settings export as JSON.

## Demonstration data

Three deterministic synthetic datasets under `examples/datasets/` cover retail sales, student performance and industrial sensor readings. They intentionally exercise different names, data types and quality conditions. Run `python examples/generate_datasets.py` to reproduce them.

## Verification performed

The project test suite passed **17 tests** after adding the filter/KPI/export and dashboard panel workflows. Coverage includes chart generation and compatibility errors, consistent filtering and calculations, empty filtered results, date/numeric/category filters, report append/edit/reorder/remove, original-version preservation, type correction, project ownership, and loading/charting all three domain demo datasets without per-dataset code changes. JavaScript files for the EDA, dashboard and application workflows also passed `node --check`.

The tests use the `work313` environment. FastAPI emits a deprecation warning for the existing `on_event` startup hook, and Starlette warns that its current HTTPX test client interface will change; these warnings did not fail tests.

## Known limitations

- The categorical filter menu shows up to 100 frequent values for a field. The server can evaluate larger categorical selections submitted through the API, but the current UI does not paginate high-cardinality value lists.
- The filter panel exposes one filter per category, numeric and date field at a time. The backend supports composing multiple filter rules.
- The app is local-first. It does not provide cloud storage, collaborative editing or production deployment hardening.
- Supabase's built-in email sender is not reliable for repeated testing. Enable custom SMTP before testing sign-up and recovery flows. Local test mode remains available for feature demonstrations without email delivery.
- Dataset merging is excluded by project direction.
