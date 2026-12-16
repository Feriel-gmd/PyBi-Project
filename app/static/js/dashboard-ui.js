"use strict";

(function registerDashboardUI(global) {
  const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);

  function dashboardPanels(config) {
    if (Array.isArray(config.charts)) return config.charts;
    if (config.chart_config) {
      return [{
        dataset_id: config.dataset_id,
        version_id: config.version_id,
        chart_config: config.chart_config,
        filters: config.filters || [],
        kpis: config.kpis || [],
      }];
    }
    return [];
  }

  async function render(context) {
    const project = context.state.projects.find((item) => item.id === context.state.projectId);
    if (!project) {
      context.content.innerHTML = context.empty("Open a project first", "Dashboards belong to a local project.");
      return;
    }

    context.content.innerHTML = context.heading(
      "DASHBOARD STUDIO", escapeHtml(project.name), "Build reports from saved chart panels. Save charts with the same report name to group them."
    ) + '<div id="dashboard-list" class="dashboard-grid"><p class="muted">Loading reports…</p></div>';

    try {
      const dashboards = await context.api(`/api/projects/${project.id}/dashboards`);
      const list = document.querySelector("#dashboard-list");
      if (!list) return;
      list.innerHTML = dashboards.length
        ? dashboards.map((dashboard) => renderCard(dashboard)).join("")
        : context.empty("No saved reports", "Build a chart in EDA & Viz Studio and save it to a report.");

      document.querySelectorAll("[data-dashboard-open]").forEach((button) => {
        button.addEventListener("click", () => showDashboard(context, button.dataset.dashboardOpen));
      });
      document.querySelectorAll("[data-dashboard-build]").forEach((button) => {
        button.addEventListener("click", () => global.PybiReportBuilder.open(context, button.dataset.dashboardBuild));
      });
      document.querySelectorAll("[data-dashboard-delete]").forEach((button) => {
        button.addEventListener("click", () => confirmDelete(context, button.dataset.dashboardDelete));
      });
    } catch (error) {
      context.toast(error.message, true);
    }
  }

  function renderCard(dashboard) {
    const count = dashboardPanels(dashboard.config).length;
    return `
      <article class="panel dashboard-card">
        <div class="panel-title"><div><h2>${escapeHtml(dashboard.name)}</h2>
          <p>${count} chart panel${count === 1 ? "" : "s"} · Updated ${new Date(dashboard.updated_at).toLocaleString()}</p></div>
          <span class="tag original">Saved report</span>
        </div>
        <div class="button-row"><button class="btn small primary" data-dashboard-open="${dashboard.id}">Open report</button>
          <button class="btn small" data-dashboard-build="${dashboard.id}">Build PDF / PowerPoint</button>
          <button class="btn small danger" data-dashboard-delete="${dashboard.id}">Delete report</button></div>
      </article>
    `;
  }

  async function showDashboard(context, dashboardId) {
    try {
      const dashboard = await context.api(`/api/dashboards/${dashboardId}`);
      const panels = dashboardPanels(dashboard.config);
      const panelEda = await Promise.all(panels.map((panel) => context.api(`/api/datasets/${panel.dataset_id}/eda?version_id=${encodeURIComponent(panel.version_id || "")}`)));
      const fieldMaps = panelEda.map((item) => new Map((item.fields || []).map((field) => [field.name, field.semantic_type])));
      const commonNames = fieldMaps.length ? [...fieldMaps[0].keys()].filter((name) => fieldMaps.every((fields) => fields.has(name))) : [];
      const commonType = (type) => commonNames.filter((name) => fieldMaps[0].get(name) === type && fieldMaps.every((fields) => fields.get(name) === type));
      const commonCategories = commonType("categorical");
      const commonNumerics = commonType("numerical");
      const commonDates = commonType("datetime");
      const panelMarkup = panels.map((panel, index) => {
        const config = panel.chart_config || {};
        return `
          <section class="panel report-chart-panel" data-report-panel="${index}">
            <div class="panel-title"><div><h3>${escapeHtml(config.title || config.chart_type || `Chart ${index + 1}`)}</h3>
              <p>${escapeHtml(config.chart_type || "chart")} · dataset ${escapeHtml((panel.dataset_id || "").slice(0, 8))} · v${escapeHtml(panel.version_id || "active")}</p></div>
              <div class="button-row">
                <button class="btn small" data-chart-up="${index}" ${index === 0 ? "disabled" : ""} aria-label="Move chart up">↑</button>
                <button class="btn small" data-chart-down="${index}" ${index === panels.length - 1 ? "disabled" : ""} aria-label="Move chart down">↓</button>
                <button class="btn small" data-chart-edit="${index}">Edit</button>
                <button class="btn small danger" data-chart-remove="${index}">Remove</button>
                <button class="btn small" data-chart-export="${index}">Export filtered CSV</button>
              </div>
            </div>
            <div class="report-kpis" id="report-kpis-${index}"></div>
            <div class="viz-plotly-box" id="report-plot-${index}"></div>
          </section>
        `;
      }).join("") || '<p class="muted">This report has no chart panels. Add a chart in EDA & Viz Studio.</p>';

      context.showModal(
        dashboard.name,
        `${panels.length} saved chart panel${panels.length === 1 ? "" : "s"}`,
        `<section class="panel dashboard-global-filters"><div class="panel-title"><div><h3>Dashboard filters</h3><p>Apply shared category, numeric, and date filters to every compatible chart.</p></div><div class="button-row"><label for="dashboard-layout-columns">Layout</label><select id="dashboard-layout-columns" class="select"><option value="1" ${Number(dashboard.config.layout_columns || 1) === 1 ? "selected" : ""}>1 column</option><option value="2" ${Number(dashboard.config.layout_columns || 1) === 2 ? "selected" : ""}>2 columns</option><option value="3" ${Number(dashboard.config.layout_columns || 1) === 3 ? "selected" : ""}>3 columns</option></select></div></div><div class="viz-filter-grid">
          <div class="form-field"><label for="dash-filter-category">Category</label><select id="dash-filter-category" class="select"><option value="">No category filter</option>${commonCategories.map((name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`).join("")}</select><select id="dash-filter-category-values" class="select" multiple size="3" aria-label="Category values"></select></div>
          <div class="form-field"><label for="dash-filter-number">Numeric range</label><select id="dash-filter-number" class="select"><option value="">No numeric filter</option>${commonNumerics.map((name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`).join("")}</select><div class="viz-filter-bounds"><input id="dash-filter-min" class="input" type="number" step="any" placeholder="Minimum"><input id="dash-filter-max" class="input" type="number" step="any" placeholder="Maximum"></div></div>
          <div class="form-field"><label for="dash-filter-date">Date range</label><select id="dash-filter-date" class="select"><option value="">No date filter</option>${commonDates.map((name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`).join("")}</select><div class="viz-filter-bounds"><input id="dash-filter-start" class="input" type="date"><input id="dash-filter-end" class="input" type="date"></div></div>
          <div class="button-row"><button class="btn primary" id="dash-filter-apply">Apply dashboard filters</button><button class="btn" id="dash-filter-clear">Clear</button></div></div></section><div class="report-panel-list" style="--dashboard-columns:${Math.max(1, Math.min(3, Number(dashboard.config.layout_columns || 1)))}">${panelMarkup}</div>`,
        '<button class="btn" data-report-export>Export report settings</button><button class="btn primary" data-report-build>Build PDF / PowerPoint</button><button class="btn" data-close>Close</button>',
        false
      );

      async function renderPanels(globalFilters = []) {
      for (const [index, panel] of panels.entries()) {
        const chartConfig = {
          ...(panel.chart_config || {}),
          version_id: panel.version_id || panel.chart_config?.version_id,
          filters: [...(panel.filters || []), ...globalFilters.filter((filter) => fieldMaps[index]?.has(filter.column))],
          kpis: panel.kpis || [],
        };
        const chartBox = document.querySelector(`#report-plot-${index}`);
        const kpiBox = document.querySelector(`#report-kpis-${index}`);
        try {
          const result = await context.api(`/api/datasets/${panel.dataset_id}/charts`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(chartConfig),
          });
          if (result.figure && global.Plotly?.newPlot) {
            global.Plotly.newPlot(chartBox, result.figure.data || [], result.figure.layout || {}, {
              responsive: true,
              displaylogo: false,
              modeBarButtonsToRemove: ["lasso2d", "select2d"],
            });
          } else {
            chartBox.innerHTML = `<p class="muted">${escapeHtml(result.empty_message || "Chart unavailable.")}</p>`;
          }
          kpiBox.innerHTML = (result.kpis || []).map((kpi) => `
            <div class="stat-card"><small>${escapeHtml(kpi.label)}</small><strong>${kpi.value == null ? "—" : Number(kpi.value).toLocaleString(undefined, { maximumFractionDigits: 3 })}</strong></div>
          `).join("");
        } catch (error) {
          chartBox.innerHTML = `<p class="preview-warning">${escapeHtml(error.message)}</p>`;
        }
      }
      }
      await renderPanels();
      document.querySelector("#dashboard-layout-columns")?.addEventListener("change", async (event) => {
        try {
          await context.api(`/api/dashboards/${dashboardId}/layout`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ columns: Number(event.target.value) }) });
          document.querySelector(".report-panel-list").style.setProperty("--dashboard-columns", String(Number(event.target.value)));
        } catch (error) { context.toast(error.message, true); }
      });
      const categoryFilter = document.querySelector("#dash-filter-category");
      const categoryValues = document.querySelector("#dash-filter-category-values");
      categoryFilter?.addEventListener("change", () => {
        const values = panelEda[0]?.category_options?.[categoryFilter.value] || [];
        categoryValues.innerHTML = values.map((value) => `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`).join("");
      });
      document.querySelector("#dash-filter-apply")?.addEventListener("click", () => {
        const filters = [];
        const chosen = [...(categoryValues?.selectedOptions || [])].map((option) => option.value);
        if (categoryFilter?.value && chosen.length) filters.push({ column: categoryFilter.value, kind: "categorical", values: chosen });
        const number = document.querySelector("#dash-filter-number")?.value;
        const min = document.querySelector("#dash-filter-min")?.value;
        const max = document.querySelector("#dash-filter-max")?.value;
        if (number && (min || max)) filters.push({ column: number, kind: "numerical", min: min || null, max: max || null });
        const date = document.querySelector("#dash-filter-date")?.value;
        const start = document.querySelector("#dash-filter-start")?.value;
        const end = document.querySelector("#dash-filter-end")?.value;
        if (date && (start || end)) filters.push({ column: date, kind: "datetime", start: start || null, end: end || null });
        renderPanels(filters);
      });
      document.querySelector("#dash-filter-clear")?.addEventListener("click", () => {
        ["#dash-filter-category", "#dash-filter-number", "#dash-filter-date"].forEach((selector) => { const element = document.querySelector(selector); if (element) element.value = ""; });
        ["#dash-filter-min", "#dash-filter-max", "#dash-filter-start", "#dash-filter-end"].forEach((selector) => { const element = document.querySelector(selector); if (element) element.value = ""; });
        if (categoryValues) categoryValues.innerHTML = "";
        renderPanels();
      });

      document.querySelectorAll("[data-chart-up], [data-chart-down]").forEach((button) => {
        button.addEventListener("click", async () => {
          const index = Number(button.dataset.chartUp ?? button.dataset.chartDown);
          const target = button.hasAttribute("data-chart-up") ? index - 1 : index + 1;
          const order = panels.map((_, panelIndex) => panelIndex);
          [order[index], order[target]] = [order[target], order[index]];
          try {
            await context.api(`/api/dashboards/${dashboardId}/charts/order`, {
              method: "PUT",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ order }),
            });
            context.closeModal();
            await showDashboard(context, dashboardId);
          } catch (error) { context.toast(error.message, true); }
        });
      });

      document.querySelectorAll("[data-chart-edit]").forEach((button) => {
        button.addEventListener("click", () => {
          const index = Number(button.dataset.chartEdit);
          const panel = panels[index];
          sessionStorage.setItem("pybi.dashboardChartEdit", JSON.stringify({
            dashboardId,
            dashboardName: dashboard.name,
            chartIndex: index,
            datasetId: panel.dataset_id,
            panel,
          }));
          context.state.datasetId = panel.dataset_id;
          localStorage.setItem("pybi.dataset", panel.dataset_id);
          context.closeModal();
          context.setPage("eda");
        });
      });

      document.querySelectorAll("[data-chart-remove]").forEach((button) => {
        button.addEventListener("click", async () => {
          const index = Number(button.dataset.chartRemove);
          if (!global.confirm("Remove this chart from the report?")) return;
          try {
            await context.api(`/api/dashboards/${dashboardId}/charts/${index}`, { method: "DELETE" });
            context.closeModal();
            context.toast("Chart removed from report");
            await showDashboard(context, dashboardId);
          } catch (error) { context.toast(error.message, true); }
        });
      });

      document.querySelectorAll("[data-chart-export]").forEach((button) => {
        button.addEventListener("click", async () => {
          const panel = panels[Number(button.dataset.chartExport)];
          try {
            await context.download(`/api/datasets/${panel.dataset_id}/filtered-export`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ version_id: panel.version_id, filters: panel.filters || [] }),
            });
          } catch (error) { context.toast(error.message, true); }
        });
      });

      document.querySelector("[data-report-export]")?.addEventListener("click", () => {
        const blob = new Blob([JSON.stringify({ name: dashboard.name, config: dashboard.config }, null, 2)], { type: "application/json" });
        const link = document.createElement("a");
        link.href = URL.createObjectURL(blob);
        link.download = `${dashboard.name.replace(/[^a-z0-9_-]+/gi, "_")}.json`;
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 1000);
      });
      document.querySelector("[data-report-build]")?.addEventListener("click", () => {
        context.closeModal();
        global.PybiReportBuilder.open(context, dashboardId);
      });
    } catch (error) {
      context.toast(error.message, true);
    }
  }

  async function confirmDelete(context, dashboardId) {
    try {
      const dashboard = await context.api(`/api/dashboards/${dashboardId}`);
      context.showModal(
        "Delete report",
        "This removes the report and its saved chart configurations.",
        `<p>Delete <strong>${escapeHtml(dashboard.name)}</strong>?</p>`,
        '<button class="btn" data-close>Cancel</button><button class="btn danger" id="dashboard-delete-confirm">Delete report</button>',
        true
      );
      document.querySelector("#dashboard-delete-confirm").addEventListener("click", async () => {
        try {
          await context.api(`/api/dashboards/${dashboardId}?confirm_name=${encodeURIComponent(dashboard.name)}`, { method: "DELETE" });
          context.closeModal();
          context.toast("Report deleted");
          await render(context);
        } catch (error) { context.toast(error.message, true); }
      });
    } catch (error) {
      context.toast(error.message, true);
    }
  }

  global.PybiDashboardUI = { render };
})(window);
