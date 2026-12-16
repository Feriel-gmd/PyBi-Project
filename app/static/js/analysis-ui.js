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

  function currentTheme() {
    return document.body.classList.contains("light") ? "light" : "dark";
  }

  function renderPlotlyFigure(container, figure) {
    if (!container) return;
    if (!global.Plotly || typeof global.Plotly.newPlot !== "function") {
      container.innerHTML = '<p class="muted">Plotly library is still loading. Click Generate chart to retry.</p>';
      return;
    }
    global.Plotly.newPlot(container, figure.data || [], figure.layout || {}, {
      responsive: true,
      displaylogo: false,
      modeBarButtonsToRemove: ["lasso2d", "select2d"],
    });
  }

  async function renderEda(context) {
    const dataset = activeDataset(context);
    if (!context.state.projectId || !dataset) {
      showDataHub(context, "EDA & Viz Studio", "Explore the active dataset and build charts.");
      return;
    }

    let pendingEdit = null;
    try {
      pendingEdit = JSON.parse(sessionStorage.getItem("pybi.dashboardChartEdit") || "null");
      if (pendingEdit?.datasetId !== dataset.id) pendingEdit = null;
    } catch {
      sessionStorage.removeItem("pybi.dashboardChartEdit");
    }
    const selectedVersionId = pendingEdit?.panel?.version_id || dataset.active_version_id;

    context.content.innerHTML = context.heading(
      "EDA & VIZ STUDIO", escapeHtml(dataset.name),
      `Active version v${escapeHtml(dataset.active_version_number || 1)}`
    ) + '<div class="panel"><p class="muted">Loading dataset schema and distributions…</p></div>';

    try {
      const data = await context.api(`/api/datasets/${dataset.id}/eda?version_id=${encodeURIComponent(selectedVersionId)}`);
      if (context.state.page !== "eda") return;

      const fields = data.fields && data.fields.length
        ? data.fields
        : [
            ...(data.numeric_columns || []).map((name) => ({ name, semantic_type: "numerical" })),
            ...(data.datetime_columns || []).map((name) => ({ name, semantic_type: "datetime" })),
            ...(data.categorical_columns || []).map((name) => ({ name, semantic_type: "categorical" })),
          ];
      const numericFields = fields.filter((f) => f.semantic_type === "numerical").map((f) => f.name);
      const categoricalFields = fields.filter((f) => f.semantic_type === "categorical").map((f) => f.name);
      const datetimeFields = fields.filter((f) => f.semantic_type === "datetime").map((f) => f.name);
      const allFields = fields.map((f) => f.name);

      const defaultType =
        categoricalFields.length && numericFields.length ? "bar"
        : datetimeFields.length && numericFields.length ? "line"
        : numericFields.length ? "histogram"
        : "bar";

      context.content.innerHTML = context.heading(
        "EDA & VIZ STUDIO", escapeHtml(dataset.name),
        `${Number(data.rows).toLocaleString()} rows · version ${escapeHtml(dataset.active_version_number || 1)} · Interactive Plotly studio`
      ) + `
        <div class="stats-row">
          <div class="stat-card"><small>Rows (filtered)</small><strong id="eda-filtered-row-count">${Number(data.rows).toLocaleString()}</strong></div>
          <div class="stat-card"><small>Numerical fields</small><strong>${numericFields.length}</strong></div>
          <div class="stat-card"><small>Categorical fields</small><strong>${categoricalFields.length}</strong></div>
          <div class="stat-card"><small>Date / Time fields</small><strong>${datetimeFields.length}</strong></div>
        </div>
        <section class="panel">
          <div class="panel-title">
            <div>
              <h2>Interactive chart builder</h2>
              <p>Select a chart type, compatible variables, aggregation, and display settings.</p>
            </div>
            <div class="button-row">
              <button id="generate-eda-chart" class="btn">↻ Refresh chart</button>
            </div>
          </div>

          <div class="viz-builder-grid">
            <div class="form-field">
              <label for="chart-type">Chart type</label>
              <select id="chart-type" class="select">
                <option value="bar">Bar chart</option>
                <option value="line">Line chart</option>
                <option value="pie">Pie chart</option>
                <option value="scatter">Scatter plot</option>
                <option value="histogram">Histogram</option>
                <option value="box">Box plot</option>
                <option value="heatmap">Correlation heatmap</option>
              </select>
            </div>
            <div class="form-field" id="field-x-wrap">
              <label for="chart-x" id="label-chart-x">X-axis / Category</label>
              <select id="chart-x" class="select"></select>
            </div>
            <div class="form-field" id="field-y-wrap">
              <label for="chart-y" id="label-chart-y">Y-axis / Value</label>
              <select id="chart-y" class="select"></select>
            </div>
            <div class="form-field" id="field-agg-wrap">
              <label for="chart-agg">Aggregation</label>
              <select id="chart-agg" class="select">
                <option value="mean">Mean</option>
                <option value="sum">Sum</option>
                <option value="count">Count</option>
                <option value="median">Median</option>
                <option value="min">Minimum</option>
                <option value="max">Maximum</option>
                <option value="none">Raw values (no aggregation)</option>
              </select>
            </div>
            <div class="form-field" id="field-color-wrap">
              <label for="chart-color">Color / Group (optional)</label>
              <select id="chart-color" class="select"></select>
            </div>
            <div class="form-field" id="field-bins-wrap" hidden>
              <label for="chart-bins">Histogram bins</label>
              <input id="chart-bins" class="input" type="number" min="4" max="80" value="20">
            </div>
          </div>

          <div class="viz-filter-section">
            <div class="panel-title"><div><h3>Filters and KPIs</h3><p>Charts, KPI values, the preview table, and export use the same filtered rows.</p></div>
              <button class="btn" id="export-filtered-data" type="button">Export filtered CSV</button></div>
            <div class="viz-filter-grid">
              <div class="form-field"><label for="filter-category-field">Category field</label>
                <select id="filter-category-field" class="select"><option value="">No category filter</option>${categoricalFields.map((name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`).join("")}</select>
              </div>
              <div class="form-field"><label for="filter-category-values">Category values (empty means all)</label>
                <select id="filter-category-values" class="select" multiple size="3" aria-label="Select category values"></select>
              </div>
              <div class="form-field"><label for="filter-number-field">Numeric range</label>
                <select id="filter-number-field" class="select"><option value="">No numeric filter</option>${numericFields.map((name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`).join("")}</select>
                <div class="viz-filter-bounds"><input id="filter-number-min" class="input" type="number" step="any" placeholder="Minimum"><input id="filter-number-max" class="input" type="number" step="any" placeholder="Maximum"></div>
              </div>
              <div class="form-field"><label for="filter-date-field">Date range</label>
                <select id="filter-date-field" class="select"><option value="">No date filter</option>${datetimeFields.map((name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`).join("")}</select>
                <div class="viz-filter-bounds"><input id="filter-date-start" class="input" type="date" aria-label="Date from"><input id="filter-date-end" class="input" type="date" aria-label="Date to"></div>
              </div>
              <div class="form-field"><label for="kpi-column">KPI field</label>
                <select id="kpi-column" class="select"><option value="">Row count</option>${numericFields.map((name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`).join("")}</select>
              </div>
              <fieldset class="viz-kpi-options"><legend>KPI calculations</legend>
                ${["count", "sum", "mean", "min", "max", "std"].map((metric) => `<label class="check-option"><input type="checkbox" data-kpi-aggregation value="${metric}" ${metric === "count" ? "checked" : ""}><span>${metric === "std" ? "Std dev" : metric[0].toUpperCase() + metric.slice(1)}</span></label>`).join("")}
              </fieldset>
            </div>
            <div class="button-row viz-filter-actions"><button class="btn primary" id="apply-eda-filters" type="button">Apply selection</button><button class="btn" id="clear-eda-filters" type="button">Clear filters</button></div>
          </div>

          <div class="form-field" id="field-heatmap-wrap" hidden>
            <label>Numerical columns for correlation heatmap (choose 2+)</label>
            <div class="check-list" id="heatmap-columns">
              ${numericFields.map((name, idx) => `<label class="check-option"><input type="checkbox" value="${escapeHtml(name)}" data-heatmap-col ${idx < 8 ? "checked" : ""}><span>${escapeHtml(name)}</span></label>`).join("") || '<p class="muted">No numerical columns available.</p>'}
            </div>
          </div>

          <details class="viz-display-details">
            <summary>Display settings (title, axis labels, legend) &amp; save to dashboard</summary>
            <div class="viz-display-grid">
              <div class="form-field"><label for="chart-title">Chart title</label><input id="chart-title" class="input" placeholder="Auto-generated title"></div>
              <div class="form-field"><label for="chart-xlabel">X-axis label</label><input id="chart-xlabel" class="input" placeholder="Default column name"></div>
              <div class="form-field"><label for="chart-ylabel">Y-axis label</label><input id="chart-ylabel" class="input" placeholder="Default metric label"></div>
              <div class="form-field viz-legend-toggle"><label class="check-option"><input id="chart-legend" type="checkbox" checked><span>Show legend</span></label></div>
            </div>
            <div class="chart-controls">
              <div class="form-field"><label for="dashboard-name">Save to Dashboard Studio as</label><input id="dashboard-name" class="input" placeholder="e.g. Revenue by region"></div>
              <button id="save-eda-chart" class="btn primary">Save chart</button>
            </div>
          </details>

          <div id="eda-chart-guidance" class="viz-guidance" hidden></div>
          <div id="eda-chart-warnings"></div>
          <div id="eda-plotly-chart" class="viz-plotly-box"></div>
        </section>
        <section class="panel"><div class="panel-title"><div><h2>Filtered data preview</h2><p id="eda-preview-summary">Showing the first rows from the active selection.</p></div></div>
          <div id="eda-kpi-cards" class="stats-row"></div><div id="eda-filtered-table" class="table-wrap"></div></section>
        <section class="panel"><div class="panel-title"><div><h2>Numeric correlation matrix</h2><p>Pearson correlation for numerical fields in the current filtered selection.</p></div></div><div id="eda-correlations">${correlationTable(data.correlations)}</div></section>
      `;

      const typeSelect = document.querySelector("#chart-type");
      const xSelect = document.querySelector("#chart-x");
      const ySelect = document.querySelector("#chart-y");
      const aggSelect = document.querySelector("#chart-agg");
      const colorSelect = document.querySelector("#chart-color");
      const binsInput = document.querySelector("#chart-bins");
      const guidanceBox = document.querySelector("#eda-chart-guidance");
      const warningsBox = document.querySelector("#eda-chart-warnings");
      const plotBox = document.querySelector("#eda-plotly-chart");
      const categoryField = document.querySelector("#filter-category-field");
      const categoryValues = document.querySelector("#filter-category-values");
      const numberField = document.querySelector("#filter-number-field");
      const dateField = document.querySelector("#filter-date-field");
      const kpiColumn = document.querySelector("#kpi-column");

      let lastRendered = null;

      function setOptions(selectEl, items, includeEmptyLabel = "", preferred = "") {
        const previous = selectEl.value;
        const opts = [];
        if (includeEmptyLabel) {
          opts.push(`<option value="">${escapeHtml(includeEmptyLabel)}</option>`);
        }
        items.forEach((name) => opts.push(`<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`));
        selectEl.innerHTML = opts.join("");
        if (previous && items.includes(previous)) {
          selectEl.value = previous;
        } else if (preferred && items.includes(preferred)) {
          selectEl.value = preferred;
        } else if (items.length && !includeEmptyLabel) {
          selectEl.value = items[0];
        } else {
          selectEl.value = "";
        }
      }

      function selectedFilters() {
        const filters = [];
        const selectedCategories = [...categoryValues.selectedOptions].map((option) => option.value);
        if (categoryField.value && selectedCategories.length) {
          filters.push({ column: categoryField.value, kind: "categorical", values: selectedCategories });
        }
        const minimum = document.querySelector("#filter-number-min").value;
        const maximum = document.querySelector("#filter-number-max").value;
        if (numberField.value && (minimum !== "" || maximum !== "")) {
          filters.push({ column: numberField.value, kind: "numerical", min: minimum || null, max: maximum || null });
        }
        const start = document.querySelector("#filter-date-start").value;
        const end = document.querySelector("#filter-date-end").value;
        if (dateField.value && (start || end)) {
          filters.push({ column: dateField.value, kind: "datetime", start: start || null, end: end || null });
        }
        return filters;
      }

      function selectedKpis() {
        return [...document.querySelectorAll("[data-kpi-aggregation]:checked")].map((input) => ({
          column: kpiColumn.value || null,
          aggregation: input.value,
        }));
      }

      function renderFilteredPreview(response) {
        const rowCount = document.querySelector("#eda-filtered-row-count");
        if (rowCount) rowCount.textContent = Number(response.filtered_rows || 0).toLocaleString();
        const summary = document.querySelector("#eda-preview-summary");
        if (summary) summary.textContent = `Showing ${Math.min(50, response.filtered_rows || 0).toLocaleString()} of ${Number(response.filtered_rows || 0).toLocaleString()} filtered rows.`;
        const kpiBox = document.querySelector("#eda-kpi-cards");
        kpiBox.innerHTML = (response.kpis || []).map((item) => `
          <div class="stat-card"><small>${escapeHtml(item.label)}</small><strong>${item.value == null ? "—" : Number(item.value).toLocaleString(undefined, { maximumFractionDigits: 3 })}</strong></div>
        `).join("") || '<p class="muted">Select KPI calculations to show summary cards.</p>';
        const table = document.querySelector("#eda-filtered-table");
        const records = response.sample || [];
        if (!records.length) {
          table.innerHTML = '<p class="muted">No records match the current selection.</p>';
          return;
        }
        const columns = Object.keys(records[0]);
        table.innerHTML = `<table><thead><tr>${columns.map((name) => `<th>${escapeHtml(name)}</th>`).join("")}</tr></thead><tbody>${records.map((record) => `<tr>${columns.map((name) => `<td>${escapeHtml(record[name] ?? "—")}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
      }

      function refreshCategoryOptions() {
        const choices = data.category_options?.[categoryField.value] || [];
        categoryValues.innerHTML = choices.map((value) => `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`).join("");
      }

      function syncKpiOptions() {
        document.querySelectorAll("[data-kpi-aggregation]").forEach((input) => {
          input.disabled = input.value !== "count" && !kpiColumn.value;
        });
      }

      function syncControlsForChartType() {
        const chartType = typeSelect.value;
        const xWrap = document.querySelector("#field-x-wrap");
        const yWrap = document.querySelector("#field-y-wrap");
        const aggWrap = document.querySelector("#field-agg-wrap");
        const colorWrap = document.querySelector("#field-color-wrap");
        const binsWrap = document.querySelector("#field-bins-wrap");
        const heatmapWrap = document.querySelector("#field-heatmap-wrap");
        const xLabelEl = document.querySelector("#label-chart-x");
        const yLabelEl = document.querySelector("#label-chart-y");

        xWrap.hidden = chartType === "heatmap";
        yWrap.hidden = chartType === "histogram" || chartType === "heatmap";
        aggWrap.hidden = !["bar", "line", "pie"].includes(chartType);
        colorWrap.hidden = ["pie", "heatmap", "box"].includes(chartType);
        binsWrap.hidden = chartType !== "histogram";
        heatmapWrap.hidden = chartType !== "heatmap";

        // Aggregation options: "none" only applies to line charts.
        [...aggSelect.options].forEach((opt) => {
          opt.hidden = opt.value === "none" && chartType !== "line";
        });
        if (aggSelect.value === "none" && chartType !== "line") {
          aggSelect.value = numericFields.length ? "mean" : "count";
        }
        if (!numericFields.length && ["bar", "line", "pie"].includes(chartType)) {
          aggSelect.value = "count";
        }

        if (chartType === "bar") {
          xLabelEl.textContent = "Category / X-axis";
          yLabelEl.textContent = "Value / Y-axis";
          const xChoices = [...categoricalFields, ...datetimeFields, ...numericFields];
          setOptions(xSelect, xChoices, "", categoricalFields[0] || xChoices[0] || "");
          setOptions(ySelect, numericFields, aggSelect.value === "count" ? "Row count" : "", numericFields[0] || "");
          setOptions(colorSelect, categoricalFields, "None");
        } else if (chartType === "line") {
          xLabelEl.textContent = "Time / Sequence (X-axis)";
          yLabelEl.textContent = "Value (Y-axis)";
          const xChoices = [...datetimeFields, ...numericFields, ...categoricalFields];
          setOptions(xSelect, xChoices, "", datetimeFields[0] || xChoices[0] || "");
          setOptions(ySelect, numericFields, aggSelect.value === "count" ? "Row count" : "", numericFields[0] || "");
          setOptions(colorSelect, categoricalFields, "None");
        } else if (chartType === "pie") {
          xLabelEl.textContent = "Category slices";
          yLabelEl.textContent = "Slice value";
          const xChoices = categoricalFields.length ? categoricalFields : allFields;
          setOptions(xSelect, xChoices, "", xChoices[0] || "");
          setOptions(ySelect, numericFields, aggSelect.value === "count" ? "Row count" : "", numericFields[0] || "");
        } else if (chartType === "scatter") {
          xLabelEl.textContent = "X-axis (numerical or date)";
          yLabelEl.textContent = "Y-axis (numerical)";
          const xChoices = [...numericFields, ...datetimeFields];
          setOptions(xSelect, xChoices, "", xChoices[0] || "");
          setOptions(ySelect, numericFields, "", numericFields[1] || numericFields[0] || "");
          setOptions(colorSelect, allFields, "None");
        } else if (chartType === "histogram") {
          xLabelEl.textContent = "Numerical field";
          setOptions(xSelect, numericFields, "", numericFields[0] || "");
          setOptions(colorSelect, categoricalFields, "None");
        } else if (chartType === "box") {
          xLabelEl.textContent = "Group by (optional category)";
          yLabelEl.textContent = "Numerical field (Y-axis)";
          setOptions(xSelect, categoricalFields, "No grouping", categoricalFields[0] || "");
          setOptions(ySelect, numericFields, "", numericFields[0] || "");
        }
      }

      function validateSelection() {
        const chartType = typeSelect.value;
        if (chartType === "histogram" && !numericFields.length) {
          return "Histograms require at least one numerical column. Use a Bar chart for categorical fields, or convert a column type in Profiler.";
        }
        if (chartType === "box" && !numericFields.length) {
          return "Box plots require at least one numerical column.";
        }
        if (chartType === "scatter" && (!numericFields.length || numericFields.length + datetimeFields.length < 2 && numericFields.length < 1)) {
          return "Scatter plots require a numerical Y-axis column and a numerical or date/time X-axis column.";
        }
        if (chartType === "scatter" && (!xSelect.value || !ySelect.value)) {
          return "Select both an X-axis (numerical/date) and a Y-axis (numerical) column for a scatter plot.";
        }
        if (chartType === "heatmap") {
          const cols = [...document.querySelectorAll("[data-heatmap-col]:checked")].map((el) => el.value);
          if (numericFields.length < 2) {
            return "Correlation heatmaps require at least two numerical columns in the dataset.";
          }
          if (cols.length < 2) {
            return "Select at least two numerical columns for the correlation heatmap.";
          }
        }
        if (["bar", "line", "pie"].includes(chartType) && aggSelect.value !== "count" && !ySelect.value) {
          return `Choose a numerical value column for '${aggSelect.value}', or switch Aggregation to Count.`;
        }
        return "";
      }

      function collectConfig() {
        const chartType = typeSelect.value;
        const heatmapCols = [...document.querySelectorAll("[data-heatmap-col]:checked")].map((el) => el.value);
        return {
          version_id: selectedVersionId,
          chart_type: chartType,
          x: chartType === "heatmap" ? null : (xSelect.value || null),
          y: ["histogram", "heatmap"].includes(chartType) ? null : (ySelect.value || null),
          color: ["pie", "heatmap", "box"].includes(chartType) ? null : (colorSelect.value || null),
          columns: chartType === "heatmap" ? heatmapCols : [],
          aggregation: aggSelect.value,
          bins: Number(binsInput.value) || 20,
          title: document.querySelector("#chart-title").value.trim(),
          x_label: document.querySelector("#chart-xlabel").value.trim(),
          y_label: document.querySelector("#chart-ylabel").value.trim(),
          show_legend: document.querySelector("#chart-legend").checked,
          theme: currentTheme(),
          filters: selectedFilters(),
          kpis: selectedKpis(),
        };
      }

      async function drawChart() {
        const guidance = validateSelection();
        warningsBox.innerHTML = "";
        if (guidance) {
          guidanceBox.hidden = false;
          guidanceBox.textContent = guidance;
          plotBox.innerHTML = "";
          lastRendered = null;
          return;
        }
        guidanceBox.hidden = true;
        const config = collectConfig();
        try {
          const response = await context.api(`/api/datasets/${dataset.id}/charts`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(config),
          });
          if (context.state.page !== "eda" || context.state.datasetId !== dataset.id) return;
          lastRendered = { config, response };
          warningsBox.innerHTML = (response.warnings || [])
            .map((note) => `<div class="preview-warning">ⓘ ${escapeHtml(note)}</div>`)
            .join("");
          renderFilteredPreview(response);
          const exportButton = document.querySelector("#export-filtered-data");
          if (exportButton) exportButton.disabled = !response.filtered_rows;
          if (response.figure) {
            renderPlotlyFigure(plotBox, response.figure);
          } else {
            plotBox.innerHTML = `<p class="muted">${escapeHtml(response.empty_message || "No chart data is available.")}</p>`;
          }
          const correlations = document.querySelector("#eda-correlations");
          if (correlations) correlations.innerHTML = correlationTable(response.correlations || {});
        } catch (error) {
          guidanceBox.hidden = false;
          guidanceBox.textContent = error.message;
          plotBox.innerHTML = "";
          lastRendered = null;
        }
      }

      typeSelect.value = defaultType;
      syncControlsForChartType();
      if (pendingEdit?.datasetId === dataset.id) {
        const config = pendingEdit.panel.chart_config || {};
        typeSelect.value = config.chart_type || defaultType;
        syncControlsForChartType();
        for (const [element, value] of [[xSelect, config.x], [ySelect, config.y], [colorSelect, config.color]]) {
          if ([...element.options].some((option) => option.value === value)) element.value = value;
        }
        if ([...aggSelect.options].some((option) => option.value === config.aggregation)) aggSelect.value = config.aggregation;
        binsInput.value = config.bins || 20;
        document.querySelector("#chart-title").value = config.title || "";
        document.querySelector("#chart-xlabel").value = config.x_label || "";
        document.querySelector("#chart-ylabel").value = config.y_label || "";
        document.querySelector("#chart-legend").checked = config.show_legend !== false;
        const categoryFilter = (pendingEdit.panel.filters || []).find((filter) => filter.kind === "categorical");
        if (categoryFilter) {
          categoryField.value = categoryFilter.column;
          refreshCategoryOptions();
          [...categoryValues.options].forEach((option) => { option.selected = categoryFilter.values.includes(option.value); });
        }
        const numericFilter = (pendingEdit.panel.filters || []).find((filter) => filter.kind === "numerical");
        if (numericFilter) {
          numberField.value = numericFilter.column;
          document.querySelector("#filter-number-min").value = numericFilter.min ?? "";
          document.querySelector("#filter-number-max").value = numericFilter.max ?? "";
        }
        const dateFilter = (pendingEdit.panel.filters || []).find((filter) => filter.kind === "datetime");
        if (dateFilter) {
          dateField.value = dateFilter.column;
          document.querySelector("#filter-date-start").value = dateFilter.start ?? "";
          document.querySelector("#filter-date-end").value = dateFilter.end ?? "";
        }
        const selectedMetrics = new Set((pendingEdit.panel.kpis || []).map((kpi) => kpi.aggregation));
        kpiColumn.value = pendingEdit.panel.kpis?.[0]?.column || "";
        document.querySelectorAll("[data-kpi-aggregation]").forEach((input) => { input.checked = selectedMetrics.has(input.value); });
        syncKpiOptions();
        document.querySelector("#dashboard-name").value = pendingEdit.dashboardName || "";
        document.querySelector("#save-eda-chart").textContent = "Update report chart";
      }

      typeSelect.addEventListener("change", () => {
        syncControlsForChartType();
        drawChart();
      });
      aggSelect.addEventListener("change", () => {
        syncControlsForChartType();
        drawChart();
      });
      [xSelect, ySelect, colorSelect, binsInput, document.querySelector("#chart-legend")].forEach((el) => {
        el.addEventListener("change", drawChart);
      });
      document.querySelector("#heatmap-columns")?.addEventListener("change", drawChart);
      ["#chart-title", "#chart-xlabel", "#chart-ylabel"].forEach((selector) => {
        document.querySelector(selector)?.addEventListener("change", drawChart);
      });
      document.querySelector("#generate-eda-chart").addEventListener("click", drawChart);
      categoryField.addEventListener("change", refreshCategoryOptions);
      kpiColumn.addEventListener("change", syncKpiOptions);
      syncKpiOptions();
      document.querySelector("#apply-eda-filters").addEventListener("click", drawChart);
      document.querySelector("#clear-eda-filters").addEventListener("click", () => {
        categoryField.value = "";
        categoryValues.innerHTML = "";
        numberField.value = "";
        document.querySelector("#filter-number-min").value = "";
        document.querySelector("#filter-number-max").value = "";
        dateField.value = "";
        document.querySelector("#filter-date-start").value = "";
        document.querySelector("#filter-date-end").value = "";
        drawChart();
      });
      document.querySelector("#export-filtered-data").addEventListener("click", async () => {
        try {
          await context.download(`/api/datasets/${dataset.id}/filtered-export`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ version_id: selectedVersionId, filters: selectedFilters() }),
          });
        } catch (error) {
          context.toast(error.message, true);
        }
      });

      await drawChart();

      document.querySelector("#save-eda-chart").addEventListener("click", async () => {
        const name = document.querySelector("#dashboard-name").value.trim();
        if (!name) return context.toast("Enter a dashboard name", true);
        if (!lastRendered) return context.toast("Generate a valid chart before saving", true);
        const { config } = lastRendered;
        try {
          if (pendingEdit?.datasetId === dataset.id) {
            await context.api(`/api/dashboards/${pendingEdit.dashboardId}/charts/${pendingEdit.chartIndex}`, {
              method: "PATCH",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                dataset_id: dataset.id,
                version_id: config.version_id,
                chart_config: config,
                filters: config.filters,
                kpis: config.kpis,
              }),
            });
            sessionStorage.removeItem("pybi.dashboardChartEdit");
            context.toast("Dashboard chart updated");
            context.setPage("dashboards");
            return;
          }
          const saved = await context.api("/api/dashboards", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              project_id: context.state.projectId,
              name,
              config: {
                dataset_id: dataset.id,
                version_id: data.version_id,
                chart_config: config,
                filters: config.filters,
                kpis: config.kpis,
              },
            }),
          });
          context.toast(`Chart saved to report (${saved.panel_count} panel${saved.panel_count === 1 ? "" : "s"})`);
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
