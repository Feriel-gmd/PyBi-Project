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
      const [versions, history] = await Promise.all([
        context.api(`/api/datasets/${dataset.id}/versions`),
        context.api(`/api/datasets/${dataset.id}/pipeline/history`),
      ]);
      if (context.state.page !== "prep" || context.state.datasetId !== dataset.id) return;
      renderWorkspace(context, dataset, draft, versions, history);
    } catch (error) {
      context.toast(error.message, true);
    }
  }

  function renderWorkspace(context, dataset, draft, versions, history) {
    const versionOptions = versions.map((version) => `
      <option value="${escapeHtml(version.id)}" ${version.id === draft.parentVersionId ? "selected" : ""}>
        ${escapeHtml(version.label)} · ${Number(version.row_count).toLocaleString()} rows
      </option>
    `).join("");
    const tabs = Object.entries(groups).map(([key, group]) => `
      <button class="prep-tab ${draft.workspace === key ? "active" : ""}" data-prep-workspace="${key}">
        ${escapeHtml(group.title)}
      </button>
    `).join("");
    const sourceVersion = versions.find((version) => version.id === draft.parentVersionId) || versions[0];
    const sourceSchema = sourceVersion?.schema || dataset.schema;
    const category = groups[draft.workspace];
    const operationOptions = category.operations.map((operation) =>
      `<option value="${operation.id}">${escapeHtml(operation.label)}</option>`
    ).join("");

    context.content.innerHTML = context.heading(
      "DATA PREPARATION",
      escapeHtml(dataset.name),
      "Preparation improves quality; transformation reshapes values and features. Both preserve version provenance."
    ) + `
      <div class="panel prep-panel">
        <div class="prep-tabs">${tabs}</div>
        <div class="prep-intro">
          <div><h2>${escapeHtml(category.title)}</h2><p>${escapeHtml(category.description)}</p></div>
          <div class="form-field prep-source"><label for="prep-source-version">Source version</label>
            <select class="select" id="prep-source-version">${versionOptions}</select>
          </div>
        </div>
        <div class="prep-builder">
          <section class="prep-config">
            <div class="form-field"><label for="prep-operation">Add an operation</label>
              <select class="select" id="prep-operation">${operationOptions}</select>
            </div>
            <div id="prep-operation-fields" class="prep-fields"></div>
            <button class="btn primary" id="prep-add-step">＋ Add step</button>
          </section>
          <section class="prep-pipeline">
            <div class="panel-title"><div><h3>Pipeline steps (${draft.operations.length})</h3>
              <p>Steps run in order against the chosen source version.</p></div></div>
            <div id="prep-step-list" class="prep-step-list"></div>
            <div class="button-row prep-history-controls">
              <button class="btn small" id="prep-undo" ${draft.operations.length ? "" : "disabled"}>↶ Undo</button>
              <button class="btn small" id="prep-redo" ${draft.redo.length ? "" : "disabled"}>↷ Redo</button>
              <button class="btn small" id="prep-reset" ${draft.operations.length ? "" : "disabled"}>Reset</button>
            </div>
            <div class="form-field prep-description"><label for="prep-description">Version description</label>
              <input class="input" id="prep-description" maxlength="200" value="${escapeHtml(draft.description)}">
            </div>
            <div class="button-row prep-actions">
              <button class="btn" id="prep-preview" ${draft.operations.length ? "" : "disabled"}>Preview pipeline</button>
              <button class="btn primary" id="prep-save" ${draft.operations.length ? "" : "disabled"}>Save as new version</button>
            </div>
          </section>
        </div>
        <details class="code-inspector prep-code" ${draft.operations.length ? "" : ""}>
          <summary>Inspect generated Python code</summary>
          <pre><code id="prep-generated-code">${escapeHtml(generatePython(draft.operations))}</code></pre>
          <p class="help">Generated from the current pipeline. The preview does not execute this code.</p>
        </details>
      </div>
      <section id="prep-preview-panel"></section>
      <section class="panel prep-history-panel">
        <div class="panel-title"><div><h2>Execution history</h2><p>Each saved run records input and output versions, parameters, fitted settings, and quality metrics.</p></div></div>
        ${renderHistory(history)}
      </section>
    `;

    const stepList = document.querySelector("#prep-step-list");
    stepList.innerHTML = renderSteps(draft.operations);
    stepList.querySelectorAll("[data-step-remove]").forEach((button) => {
      button.addEventListener("click", () => {
        draft.operations.splice(Number(button.dataset.stepRemove), 1);
        draft.preview = null;
        render(context);
      });
    });

    document.querySelectorAll("[data-prep-workspace]").forEach((button) => {
      button.addEventListener("click", () => {
        draft.workspace = button.dataset.prepWorkspace;
        draft.preview = null;
        render(context);
      });
    });
    document.querySelector("#prep-source-version").addEventListener("change", (event) => {
      draft.parentVersionId = event.target.value;
      draft.preview = null;
      render(context);
    });

    const operationSelect = document.querySelector("#prep-operation");
    const fieldsContainer = document.querySelector("#prep-operation-fields");
    const drawFields = () => {
      const operation = operationMap[operationSelect.value];
      fieldsContainer.innerHTML = operation.fields.map((field) => renderField(field, sourceSchema)).join("");
    };
    operationSelect.addEventListener("change", drawFields);
    drawFields();

    document.querySelector("#prep-add-step").addEventListener("click", () => {
      try {
        const operation = operationMap[operationSelect.value];
        const params = readFields(operation.fields);
        draft.operations.push({ operation: operation.id, params });
        draft.redo = [];
        draft.preview = null;
        render(context);
      } catch (error) {
        context.toast(error.message, true);
      }
    });
    document.querySelector("#prep-undo").addEventListener("click", () => {
      if (draft.operations.length) draft.redo.push(draft.operations.pop());
      draft.preview = null;
      render(context);
    });
    document.querySelector("#prep-redo").addEventListener("click", () => {
      if (draft.redo.length) draft.operations.push(draft.redo.pop());
      draft.preview = null;
      render(context);
    });
    document.querySelector("#prep-reset").addEventListener("click", () => {
      draft.operations = [];
      draft.redo = [];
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
    drawPreview(draft.preview);
  }

  function renderField(field, schema) {
    const id = `prep-param-${field.key}`;
    const initial = field.value ?? "";
    if (field.type === "checkbox") {
      return `<label class="check-option"><input id="${id}" type="checkbox" ${field.value ? "checked" : ""}><span>${escapeHtml(field.label)}</span></label>`;
    }
    let control;
    if (field.type === "select") {
      control = `<select class="select" id="${id}">${field.options.map(([value, label]) => `<option value="${escapeHtml(value)}" ${String(value) === String(initial) ? "selected" : ""}>${escapeHtml(label)}</option>`).join("")}</select>`;
    } else if (field.type === "column") {
      const emptyOption = field.optional ? `<option value="">All columns / none</option>` : "";
      control = `<select class="select" id="${id}">${emptyOption}${schema.map((item) => `<option value="${escapeHtml(item.name)}">${escapeHtml(item.name)}</option>`).join("")}</select>`;
    } else if (field.type === "json") {
      control = `<textarea class="textarea mono" id="${id}">${escapeHtml(initial)}</textarea>`;
    } else {
      const type = field.type === "number" ? "number" : "text";
      const range = field.type === "number" ? `min="${field.min ?? ""}" max="${field.max ?? ""}" step="${field.step ?? "any"}"` : "";
      control = `<input class="input" id="${id}" type="${type}" value="${escapeHtml(initial)}" ${range}>`;
    }
    return `<div class="form-field prep-parameter"><label for="${id}">${escapeHtml(field.label)}</label>${control}</div>`;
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
      <article class="prep-step">
        <span class="prep-step-number">${index + 1}</span>
        <div class="prep-step-content"><strong>${escapeHtml(operationMap[step.operation]?.label || step.operation)}</strong>
          <small>${escapeHtml(JSON.stringify(step.params))}</small></div>
        <button class="icon-button" title="Remove step" aria-label="Remove step ${index + 1}" data-step-remove="${index}">×</button>
      </article>
    `).join("");
  }

  function generatePython(operations) {
    if (!operations.length) return "# Add steps to see the generated pandas code.";
    const lines = ["import pandas as pd", "import numpy as np", "", "# df is loaded from the selected, immutable source version."];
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

  function drawPreview(previewResult) {
    const panel = document.querySelector("#prep-preview-panel");
    if (!panel) return;
    if (!previewResult) {
      panel.innerHTML = "";
      return;
    }
    const before = previewResult.before.quality;
    const after = previewResult.after.quality;
    panel.innerHTML = `
      <section class="panel prep-preview">
        <div class="panel-title"><div><h2>Live before / after preview</h2>
          <p>Showing up to ${previewResult.sample_limit} rows. The stored source remains unchanged.</p></div>
          <span class="tag original">Input ${escapeHtml(previewResult.input_version_id.slice(0, 8))}</span>
        </div>
        <div class="prep-quality-grid">
          ${qualityCards("Before", before)}${qualityCards("After", after)}
        </div>
        <div class="prep-preview-grid">
          <div><h3>Before</h3>${renderTable(previewResult.before.sample)}</div>
          <div><h3>After</h3>${renderTable(previewResult.after.sample)}</div>
        </div>
        ${previewResult.duplicate_groups ? `
          <div class="prep-duplicate-preview">
            <h3>Duplicate groups detected</h3>
            <p>${previewResult.duplicate_groups.groups} group(s), ${previewResult.duplicate_groups.rows} row(s). Sample shown below.</p>
            ${renderTable(previewResult.duplicate_groups.sample)}
          </div>
        ` : ""}
      </section>
    `;
  }

  function qualityCards(label, quality) {
    return `<article class="prep-quality-card"><small>${label}</small>
      <strong>${Number(quality.rows).toLocaleString()} rows × ${quality.columns} columns</strong>
      <span>Missing ${quality.missing_percent}% · Duplicates ${Number(quality.duplicate_rows).toLocaleString()}</span>
    </article>`;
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
