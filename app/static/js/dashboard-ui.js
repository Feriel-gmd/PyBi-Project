"use strict";

(function registerDashboardUI(global) {
  const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);

  async function render(context) {
    const project = context.state.projects.find((item) => item.id === context.state.projectId);
    if (!project) {
      context.content.innerHTML = context.empty("Open a project first", "Dashboards belong to a local project.");
      return;
    }

    context.content.innerHTML = context.heading(
      "DASHBOARD STUDIO", escapeHtml(project.name), "Review and manage saved chart panels."
    ) + '<div id="dashboard-list" class="dashboard-grid"><p class="muted">Loading dashboards…</p></div>';

    try {
      const dashboards = await context.api(`/api/projects/${project.id}/dashboards`);
      const list = document.querySelector("#dashboard-list");
      if (!list) return;
      list.innerHTML = dashboards.length
        ? dashboards.map(renderCard).join("")
        : context.empty("No saved dashboards", "Build a chart in EDA & Viz Studio and save it here.");

      document.querySelectorAll("[data-dashboard-open]").forEach((button) => {
        button.addEventListener("click", () => showDashboard(context, button.dataset.dashboardOpen));
      });
      document.querySelectorAll("[data-dashboard-delete]").forEach((button) => {
        button.addEventListener("click", () => confirmDelete(context, button.dataset.dashboardDelete));
      });
    } catch (error) {
      context.toast(error.message, true);
    }
  }

  function renderCard(dashboard) {
    const config = dashboard.config;
    const chart = global.PybiAnalysisUI.renderBars(config.labels || [], config.values || []);
    return `
      <article class="panel dashboard-card">
        <div class="panel-title"><div><h2>${escapeHtml(dashboard.name)}</h2>
          <p>${escapeHtml(config.column || "Saved view")} · ${new Date(dashboard.created_at).toLocaleString()}</p></div>
          <span class="tag original">Saved</span>
        </div>
        <div class="dashboard-chart-preview">${chart}</div>
        <div class="button-row"><button class="btn small" data-dashboard-open="${dashboard.id}">Details</button>
          <button class="btn small danger" data-dashboard-delete="${dashboard.id}">Delete</button></div>
      </article>
    `;
  }

  async function showDashboard(context, dashboardId) {
    try {
      const dashboard = await context.api(`/api/dashboards/${dashboardId}`);
      const config = dashboard.config;
      context.showModal(
        escapeHtml(dashboard.name),
        `Dataset version · ${escapeHtml((config.version_id || "").slice(0, 8))}`,
        `<p class="muted">Column: ${escapeHtml(config.column || "—")} · ${escapeHtml(config.chart_kind || "bar")}</p>${global.PybiAnalysisUI.renderBars(config.labels || [], config.values || [])}`,
        '<button class="btn" data-close>Close</button>'
      );
    } catch (error) {
      context.toast(error.message, true);
    }
  }

  async function confirmDelete(context, dashboardId) {
    try {
      const dashboard = await context.api(`/api/dashboards/${dashboardId}`);
      context.showModal(
        "Delete dashboard",
        "This removes the saved dashboard configuration.",
        `<p>Type <strong>${escapeHtml(dashboard.name)}</strong> to confirm.</p><input class="input" id="dashboard-delete-name" autocomplete="off">`,
        '<button class="btn" data-close>Cancel</button><button class="btn danger" id="dashboard-delete-confirm" disabled>Delete dashboard</button>',
        true
      );
      const input = document.querySelector("#dashboard-delete-name");
      const button = document.querySelector("#dashboard-delete-confirm");
      input.addEventListener("input", () => { button.disabled = input.value !== dashboard.name; });
      button.addEventListener("click", async () => {
        try {
          await context.api(`/api/dashboards/${dashboardId}?confirm_name=${encodeURIComponent(input.value)}`, { method: "DELETE" });
          context.closeModal();
          context.toast("Dashboard deleted");
          await render(context);
        } catch (error) {
          context.toast(error.message, true);
        }
      });
    } catch (error) {
      context.toast(error.message, true);
    }
  }

  global.PybiDashboardUI = { render };
})(window);
