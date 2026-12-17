"use strict";

(function registerMachineLearningUI(global) {
  let modelRunsCache = [];

  const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);

  function renderBars(labels, values) {
    if (!values.length) return '<p class="muted">No values to chart.</p>';
    const width = 760, height = 260;
    const margin = { left: 36, right: 16, top: 16, bottom: 60 };
    const chartWidth = width - margin.left - margin.right;
    const chartHeight = height - margin.top - margin.bottom;
    const maximum = Math.max(...values.map(Number), 1);
    const slot = chartWidth / values.length;
    const bars = values.map((rawValue, index) => {
      const value = Number(rawValue) || 0;
      const barHeight = (value / maximum) * chartHeight;
      const x = margin.left + index * slot + slot * 0.16;
      const y = margin.top + chartHeight - barHeight;
      const label = String(labels[index] ?? "").slice(0, 12);
      return `<g><rect x="${x}" y="${y}" width="${slot * 0.68}" height="${barHeight}" rx="3" fill="#3B82F6"><title>${escapeHtml(labels[index])}: ${value}</title></rect><text x="${margin.left + index * slot + slot / 2}" y="${margin.top + chartHeight + 18}" text-anchor="middle" fill="#98a3b5" font-size="9">${escapeHtml(label)}</text></g>`;
    }).join("");
    return `<svg class="data-chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="Bar chart"><line x1="${margin.left}" y1="${margin.top + chartHeight}" x2="${width - margin.right}" y2="${margin.top + chartHeight}" stroke="#384153"/>${bars}</svg>`;
  }

  async function render(context) {
    const dataset = context.state.datasets.find((item) => item.id === context.state.datasetId);
    if (!context.state.projectId || !dataset) {
      context.content.innerHTML = context.empty(
        "Select a dataset first",
        "Experiments retain the project, dataset, and exact version context.",
        '<button class="btn primary" id="ml-to-data">Open Data Hub</button>'
      );
      document.querySelector("#ml-to-data")?.addEventListener("click", () => context.setPage("data"));
      return;
    }

    const versions = await context.api(`/api/datasets/${dataset.id}/versions`);
    let selectedVersion = versions.find((version) => version.id === dataset.active_version_id) || versions[0];
    let fields = selectedVersion?.schema?.map((field) => field.name) || dataset.schema.map((field) => field.name);
    const targetOptions = fields.map((field) => `<option value="${escapeHtml(field)}">${escapeHtml(field)}</option>`).join("");
    const featureOptions = fields.map((field) => `
      <label class="check-option"><input type="checkbox" value="${escapeHtml(field)}" data-ml-feature>
        <span>${escapeHtml(field)}</span></label>
    `).join("");

    context.content.innerHTML = context.heading(
      "MACHINE LEARNING STUDIO", escapeHtml(dataset.name),
      `Run models against an exact, immutable dataset version.`
    ) + `
      <div class="analysis-layout">
        <section class="panel">
          <div class="panel-title"><div><h2>Experiment builder</h2><p>Preprocessing is fitted only on training rows.</p></div></div>
          <div class="form-field"><label for="ml-version">Dataset version</label><select id="ml-version" class="select">${versions.map((version) => `<option value="${escapeHtml(version.id)}" ${version.id === selectedVersion?.id ? "selected" : ""}>${escapeHtml(version.label)} · ${Number(version.row_count).toLocaleString()} rows</option>`).join("")}</select></div>
          <div class="form-field"><label for="ml-name">Experiment name</label><input class="input" id="ml-name" value="${escapeHtml(dataset.name)} experiment"></div>
          <div class="form-field"><label for="ml-task">Task</label><select id="ml-task" class="select"><option value="classification">Classification</option><option value="regression">Regression</option></select></div>
          <div class="form-field"><label for="ml-target">Target</label><select id="ml-target" class="select">${targetOptions}</select></div>
          <div class="form-field"><label for="ml-algorithm">Algorithm</label><select id="ml-algorithm" class="select"></select></div>
          <div class="form-field"><label for="ml-test-size">Test set</label><select id="ml-test-size" class="select"><option value="0.2">20%</option><option value="0.25">25%</option><option value="0.3">30%</option></select></div>
          <div class="form-field"><label for="ml-cv-folds">Cross-validation</label><select id="ml-cv-folds" class="select"><option value="0">Off</option><option value="3">3 folds</option><option value="5" selected>5 folds</option><option value="10">10 folds</option></select></div>
          <details class="ml-preprocessing"><summary>Preprocessing options</summary><div class="form-field"><label for="ml-numeric-impute">Numeric missing values</label><select id="ml-numeric-impute" class="select"><option value="median">Median</option><option value="mean">Mean</option></select></div><div class="form-field"><label for="ml-category-impute">Categorical missing values</label><select id="ml-category-impute" class="select"><option value="most_frequent">Most frequent</option><option value="constant">Use “missing” category</option></select></div><div class="form-field"><label for="ml-scaling">Numeric scaling</label><select id="ml-scaling" class="select"><option value="standard">Standardization</option><option value="minmax">Min-max</option><option value="none">No scaling</option></select></div><p class="help">All preprocessing is fitted on training folds only; categorical values use one-hot encoding.</p></details>
          <div class="form-field"><label>Features</label><div class="check-list" data-ml-feature-list>${featureOptions}</div></div>
          <button class="btn primary" id="ml-run">Run experiment</button>
        </section>
        <section class="panel"><div class="panel-title"><div><h2>Evaluation</h2><p>Metrics use held-out test rows.</p></div></div><div id="ml-result" class="empty-state"><p>Configure a run to see test metrics.</p></div></section>
      </div>
      <section class="panel"><div class="panel-title"><div><h2>Experiment registry</h2><p>Runs retain version and source checksum. Select comparable runs to see visual comparisons.</p></div><button class="btn primary small" id="ml-compare" disabled>Compare selected</button></div><div id="ml-history" class="run-list">Loading…</div></section>
      <section class="panel ml-comparison-panel" id="ml-comparison-panel" hidden><div class="panel-title"><div><h2>Model comparison</h2><p id="ml-comparison-caption"></p></div><button class="icon-button" id="ml-comparison-close" aria-label="Close comparison">×</button></div><div id="ml-comparison"></div></section>
    `;

    const refreshVersionFields = () => {
      const version = versions.find((item) => item.id === document.querySelector("#ml-version").value);
      selectedVersion = version;
      const versionFields = version?.schema?.map((field) => field.name) || fields;
      document.querySelector("#ml-target").innerHTML = versionFields.map((field) => `<option value="${escapeHtml(field)}">${escapeHtml(field)}</option>`).join("");
      document.querySelector("[data-ml-feature-list]").innerHTML = versionFields.map((field) => `<label class="check-option"><input type="checkbox" value="${escapeHtml(field)}" data-ml-feature><span>${escapeHtml(field)}</span></label>`).join("");
      document.querySelectorAll("[data-ml-feature]").forEach((input) => input.addEventListener("change", () => { if (input.value === document.querySelector("#ml-target").value) input.checked = false; }));
      document.querySelector("#ml-target").dispatchEvent(new Event("change"));
    };
    document.querySelector("#ml-version").addEventListener("change", refreshVersionFields);
    const taskSelect = document.querySelector("#ml-task");
    const updateAlgorithms = () => {
      const choices = taskSelect.value === "classification"
        ? [["random_forest", "Random Forest"], ["logistic_regression", "Logistic Regression"], ["decision_tree", "Decision Tree"]]
        : [["random_forest", "Random Forest"], ["linear_regression", "Linear Regression"], ["decision_tree", "Decision Tree"]];
      document.querySelector("#ml-algorithm").innerHTML = choices.map(([value, label]) => `<option value="${value}">${label}</option>`).join("");
    };
    updateAlgorithms();
    taskSelect.addEventListener("change", updateAlgorithms);
    document.querySelector("#ml-target").addEventListener("change", (event) => {
      document.querySelectorAll("[data-ml-feature]").forEach((input) => {
        input.disabled = input.value === event.target.value;
        if (input.disabled) input.checked = false;
      });
    });
    document.querySelector("#ml-target").dispatchEvent(new Event("change"));
    refreshVersionFields();
    document.querySelector("#ml-run").addEventListener("click", (event) => runExperiment(context, dataset, event.currentTarget));
    document.querySelector("#ml-compare").addEventListener("click", () => compareSelected(context));
    document.querySelector("#ml-comparison-close").addEventListener("click", () => { document.querySelector("#ml-comparison-panel").hidden = true; });
    await loadHistory(context);
  }

  async function runExperiment(context, dataset, button) {
    const features = [...document.querySelectorAll("[data-ml-feature]:checked")].map((input) => input.value);
    if (!features.length) return context.toast("Select at least one feature", true);
    button.disabled = true;
    button.textContent = "Training…";

    try {
      const result = await context.api("/api/ml/runs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          project_id: context.state.projectId,
          dataset_id: dataset.id,
          version_id: document.querySelector("#ml-version").value,
          name: document.querySelector("#ml-name").value.trim() || "Experiment",
          task: document.querySelector("#ml-task").value,
          target: document.querySelector("#ml-target").value,
          features,
          algorithm: document.querySelector("#ml-algorithm").value,
          test_size: Number(document.querySelector("#ml-test-size").value),
          cross_validation_folds: Number(document.querySelector("#ml-cv-folds").value),
          numeric_imputation: document.querySelector("#ml-numeric-impute").value,
          categorical_imputation: document.querySelector("#ml-category-impute").value,
          scaling: document.querySelector("#ml-scaling").value,
        }),
      });
      document.querySelector("#ml-result").className = "analysis-result";
      document.querySelector("#ml-result").innerHTML = renderMetrics(result);
      await loadHistory(context);
      context.toast("Experiment completed and saved");
    } catch (error) {
      context.toast(error.message, true);
    } finally {
      button.disabled = false;
      button.textContent = "Run experiment";
    }
  }

  function renderMetrics(result) {
    const metricCards = Object.entries(result)
      .filter(([key, value]) => typeof value === "number" && !["train_rows", "test_rows", "rows_used", "feature_count", "test_size"].includes(key))
      .map(([key, value]) => `<div class="stat-card"><small>${escapeHtml(key.replaceAll("_", " "))}</small><strong>${Number(value).toLocaleString()}</strong></div>`)
      .join("");
    const confusion = result.confusion_matrix
      ? `<h3>Confusion matrix</h3>${renderConfusionMatrix(result.confusion_matrix, result.classes || [])}`
      : "";
    const crossValidation = result.cross_validation ? `<h3>${result.cross_validation.folds}-fold cross-validation · ${escapeHtml(result.cross_validation.metric)}</h3><div class="stats-row"><div class="stat-card"><small>Mean</small><strong>${result.cross_validation.mean}</strong></div><div class="stat-card"><small>Std dev</small><strong>${result.cross_validation.std}</strong></div></div>${renderBars(result.cross_validation.scores.map((_, index) => `Fold ${index + 1}`), result.cross_validation.scores)}` : "";
    const importance = result.feature_importance?.length ? `<h3>Feature importance (top 10)</h3>${renderBars(result.feature_importance.slice(0, 10).map((item) => item.feature), result.feature_importance.slice(0, 10).map((item) => item.importance))}` : "";
    const roc = result.roc_curve ? `<h3>ROC curve · AUC ${result.roc_auc}</h3>${renderLine(result.roc_curve.fpr, result.roc_curve.tpr)}` : "";
    const regression = result.actual_predicted ? `<h3>Actual vs predicted</h3>${renderScatter(result.actual_predicted, true)}<h3>Residuals vs predicted</h3>${renderScatter(result.residual_plot, false)}<h3>Residual distribution</h3>${renderBars(["negative", "near zero", "positive"], [result.residuals.filter((value) => value < -1).length, result.residuals.filter((value) => value >= -1 && value <= 1).length, result.residuals.filter((value) => value > 1).length])}` : "";
    return `<div class="stats-row">${metricCards}</div><p class="muted">${result.train_rows} training rows · ${result.test_rows} test rows · ${result.cross_validation_folds || 0} CV folds</p>${confusion}${roc}${regression}${crossValidation}${importance}`;
  }

  function renderLine(xValues, yValues) {
    if (!xValues?.length) return "";
    const width = 620, height = 260, padding = 24;
    const xs = xValues.map(Number), ys = yValues.map(Number);
    const xMin = Math.min(...xs), xRange = Math.max(...xs) - xMin || 1;
    const yMin = Math.min(...ys), yRange = Math.max(...ys) - yMin || 1;
    const points = xs.map((x, index) => `${padding + ((x - xMin) / xRange) * (width - 2 * padding)},${height - padding - ((ys[index] - yMin) / yRange) * (height - 2 * padding)}`).join(" ");
    return `<svg class="data-chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="Model evaluation plot"><polyline points="${points}" fill="none" stroke="#3B82F6" stroke-width="2"/><circle cx="${padding}" cy="${height - padding}" r="3" fill="#F59E0B"/><circle cx="${width - padding}" cy="${padding}" r="3" fill="#10B981"/></svg>`;
  }

  function renderScatter(pairs, diagonal) {
    if (!pairs?.length) return "";
    const width = 620, height = 260, padding = 24;
    const xValues = pairs.map((pair) => Number(pair[0]) || 0), yValues = pairs.map((pair) => Number(pair[1]) || 0);
    let xMin = Math.min(...xValues), xMax = Math.max(...xValues), yMin = Math.min(...yValues), yMax = Math.max(...yValues);
    if (diagonal) { xMin = yMin = Math.min(xMin, yMin); xMax = yMax = Math.max(xMax, yMax); }
    else { yMin = Math.min(yMin, 0); yMax = Math.max(yMax, 0); }
    const xRange = xMax - xMin || 1, yRange = yMax - yMin || 1;
    const point = (x, y) => `${padding + ((x - xMin) / xRange) * (width - 2 * padding)},${height - padding - ((y - yMin) / yRange) * (height - 2 * padding)}`;
    const dots = pairs.map(([x, y]) => { const [cx, cy] = point(x, y).split(","); return `<circle cx="${cx}" cy="${cy}" r="3" fill="#3B82F6" opacity=".55"/>`; }).join("");
    const [x1, y1] = point(xMin, diagonal ? xMin : 0).split(","), [x2, y2] = point(xMax, diagonal ? xMax : 0).split(",");
    return `<svg class="data-chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="${diagonal ? "Actual versus predicted scatter plot" : "Residuals versus predicted scatter plot"}>${diagonal ? `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#10B981" stroke-dasharray="5 4"/>` : `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#EF4444" stroke-dasharray="5 4"/>`}${dots}</svg>`;
  }

  async function loadHistory(context) {
    try {
      const runs = await context.api(`/api/projects/${context.state.projectId}/ml/runs`);
      modelRunsCache = runs;
      const container = document.querySelector("#ml-history");
      if (!container) return;
      container.innerHTML = runs.length ? runs.map((run) => `
        <div class="run-row"><label class="ml-run-select"><input type="checkbox" data-model-compare="${escapeHtml(run.id)}" aria-label="Select ${escapeHtml(run.name)} for comparison"></label><div><strong>${escapeHtml(run.name)}</strong>
          <small>${escapeHtml(run.task)} · ${escapeHtml(run.algorithm)} · ${new Date(run.created_at).toLocaleString()}</small>
          <small>Target ${escapeHtml(run.target)} · Version ${escapeHtml(run.version_id.slice(0, 8))} · ${escapeHtml(run.artifact_status)}</small></div>
          <button class="btn small" data-model-predict="${run.id}">Try prediction</button></div>
      `).join("") : '<p class="muted">No experiments in this project yet.</p>';
      const compareButton = document.querySelector("#ml-compare");
      const updateCompareButton = () => { if (compareButton) compareButton.disabled = document.querySelectorAll("[data-model-compare]:checked").length < 2; };
      document.querySelectorAll("[data-model-compare]").forEach((input) => input.addEventListener("change", updateCompareButton));
      updateCompareButton();
      document.querySelectorAll("[data-model-predict]").forEach((button) => {
        button.addEventListener("click", () => openPrediction(context, button.dataset.modelPredict));
      });
    } catch (error) {
      context.toast(error.message, true);
    }
  }

  function comparableMetricKeys(task) {
    return task === "classification"
      ? [["accuracy", "Accuracy", true], ["roc_auc", "ROC-AUC", true], ["f1_weighted", "Weighted F1", true], ["precision_weighted", "Weighted precision", true], ["recall_weighted", "Weighted recall", true]]
      : [["mae", "Mean absolute error", false], ["rmse", "Root mean squared error", false], ["r2", "R²", true]];
  }

  function renderConfusionMatrix(matrix, classes) {
    if (!matrix?.length) return "";
    const max = Math.max(1, ...matrix.flat());
    const headers = classes.map((label) => `<th>${escapeHtml(label)}</th>`).join("");
    const rows = matrix.map((row, index) => `<tr><th>${escapeHtml(classes[index] ?? index)}</th>${row.map((value, columnIndex) => {
      const intensity = Math.round(10 + (Number(value) / max) * 65);
      return `<td class="mono ml-confusion-cell" style="--cell-alpha:${intensity}%" title="Actual ${escapeHtml(classes[index] ?? index)} · predicted ${escapeHtml(classes[columnIndex] ?? columnIndex)}">${Number(value).toLocaleString()}</td>`;
    }).join("")}</tr>`).join("");
    return `<div class="table-wrap ml-confusion-wrap"><table class="ml-confusion"><thead><tr><th>Actual / predicted</th>${headers}</tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  function metricComparisonChart(runs, [key, label, higherIsBetter]) {
    const values = runs.map((run) => ({ run, value: run.metrics?.[key] == null ? Number.NaN : Number(run.metrics[key]) })).filter((entry) => Number.isFinite(entry.value));
    if (!values.length) return "";
    const best = values.reduce((winner, item) => (higherIsBetter ? item.value > winner.value : item.value < winner.value) ? item : winner, values[0]);
    const minimum = Math.min(...values.map((item) => item.value));
    const maximum = Math.max(...values.map((item) => item.value));
    const rows = values.map(({ run, value }) => {
      const score = maximum === minimum ? 100 : higherIsBetter
        ? (value - minimum) / (maximum - minimum) * 100
        : (maximum - value) / (maximum - minimum) * 100;
      const width = Math.max(8, score);
      const isBest = value === best.value;
      return `<div class="ml-metric-row"><span class="ml-model-label" title="${escapeHtml(run.name)}">${escapeHtml(run.name)}</span><div class="ml-metric-track"><i class="${isBest ? "is-best" : ""}" style="width:${width}%"></i></div><strong class="mono">${value.toLocaleString(undefined, { maximumFractionDigits: 4 })}</strong>${isBest ? '<span class="ml-best-tag">Best</span>' : ""}</div>`;
    }).join("");
    return `<article class="ml-metric-chart"><h3>${escapeHtml(label)} <small>${higherIsBetter ? "higher is better" : "lower is better"}</small></h3>${rows}</article>`;
  }

  function compareSelected(context) {
    const ids = [...document.querySelectorAll("[data-model-compare]:checked")].map((input) => input.dataset.modelCompare);
    const runs = ids.map((id) => modelRunsCache.find((run) => run.id === id)).filter(Boolean);
    if (runs.length < 2) return context.toast("Select at least two model runs.", true);
    const signature = (run) => JSON.stringify({ task: run.task, dataset_id: run.dataset_id, version_id: run.version_id, target: run.target, features: [...(run.features || [])].sort(), test_rows: run.metrics?.test_rows, test_size: run.test_size ?? run.metrics?.test_size ?? null, cross_validation_folds: run.metrics?.cross_validation_folds, preprocessing: run.metrics?.preprocessing_config });
    if (new Set(runs.map(signature)).size !== 1) return context.toast("Select runs with the same task, dataset version, target, features, test split, and preprocessing settings.", true);
    const task = runs[0].task;
    const charts = comparableMetricKeys(task).map((metric) => metricComparisonChart(runs, metric)).join("");
    const matrices = task === "classification" ? `<h3>Confusion matrices</h3><div class="ml-matrix-grid">${runs.filter((run) => run.metrics?.confusion_matrix).map((run) => `<article class="ml-matrix-card"><h4>${escapeHtml(run.name)} · ${escapeHtml(run.algorithm)}</h4>${renderConfusionMatrix(run.metrics.confusion_matrix, run.metrics.classes || [])}</article>`).join("")}</div>` : "";
    document.querySelector("#ml-comparison-caption").textContent = `${runs.length} runs · ${task} · same dataset version, target, features, and test rows`;
    document.querySelector("#ml-comparison").innerHTML = `<div class="ml-comparison-charts">${charts}</div>${matrices}<p class="muted ml-comparison-note">Metrics are calculated on each run’s held-out test set. Use identical experiment settings for a fair comparison.</p>`;
    document.querySelector("#ml-comparison-panel").hidden = false;
    document.querySelector("#ml-comparison-panel").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function openPrediction(context, runId) {
    context.showModal(
      "Try a prediction",
      "Enter rows as a JSON array using the model feature names.",
      `<div class="form-field"><label for="prediction-json">Input rows (JSON)</label><textarea id="prediction-json" class="textarea mono">[{"age": 35, "region": "north"}]</textarea></div><div id="prediction-result" class="muted"></div>`,
      '<button class="btn" data-close>Close</button><button class="btn primary" id="run-prediction">Predict</button>',
      true
    );
    document.querySelector("#run-prediction").addEventListener("click", async (event) => {
      let rows;
      try {
        rows = JSON.parse(document.querySelector("#prediction-json").value);
        if (!Array.isArray(rows)) throw new Error("Input must be a JSON array.");
      } catch (error) {
        return context.toast(error.message, true);
      }
      const button = event.currentTarget;
      button.disabled = true;
      button.textContent = "Predicting…";
      try {
        const result = await context.api(`/api/ml/runs/${runId}/predict`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ rows }),
        });
        document.querySelector("#prediction-result").innerHTML = `<strong>Predictions</strong><pre class="mono">${escapeHtml(JSON.stringify(result.predictions, null, 2))}</pre>`;
      } catch (error) {
        context.toast(error.message, true);
      } finally {
        button.disabled = false;
        button.textContent = "Predict";
      }
    });
  }

  global.PybiMLUI = { render };
})(window);
