"use strict";

(function registerPreparationUI(global) {
  const drafts = new Map();

  const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);

  const groups = {
    preparation: {
      title: "Data Preparation",
      description: "Clean data, resolve quality issues, and validate the result.",
      operations: [
        { id: "fill_missing", label: "Missing values", fields: [
          { key: "column", label: "Column (optional for row or column removal)", type: "column", optional: true },
          { key: "strategy", label: "Strategy", type: "select", value: "median", options: [
            ["drop_rows", "Remove rows with missing values"], ["drop_columns", "Remove columns by missingness"],
            ["constant", "Fill with a constant"], ["mean", "Fill with mean"], ["median", "Fill with median"],
            ["mode", "Fill with most frequent value"], ["ffill", "Forward fill"], ["bfill", "Backward fill"],
            ["interpolate", "Interpolate numeric values"], ["group_mean", "Group mean"],
            ["group_median", "Group median"], ["group_mode", "Group mode"], ["indicator", "Add missing indicator"],
          ] },
          { key: "value", label: "Constant fill value", type: "text" },
          { key: "threshold", label: "Drop column at missingness (%)", type: "number", value: 50, min: 0, max: 100 },
          { key: "group_column", label: "Group column", type: "column", optional: true },
          { key: "output", label: "Indicator column name", type: "text" },
        ] },
        { id: "drop_duplicates", label: "Duplicates", fields: [
          { key: "columns", label: "Compare these columns (blank means all)", type: "list" },
          { key: "keep", label: "Keep", type: "select", value: "first", options: [["first", "First row"], ["last", "Last row"], ["none", "Remove every duplicate"]] },
        ] },
        { id: "handle_outliers", label: "Outliers", fields: [
          { key: "column", label: "Numeric column", type: "column" },
          { key: "method", label: "Detection method", type: "select", value: "iqr", options: [["iqr", "IQR"], ["zscore", "Z-score"], ["modified_zscore", "Modified Z-score"], ["percentile", "Percentile bounds"]] },
          { key: "action", label: "Action", type: "select", value: "flag", options: [["flag", "Flag rows"], ["cap", "Cap values"], ["remove", "Remove rows"]] },
          { key: "cutoff", label: "Z-score cutoff", type: "number", value: 3, min: 0.1 },
          { key: "lower_percentile", label: "Lower percentile", type: "number", value: 1, min: 0, max: 49 },
          { key: "upper_percentile", label: "Upper percentile", type: "number", value: 99, min: 51, max: 100 },
          { key: "output", label: "Flag column name", type: "text" },
        ] },
        { id: "cast_type", label: "Data types", fields: [
          { key: "column", label: "Column", type: "column" },
          { key: "target", label: "Convert to", type: "select", value: "float", options: [["integer", "Integer"], ["float", "Float"], ["datetime", "Date/time"], ["category", "Category"], ["string", "String"], ["boolean", "Boolean"]] },
          { key: "errors", label: "Invalid values", type: "select", value: "coerce", options: [["coerce", "Convert invalid values to missing"], ["raise", "Reject the step"]] },
        ] },
        { id: "clean_text", label: "Text cleaning", fields: [
          { key: "column", label: "Text column", type: "column" },
          { key: "case", label: "Case", type: "select", value: "preserve", options: [["preserve", "Preserve"], ["lower", "Lowercase"], ["upper", "Uppercase"], ["title", "Title case"]] },
          { key: "trim", label: "Trim edges", type: "checkbox", value: true },
          { key: "collapse_spaces", label: "Collapse extra spaces", type: "checkbox", value: true },
          { key: "remove_punctuation", label: "Remove punctuation and symbols", type: "checkbox" },
          { key: "unicode_normalization", label: "Unicode normalization", type: "select", value: "NFC", options: [["NFC", "Canonical (NFC)"], ["NFKC", "Compatibility (NFKC)"], ["NFD", "Decomposed (NFD)"], ["NFKD", "Compatibility decomposed (NFKD)"]] },
          { key: "remove_accents", label: "Remove accents", type: "checkbox" },
          { key: "remove_pattern", label: "Remove matching text (regex, max 128 characters)", type: "text" },
          { key: "standardize_categories", label: "Standardize category casing and spacing", type: "checkbox" },
        ] },
        { id: "replace_values", label: "Replace values", fields: [
          { key: "column", label: "Column", type: "column" },
          { key: "mapping", label: 'Mapping JSON (example: {"algeria":"Algeria"})', type: "json", value: "{}" },
        ] },
        { id: "validate_range", label: "Validate ranges", fields: [
          { key: "column", label: "Numeric column", type: "column" },
          { key: "minimum", label: "Minimum", type: "number" }, { key: "maximum", label: "Maximum", type: "number" },
          { key: "action", label: "Invalid values", type: "select", value: "flag", options: [["flag", "Flag rows"], ["clip", "Clip to range"], ["missing", "Replace with missing"]] },
          { key: "output", label: "Flag column name", type: "text" },
        ] },
        { id: "manage_columns", label: "Columns", fields: [
          { key: "action", label: "Action", type: "select", value: "rename", options: [["rename", "Rename"], ["drop", "Drop"], ["keep", "Keep selected"], ["reorder", "Reorder"]] },
          { key: "from", label: "Column to rename", type: "column", optional: true },
          { key: "to", label: "New column name", type: "text" },
          { key: "columns", label: "Columns (comma separated)", type: "list" },
        ] },
        { id: "filter_rows", label: "Filter rows", fields: [
          { key: "column", label: "Column", type: "column" },
          { key: "operator", label: "Condition", type: "select", value: "equals", options: [["equals", "Equals"], ["not_equals", "Does not equal"], ["greater", "Greater than"], ["greater_equal", "At least"], ["less", "Less than"], ["less_equal", "At most"], ["contains", "Contains text"], ["starts_with", "Starts with"], ["ends_with", "Ends with"], ["is_missing", "Is missing"], ["not_missing", "Is not missing"], ["in", "Is in list"]] },
          { key: "value", label: "Value (comma separated for list)", type: "text" },
        ] },
        { id: "sort_rows", label: "Sort rows", fields: [
          { key: "columns", label: "Sort columns (comma separated)", type: "list" },
          { key: "direction", label: "Direction", type: "select", value: "ascending", options: [["ascending", "Ascending"], ["descending", "Descending"]] },
        ] },
        { id: "select_rows", label: "Select row range", fields: [
          { key: "start", label: "Start row (zero based)", type: "number", value: 0, min: 0 },
          { key: "end", label: "End row (exclusive)", type: "number", min: 1 },
        ] },
      ],
    },
    transformation: {
      title: "Data Transformation",
      description: "Scale, encode, reshape, aggregate, and engineer features for analysis.",
      operations: [
        { id: "scale", label: "Scale numeric values", fields: [
          { key: "columns", label: "Numeric columns (comma separated)", type: "list" },
          { key: "method", label: "Method", type: "select", value: "standard", options: [["minmax", "Min-max"], ["standard", "Standardization (Z-score)"], ["robust", "Robust scaling"], ["log", "Natural log"], ["sqrt", "Square root"], ["power", "Power (Yeo-Johnson)"], ["normalize", "Row normalization"]] },
          { key: "range_min", label: "Min-max output minimum", type: "number", value: 0 },
          { key: "range_max", label: "Min-max output maximum", type: "number", value: 1 },
        ] },
        { id: "bin", label: "Bin values", fields: [
          { key: "column", label: "Numeric column", type: "column" },
          { key: "output", label: "Output column", type: "text" },
          { key: "method", label: "Binning", type: "select", value: "equal_width", options: [["equal_width", "Equal width"], ["quantile", "Quantiles"]] },
          { key: "bins", label: "Number of bins", type: "number", value: 5, min: 2, max: 100 },
        ] },
        { id: "encode", label: "Encode categories", fields: [
          { key: "column", label: "Category column", type: "column" },
          { key: "method", label: "Encoding", type: "select", value: "one_hot", options: [["one_hot", "One-hot"], ["label", "Label"], ["ordinal", "Ordinal"], ["binary", "Binary"], ["frequency", "Frequency"]] },
          { key: "order", label: "Ordinal order (comma separated)", type: "list" },
          { key: "include_missing", label: "Add a missing-value category", type: "checkbox" },
          { key: "drop_first", label: "Drop first one-hot column", type: "checkbox" },
        ] },
        { id: "date_extract", label: "Date features", fields: [
          { key: "column", label: "Date column", type: "column" },
          { key: "parts", label: "Components (comma separated)", type: "list", value: "year,month,day,weekday" },
          { key: "output", label: "Output name (single component only)", type: "text" },
          { key: "reference_date", label: "Reference date for age (YYYY-MM-DD)", type: "text" },
        ] },
        { id: "derive", label: "Calculate a feature", fields: [
          { key: "output", label: "New feature name", type: "text" },
          { key: "left", label: "First numeric column", type: "column" },
          { key: "operation", label: "Calculation", type: "select", value: "subtract", options: [["add", "Add"], ["subtract", "Subtract"], ["multiply", "Multiply"], ["divide", "Divide"]] },
          { key: "right", label: "Second column (optional)", type: "column", optional: true },
          { key: "constant", label: "Or use a number", type: "number" },
        ] },
        { id: "derive_conditional", label: "Conditional feature", fields: [
          { key: "output", label: "New feature name", type: "text" },
          { key: "column", label: "Column to check", type: "column" },
          { key: "operator", label: "Condition", type: "select", value: "equals", options: [["equals", "Equals"], ["not_equals", "Does not equal"], ["greater", "Greater than"], ["greater_equal", "At least"], ["less", "Less than"], ["less_equal", "At most"], ["contains", "Contains text"], ["is_missing", "Is missing"], ["not_missing", "Is not missing"]] },
          { key: "condition_value", label: "Compare with", type: "text" },
          { key: "true_value", label: "Value when true", type: "text", value: "1" },
          { key: "false_value", label: "Value when false", type: "text", value: "0" },
        ] },
        { id: "text_feature", label: "Text features", fields: [
          { key: "column", label: "Text column", type: "column" },
          { key: "feature", label: "Operation", type: "select", value: "length", options: [["length", "Character length"], ["word_count", "Word count"], ["split_part", "Split field"], ["replace", "Replace text"], ["regex_extract", "Extract with regular expression"]] },
          { key: "output", label: "Output column", type: "text" },
          { key: "separator", label: "Split separator", type: "text", value: "," },
          { key: "part", label: "Split part (zero based)", type: "number", value: 0 },
          { key: "find", label: "Text to find", type: "text" }, { key: "replace", label: "Replace with", type: "text" },
          { key: "pattern", label: "Regular expression (max 128 characters)", type: "text" },
        ] },
        { id: "group_aggregate", label: "Group and aggregate", fields: [
          { key: "group_by", label: "Group columns (comma separated)", type: "list" },
          { key: "column", label: "Value column", type: "column" },
          { key: "aggregations", label: "Aggregations (comma separated)", type: "list", value: "sum,mean" },
        ] },
        { id: "melt", label: "Reshape wide to long", fields: [
          { key: "id_vars", label: "Identifier columns", type: "list" },
          { key: "value_vars", label: "Value columns", type: "list" },
          { key: "variable_name", label: "Variable column name", type: "text", value: "variable" },
          { key: "value_name", label: "Value column name", type: "text", value: "value" },
        ] },
        { id: "pivot", label: "Pivot long to wide", fields: [
          { key: "index", label: "Index columns", type: "list" },
          { key: "columns", label: "Pivot column", type: "column" },
          { key: "values", label: "Value column", type: "column" },
          { key: "aggregation", label: "Aggregate duplicates with", type: "select", value: "mean", options: [["sum", "Sum"], ["mean", "Mean"], ["median", "Median"], ["min", "Minimum"], ["max", "Maximum"], ["count", "Count"], ["first", "First"]] },
        ] },
        { id: "feature_select", label: "Feature selection", fields: [
          { key: "method", label: "Selection rule", type: "select", value: "constant", options: [["constant", "Remove constant columns"], ["low_variance", "Remove low-variance numeric columns"], ["high_correlation", "Remove highly correlated columns"]] },
          { key: "variance_threshold", label: "Variance threshold", type: "number", value: 0, min: 0 },
          { key: "threshold", label: "Correlation threshold", type: "number", value: 0.95, min: 0, max: 1, step: 0.01 },
        ] },
      ],
    },
  };

  const operationMap = Object.fromEntries(
    Object.values(groups).flatMap((group) => group.operations.map((operation) => [operation.id, operation]))
  );

  function pythonLiteral(value) {
    if (value === null || value === undefined) return "None";
    if (typeof value === "boolean") return value ? "True" : "False";
    if (typeof value === "number") return Number.isFinite(value) ? String(value) : "None";
    if (Array.isArray(value)) return `[${value.map(pythonLiteral).join(", ")}]`;
    if (typeof value === "object") {
      return `{${Object.entries(value).map(([key, item]) => `${pythonLiteral(key)}: ${pythonLiteral(item)}`).join(", ")}}`;
    }
    return JSON.stringify(String(value));
  }

  function getDraft(datasetId, activeVersionId) {
    if (!drafts.has(datasetId)) {
      drafts.set(datasetId, {
        workspace: "preparation",
        parentVersionId: activeVersionId,
        operations: [],
        redo: [],
        preview: null,
        description: "Processed dataset",
        selectedOperation: "fill_missing",
        selectedStepIndex: null,
        search: "",
      });
    }
    const draft = drafts.get(datasetId);
    if (!draft.parentVersionId) draft.parentVersionId = activeVersionId;
    return draft;
  }

  async function render(context) {
    const dataset = context.state.datasets.find((item) => item.id === context.state.datasetId);
    if (!context.state.projectId || !dataset) {
      context.content.innerHTML = context.heading(
        "DATA PREPARATION", "Choose a dataset", "Select a dataset version to begin a version-safe pipeline."
      ) + context.empty("No active dataset", "Import or select a dataset in the Data Hub.", '<button class="btn primary" id="prep-open-data">Open Data Hub</button>');
      document.querySelector("#prep-open-data")?.addEventListener("click", () => context.setPage("data"));
      return;
    }

    const draft = getDraft(dataset.id, dataset.active_version_id);
    context.content.innerHTML = context.heading(
      "DATA PREPARATION", escapeHtml(dataset.name),
      "Build a reproducible pipeline, preview its impact, and save the result as a new version."
    ) + '<div class="panel"><p class="muted">Loading dataset versions and pipeline history…</p></div>';

    try {
      const [versions, history, profile] = await Promise.all([
        context.api(`/api/datasets/${dataset.id}/versions`),
        context.api(`/api/datasets/${dataset.id}/pipeline/history`),
        context.api(`/api/datasets/${dataset.id}/profile?version_id=${encodeURIComponent(draft.parentVersionId || dataset.active_version_id)}`),
      ]);
      if (context.state.page !== "prep" || context.state.datasetId !== dataset.id) return;
      renderWorkspace(context, dataset, draft, versions, history, profile);
    } catch (error) {
      context.toast(error.message, true);
    }
  }

  function renderWorkspace(context, dataset, draft, versions, history, profile) {
    const versionOptions = versions.map((version) => `
      <option value="${escapeHtml(version.id)}" ${version.id === draft.parentVersionId ? "selected" : ""}>
        ${escapeHtml(version.label)} · ${Number(version.row_count).toLocaleString()} rows
      </option>
    `).join("");
    const tabs = Object.entries(groups).map(([key, group]) => `
      <button class="prep-tab ${draft.workspace === key ? "active" : ""}" data-prep-workspace="${key}">
        ${escapeHtml(key === "preparation" ? "Preparation" : "Transformation")} <span>${group.operations.length}</span>
      </button>
    `).join("");
    const sourceVersion = versions.find((version) => version.id === draft.parentVersionId) || versions[0];
    const sourceSchema = sourceVersion?.schema || dataset.schema;
    const category = groups[draft.workspace];
    const selectedOperation = category.operations.find((operation) => operation.id === draft.selectedOperation) || category.operations[0];
    draft.selectedOperation = selectedOperation.id;
    const selectedStep = Number.isInteger(draft.selectedStepIndex) ? draft.operations[draft.selectedStepIndex] : null;
    const descriptions = {
      fill_missing: "Fill or remove missing data", drop_duplicates: "Find and handle duplicate rows",
      handle_outliers: "Detect and manage unusual values", cast_type: "Convert columns to reliable types",
      clean_text: "Clean and standardize text", replace_values: "Replace inconsistent values",
      validate_range: "Flag or correct values outside a range", manage_columns: "Rename, reorder, keep, or drop columns",
      filter_rows: "Keep rows that match conditions", sort_rows: "Sort rows by selected columns",
      select_rows: "Select a row range", scale: "Scale numeric values", bin: "Turn numbers into intervals",
      encode: "Convert categories into numeric features", date_extract: "Extract date and time features",
      derive: "Create a feature from numeric columns", derive_conditional: "Create a feature from a condition", text_feature: "Create features from text",
      group_aggregate: "Group rows and calculate summaries", melt: "Reshape wide data into long format",
      pivot: "Reshape long data into wide format", feature_select: "Remove constant, low-variance, or correlated features",
    };
    const icons = { fill_missing: "◉", drop_duplicates: "▣", handle_outliers: "▥", cast_type: "Aa", clean_text: "Aa", replace_values: "⇄", validate_range: "✓", manage_columns: "▤", filter_rows: "↧", sort_rows: "↕", select_rows: "▤", scale: "↗", bin: "▥", encode: "◈", date_extract: "◷", derive: "ƒx", derive_conditional: "?ƒ", text_feature: "T", group_aggregate: "Σ", melt: "↘", pivot: "▦", feature_select: "⌁" };
    const searchTerm = draft.search.trim().toLowerCase();
    const filteredOperations = category.operations.filter((operation) =>
      `${operation.label} ${descriptions[operation.id]}`.toLowerCase().includes(searchTerm)
    );
    const catalog = filteredOperations.map((operation) => `
      <button class="prep-catalog-item ${operation.id === selectedOperation.id ? "active" : ""}" data-catalog-op="${operation.id}">
        <span class="prep-catalog-icon prep-icon-${operation.id}">${icons[operation.id] || "•"}</span>
        <span><strong>${escapeHtml(operation.label)}</strong><small>${escapeHtml(descriptions[operation.id] || "Configure this operation")}</small></span>
        <span class="prep-catalog-chevron">›</span>
      </button>
    `).join("") || '<p class="muted prep-catalog-empty">No operations match this search.</p>';

    context.content.innerHTML = context.heading(
      "DATA PREPARATION",
      escapeHtml(dataset.name),
      "Preparation improves quality; transformation reshapes values and features. Both preserve version provenance."
    ) + `
      <section class="prep-dataset-bar">
        <div class="prep-dataset-mark">▤</div>
        <div class="prep-dataset-title"><strong>${escapeHtml(dataset.name)}</strong><span>${Number(sourceVersion?.row_count || 0).toLocaleString()} rows · ${sourceVersion?.column_count || 0} columns · ${escapeHtml(sourceVersion?.label || "Source version")}</span></div>
        <span class="prep-ready"><i></i> Ready to work</span>
        <span class="prep-quality"><b>✓</b> Completeness: ${Math.max(0, 100 - Number(profile?.missing_percent || 0)).toFixed(1)}%</span>
        <div class="form-field prep-source"><label for="prep-source-version">Source version</label><select class="select" id="prep-source-version">${versionOptions}</select></div>
      </section>
      <div class="prep-workspace">
        <aside class="prep-catalog panel">
          <div class="prep-catalog-title"><span>▦</span><h2>Operation Catalog</h2></div>
          <label class="prep-search"><span>⌕</span><input id="prep-search" class="input" type="search" placeholder="Search operations..." value="${escapeHtml(draft.search)}"></label>
          <div class="prep-tabs">${tabs}</div>
          <div class="prep-catalog-list">${catalog}</div>
        </aside>
        <section class="prep-main panel">
          <div class="prep-pipeline-heading"><h2><span>◆</span> Your Pipeline <small>${draft.operations.length} step${draft.operations.length === 1 ? "" : "s"}</small></h2>
            <button class="btn small" id="prep-add-operation">＋ Add Operation</button></div>
          <div id="prep-step-list" class="prep-step-list"></div>
          <div class="prep-pipeline-controls">
            <button class="btn small" id="prep-undo" ${draft.operations.length ? "" : "disabled"}>↶ Undo</button>
            <button class="btn small" id="prep-redo" ${draft.redo.length ? "" : "disabled"}>↷ Redo</button>
            <button class="btn small" id="prep-reset" ${draft.operations.length ? "" : "disabled"}>Reset</button>
            <span class="prep-control-spacer"></span>
            <button class="btn small" id="prep-preview" ${draft.operations.length ? "" : "disabled"}>Refresh Preview</button>
            <button class="btn primary small" id="prep-save" ${draft.operations.length ? "" : "disabled"}>Save New Version</button>
          </div>
          <section class="prep-config-block">
            <div class="prep-section-heading"><span>⚙</span><div><h3>Configuration</h3><p>${escapeHtml(selectedOperation.label)} · ${escapeHtml(descriptions[selectedOperation.id])}</p></div></div>
            <div id="prep-operation-fields" class="prep-fields"></div>
            <div class="prep-config-footer"><div class="form-field prep-description"><label for="prep-description">Version description</label><input class="input" id="prep-description" maxlength="200" value="${escapeHtml(draft.description)}"></div>
              <button class="btn primary" id="prep-apply-operation">${selectedStep ? "Update Step" : "Apply"}</button></div>
          </section>
          <section id="prep-preview-panel" class="prep-results-slot"></section>
        </section>
      </div>
      <details class="code-inspector prep-code"><summary>Inspect generated Python code</summary><pre><code id="prep-generated-code">${escapeHtml(generatePython(draft.operations))}</code></pre><p class="help">Generated from the current pipeline. The preview does not execute this code.</p></details>
      <details class="panel prep-history-panel">
        <summary><strong>Execution history</strong><span>${history.length} saved run${history.length === 1 ? "" : "s"}</span></summary>
        <div class="prep-history-content">${renderHistory(history)}</div>
      </details>
    `;

    const stepList = document.querySelector("#prep-step-list");
    stepList.innerHTML = renderSteps(draft.operations);
    stepList.querySelectorAll("[data-step-edit]").forEach((button) => {
      button.addEventListener("click", () => {
        const index = Number(button.dataset.stepEdit);
        const step = draft.operations[index];
        const owner = Object.keys(groups).find((key) => groups[key].operations.some((operation) => operation.id === step.operation));
        draft.workspace = owner;
        draft.selectedOperation = step.operation;
        draft.selectedStepIndex = index;
        render(context);
      });
    });
    stepList.querySelectorAll("[data-step-remove]").forEach((button) => {
      button.addEventListener("click", () => {
        draft.operations.splice(Number(button.dataset.stepRemove), 1);
        draft.selectedStepIndex = null;
        draft.preview = null;
        render(context);
      });
    });

    document.querySelectorAll("[data-prep-workspace]").forEach((button) => {
      button.addEventListener("click", () => {
        draft.workspace = button.dataset.prepWorkspace;
        draft.selectedOperation = groups[draft.workspace].operations[0].id;
        draft.selectedStepIndex = null;
        draft.preview = null;
        render(context);
      });
    });
    document.querySelector("#prep-source-version").addEventListener("change", (event) => {
      draft.parentVersionId = event.target.value;
      draft.preview = null;
      render(context);
    });

    const fieldsContainer = document.querySelector("#prep-operation-fields");
    let selectedParams = { ...(selectedStep?.params || {}) };
    let activeFields = [];
    const drawFields = () => {
      activeFields = visibleFields(selectedOperation, selectedParams);
      fieldsContainer.innerHTML = activeFields.map((field) => renderField(field, sourceSchema, selectedParams)).join("");
    };
    drawFields();
    fieldsContainer.addEventListener("change", (event) => {
      if (event.target.tagName !== "SELECT") return;
      selectedParams = { ...selectedParams, ...readFields(activeFields) };
      drawFields();
    });
    document.querySelectorAll("[data-catalog-op]").forEach((button) => {
      button.addEventListener("click", () => {
        draft.selectedOperation = button.dataset.catalogOp;
        draft.selectedStepIndex = null;
        renderWorkspace(context, dataset, draft, versions, history, profile);
      });
    });
    document.querySelector("#prep-search").addEventListener("input", (event) => {
      draft.search = event.target.value;
      renderWorkspace(context, dataset, draft, versions, history, profile);
      const search = document.querySelector("#prep-search");
      search.focus();
      search.setSelectionRange(search.value.length, search.value.length);
    });
    document.querySelector("#prep-add-operation").addEventListener("click", () => {
      document.querySelector("#prep-search").focus();
      document.querySelector(".prep-catalog").scrollIntoView({ behavior: "smooth", block: "start" });
    });
    document.querySelector("#prep-apply-operation").addEventListener("click", async () => {
      try {
        const params = readFields(activeFields);
        const step = { operation: selectedOperation.id, params };
        if (Number.isInteger(draft.selectedStepIndex)) draft.operations[draft.selectedStepIndex] = step;
        else draft.operations.push(step);
        draft.selectedStepIndex = null;
        draft.redo = [];
        draft.preview = null;
        renderWorkspace(context, dataset, draft, versions, history, profile);
        await preview(context, dataset, draft);
      } catch (error) {
        context.toast(error.message, true);
      }
    });
    document.querySelector("#prep-undo").addEventListener("click", () => {
      if (draft.operations.length) draft.redo.push(draft.operations.pop());
      draft.selectedStepIndex = null;
      draft.preview = null;
      render(context);
    });
    document.querySelector("#prep-redo").addEventListener("click", () => {
      if (draft.redo.length) draft.operations.push(draft.redo.pop());
      draft.selectedStepIndex = null;
      draft.preview = null;
      render(context);
    });
    document.querySelector("#prep-reset").addEventListener("click", () => {
      draft.operations = [];
      draft.redo = [];
      draft.selectedStepIndex = null;
      draft.preview = null;
      render(context);
    });
    document.querySelector("#prep-description").addEventListener("input", (event) => {
      draft.description = event.target.value;
    });
    document.querySelector("#prep-preview").addEventListener("click", () => preview(context, dataset, draft));
    document.querySelector("#prep-save").addEventListener("click", () => saveVersion(context, dataset, draft));
    document.querySelectorAll("[data-run-reapply]").forEach((button) => {
      button.addEventListener("click", () => {
        const run = history.find((item) => item.id === button.dataset.runReapply);
        if (!run) return;
        draft.parentVersionId = run.input_version_id;
        draft.operations = run.operations;
        draft.redo = [];
        draft.preview = null;
        render(context);
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
    });
    document.querySelectorAll("[data-run-restore]").forEach((button) => {
      button.addEventListener("click", () => restoreVersion(context, dataset, button.dataset.runRestore));
    });
    drawPreview(draft.preview, draft);
  }

  function renderField(field, schema, values = {}) {
    const id = `prep-param-${field.key}`;
    const initial = values[field.key] ?? field.value ?? "";
    if (field.type === "checkbox") {
      return `<label class="check-option"><input id="${id}" type="checkbox" ${initial ? "checked" : ""}><span>${escapeHtml(field.label)}</span></label>`;
    }
    let control;
    if (field.type === "select") {
      control = `<select class="select" id="${id}">${field.options.map(([value, label]) => `<option value="${escapeHtml(value)}" ${String(value) === String(initial) ? "selected" : ""}>${escapeHtml(label)}</option>`).join("")}</select>`;
    } else if (field.type === "column") {
      const emptyOption = field.optional ? `<option value="">All columns / none</option>` : "";
      control = `<select class="select" id="${id}">${emptyOption}${schema.map((item) => `<option value="${escapeHtml(item.name)}" ${String(item.name) === String(initial) ? "selected" : ""}>${escapeHtml(item.name)}</option>`).join("")}</select>`;
    } else if (field.type === "json") {
      const jsonValue = typeof initial === "string" ? initial : JSON.stringify(initial, null, 2);
      control = `<textarea class="textarea mono" id="${id}">${escapeHtml(jsonValue)}</textarea>`;
    } else {
      const type = field.type === "number" ? "number" : "text";
      const range = field.type === "number" ? `min="${field.min ?? ""}" max="${field.max ?? ""}" step="${field.step ?? "any"}"` : "";
      const value = Array.isArray(initial) ? initial.join(", ") : initial;
      control = `<input class="input" id="${id}" type="${type}" value="${escapeHtml(value)}" ${range}>`;
    }
    return `<div class="form-field prep-parameter"><label for="${id}">${escapeHtml(field.label)}</label>${control}</div>`;
  }

  function visibleFields(operation, params) {
    const strategy = params.strategy;
    const action = params.action;
    const method = params.method;
    const feature = params.feature;
    const selectedParts = Array.isArray(params.parts) ? params.parts : String(params.parts || "").split(",").map((part) => part.trim()).filter(Boolean);
    return operation.fields.filter((field) => {
      if (operation.id === "fill_missing") {
        if (field.key === "value") return strategy === "constant";
        if (field.key === "threshold") return strategy === "drop_columns";
        if (field.key === "group_column") return strategy?.startsWith("group_");
        if (field.key === "output") return strategy === "indicator";
      }
      if (operation.id === "handle_outliers") {
        if (field.key === "cutoff") return method === "zscore" || method === "modified_zscore";
        if (field.key === "lower_percentile" || field.key === "upper_percentile") return method === "percentile";
        if (field.key === "output") return action === "flag";
      }
      if (operation.id === "validate_range" && field.key === "output") return action === "flag";
      if (operation.id === "manage_columns") {
        if (field.key === "from" || field.key === "to") return action === "rename";
        if (field.key === "columns") return action !== "rename";
      }
      if (operation.id === "filter_rows" && field.key === "value") return !["is_missing", "not_missing"].includes(params.operator);
      if (operation.id === "derive_conditional" && field.key === "condition_value") return !["is_missing", "not_missing"].includes(params.operator);
      if (operation.id === "scale") return !["range_min", "range_max"].includes(field.key) || method === "minmax";
      if (operation.id === "encode") {
        if (field.key === "order") return method === "ordinal";
        if (field.key === "include_missing" || field.key === "drop_first") return method === "one_hot";
      }
      if (operation.id === "date_extract") {
        if (field.key === "output" || field.key === "reference_date") return true;
      }
      if (operation.id === "text_feature") {
        if (field.key === "separator" || field.key === "part") return feature === "split_part";
        if (field.key === "find" || field.key === "replace") return feature === "replace";
        if (field.key === "pattern") return feature === "regex_extract";
      }
      if (operation.id === "feature_select") {
        if (field.key === "variance_threshold") return method === "low_variance";
        if (field.key === "threshold") return method === "high_correlation";
      }
      return true;
    });
  }

  function readFields(fields) {
    const params = {};
    for (const field of fields) {
      const element = document.getElementById(`prep-param-${field.key}`);
      if (field.type === "checkbox") {
        params[field.key] = element.checked;
      } else if (field.type === "json") {
        const value = element.value.trim();
        if (value) params[field.key] = JSON.parse(value);
      } else if (field.type === "list") {
        const values = element.value.split(",").map((value) => value.trim()).filter(Boolean);
        if (values.length) params[field.key] = values;
      } else if (field.type === "number") {
        if (element.value !== "") params[field.key] = Number(element.value);
      } else if (element.value !== "") {
        params[field.key] = element.value;
      }
    }
    return params;
  }

  function renderSteps(steps) {
    if (!steps.length) return '<p class="muted prep-no-steps">Add one or more steps to build a pipeline.</p>';
    return steps.map((step, index) => `
      <article class="prep-step ${index === steps.length - 1 ? "active" : ""}">
        <span class="prep-step-number">${index + 1}</span>
        <div class="prep-step-content"><strong>${escapeHtml(operationMap[step.operation]?.label || step.operation)}</strong>
          <small>${escapeHtml(summarizeStep(step))}</small></div>
        <button class="icon-button" title="Edit step" aria-label="Edit step ${index + 1}" data-step-edit="${index}">✎</button>
        <button class="icon-button" title="Remove step" aria-label="Remove step ${index + 1}" data-step-remove="${index}">×</button>
      </article>
    `).join("");
  }

  function summarizeStep({ operation, params = {} }) {
    const column = params.column || "";
    switch (operation) {
      case "fill_missing": return `${column || "all columns"} · ${params.strategy || "median"}`;
      case "drop_duplicates": return `${params.columns?.join(", ") || "all columns"} · keep ${params.keep || "first"}`;
      case "handle_outliers": return `${column} · ${params.method || "iqr"} · ${params.action || "flag"}`;
      case "cast_type": return `${column} → ${params.target || "float"}`;
      case "clean_text": return `${column} · ${params.case || "preserve"} case`;
      case "manage_columns": return `${params.action || "drop"} columns`;
      case "scale": return `${params.columns?.join(", ") || "selected columns"} · ${params.method || "standard"}`;
      case "bin": return `${column} · ${params.method || "equal_width"} · ${params.bins || 5} bins`;
      case "encode": return `${column} · ${params.method || "one_hot"}`;
      case "date_extract": return `${column} · ${params.parts?.join(", ") || "date parts"}`;
      case "derive": return `${params.output || "new feature"} · ${params.left || "column"} ${params.operation || "subtract"} ${params.right || params.constant || "0"}`;
      case "derive_conditional": return `${params.output || "new feature"} · ${params.column || "column"} ${params.operator || "equals"} ${params.condition_value ?? ""}`;
      case "text_feature": return `${column} · ${params.feature || "length"}`;
      case "filter_rows": return `${column} · ${params.operator || "equals"}`;
      case "sort_rows": return `${params.columns?.join(", ") || "selected columns"} · ${params.direction || "ascending"}`;
      case "group_aggregate": return `${params.group_by?.join(", ") || "groups"} · ${params.aggregations?.join(", ") || "aggregate"}`;
      default: return Object.entries(params).slice(0, 3).map(([key, value]) => `${key}: ${Array.isArray(value) ? value.join(", ") : value}`).join(" · ") || "Configured operation";
    }
  }

  function generatePython(operations) {
    if (!operations.length) return "# Add steps to see the generated pandas code.";
    const lines = ["import pandas as pd", "import numpy as np", "import unicodedata", "", "# df is loaded from the selected, immutable source version."];
    operations.forEach(({ operation, params }, index) => {
      const col = pythonLiteral(params.column);
      const cols = pythonLiteral(params.columns || []);
      lines.push(`\n# Step ${index + 1}: ${operationMap[operation]?.label || operation}`);
      switch (operation) {
        case "fill_missing":
          if (params.strategy === "drop_rows") lines.push(`df = df.dropna(subset=${params.column ? `[${col}]` : "None"})`);
          else if (params.strategy === "drop_columns") lines.push(`df = df.drop(columns=df.columns[df.isna().mean().mul(100).gt(${pythonLiteral(params.threshold ?? 50)})])`);
          else if (params.strategy === "constant") lines.push(`df[${col}] = df[${col}].fillna(${pythonLiteral(params.value ?? "")})`);
          else if (["mean", "median"].includes(params.strategy)) lines.push(`df[${col}] = df[${col}].fillna(df[${col}].${params.strategy}())`);
          else if (params.strategy === "mode") lines.push(`df[${col}] = df[${col}].fillna(df[${col}].mode().iloc[0])`);
          else if (["ffill", "bfill"].includes(params.strategy)) lines.push(`df[${col}] = df[${col}].${params.strategy}()`);
          else if (params.strategy === "interpolate") lines.push(`df[${col}] = df[${col}].interpolate(method="linear", limit_direction="both")`);
          else if (params.strategy === "indicator") lines.push(`df[${pythonLiteral(params.output || `${params.column}_was_missing`)}] = df[${col}].isna()`);
          else lines.push(`# ${params.strategy} uses the grouped statistics fitted on this source version.`);
          break;
        case "drop_duplicates": lines.push(`df = df.drop_duplicates(subset=${cols.length > 2 ? cols : "None"}, keep=${pythonLiteral(params.keep || "first")})`); break;
        case "cast_type":
          lines.push(params.target === "datetime"
            ? `df[${col}] = pd.to_datetime(df[${col}], errors=${pythonLiteral(params.errors || "coerce")})`
            : params.target === "integer" || params.target === "float"
              ? `df[${col}] = pd.to_numeric(df[${col}], errors=${pythonLiteral(params.errors || "coerce")}).astype(${pythonLiteral(params.target === "integer" ? "Int64" : "float64")})`
              : `df[${col}] = df[${col}].astype(${pythonLiteral(params.target || "string")})`);
          break;
        case "clean_text":
          lines.push(`df[${col}] = df[${col}].astype("string")`);
          if (params.trim !== false) lines.push(`df[${col}] = df[${col}].str.strip()`);
          if (params.collapse_spaces !== false) lines.push(`df[${col}] = df[${col}].str.replace(r"\\s+", " ", regex=True)`);
          if (params.case && params.case !== "preserve") lines.push(`df[${col}] = df[${col}].str.${params.case}()`);
          lines.push(`df[${col}] = df[${col}].map(lambda value: unicodedata.normalize(${pythonLiteral(params.unicode_normalization || "NFC")}, value) if pd.notna(value) else value)`);
          if (params.remove_accents) lines.push(`df[${col}] = df[${col}].map(lambda value: "".join(char for char in unicodedata.normalize("NFKD", value) if not unicodedata.combining(char)) if pd.notna(value) else value)`);
          if (params.remove_pattern) lines.push(`df[${col}] = df[${col}].str.replace(${pythonLiteral(params.remove_pattern)}, "", regex=True)`);
          if (params.standardize_categories) {
            const normalized = `__normalized_${String(params.column || "column").replace(/\W/g, "_")}`;
            const canonical = `__canonical_${String(params.column || "column").replace(/\W/g, "_")}`;
            lines.push(`${normalized} = df[${col}].astype("string").str.strip().str.replace(r"\\s+", " ", regex=True).str.casefold()`);
            lines.push(`${canonical} = df[${col}].groupby(${normalized}, dropna=True).agg(lambda values: values.value_counts().index[0])`);
            lines.push(`df[${col}] = ${normalized}.map(${canonical}).where(${normalized}.notna(), df[${col}])`);
          }
          break;
        case "replace_values": lines.push(`df[${col}] = df[${col}].replace(${pythonLiteral(params.mapping || {})})`); break;
        case "manage_columns":
          if (params.action === "rename") lines.push(`df = df.rename(columns={${pythonLiteral(params.from)}: ${pythonLiteral(params.to)}})`);
          else if (params.action === "drop") lines.push(`df = df.drop(columns=${cols})`);
          else if (params.action === "keep") lines.push(`df = df[${cols}]`);
          else lines.push(`df = df[${cols}]  # requested column order`);
          break;
        case "sort_rows": lines.push(`df = df.sort_values(${cols}, ascending=${params.direction !== "descending"}, kind="mergesort")`); break;
        case "select_rows": lines.push(`df = df.iloc[${pythonLiteral(params.start ?? 0)}:${pythonLiteral(params.end ?? "end")}]`); break;
        case "scale":
          if (params.method === "minmax") lines.push(`df[${cols}] = (df[${cols}] - df[${cols}].min()) / (df[${cols}].max() - df[${cols}].min()) * (${pythonLiteral(params.range_max ?? 1)} - ${pythonLiteral(params.range_min ?? 0)}) + ${pythonLiteral(params.range_min ?? 0)}`);
          else if (params.method === "standard") lines.push(`df[${cols}] = (df[${cols}] - df[${cols}].mean()) / df[${cols}].std(ddof=0)`);
          else if (params.method === "robust") lines.push(`df[${cols}] = (df[${cols}] - df[${cols}].median()) / (df[${cols}].quantile(.75) - df[${cols}].quantile(.25))`);
          else if (params.method === "log") lines.push(`df[${cols}] = np.log(df[${cols}])`);
          else if (params.method === "sqrt") lines.push(`df[${cols}] = np.sqrt(df[${cols}])`);
          else if (params.method === "normalize") lines.push(`df[${cols}] = df[${cols}].div(np.sqrt((df[${cols}] ** 2).sum(axis=1)), axis=0)`);
          else lines.push(`# Fit and apply a Yeo-Johnson PowerTransformer to ${params.columns || "the selected columns"}.`);
          break;
        case "bin": lines.push(params.method === "quantile"
          ? `df[${pythonLiteral(params.output || `${params.column}_band`)}] = pd.qcut(df[${col}], q=${pythonLiteral(params.bins || 5)}, duplicates="drop")`
          : `df[${pythonLiteral(params.output || `${params.column}_band`)}] = pd.cut(df[${col}], bins=${pythonLiteral(params.bins || 5)}, duplicates="drop")`); break;
        case "encode":
          if (params.method === "one_hot") lines.push(`df = pd.get_dummies(df, columns=[${col}], drop_first=${Boolean(params.drop_first)})`);
          else lines.push(`# ${params.method} encoding: fitted categories/frequencies are recorded with this version.`);
          break;
        case "date_extract": lines.push(`df[${pythonLiteral(params.column)}] = pd.to_datetime(df[${col}], errors="coerce")`); (params.parts || []).forEach((part) => lines.push(`df[${pythonLiteral(`${params.column}_${part}`)}] = df[${col}].dt.${part === "weekday" ? "dayofweek" : part} `)); break;
        case "derive": {
          const operator = { add: "+", subtract: "-", multiply: "*", divide: "/" }[params.operation] || "-";
          const right = params.right ? `df[${pythonLiteral(params.right)}]` : pythonLiteral(params.constant ?? 0);
          lines.push(`df[${pythonLiteral(params.output)}] = df[${pythonLiteral(params.left)}] ${operator} ${right}`);
          break;
        }
        case "derive_conditional": {
          const operand = `df[${pythonLiteral(params.column)}]`;
          const operators = { equals: "==", not_equals: "!=", greater: ">", greater_equal: ">=", less: "<", less_equal: "<=" };
          let condition;
          if (params.operator === "is_missing") condition = `${operand}.isna()`;
          else if (params.operator === "not_missing") condition = `${operand}.notna()`;
          else if (params.operator === "contains") condition = `${operand}.astype("string").str.contains(${pythonLiteral(params.condition_value || "")}, case=False, regex=False, na=False)`;
          else condition = `${operand} ${operators[params.operator] || "=="} ${pythonLiteral(params.condition_value || "")}`;
          lines.push(`df[${pythonLiteral(params.output)}] = np.where(${condition}, ${pythonLiteral(params.true_value ?? "1")}, ${pythonLiteral(params.false_value ?? "0")})`);
          break;
        }
        case "text_feature":
          if (params.feature === "length") lines.push(`df[${pythonLiteral(params.output || `${params.column}_length`)}] = df[${col}].astype("string").str.len()`);
          else if (params.feature === "word_count") lines.push(`df[${pythonLiteral(params.output || `${params.column}_word_count`)}] = df[${col}].astype("string").str.split().str.len()`);
          else if (params.feature === "replace") lines.push(`df[${pythonLiteral(params.output || `${params.column}_replace`)}] = df[${col}].astype("string").str.replace(${pythonLiteral(params.find)}, ${pythonLiteral(params.replace || "")}, regex=False)`);
          else lines.push(`# Apply ${params.feature || "split/extract"} to ${params.column || "the selected text column"}.`);
          break;
        case "group_aggregate": lines.push(`df = df.groupby(${pythonLiteral(params.group_by || [])}, dropna=False)[${pythonLiteral(params.column)}].agg(${pythonLiteral(params.aggregations || [])}).reset_index()`); break;
        case "melt": lines.push(`df = df.melt(id_vars=${pythonLiteral(params.id_vars || [])}, value_vars=${pythonLiteral(params.value_vars || [])}, var_name=${pythonLiteral(params.variable_name || "variable")}, value_name=${pythonLiteral(params.value_name || "value")})`); break;
        case "pivot": lines.push(`df = df.pivot_table(index=${pythonLiteral(params.index || [])}, columns=${pythonLiteral(params.columns)}, values=${pythonLiteral(params.values)}, aggfunc=${pythonLiteral(params.aggregation || "mean")}).reset_index()`); break;
        case "feature_select": lines.push(`# Apply ${params.method || "constant"} feature selection; fitted dropped columns are stored in pipeline history.`); break;
        case "handle_outliers": lines.push(`# Detect ${params.method || "iqr"} outliers in ${params.column || "the selected column"}; action: ${params.action || "flag"}.`); break;
        case "validate_range": lines.push(`# Validate ${params.column || "the selected numeric column"} against [${params.minimum ?? "-inf"}, ${params.maximum ?? "inf"}].`); break;
        case "filter_rows": lines.push(`# Filter df[${pythonLiteral(params.column)}] ${params.operator || "equals"} ${pythonLiteral(params.value)}.`); break;
        default: lines.push(`# ${operation}`);
      }
    });
    return lines.join("\n");
  }

  async function preview(context, dataset, draft) {
    const button = document.querySelector("#prep-preview");
    button.disabled = true;
    button.textContent = "Previewing…";
    try {
      draft.preview = await context.api(`/api/datasets/${dataset.id}/pipeline/preview`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ parent_version_id: draft.parentVersionId, operations: draft.operations }),
      });
      render(context);
    } catch (error) {
      button.disabled = false;
      button.textContent = "Preview pipeline";
      context.toast(error.message, true);
    }
  }

  async function saveVersion(context, dataset, draft) {
    const button = document.querySelector("#prep-save");
    button.disabled = true;
    button.textContent = "Saving version…";
    try {
      await context.api(`/api/datasets/${dataset.id}/versions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          parent_version_id: draft.parentVersionId,
          description: draft.description || "Processed dataset",
          operations: draft.operations,
        }),
      });
      context.state.datasets = await context.api(`/api/projects/${context.state.projectId}/datasets`);
      draft.operations = [];
      draft.redo = [];
      draft.preview = null;
      draft.parentVersionId = context.state.datasets.find((item) => item.id === dataset.id)?.active_version_id;
      context.toast("New version saved; source and history preserved");
      render(context);
    } catch (error) {
      button.disabled = false;
      button.textContent = "Save as new version";
      context.toast(error.message, true);
    }
  }

  function drawPreview(previewResult, draft) {
    const panel = document.querySelector("#prep-preview-panel");
    if (!panel) return;
    if (!previewResult) {
      panel.innerHTML = "";
      return;
    }
    const before = previewResult.before.quality;
    const after = previewResult.after.quality;
    const chartKinds = [
      ...(previewResult.visualizations.numeric.length ? ["numeric"] : []),
      ...(previewResult.visualizations.categorical.length ? ["categorical"] : []),
    ];
    const visualKind = chartKinds.includes(draft.visualizationKind) ? draft.visualizationKind : chartKinds[0];
    const charts = visualKind ? previewResult.visualizations[visualKind] : [];
    const chart = charts.find((item) => item.column === draft.visualizationColumn) || charts[0];
    draft.visualizationKind = visualKind;
    draft.visualizationColumn = chart?.column;
    panel.innerHTML = `
      <section class="prep-preview">
        <div class="panel-title"><div><h2>Live before / after preview</h2>
          <p>Showing up to ${previewResult.sample_limit} rows. The stored source remains unchanged.</p></div>
          <span class="tag original">Input ${escapeHtml(previewResult.input_version_id.slice(0, 8))}</span>
        </div>
        <div class="prep-preview-summary">
          <span>Rows <b>${Number(before.rows).toLocaleString()}</b> → <b>${Number(after.rows).toLocaleString()}</b></span>
          <span>Missing <b>${before.missing_percent}%</b> → <b>${after.missing_percent}%</b></span>
          <span>Duplicates <b>${Number(before.duplicate_rows).toLocaleString()}</b> → <b>${Number(after.duplicate_rows).toLocaleString()}</b></span>
        </div>
        <div class="prep-visual-panel">
          <div class="prep-visual-heading"><div><h3>Visual insights</h3><p>Compare the complete source and result datasets.</p></div>
            ${chart ? `<div class="prep-visual-controls">
              ${chartKinds.length > 1 ? `<select class="select" id="prep-visual-kind" aria-label="Visualization type"><option value="numeric" ${visualKind === "numeric" ? "selected" : ""}>Numeric distribution</option><option value="categorical" ${visualKind === "categorical" ? "selected" : ""}>Category counts</option></select>` : `<span>${visualKind === "numeric" ? "Numeric distribution" : "Category counts"}</span>`}
              <select class="select" id="prep-visual-column" aria-label="Visualization column">${charts.map((item) => `<option value="${escapeHtml(item.column)}" ${item.column === chart.column ? "selected" : ""}>${escapeHtml(item.column)}</option>`).join("")}</select>
            </div>` : ""}
          </div>
          ${chart ? `<div class="prep-chart-legend"><span><i class="prep-legend-before"></i> Before</span><span><i class="prep-legend-after"></i> After</span></div>
            ${visualKind === "numeric" ? renderHistogram(chart) : renderCategoryBars(chart)}`
            : '<div class="prep-no-visuals">This operation changes the dataset structure, so there are no shared columns to compare. Open the sample rows below to inspect the result.</div>'}
        </div>
        <details class="prep-sample-details"><summary>Inspect sample rows</summary>
          <div class="prep-preview-grid"><div><h3>Before</h3>${renderTable(previewResult.before.sample)}</div><div><h3>After</h3>${renderTable(previewResult.after.sample)}</div></div>
          ${previewResult.duplicate_groups ? `<div class="prep-duplicate-preview"><h3>Duplicate groups detected</h3><p>${previewResult.duplicate_groups.groups} group(s), ${previewResult.duplicate_groups.rows} row(s).</p>${renderTable(previewResult.duplicate_groups.sample)}</div>` : ""}
        </details>
      </section>
    `;
    document.querySelector("#prep-visual-kind")?.addEventListener("change", (event) => {
      draft.visualizationKind = event.target.value;
      draft.visualizationColumn = null;
      drawPreview(previewResult, draft);
    });
    document.querySelector("#prep-visual-column")?.addEventListener("change", (event) => {
      draft.visualizationColumn = event.target.value;
      drawPreview(previewResult, draft);
    });
  }

  function renderHistogram(chart) {
    const width = 720;
    const height = 230;
    const margin = { top: 12, right: 14, bottom: 40, left: 42 };
    const plotWidth = width - margin.left - margin.right;
    const plotHeight = height - margin.top - margin.bottom;
    const maxCount = Math.max(1, ...chart.before, ...chart.after);
    const groupWidth = plotWidth / chart.labels.length;
    const barWidth = Math.max(2, groupWidth * 0.34);
    const bars = chart.labels.map((label, index) => {
      const x = margin.left + index * groupWidth;
      const beforeHeight = (chart.before[index] / maxCount) * plotHeight;
      const afterHeight = (chart.after[index] / maxCount) * plotHeight;
      const labelMark = index % 2 === 0 || chart.labels.length < 7
        ? `<text x="${x + groupWidth / 2}" y="${height - 12}" text-anchor="middle">${escapeHtml(label)}</text>`
        : "";
      return `<rect x="${x + groupWidth * 0.12}" y="${margin.top + plotHeight - beforeHeight}" width="${barWidth}" height="${beforeHeight}" rx="2" fill="#3B82F6"><title>Before · ${escapeHtml(label)}: ${chart.before[index]}</title></rect>
        <rect x="${x + groupWidth * 0.52}" y="${margin.top + plotHeight - afterHeight}" width="${barWidth}" height="${afterHeight}" rx="2" fill="#10B981"><title>After · ${escapeHtml(label)}: ${chart.after[index]}</title></rect>${labelMark}`;
    }).join("");
    const grid = [0, 0.5, 1].map((fraction) => {
      const y = margin.top + plotHeight * fraction;
      const value = Math.round(maxCount * (1 - fraction));
      return `<line x1="${margin.left}" y1="${y}" x2="${width - margin.right}" y2="${y}" class="prep-chart-gridline"/><text x="${margin.left - 8}" y="${y + 4}" text-anchor="end">${value}</text>`;
    }).join("");
    return `<div class="prep-chart-scroll"><svg class="prep-histogram" viewBox="0 0 ${width} ${height}" role="img" aria-label="Before and after distribution for ${escapeHtml(chart.column)}">${grid}${bars}</svg></div>`;
  }

  function renderCategoryBars(chart) {
    const maxCount = Math.max(1, ...chart.before, ...chart.after);
    return `<div class="prep-category-chart">${chart.labels.map((label, index) => `
      <div class="prep-category-row"><span class="prep-category-label" title="${escapeHtml(label)}">${escapeHtml(label)}</span>
        <div class="prep-category-bars"><div><i class="prep-bar-before" style="width:${Math.max(1, chart.before[index] / maxCount * 100)}%"></i></div><small>${Number(chart.before[index]).toLocaleString()}</small>
          <div><i class="prep-bar-after" style="width:${Math.max(1, chart.after[index] / maxCount * 100)}%"></i></div><small>${Number(chart.after[index]).toLocaleString()}</small></div>
      </div>`).join("")}</div>`;
  }

  function renderTable(records) {
    if (!records.length) return '<p class="muted">No rows remain after these steps.</p>';
    const columns = Object.keys(records[0]);
    const headers = columns.map((column) => `<th>${escapeHtml(column)}</th>`).join("");
    const rows = records.map((record) => `<tr>${columns.map((column) => `<td>${escapeHtml(displayValue(record[column]))}</td>`).join("")}</tr>`).join("");
    return `<div class="table-wrap prep-table"><table><thead><tr>${headers}</tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  function displayValue(value) {
    if (value === null || value === undefined) return "—";
    if (typeof value === "object") return JSON.stringify(value);
    return String(value);
  }

  function renderHistory(history) {
    if (!history.length) return '<p class="muted">No saved preparation runs for this dataset.</p>';
    return `<div class="prep-history-list">${history.map((run) => `
      <article class="prep-history-row">
        <div><strong>${escapeHtml(run.status)}</strong><small>${new Date(run.created_at).toLocaleString()} · ${run.operations.length} step(s)</small>
          <small>Input ${escapeHtml(run.input_version_id.slice(0, 8))} → output ${escapeHtml(run.output_version_id.slice(0, 8))}</small></div>
        <div class="button-row"><button class="btn small" data-run-reapply="${run.id}">Reapply</button>
          <button class="btn small" data-run-restore="${run.input_version_id}">Restore input version</button></div>
      </article>
    `).join("")}</div>`;
  }

  async function restoreVersion(context, dataset, versionId) {
    try {
      await context.api(`/api/datasets/${dataset.id}/versions/${versionId}/activate`, { method: "POST" });
      context.state.datasets = await context.api(`/api/projects/${context.state.projectId}/datasets`);
      const draft = getDraft(dataset.id, context.state.datasets.find((item) => item.id === dataset.id)?.active_version_id);
      draft.parentVersionId = versionId;
      context.toast("Earlier version is active again");
      render(context);
    } catch (error) {
      context.toast(error.message, true);
    }
  }

  global.PybiPreparationUI = { render };
})(window);
