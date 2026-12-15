"use strict";

(function registerMachineLearningUI(global) {
  const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);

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

    const fields = dataset.schema.map((field) => field.name);
    const targetOptions = fields.map((field) => `<option value="${escapeHtml(field)}">${escapeHtml(field)}</option>`).join("");
    const featureOptions = fields.map((field) => `
      <label class="check-option"><input type="checkbox" value="${escapeHtml(field)}" data-ml-feature>
        <span>${escapeHtml(field)}</span></label>
    `).join("");

    context.content.innerHTML = context.heading(
      "MACHINE LEARNING STUDIO", escapeHtml(dataset.name),
      `Run models against version v${escapeHtml(dataset.active_version_number || 1)}.`
    ) + `
      <div class="analysis-layout">
        <section class="panel">
          <div class="panel-title"><div><h2>Experiment builder</h2><p>Preprocessing is fitted only on training rows.</p></div></div>
          <div class="form-field"><label for="ml-name">Experiment name</label><input class="input" id="ml-name" value="${escapeHtml(dataset.name)} experiment"></div>
          <div class="form-field"><label for="ml-task">Task</label><select id="ml-task" class="select"><option value="classification">Classification</option><option value="regression">Regression</option></select></div>
          <div class="form-field"><label for="ml-target">Target</label><select id="ml-target" class="select">${targetOptions}</select></div>
          <div class="form-field"><label for="ml-algorithm">Algorithm</label><select id="ml-algorithm" class="select"></select></div>
          <div class="form-field"><label for="ml-test-size">Test set</label><select id="ml-test-size" class="select"><option value="0.2">20%</option><option value="0.25">25%</option><option value="0.3">30%</option></select></div>
          <div class="form-field"><label>Features</label><div class="check-list">${featureOptions}</div></div>
          <button class="btn primary" id="ml-run">Run experiment</button>
        </section>
        <section class="panel"><div class="panel-title"><div><h2>Evaluation</h2><p>Metrics use held-out test rows.</p></div></div><div id="ml-result" class="empty-state"><p>Configure a run to see test metrics.</p></div></section>
      </div>
      <section class="panel"><div class="panel-title"><div><h2>Experiment registry</h2><p>Runs retain version and source checksum.</p></div></div><div id="ml-history" class="run-list">Loading…</div></section>
    `;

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
    document.querySelector("#ml-run").addEventListener("click", (event) => runExperiment(context, dataset, event.currentTarget));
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
          version_id: dataset.active_version_id,
          name: document.querySelector("#ml-name").value.trim() || "Experiment",
          task: document.querySelector("#ml-task").value,
          target: document.querySelector("#ml-target").value,
          features,
          algorithm: document.querySelector("#ml-algorithm").value,
          test_size: Number(document.querySelector("#ml-test-size").value),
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
      .filter(([key, value]) => typeof value === "number" && !["train_rows", "test_rows", "rows_used", "feature_count"].includes(key))
      .map(([key, value]) => `<div class="stat-card"><small>${escapeHtml(key.replaceAll("_", " "))}</small><strong>${Number(value).toLocaleString()}</strong></div>`)
      .join("");
    const confusion = result.confusion_matrix
      ? `<h3>Confusion matrix</h3><div class="table-wrap"><table><tbody>${result.confusion_matrix.map((row) => `<tr>${row.map((value) => `<td class="mono">${value}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`
      : "";
    return `<div class="stats-row">${metricCards}</div><p class="muted">${result.train_rows} training rows · ${result.test_rows} test rows</p>${confusion}`;
  }

  async function loadHistory(context) {
    try {
      const runs = await context.api(`/api/projects/${context.state.projectId}/ml/runs`);
      const container = document.querySelector("#ml-history");
      if (!container) return;
      container.innerHTML = runs.length ? runs.map((run) => `
        <div class="run-row"><div><strong>${escapeHtml(run.name)}</strong>
          <small>${escapeHtml(run.task)} · ${escapeHtml(run.algorithm)} · ${new Date(run.created_at).toLocaleString()}</small>
          <small>Version ${escapeHtml(run.version_id.slice(0, 8))} · ${escapeHtml(run.artifact_status)}</small></div>
          <button class="btn small" data-model-predict="${run.id}">Try prediction</button></div>
      `).join("") : '<p class="muted">No experiments in this project yet.</p>';
      document.querySelectorAll("[data-model-predict]").forEach((button) => {
        button.addEventListener("click", () => openPrediction(context, button.dataset.modelPredict));
      });
    } catch (error) {
      context.toast(error.message, true);
    }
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
