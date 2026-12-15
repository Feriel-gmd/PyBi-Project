"use strict";

(function (global) {
  const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);

  function renderBars(labels, values) {
    if (!values.length) return '<p class="muted">No values to chart.</p>';
    const width = 760;
    const height = 260;
    const margin = { left: 36, right: 16, top: 16, bottom: 60 };
    const chartWidth = width - margin.left - margin.right;
    const chartHeight = height - margin.top - margin.bottom;
    const maximum = Math.max(...values, 1);
    const slot = chartWidth / values.length;
    const bars = values.map((value, index) => {
      const barHeight = (value / maximum) * chartHeight;
      const x = margin.left + index * slot + slot * 0.16;
      const y = margin.top + chartHeight - barHeight;
      const label = String(labels[index] ?? "").slice(0, 12);
      return `<g><rect x="${x}" y="${y}" width="${slot * 0.68}" height="${barHeight}" rx="3" fill="#3B82F6"><title>${escapeHtml(labels[index])}: ${value}</title></rect><text x="${margin.left + index * slot + slot / 2}" y="${margin.top + chartHeight + 18}" text-anchor="middle" fill="#98a3b5" font-size="9">${escapeHtml(label)}</text></g>`;
    }).join("");
    return `<svg class="data-chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="Bar chart"><line x1="${margin.left}" y1="${margin.top + chartHeight}" x2="${width - margin.right}" y2="${margin.top + chartHeight}" stroke="#384153"/>${bars}</svg>`;
  }

  function activeDataset(context) {
    return context.state.datasets.find((dataset) => dataset.id === context.state.datasetId);
  }

  function showDataHub(context, pageTitle, description) {
    context.content.innerHTML = context.heading("DATA WORKSPACE", pageTitle, description) + context.empty(
      "Select a dataset first",
      "Open a project and choose a dataset from the Data Hub.",
      '<button class="btn primary" id="go-to-data">Open Data Hub</button>'
    );
    document.querySelector("#go-to-data")?.addEventListener("click", () => context.setPage("data"));
  }

  async function renderEda(context) {
    const dataset = activeDataset(context);
    if (!context.state.projectId || !dataset) {
      showDataHub(context, "EDA & Viz Studio", "Explore the active dataset and build charts.");
      return;
    }

    context.content.innerHTML = context.heading(
      "EDA & VIZ STUDIO", escapeHtml(dataset.name),
      `Active version v${escapeHtml(dataset.active_version_number || 1)}`
    ) + '<div class="panel"><p class="muted">Loading dataset distributions…</p></div>';

    try {
      const data = await context.api(`/api/datasets/${dataset.id}/eda?version_id=${encodeURIComponent(dataset.active_version_id)}`);
      if (context.state.page !== "eda") return;
      const columns = Object.keys(data.distributions);
      const options = columns.map((name) => `<option>${escapeHtml(name)}</option>`).join("");
      context.content.innerHTML = context.heading(
        "EDA & VIZ STUDIO", escapeHtml(dataset.name),
        `${Number(data.rows).toLocaleString()} rows · version ${escapeHtml(dataset.active_version_number || 1)}`
      ) + `
        <div class="stats-row">
          <div class="stat-card"><small>Rows</small><strong>${Number(data.rows).toLocaleString()}</strong></div>
          <div class="stat-card"><small>Numeric fields</small><strong>${data.numeric_columns.length}</strong></div>
          <div class="stat-card"><small>Categorical fields</small><strong>${data.categorical_columns.length}</strong></div>
          <div class="stat-card"><small>Active version</small><strong>v${escapeHtml(dataset.active_version_number || 1)}</strong></div>
        </div>
        <section class="panel">
          <div class="panel-title"><div><h2>Chart builder</h2><p>Inspect a field distribution and save it to a dashboard.</p></div></div>
          <div class="chart-controls">
            <div class="form-field"><label for="eda-column">Column</label><select id="eda-column" class="select">${options}</select></div>
            <div class="form-field"><label for="dashboard-name">Dashboard name</label><input id="dashboard-name" class="input" placeholder="Sales overview"></div>
            <button id="save-eda-chart" class="btn primary">Save chart</button>
          </div>
          <div id="eda-chart-panel" class="chart-panel"></div>
        </section>
        <section class="panel"><div class="panel-title"><div><h2>Numeric correlation</h2><p>Pearson correlation for numeric fields in this version.</p></div></div>${correlationTable(data.correlations)}</section>
      `;

      const select = document.querySelector("#eda-column");
      const draw = () => {
        const name = select.value;
        const distribution = data.distributions[name];
        document.querySelector("#eda-chart-panel").innerHTML = `
          <div class="panel-title"><div><h3>${escapeHtml(name)}</h3><p>${distribution.kind === "numeric" ? "Histogram" : "Most frequent values"}</p></div></div>
          ${renderBars(distribution.labels, distribution.values)}
        `;
      };
      select.addEventListener("change", draw);
      draw();

      document.querySelector("#save-eda-chart").addEventListener("click", async () => {
        const name = document.querySelector("#dashboard-name").value.trim();
        if (!name) return context.toast("Enter a dashboard name", true);
        const column = select.value;
        const distribution = data.distributions[column];
        try {
          await context.api("/api/dashboards", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              project_id: context.state.projectId,
              name,
              config: {
                dataset_id: dataset.id,
                version_id: data.version_id,
                column,
                chart_kind: distribution.kind,
                labels: distribution.labels,
                values: distribution.values,
              },
            }),
          });
          context.toast("Chart saved to Dashboard Studio");
          document.querySelector("#dashboard-name").value = "";
        } catch (error) {
          context.toast(error.message, true);
        }
      });
    } catch (error) {
      context.toast(error.message, true);
    }
  }

  function correlationTable(matrix) {
    const columns = Object.keys(matrix || {});
    if (columns.length < 2) return '<p class="muted">At least two numeric columns are needed.</p>';
    const header = columns.map((name) => `<th>${escapeHtml(name)}</th>`).join("");
    const rows = columns.map((row) => `<tr><th>${escapeHtml(row)}</th>${columns.map((col) => `<td class="mono">${Number(matrix[col]?.[row] || 0).toFixed(3)}</td>`).join("")}</tr>`).join("");
    return `<div class="table-wrap"><table><thead><tr><th></th>${header}</tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  async function compareSelections(context, selections) {
    if (selections.length < 2) return context.toast("Select at least two datasets", true);
    try {
      const result = await context.api("/api/compare", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          project_id: context.state.projectId,
          datasets: selections.map((item) => ({ dataset_id: item.datasetId, version_id: item.versionId || null })),
        }),
      });
      const rows = result.datasets.map((dataset) => `
        <tr><td>${escapeHtml(dataset.name)}</td><td><span class="version-pill">${escapeHtml(dataset.version)}</span></td>
        <td class="mono">${Number(dataset.rows).toLocaleString()}</td><td class="mono">${dataset.columns}</td>
        <td class="mono">${dataset.missing_cells}</td><td class="mono">${dataset.duplicate_rows}</td></tr>
      `).join("");
      context.showModal(
        "Compare selected datasets",
        "The datasets remain separate; this view compares their schema and quality summary.",
        `<div class="table-wrap"><table><thead><tr><th>Dataset</th><th>Version</th><th>Rows</th><th>Columns</th><th>Missing</th><th>Duplicates</th></tr></thead><tbody>${rows}</tbody></table></div>
        <div class="comparison-columns"><div><h3>Shared columns · ${result.shared_columns.length}</h3><p>${result.shared_columns.map(escapeHtml).join(", ") || "None"}</p></div>
        <div><h3>Columns not shared · ${result.columns_not_shared.length}</h3><p>${result.columns_not_shared.map(escapeHtml).join(", ") || "None"}</p></div></div>`,
        '<button class="btn" data-close>Close</button>'
      );
    } catch (error) {
      context.toast(error.message, true);
    }
  }

  async function renderAdvanced(context) {
    const dataset = activeDataset(context);
    if (!context.state.projectId || !dataset) return showDataHub(context, "Advanced Analytics", "Run analysis against a selected dataset version.");
    const features = dataset.schema.filter((field) => /int|float|decimal/i.test(field.type));
    const checks = features.map((field) => `<label class="check-option"><input type="checkbox" value="${escapeHtml(field.name)}" data-analysis-feature><span>${escapeHtml(field.name)}</span></label>`).join("");
    context.content.innerHTML = context.heading("ADVANCED ANALYTICS", escapeHtml(dataset.name), `Version-bound analysis · v${escapeHtml(dataset.active_version_number || 1)}`) + `
      <div class="analysis-layout">
        <section class="panel">
          <div class="panel-title"><div><h2>Analysis setup</h2><p>Numeric inputs · up to 10,000 rows.</p></div></div>
          <div class="form-field"><label for="analysis-method">Method</label><select id="analysis-method" class="select">
            <option value="correlation">Correlation</option><option value="pca">PCA</option><option value="kmeans">K-means</option><option value="outliers">Isolation Forest</option>
          </select></div>
          <div class="form-field" id="cluster-count-field" hidden><label for="cluster-count">Clusters</label><input id="cluster-count" class="input" type="number" min="2" max="10" value="3"></div>
          <div class="form-field"><label>Features (blank means all numeric)</label><div class="check-list">${checks || '<p class="muted">No numeric columns available.</p>'}</div></div>
          <button id="run-analysis" class="btn primary" ${features.length ? "" : "disabled"}>Run analysis</button>
        </section>
        <section class="panel"><div class="panel-title"><div><h2>Result</h2><p>Saved with version and checksum provenance.</p></div></div><div id="analysis-result" class="empty-state"><p>Choose a method to begin.</p></div></section>
      </div>
      <section class="panel"><div class="panel-title"><div><h2>Recent runs</h2><p>Source version remains fixed for each run.</p></div></div><div id="analysis-history" class="run-list">Loading…</div></section>
    `;

    const method = document.querySelector("#analysis-method");
    method.addEventListener("change", () => { document.querySelector("#cluster-count-field").hidden = method.value !== "kmeans"; });
    document.querySelector("#run-analysis").addEventListener("click", async (event) => {
      const button = event.currentTarget;
      button.disabled = true;
      button.textContent = "Running…";
      const selected = [...document.querySelectorAll("[data-analysis-feature]:checked")].map((input) => input.value);
      const parameters = method.value === "kmeans" ? { clusters: Number(document.querySelector("#cluster-count").value) || 3 } : {};
      try {
        const result = await context.api("/api/analytics/runs", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ project_id: context.state.projectId, dataset_id: dataset.id, version_id: dataset.active_version_id, method: method.value, features: selected, parameters }),
        });
        document.querySelector("#analysis-result").className = "analysis-result";
        document.querySelector("#analysis-result").innerHTML = renderAnalysisResult(result);
        await loadRunHistory(context);
        context.toast("Analysis completed and saved");
      } catch (error) {
        context.toast(error.message, true);
      } finally {
        button.disabled = false;
        button.textContent = "Run analysis";
      }
    });
    await loadRunHistory(context);
  }

  function renderAnalysisResult(result) {
    if (result.matrix) return correlationTable(result.matrix);
    if (result.counts) return `<div class="stats-row"><div class="stat-card"><small>Clusters</small><strong>${result.clusters}</strong></div><div class="stat-card"><small>Inertia</small><strong>${Number(result.inertia).toLocaleString()}</strong></div></div>${renderBars(Object.keys(result.counts), Object.values(result.counts))}`;
    if (result.explained_variance) return `<div class="stats-row">${result.explained_variance.map((value, index) => `<div class="stat-card"><small>Component ${index + 1}</small><strong>${(value * 100).toFixed(1)}%</strong></div>`).join("")}</div>`;
    if (result.outliers !== undefined) return `<div class="stats-row"><div class="stat-card"><small>Outliers</small><strong class="text-amber">${result.outliers}</strong></div><div class="stat-card"><small>Inliers</small><strong class="text-green">${result.inliers}</strong></div><div class="stat-card"><small>Rows used</small><strong>${result.rows_used}</strong></div></div><p class="muted">Outlier row positions are zero-based for this version.</p>`;
    return '<p class="muted">No result fields were returned.</p>';
  }

  async function loadRunHistory(context) {
    try {
      const runs = await context.api(`/api/projects/${context.state.projectId}/analytics/runs`);
      const container = document.querySelector("#analysis-history");
      if (!container) return;
      container.innerHTML = runs.length ? runs.map((run) => `<div class="run-row"><div><strong>${escapeHtml(run.kind)}</strong><small>${escapeHtml(run.result.version_id.slice(0, 8))} · ${new Date(run.created_at).toLocaleString()}</small></div><span class="version-pill">${escapeHtml(run.result.method)}</span></div>`).join("") : '<p class="muted">No saved analysis runs.</p>';
    } catch (error) {
      context.toast(error.message, true);
    }
  }

  async function renderLineage(context) {
    if (!context.state.projectId) return showDataHub(context, "Lineage & Reports", "Open a project to inspect dataset lineage.");
    try {
      const result = await context.api(`/api/projects/${context.state.projectId}/lineage`);
      const cards = result.datasets.map((dataset) => `
        <article class="lineage-dataset"><div class="lineage-heading"><span class="folder-icon">▤</span><div><strong>${escapeHtml(dataset.name)}</strong><small>${dataset.versions.length} version(s)</small></div></div>
        <div class="lineage-versions">${dataset.versions.map((version) => `<div class="lineage-version ${version.id === dataset.active_version_id ? "active" : ""}"><span class="version-pill">${escapeHtml(version.label)}</span><span class="tag ${version.kind === "original" ? "original" : "processed"}">${escapeHtml(version.kind)}</span>${version.parent_id ? `<span class="muted">Parent ${escapeHtml(version.parent_id.slice(0, 8))}</span>` : '<span class="text-green">Source</span>'}<small class="mono">SHA-256 ${escapeHtml(version.sha256.slice(0, 16))}…</small></div>`).join("")}</div></article>
      `).join("");
      context.content.innerHTML = context.heading("LINEAGE & REPORTS", "Dataset lineage", "Trace saved versions to their original import and checksums.", '<button class="btn" id="export-lineage">⇩ Export lineage JSON</button>') + (cards || context.empty("No datasets yet", "Import a dataset to start its lineage."));
      document.querySelector("#export-lineage")?.addEventListener("click", () => {
        const file = new Blob([JSON.stringify(result, null, 2)], { type: "application/json" });
        const url = URL.createObjectURL(file);
        const link = document.createElement("a");
        link.href = url;
        link.download = "pybi-lineage.json";
        link.click();
        URL.revokeObjectURL(url);
      });
    } catch (error) {
      context.toast(error.message, true);
    }
  }

  global.PybiAnalysisUI = { compareSelections, renderAdvanced, renderBars, renderEda, renderLineage };
})(window);
