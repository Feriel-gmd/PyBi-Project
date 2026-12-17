"use strict";

(function registerReportBuilder(global) {
  const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);

  function panelsFrom(config) {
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

  async function open(context, dashboardId) {
    try {
      const dashboard = await context.api(`/api/dashboards/${dashboardId}`);
      const panels = panelsFrom(dashboard.config);
      if (!panels.length) return context.toast("Add at least one chart to this report first.", true);

      const makeComponents = (includeFirstFour = false) => Object.fromEntries(
        panels.map((_, index) => [index, {
          chart: includeFirstFour && index < 4,
          kpis: includeFirstFour && index < 4,
          details: includeFirstFour && index < 4,
        }])
      );
      const savedSlides = dashboard.config.report?.slides;
      const slides = Array.isArray(savedSlides) && savedSlides.length
        ? savedSlides.map((slide) => ({
          title: slide.title || "Untitled slide",
          notes: slide.notes || "",
          components: Object.fromEntries(panels.map((_, index) => {
            const selected = (slide.panels || []).find((panel) => panel.index === index);
            return [index, selected ? {
              chart: Boolean(selected.include_chart),
              kpis: Boolean(selected.include_kpis),
              details: Boolean(selected.include_details),
            } : {}];
          })),
        }))
        : [{ title: dashboard.name, notes: "", components: makeComponents(true) }];

      const reportPlan = () => ({
        slides: slides.map((slide) => ({
          title: slide.title.trim(),
          notes: slide.notes.trim(),
          panels: Object.entries(slide.components)
            .filter(([, selected]) => selected.chart || selected.kpis || selected.details)
            .map(([index, selected]) => ({
              index: Number(index),
              include_chart: Boolean(selected.chart),
              include_kpis: Boolean(selected.kpis),
              include_details: Boolean(selected.details),
            })),
        })),
      });

      async function savePlan(button) {
        const plan = reportPlan();
        if (plan.slides.some((slide) => !slide.title)) {
          throw new Error("Every slide needs a title.");
        }
        const original = button?.textContent;
        if (button) { button.disabled = true; button.textContent = "Saving…"; }
        try {
          await context.api(`/api/dashboards/${dashboardId}/report`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(plan),
          });
          return true;
        } finally {
          if (button) { button.disabled = false; button.textContent = original; }
        }
      }

      function drawBuilder() {
        const slideMarkup = slides.map((slide, slideIndex) => `
          <section class="report-builder-slide panel" data-report-slide="${slideIndex}">
            <div class="report-builder-slide-heading">
              <h3>Slide ${slideIndex + 1}</h3>
              <button class="btn small subtle" type="button" data-remove-slide="${slideIndex}" ${slides.length === 1 ? "disabled" : ""}>Remove slide</button>
            </div>
            <label class="form-field">
              <span>Slide title</span>
              <input class="input" maxlength="120" data-slide-title="${slideIndex}" value="${escapeHtml(slide.title)}">
            </label>
            <label class="form-field">
              <span>Notes or introduction</span>
              <textarea class="input report-slide-notes" maxlength="2000" data-slide-notes="${slideIndex}" placeholder="Optional text for this slide">${escapeHtml(slide.notes)}</textarea>
            </label>
            <div class="report-builder-content-heading">Choose slide content</div>
            <div class="report-builder-panel-grid">
              ${panels.map((panel, panelIndex) => {
                const chart = panel.chart_config || {};
                const choices = slide.components[panelIndex] || {};
                const chartName = chart.title || chart.chart_type || `Chart ${panelIndex + 1}`;
                return `
                  <article class="report-builder-panel">
                    <strong>${escapeHtml(chartName)}</strong>
                    <small>${escapeHtml(chart.chart_type || "chart")} · ${escapeHtml(String(panel.dataset_id || "").slice(0, 8))}</small>
                    <div class="report-builder-options">
                      ${[["chart", "Chart"], ["kpis", "KPI cards"], ["details", "Dataset details"]].map(([key, label]) => `
                        <label><input type="checkbox" data-slide-component="${key}" data-slide-index="${slideIndex}" data-panel-index="${panelIndex}" ${choices[key] ? "checked" : ""}> ${label}</label>
                      `).join("")}
                    </div>
                  </article>`;
              }).join("")}
            </div>
          </section>
        `).join("");

        context.showModal(
          `Build report · ${dashboard.name}`,
          "Create PDF pages or PowerPoint slides by choosing content for each slide.",
          `<div class="report-builder">
            <div class="report-builder-top">
              <p>${panels.length} saved chart panel${panels.length === 1 ? "" : "s"} available · Up to 4 panels per slide</p>
              <label class="form-field"><span>Export format</span>
                <select class="select" id="report-export-format">
                  <option value="pdf">PDF document</option>
                  <option value="pptx">PowerPoint presentation (.pptx)</option>
                </select>
              </label>
            </div>
            <div class="report-builder-slides">${slideMarkup}</div>
          </div>`,
          '<button class="btn" id="report-add-slide" type="button">＋ Add slide</button><button class="btn" data-close type="button">Cancel</button><button class="btn" id="report-save-plan" type="button">Save report</button><button class="btn primary" id="report-export-submit" type="button">Export report</button>',
          false
        );

        document.querySelectorAll("[data-slide-title]").forEach((input) => {
          input.addEventListener("input", () => { slides[Number(input.dataset.slideTitle)].title = input.value; });
        });
        document.querySelectorAll("[data-slide-notes]").forEach((input) => {
          input.addEventListener("input", () => { slides[Number(input.dataset.slideNotes)].notes = input.value; });
        });
        document.querySelectorAll("[data-slide-component]").forEach((input) => {
          input.addEventListener("change", () => {
            const slide = slides[Number(input.dataset.slideIndex)];
            const panelIndex = Number(input.dataset.panelIndex);
            slide.components[panelIndex] ||= {};
            slide.components[panelIndex][input.dataset.slideComponent] = input.checked;
            const selectedCount = Object.values(slide.components).filter((selection) =>
              selection.chart || selection.kpis || selection.details
            ).length;
            if (selectedCount > 4) {
              input.checked = false;
              slide.components[panelIndex][input.dataset.slideComponent] = false;
              context.toast("A slide can contain up to four chart panels.", true);
            }
          });
        });
        document.querySelectorAll("[data-remove-slide]").forEach((button) => {
          button.addEventListener("click", () => {
            if (slides.length <= 1) return;
            slides.splice(Number(button.dataset.removeSlide), 1);
            drawBuilder();
          });
        });
        document.querySelector("#report-add-slide").addEventListener("click", () => {
          if (slides.length >= 20) return context.toast("A report can contain up to 20 slides.", true);
          slides.push({ title: `Slide ${slides.length + 1}`, notes: "", components: makeComponents() });
          drawBuilder();
        });
        document.querySelector("#report-export-submit").addEventListener("click", (event) => {
          exportSlides(context, dashboardId, panels, slides, event.currentTarget);
        });
        document.querySelector("#report-save-plan").addEventListener("click", async (event) => {
          const button = event.currentTarget;
          try {
            await savePlan(button);
            context.toast("Report plan saved.");
          } catch (error) {
            context.toast(error.message || "The report plan could not be saved.", true);
          }
        });
      }

      drawBuilder();
    } catch (error) {
      context.toast(error.message, true);
    }
  }

  async function exportSlides(context, dashboardId, panels, slides, button) {
    const preparedSlides = slides.map((slide) => ({
      title: slide.title.trim(),
      notes: slide.notes.trim(),
      panels: Object.entries(slide.components)
        .filter(([, selected]) => selected.chart || selected.kpis || selected.details)
        .map(([index, selected]) => ({ index: Number(index), ...selected })),
    }));
    if (preparedSlides.some((slide) => !slide.title)) return context.toast("Every slide needs a title.", true);
    if (preparedSlides.some((slide) => !slide.panels.length && !slide.notes)) {
      return context.toast("Add notes or select content for each slide.", true);
    }
    if (preparedSlides.some((slide) => slide.panels.length > 4)) {
      return context.toast("A slide can contain up to four chart panels.", true);
    }

    const format = document.querySelector("#report-export-format").value;
    const buttonText = button.textContent;
    button.disabled = true;
    button.textContent = "Preparing charts…";
    const imageCache = new Map();
    try {
      const plan = {
        slides: slides.map((slide) => ({
          title: slide.title.trim(),
          notes: slide.notes.trim(),
          panels: Object.entries(slide.components)
            .filter(([, selected]) => selected.chart || selected.kpis || selected.details)
            .map(([index, selected]) => ({
              index: Number(index),
              include_chart: Boolean(selected.chart),
              include_kpis: Boolean(selected.kpis),
              include_details: Boolean(selected.details),
            })),
        })),
      };
      await context.api(`/api/dashboards/${dashboardId}/report`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(plan),
      });
      const panelImage = async (panelIndex) => {
        if (!imageCache.has(panelIndex)) {
          imageCache.set(panelIndex, (async () => {
            if (!global.Plotly?.newPlot || !global.Plotly?.toImage) {
              throw new Error("Plotly image export is unavailable. Refresh PyBI and try again.");
            }
            const panel = panels[panelIndex];
            const chartConfig = {
              ...(panel.chart_config || {}),
              version_id: panel.version_id || panel.chart_config?.version_id,
              filters: panel.filters || [],
              kpis: panel.kpis || [],
            };
            const result = await context.api(`/api/datasets/${panel.dataset_id}/charts`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(chartConfig),
            });
            if (!result.figure) throw new Error(result.empty_message || "A selected chart has no data to export.");

            const chartNode = document.createElement("div");
            chartNode.style.cssText = "position:fixed;left:-5000px;top:0;width:1200px;height:650px;pointer-events:none;";
            document.body.append(chartNode);
            try {
              await global.Plotly.newPlot(chartNode, result.figure.data || [], {
                ...(result.figure.layout || {}), width: 1200, height: 650, autosize: false,
              }, { staticPlot: true, displayModeBar: false, responsive: false });
              const imageUrl = await global.Plotly.toImage(chartNode, { format: "png", width: 1200, height: 650, scale: 1 });
              return imageUrl.split(",", 2)[1];
            } finally {
              global.Plotly.purge(chartNode);
              chartNode.remove();
            }
          })());
        }
        return imageCache.get(panelIndex);
      };

      for (const slide of preparedSlides) {
        for (const panel of slide.panels) {
          if (panel.chart) panel.chart_png = await panelImage(panel.index);
        }
      }
      button.textContent = "Generating file…";
      await context.download(`/api/dashboards/${dashboardId}/export`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ format, slides: preparedSlides }),
      });
      context.closeModal();
      context.toast(`${format === "pdf" ? "PDF" : "PowerPoint"} exported successfully.`);
    } catch (error) {
      context.toast(error.message || "The report could not be exported.", true);
    } finally {
      button.disabled = false;
      button.textContent = buttonText;
    }
  }

  global.PybiReportBuilder = { open };
})(window);
