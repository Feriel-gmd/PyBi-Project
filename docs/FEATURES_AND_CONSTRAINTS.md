# PyBI Studio: Features, Acceptance Criteria, and Constraints

## 1. Purpose and scope

PyBI Studio is a local-first business-intelligence and dataset-exploration application. A user imports tabular files into a project, profiles and prepares data, explores it with charts and filters, runs supported analyses, and saves project assets and version history.

The web interface is HTML, CSS, and JavaScript. FastAPI serves the interface and API; Pandas/NumPy and Plotly power data operations and charts; SQLite stores the local catalog and project metadata. Dataset artifacts are stored as files below the configured local storage directory (`PYBI_HOME`, or `storage/` by default).

This document describes the current product behavior and observable acceptance criteria. It is not a promise that every criterion has automated test coverage or that external services have been tested live. A known incomplete feature is called out in Section 5.

## 2. Feature inventory and acceptance criteria

### 2.1 Accounts and access control

**Capability**

- Supabase-backed account creation, sign-in, sign-out, email-verification callback, resend-verification, password recovery, and password reset.
- Workspace API calls require a validated bearer token by default. Projects are scoped to the authenticated user.
- New imports and archive imports are assigned to the signed-in project owner. Legacy projects with no owner are claimed by the first authenticated user who accesses the app.
- The frontend uses the Supabase publishable key; a Supabase secret or service-role key must remain server-side and is not required by this application.

**Acceptance criteria**

1. A user can create an account with a name, email, and matching password fields; the browser requires a password of at least 12 characters.
2. With email confirmation enabled, signup reports that confirmation is needed and the configured callback can return the user to the app after verification. With confirmation disabled, a valid session is checked before navigating to the workspace.
3. A valid user can sign in, see their account identity, sign out, request a recovery link, and set a new password through the configured Supabase flow.
4. Workspace API requests without a valid authenticated session are rejected. A user cannot read, change, export, or delete another user's project or its data through the ownership-checked routes.
5. Authentication works only when the Supabase URL, publishable key, redirect URLs, and provider email settings are configured correctly.

**Important ownership behavior**

- Temporary demo mode (`AUTH_REQUIRED = False`) uses the shared `local-test-user` identity. Demo-created project data does not automatically transfer to a Supabase account when authentication is switched back on.
- Projects whose owner is still `NULL` are claimed by the first authenticated user reaching the app. Back up or deliberately migrate shared local data before allowing multiple accounts to use the same catalog.

### 2.2 Project Hub and project lifecycle

**Capability**

- Create, list, search, open, rename, archive-export, archive-import, and confirmed-delete projects.
- Project cards summarize dataset and version counts and show local storage status.
- Project and dataset names are limited to 80 characters after whitespace normalization.
- The top-left PyBI-Studio brand button opens the Sample Projects gallery.

**Acceptance criteria**

1. A signed-in user can create a named project and see it in their Project Hub.
2. Searching the hub filters the user's projects by name; opening a project shows its datasets.
3. A project can be renamed, exported as an archive, or deleted only after an explicit confirmation.
4. The project list and project operations show only resources owned by the current account.

### 2.3 Dataset import and Data Hub

**Capability**

- Preview and import CSV, XLSX, and legacy XLS files. CSV input is attempted as UTF-8 with BOM, UTF-8, then Windows-1252; malformed CSV rows fail instead of being silently skipped.
- Excel preview exposes workbook sheets and selects a sheet for import. Multiple files can be staged together and added to an existing project or a newly created project.
- Preview includes dimensions, inferred schema, a sample of up to 12 rows, and a warning when formula-like text is detected.
- Duplicate source content is rejected when it is already present in the selected project (content checksum and selected sheet are compared).
- Imported source files are retained as immutable original version 1.

**Acceptance criteria**

1. A supported, readable file can be previewed before it is committed; unsupported, empty, malformed, or oversized files produce an explicit error.
2. A user can select the intended workbook sheet and confirm one or more preview tokens into a project.
3. The imported dataset appears in that project with its original filename, format, dimensions, schema, and original version.
4. Preview tokens are bound to their creating account; another account cannot confirm them.
5. Importing the same source and sheet again into the same project is rejected rather than silently duplicating the dataset.
6. Original files and prior versions remain unchanged when later preparation work is saved.

### 2.4 Schema inference, profiler, and data quality

**Capability**

- Each field has a stored name, pandas type, semantic type (numerical, categorical, or datetime), and missing-value count.
- Profiling reports row/column counts, completeness, missing cells, duplicate rows, distinct values, numeric summary statistics, categorical top values, and invalid-date counts/date ranges where applicable.
- EDA summarizes distributions and numerical correlations from the active dataset version.

**Acceptance criteria**

1. A user can inspect dimensions, field types, missingness, duplicate rows, and field-level summaries for a selected version.
2. Numeric fields expose available mean, median, standard deviation, minimum, and maximum values.
3. Date-like fields expose valid date bounds and a count of non-null values that cannot be parsed as dates.
4. Categorical fields expose frequent values; inferred types can be corrected through preparation operations.
5. Empty or constant columns do not cause the profiling or EDA response to fail.

### 2.5 Data preparation and transformation

**Capability**

The preparation workspace builds an ordered pipeline against a selected source version. It supports:

- Missing-value handling: drop rows/columns, constant fill, mean/median/mode, grouped mean/median/mode, forward/back fill, numeric interpolation, and missing-value indicators.
- Duplicate removal; numeric outlier handling; type conversion; text cleanup; value replacement; range validation.
- Column rename/reorder/keep/drop, row filtering/sorting, and row-range selection.
- Numeric scaling and binning; category encoding; date-part extraction; derived numeric and text features; grouped aggregation; wide/long reshaping; feature selection.
- Before/after preview, quality metrics, bounded data samples, visual summaries, operation history, and generated Python code for inspection.

**Acceptance criteria**

1. A user can choose a source version, configure an ordered pipeline, edit/remove steps, and preview the result before saving.
2. Preview reports the selected input version, before/after quality, and representative samples; it does not change stored data.
3. Invalid columns, incompatible types, invalid ranges, or unsupported operation settings produce a useful validation error.
4. Saving a valid pipeline creates a new immutable version with its parent version, schema, checksum, description, and preparation history; it does not overwrite the source.
5. The generated Python shown in the UI is informational. The preview does not execute this generated code; the backend applies its own validated operations.

### 2.6 Dataset versions, comparisons, and exports

**Capability**

- Versions form a parent-linked history. Users can inspect versions and activate a prior version.
- The app checks stored dataset artifacts against their SHA-256 checksums before reading them.
- Dataset-version comparison reports row/column counts, added/removed/shared fields, and row delta.
- Comparison of different datasets reports dimensions, missing and duplicate counts, shared field names, and fields not shared.
- Full and filtered exports are CSV. Formula-like text is prefixed in exported spreadsheet data to reduce formula-injection risk.

**Acceptance criteria**

1. A user can list versions, identify the active version, activate a valid prior version, and compare two versions.
2. A missing, unsafe, or checksum-mismatched artifact fails with a controlled error rather than being used.
3. Dataset comparison reports schema/quality summaries without merging or changing the compared datasets.
4. Export downloads the selected version or filtered rows as CSV while leaving stored artifacts unchanged.

### 2.7 EDA, visualization, filters, and KPIs

**Capability**

- Interactive bar, line, pie, scatter, histogram, box, and correlation heatmap charts.
- Chart configuration includes supported aggregation, optional grouping/color, title, axis labels, legend, and histogram bin count.
- Category, numeric-range, and date-range filters; KPI cards for count, sum, mean, minimum, maximum, and standard deviation.
- The filtered chart, KPI calculations, correlation matrix, table preview, and filtered CSV export use the same filtered rows.

**Acceptance criteria**

1. A user can select a dataset version, chart type, compatible fields, aggregation, and display options to build a chart.
2. Incompatible fields/settings return validation feedback; a valid empty filter result displays an empty-state message instead of a misleading chart.
3. Applying or clearing filters updates the chart, KPIs, correlation matrix, table preview, and filtered export consistently.
4. The preview displays a bounded sample while the summary metrics and export operate on all matching rows.
5. Charts can be saved into Dashboard Studio under a report name.

### 2.8 Dashboard Studio

**Capability**

- Saved reports contain chart panels and their dataset/version, chart configuration, filters, and KPIs.
- Saving another chart with the same report name appends a panel.
- Users can reopen reports, edit or remove panels, reorder panels, delete a report after confirming its name, and export report settings as JSON.

**Acceptance criteria**

1. Saving a chart creates a report or appends a panel to the same-named report in the selected project.
2. Reopening a report restores its saved panel configuration and data references.
3. Editing, removing, and reordering panels persists and is reflected when the report is reopened.
4. Report deletion requires the exact report name as confirmation.
5. Invalid panel ordering or oversized report configuration is rejected without corrupting the saved report.

### 2.9 Advanced analytics

**Capability**

- Numeric-only correlation, principal component analysis (PCA), K-means clustering, and Isolation Forest outlier analysis.
- Analysis history stores the method, project, dataset, source version, and source checksum.

**Acceptance criteria**

1. A user can select a supported method and numeric features, run the analysis, and see its result and saved run history.
2. Runs are tied to the source version and checksum used, even if a different dataset version is later activated.
3. Invalid, missing, or non-numeric feature selections return a controlled validation error.
4. PCA, clustering, correlation, and outlier results are reproducible for identical input and settings where the underlying method is seeded.

### 2.10 ML Studio

**Capability**

- Classification and regression with task-compatible logistic/linear regression, random forest, and decision tree models.
- Numeric features are imputed and scaled; categorical features are imputed and one-hot encoded inside a train/test pipeline.
- Held-out evaluation metrics, experiment registry, saved local model artifacts, and prediction against a saved experiment.

**Acceptance criteria**

1. A user can select a dataset version, target, one or more features, task, compatible algorithm, experiment name, and test-set size.
2. Training rejects a target that is missing or also selected as a feature, incompatible algorithms, unavailable columns, or fewer than 20 labeled rows.
3. Evaluation uses held-out rows and returns task-appropriate metrics and row counts.
4. A saved experiment records the input version/checksum and artifact checksum.
5. Predictions are produced only from a trusted, present, checksum-valid artifact; quarantined or invalid artifacts cannot be executed.

### 2.11 Project archives

**Capability**

- Export/import a project with datasets and versions, dashboards, analytical and preparation history, and model metadata/artifacts.
- Import validates archive paths, manifest structure, references, checksums, and archive resource bounds before committing the project.
- Imported projects are assigned to the importing account. Imported model artifacts are stored in quarantine and cannot be predicted with by default.

**Acceptance criteria**

1. A project archive can be exported by its owner and imported as a project without replacing an existing project.
2. Invalid, unsafe, oversized, duplicate-path, checksum-invalid, or unsupported archives are rejected without partially registering a project.
3. Imported datasets, versions, and saved analysis/report metadata preserve their project relationships.
4. Imported model files remain quarantined until an explicit, separately designed trust workflow exists.

### 2.12 PyBI Copilot

**Capability**

- Optional Ollama chat for general data questions or questions grounded in the selected, ownership-checked project/dataset.
- Dataset context includes schema, aggregate quality/EDA summaries, and recent preparation metrics; it excludes raw records and filesystem paths.
- Copilot is advisory and read-only; it cannot change datasets, run pipelines, train models, or save assets.

**Acceptance criteria**

1. With an available Ollama endpoint and model, a user can submit a message and receive a non-empty response.
2. Dataset context is built only after ownership checks and is limited to aggregate/summary information.
3. Copilot failures are presented as controlled errors without exposing provider response bodies or API keys.
4. The UI and system prompt make clear that recommendations do not execute actions.

### 2.13 Interface and accessibility behaviors

**Capability**

- Dark default theme with a light-theme toggle, responsive navigation, project search, status messages/toasts, and keyboard-accessible form controls.

**Acceptance criteria**

1. The workspace remains usable at narrow viewport widths and supports switching themes.
2. Form failures and asynchronous operation results are communicated visibly, including through live status regions where provided.
3. Selecting the top-left brand button opens the sample gallery; selecting a demo opens its profiler or full project workspace.

### 2.14 Preconfigured sample projects

**Capability**

- Signup initializes one separate, user-owned project for each packaged dataset: Retail Sales, Student Performance, and Industrial Sensors.
- Each copy contains the original source as version 1, a prepared version 2, a completed preparation-history record, a two-panel dashboard, and saved correlation, PCA, K-means, and Isolation Forest runs.
- The prepared version fills a missing value in one suitable field (median for numeric data, mode otherwise) and removes duplicate rows. Users can further prepare, rename, version, export, or delete their own copies.
- The checked-in CSV files act as the unchanged source templates. Different accounts receive different project and dataset IDs and separate storage files.

**Acceptance criteria**

1. A newly created account receives exactly three sample projects and is sent to the Sample Projects gallery after session validation. If email confirmation is enabled, this happens after the confirmation callback establishes a valid session.
2. The gallery shows each demo's dataset dimensions, version count, dashboard count, and saved analysis count, with actions to open the Profiler or full project.
3. Clicking the PyBI-Studio brand button opens the gallery. Returning sign-ins continue to land in their Project Hub.
4. Reopening the gallery is idempotent: it does not create duplicate copies for the same account.
5. A user's changes to a demo project affect only that account's copy. Another account retains its own original copy, and all packaged source CSV bytes remain unchanged.

## 3. Application constraints and limits

| Area | Current limit or behavior |
|---|---|
| Upload file types | CSV, XLSX, XLS only. |
| Individual dataset upload | 50 MiB maximum per file. |
| Multi-file confirmation | At most 20 preview tokens per confirmation. |
| Pending import previews | In-memory, server-process-wide cap of 100 tokens / 250 MiB; tokens expire after 30 minutes. A preview is not durable across restart and can fail across multiple workers/instances if requests reach different processes. |
| Import parsing | CSV tries UTF-8 BOM, UTF-8, then Windows-1252. Excel imports one selected sheet (first sheet by default), not an entire workbook as multiple datasets. |
| Dataset size | No separate row/column quota is configured. Processing loads data into memory, so practical capacity depends on available RAM, CPU, and disk; the 50 MiB compressed/input file limit does not guarantee a given row count will process quickly. |
| Pipeline | 1-20 steps per preview/save request. Version descriptions are at most 200 characters. |
| Preview samples | Import sample: up to 12 rows; preparation preview and EDA table: up to 50 rows. Profiling returns summaries rather than a row sample. Samples are not full-data exports. |
| EDA | EDA distributions/category choices are limited to the first 40 dataset fields; correlation output uses at most 20 numeric fields. The category selector offers up to 100 frequent values per field. |
| Chart request | At most 25 selected chart columns, 4-80 histogram bins, title up to 120 characters, axis labels up to 80 characters, at most 12 filters and 8 KPIs. |
| Dataset comparison | 2-8 dataset/version selections per comparison. |
| Dashboard | Each serialized dashboard configuration is limited to 100 KB; the reorder request supports up to 100 panel indices. |
| Advanced analytics | Numeric data only; at most 10,000 complete rows are analyzed. PCA returns coordinates for at most 500 rows; outlier row positions are capped at 300 in the response. |
| ML training | 1-40 feature columns; at least 20 labeled rows; test fraction 10%-40% through the API (the UI offers 20%, 25%, and 30%). Categorical one-hot encoding is capped at 100 categories per field. |
| Prediction | 1-500 rows per request. |
| Run histories | Analysis and ML run-history endpoints return at most the latest 100 runs. Preparation history returns at most the latest 100 runs. |
| Project archive upload | 250 MiB compressed maximum; 1 GiB expanded maximum; at most 5,000 ZIP members. An archive can contain at most 500 datasets and 1,000 versions per dataset, subject to the overall archive limits. |
| Copilot request | Message up to 6,000 characters; at most 12 prior history messages; context up to 12,000 characters; default provider timeout 90 seconds. |
| Copilot data destination | Default endpoint is local Ollama. If configured for a cloud endpoint/model, user prompts, recent chat history, and included aggregate dataset context are sent to that provider. Review provider terms before using sensitive data. |
| Sample projects | Three private project copies are initialized per account. They use local storage and therefore count toward that user's local project data; deleted copies are recreated from the packaged templates when the gallery is initialized again. |

## 4. Operational and security constraints

- **Local persistence:** SQLite metadata and project files live on the configured local filesystem. Supabase provides identity/session validation; it does not make project datasets cloud-hosted or synchronize them across devices.
- **Deployment scale:** This is a local-first application, not a collaborative multi-tenant SaaS deployment. There is no shared cloud object store, multi-user editing, distributed job queue, or distributed cache for import previews.
- **Backups:** Users/operators must back up the storage directory and database. Project archives provide a portable project-level export, but are not an automatic backup schedule.
- **Email delivery:** Confirmation and password recovery email availability depends on Supabase project settings, redirect allowlists, templates, and configured SMTP.
- **Model trust:** Joblib model artifacts can execute code when loaded. Artifacts imported from archives are therefore quarantined; do not bypass this trust boundary.
- **Provider trust:** Local Copilot is processed by the configured local Ollama service. A cloud Ollama endpoint receives request data as described above; PyBI cannot enforce that provider's retention or handling policy.
- **Statistical interpretation:** Charts and models are exploratory outputs, not proof of causation or production model validation. Train/test results depend on the dataset, split, feature choices, class balance, and assumptions of the selected algorithm.
- **No automatic data joining:** Dataset merging/joining is outside the current product scope. Dataset comparison reports differences but does not combine rows or columns.
- **Exports:** Dataset exports are CSV, not Excel. Dashboard configuration export is JSON; it is not a rendered PDF report.

## 5. Known incomplete behavior and non-goals

1. **Lineage & Reports page is currently incomplete.** The UI requests `GET /api/projects/{project_id}/lineage`, but there is no matching backend route in the current app. The page therefore cannot currently satisfy its intended acceptance criterion (displaying the project's version tree and exporting lineage JSON). Version history and checksums are available through other existing endpoints, but that does not make this page functional.
2. Project cards show placeholder dashes for visualization, dashboard, ML, and report counts; these are not live asset totals.
3. Project Explorer currently labels Models, Visualizations, Dashboards, and Reports as "Not yet available" placeholders.
4. Live Supabase account creation, confirmation/recovery email delivery, and a real Ollama provider call are external integration checks and have not been established by the local automated test suite.
5. Cloud hosting, team collaboration, role administration, dataset merging, arbitrary SQL, arbitrary Python execution, automatic scheduled refresh, and PDF report generation are not current features.

## 6. Release acceptance checklist

- [ ] Run the full automated test suite and resolve failures.
- [ ] Test signup, confirmation, sign-in, sign-out, recovery, and reset using the configured Supabase project and SMTP.
- [ ] Test two separate accounts and confirm that project, dataset, archive, analysis, ML, and Copilot context access remains owner-scoped.
- [ ] Exercise import limits, malformed CSV/Excel handling, duplicate import rejection, preview expiry, and multi-file confirmation.
- [ ] Confirm source immutability, version activation/comparison, pipeline preview/save/history, and CSV formula neutralization.
- [ ] Confirm all chart/filter/KPI/export outputs use the same filtered rows and dashboard edits persist after reload.
- [ ] Test advanced analysis and ML with compatible, incompatible, small, missing-value, and high-cardinality data.
- [ ] Confirm invalid archives are rejected atomically and imported models remain quarantined.
- [ ] Decide whether to implement or remove the incomplete Lineage & Reports page before calling the full feature set complete.
- [ ] Verify backup/restore procedures and document the intended deployment topology before using shared or production data.
