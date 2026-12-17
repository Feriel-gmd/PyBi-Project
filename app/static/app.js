// ---------------------------------------------------------------------------
// Small DOM helpers
// ---------------------------------------------------------------------------

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[ch]));

// ---------------------------------------------------------------------------
// App state
// ---------------------------------------------------------------------------

const initialPage = new URLSearchParams(window.location.search).get("view") === "samples" ||
  window.location.hash === "#samples"
  ? "samples"
  : "hub";

const state = {
  page: initialPage,
  projects: [],
  projectId: localStorage.getItem("pybi.project") || "",
  datasetId: localStorage.getItem("pybi.dataset") || "",
  datasets: [],
  previews: [],
  previewActiveIndex: -1,
};

const content = $("#page-content");
const modalRoot = $("#modal-root");

const pageNames = {
  hub: "Project Hub",
  samples: "Sample Projects",
  data: "Data Hub",
  merge: "Merge & Combine",
  profile: "Profiler & Quality",
  prep: "Prep & Transform",
  eda: "EDA & Viz Studio",
  dashboards: "Dashboard Studio",
  analytics: "Advanced Analytics",
  ml: "ML Studio",
  lineage: "Lineage & Reports",
  settings: "Settings",
};

const PROFILE_GRAPHICS_KEY = "pybi.profile-graphics";
const PROFILE_GRAPHIC_OPTIONS = [
  ["numeric", "Numeric distributions", "Histograms for numerical columns"],
  ["categorical", "Category frequencies", "Most frequent values in categorical columns"],
  ["missingness", "Missing values", "Missing or blank percentage by column"],
  ["dates", "Date trends", "Record counts over time"],
  ["correlation", "Correlation heatmap", "Relationships between numerical columns"],
];

function selectedProfileGraphics() {
  const defaults = Object.fromEntries(PROFILE_GRAPHIC_OPTIONS.map(([key]) => [key, true]));
  try {
    const saved = JSON.parse(localStorage.getItem(PROFILE_GRAPHICS_KEY) || "{}");
    return Object.fromEntries(Object.keys(defaults).map((key) => [key, saved[key] !== false]));
  } catch {
    return defaults;
  }
}

// GitHub-style folder glyph used on project cards.
const folderIcon = `
  <svg viewBox="0 0 16 16" width="16" height="16" fill="currentColor" aria-hidden="true">
    <path d="M1.75 1A1.75 1.75 0 0 0 0 2.75v10.5C0 14.216.784 15 1.75 15h12.5A1.75 1.75 0 0 0 16 13.25v-8.5A1.75 1.75 0 0 0 14.25 3H7.5a.25.25 0 0 1-.2-.1l-.9-1.2C6.07 1.26 5.55 1 5 1H1.75Z"/>
  </svg>
`;

// ---------------------------------------------------------------------------
// Toasts & generic API helper
// ---------------------------------------------------------------------------

function toast(message, isError = false) {
  const el = document.createElement("div");
  el.className = "toast" + (isError ? " error" : "");
  el.textContent = message;
  $("#toast-region").append(el);
  setTimeout(() => el.remove(), 3800);
}

async function api(url, options = {}) {
  const isProtectedApi = url.startsWith("/api/") &&
    url !== "/api/auth/config" && url !== "/api/health";
  if (window.pybiAuthEnabled && isProtectedApi) {
    const auth = await window.pybiAuthReady;
    const session = await auth?.getSession();
    if (!session?.access_token) {
      window.location.replace("/login");
      throw new Error("Please sign in to use the workspace.");
    }
    const headers = new Headers(options.headers || {});
    headers.set("Authorization", `Bearer ${session.access_token}`);
    options = { ...options, headers };
  }

  const response = await fetch(url, options);
  let data = {};
  try {
    data = await response.json();
  } catch {
    // Non-JSON response body is fine for some endpoints.
  }
  if (!response.ok) {
    if (window.pybiAuthEnabled && response.status === 401 && isProtectedApi) {
      const auth = await window.pybiAuthReady;
      try {
        await auth?.signOut();
      } catch {
        // The local Supabase session is cleared before its best-effort revoke call.
      } finally {
        window.location.replace("/login");
      }
    }
    throw new Error(data.detail || `Request failed (${response.status})`);
  }
  return data;
}

async function downloadApi(url, options = {}) {
  const headers = new Headers(options.headers || {});
  if (window.pybiAuthEnabled && url.startsWith("/api/")) {
    const auth = await window.pybiAuthReady;
    const session = await auth?.getSession();
    if (!session?.access_token) throw new Error("Please sign in to export data.");
    headers.set("Authorization", `Bearer ${session.access_token}`);
  }
  const response = await fetch(url, { ...options, headers });
  if (!response.ok) {
    let detail = `Export failed (${response.status})`;
    try { detail = (await response.json()).detail || detail; } catch { /* Keep fallback. */ }
    throw new Error(detail);
  }
  const blob = await response.blob();
  const disposition = response.headers.get("Content-Disposition") || "";
  const filename = disposition.match(/filename="?([^";]+)"?/i)?.[1] || "pybi-export.csv";
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  link.click();
  URL.revokeObjectURL(link.href);
}

// ---------------------------------------------------------------------------
// Navigation
// ---------------------------------------------------------------------------

function setPage(page) {
  state.page = page;
  const url = new URL(window.location.href);
  url.searchParams.delete("view");
  url.hash = page === "samples" ? "samples" : "";
  window.history.replaceState(null, "", url);
  $(".nav-item.active")?.classList.remove("active");
  $(`.nav-item[data-page="${page}"]`)?.classList.add("active");
  render();
}

// Keeps the top bar showing which project (and dataset, where relevant) is active,
// instead of just the current page's name.
function updateCrumb() {
  const project = currentProject();
  const dataset = state.datasets.find((d) => d.id === state.datasetId);
  const segments = [`<span>Workspace</span>`];

  if (project) {
    segments.push(
      `<b>/</b><span class="crumb-link" data-crumb-project>${folderIcon}${esc(project.name)}</span>`
    );
  }

  if (project && dataset && state.page !== "hub") {
    segments.push(`<b>/</b><strong>▤ ${esc(dataset.name)}</strong>`);
  } else {
    segments.push(`<b>/</b><strong>${esc(pageNames[state.page] || "Project Hub")}</strong>`);
  }

  $(".crumb").innerHTML = segments.join("");
  $("[data-crumb-project]")?.addEventListener("click", () => {
    if (state.projectId) openProject(state.projectId);
  });
}

function currentProject() {
  return state.projects.find((p) => p.id === state.projectId);
}

function render() {
  updateCrumb();
  if (state.page === "hub") {
    renderHub();
  } else if (state.page === "samples") {
    renderDemoProjects();
  } else if (state.page === "data") {
    renderData();
  } else if (state.page === "merge") {
    PybiMergeUI.render(pageContext());
  } else if (state.page === "profile") {
    state.datasetId ? showProfile(state.datasetId) : renderData();
  } else if (state.page === "prep") {
    renderPrep();
  } else if (state.page === "eda") {
    PybiAnalysisUI.renderEda(pageContext());
  } else if (state.page === "analytics") {
    PybiAnalysisUI.renderAdvanced(pageContext());
  } else if (state.page === "lineage") {
    PybiAnalysisUI.renderLineage(pageContext());
  } else if (state.page === "dashboards") {
    PybiDashboardUI.render(pageContext());
  } else if (state.page === "ml") {
    PybiMLUI.render(pageContext());
  } else if (state.page === "settings") {
    renderSettings();
  } else {
    content.innerHTML =
      heading(
        "STUDIO MODULE",
        pageNames[state.page] || "Workspace",
        "This module is connected to the shared project and dataset context."
      ) +
      empty(
        "Building this workflow",
        "The project foundation is in place. This module will be added in the next implementation stage."
      );
  }
}

function renderSettings() {
  const theme = document.body.classList.contains("light") ? "light" : "dark";
  const project = currentProject();
  const dataset = state.datasets.find((item) => item.id === state.datasetId);
  const account = $("#account-email")?.textContent?.trim() || "Loading account…";
  const authMode = window.pybiAuthEnabled ? "Authenticated account" : "Local test mode";

  content.innerHTML = heading(
    "PREFERENCES",
    "Settings",
    "Manage the appearance and review your current workspace configuration."
  ) + `
    <div class="settings-grid">
      <section class="panel settings-card" aria-labelledby="settings-appearance-title">
        <div class="panel-title"><div><h2 id="settings-appearance-title">Appearance</h2><p>Choose the theme used across PyBI Studio.</p></div></div>
        <div class="settings-theme-options" role="group" aria-label="Color theme">
          <button class="settings-theme-option ${theme === "dark" ? "selected" : ""}" data-theme-set="dark" aria-pressed="${theme === "dark"}">
            <span class="theme-preview theme-preview-dark" aria-hidden="true">◐</span><span><b>Dark</b><small>Precision Slate</small></span>
          </button>
          <button class="settings-theme-option ${theme === "light" ? "selected" : ""}" data-theme-set="light" aria-pressed="${theme === "light"}">
            <span class="theme-preview theme-preview-light" aria-hidden="true">☼</span><span><b>Light</b><small>High contrast</small></span>
          </button>
        </div>
      </section>

      <section class="panel settings-card" aria-labelledby="settings-graphics-title">
        <div class="panel-title"><div><h2 id="settings-graphics-title">Automatic profiler graphics</h2><p>Select which charts appear when you inspect a dataset.</p></div></div>
        <div class="settings-graphics-options">
          ${PROFILE_GRAPHIC_OPTIONS.map(([key, title, description]) => `<label class="settings-graphics-option"><input type="checkbox" name="profile-graphic" value="${key}" ${selectedProfileGraphics()[key] ? "checked" : ""}><span><b>${title}</b><small>${description}</small></span></label>`).join("")}
        </div>
      </section>

      <section class="panel settings-card" aria-labelledby="settings-account-title">
        <div class="panel-title"><div><h2 id="settings-account-title">Account</h2><p>Your signed-in identity and session controls.</p></div></div>
        <dl class="settings-details">
          <div><dt>Email</dt><dd>${esc(account)}</dd></div>
          <div><dt>Sign-in mode</dt><dd>${esc(authMode)}</dd></div>
        </dl>
        ${window.pybiAuthEnabled ? '<button class="btn" type="button" data-settings-signout>Sign out</button>' : ""}
      </section>

      <section class="panel settings-card" aria-labelledby="settings-workspace-title">
        <div class="panel-title"><div><h2 id="settings-workspace-title">Current workspace</h2><p>Projects and datasets available in this session.</p></div></div>
        <dl class="settings-details">
          <div><dt>Active project</dt><dd>${esc(project?.name || "No project selected")}</dd></div>
          <div><dt>Active dataset</dt><dd>${esc(dataset?.name || "No dataset selected")}</dd></div>
          <div><dt>Datasets in project</dt><dd>${project ? state.datasets.length.toLocaleString() : "—"}</dd></div>
        </dl>
        <button class="btn" type="button" data-settings-hub>Open Project Hub</button>
      </section>

      <section class="panel settings-card" aria-labelledby="settings-copilot-title">
        <div class="panel-title"><div><h2 id="settings-copilot-title">AI Copilot</h2><p>Connection status for the configured Ollama provider.</p></div></div>
        <dl class="settings-details" id="settings-copilot-status"><div><dt>Status</dt><dd>Checking configuration…</dd></div></dl>
        <p class="muted settings-note">The server keeps provider credentials private. Settings only report whether a provider is configured.</p>
      </section>
    </div>`;

  api("/api/v1/copilot/status").then((status) => {
    if (state.page !== "settings") return;
    const statusSlot = $("#settings-copilot-status");
    if (!statusSlot) return;
    const readiness = status.configured ? "Configured" : "Not configured";
    statusSlot.innerHTML = `<div><dt>Provider</dt><dd>${esc(status.provider)}</dd></div><div><dt>Model</dt><dd class="settings-mono">${esc(status.model)}</dd></div><div><dt>Status</dt><dd><span class="settings-status ${status.configured ? "ready" : "missing"}">${readiness}</span></dd></div>`;
  }).catch((error) => {
    const statusSlot = $("#settings-copilot-status");
    if (statusSlot && state.page === "settings") {
      statusSlot.innerHTML = `<div><dt>Status</dt><dd>${esc(error.message || "Status unavailable")}</dd></div>`;
    }
  });
}

function setTheme(theme) {
  document.body.classList.toggle("light", theme === "light");
  localStorage.setItem("pybi.theme", theme === "light" ? "light" : "dark");
}

function renderPrep() {
  PybiPreparationUI.render(pageContext());
}

function pageContext() {
  return { content, state, api, download: downloadApi, toast, heading, empty, showModal, closeModal, setPage };
}

// ---------------------------------------------------------------------------
// Small markup builders shared across pages
// ---------------------------------------------------------------------------

function heading(kicker, title, subtitle, actions = "") {
  return `
    <div class="page-heading">
      <div>
        <div class="eyebrow">${kicker}</div>
        <h1>${title}</h1>
        <p>${subtitle}</p>
      </div>
      <div class="button-row">${actions}</div>
    </div>
  `;
}

function empty(title, copy, action = "", id = "") {
  return `
    <div class="empty-state"${id ? ` id="${id}"` : ""}>
      <div class="empty-icon">◇</div>
      <h3>${title}</h3>
      <p>${copy}</p>
      ${action}
    </div>
  `;
}

// Lets a drop target (an empty state box) accept dragged-in files directly,
// and also opens the system file picker on click — same two ways to pick
// files as the import dialog's own dropzone.
function wireDropTarget(selector, onFiles) {
  const el = $(selector);
  if (!el) return;

  const fileInput = document.createElement("input");
  fileInput.type = "file";
  fileInput.accept = ".csv,.xlsx,.xls";
  fileInput.multiple = true;
  fileInput.style.display = "none";
  el.append(fileInput);

  el.addEventListener("click", (e) => {
    // Don't hijack clicks on the box's own CTA button (it already opens the import dialog).
    if (e.target.closest("button, a, input")) return;
    fileInput.click();
  });

  fileInput.addEventListener("change", (e) => {
    const files = [...e.target.files];
    e.target.value = "";
    if (files.length) onFiles(files);
  });

  el.addEventListener("dragover", (e) => {
    e.preventDefault();
    el.classList.add("drag-over");
  });
  el.addEventListener("dragleave", () => el.classList.remove("drag-over"));
  el.addEventListener("drop", (e) => {
    e.preventDefault();
    el.classList.remove("drag-over");
    const files = [...(e.dataTransfer?.files || [])];
    if (files.length) onFiles(files);
  });
}

function metric(icon, label, value) {
  return `
    <div class="metric-tile">
      <span class="glyph">${icon}</span>
      <span>
        <small>${label}</small>
        <strong>${value}</strong>
      </span>
    </div>
  `;
}

// ---------------------------------------------------------------------------
// Project Hub page
// ---------------------------------------------------------------------------

function projectCard(p) {
  return `
    <article class="project-card">
      <button class="icon-button project-card-menu" data-manage-project="${p.id}" aria-label="Manage project">⋮</button>
      <div class="project-card-head">
        <div class="project-title">
          <span class="folder-icon">${folderIcon}</span>
          <span title="${esc(p.name)}">${esc(p.name)}</span>
        </div>
        <div class="project-path">Local project · ${esc(p.folder_name)}</div>
        <div class="project-time">Updated ${new Date(p.updated_at).toLocaleString()}</div>
      </div>
      <div class="project-metrics">
        ${metric("▤", "Datasets", p.datasets)}
        ${metric("♧", "Versions", p.versions)}
        ${metric("▥", "Visualizations", "—")}
        ${metric("▦", "Dashboards", "—")}
        ${metric("⚗", "ML Experiments", "—")}
        ${metric("▧", "Reports", "—")}
      </div>
      <div class="project-card-footer">
        <span>Project workspace</span>
        <div class="project-card-actions">
          <button class="btn small" data-project-export="${p.id}">Archive</button>
          <button class="btn primary small" data-open-project="${p.id}">
            Open workspace <span>↗</span>
          </button>
        </div>
      </div>
    </article>
  `;
}

function renderHub() {
  const total = state.projects.reduce((sum, p) => sum + Number(p.datasets), 0);
  const totalVersions = state.projects.reduce((sum, p) => sum + Number(p.versions), 0);

  content.innerHTML =
    heading(
      "LOCAL WORKSPACE",
      "Project Hub",
      "Manage your local data projects and datasets.",
      `
        <button class="btn primary" id="new-project">＋ New Project</button>
        <button class="btn" id="open-import">⇩ Import dataset</button>
        <button class="btn" id="import-project-archive">⇧ Import archive</button>
      `
    ) +
    `
      <div class="stats-row">
        <div class="stat-card"><small>Projects</small><strong>${state.projects.length}</strong></div>
        <div class="stat-card"><small>Datasets</small><strong>${total}</strong></div>
        <div class="stat-card"><small>Versions</small><strong>${totalVersions}</strong></div>
        <div class="stat-card"><small>Storage</small><strong>Local</strong></div>
      </div>

      <div class="project-toolbar">
        <button class="btn subtle small toolbar-end" id="hub-view-all">View all</button>
      </div>

      ${
        state.projects.length
          ? `<div class="project-grid">${state.projects.map(projectCard).join("")}</div>`
          : empty(
              "Start with your data",
              "Create a project or import a dataset. If you import first, PyBI-Studio can create its project automatically.",
              `<button class="btn primary" id="empty-import">＋ Import your first dataset</button>`,
              "hub-empty-dropzone"
            )
      }

      <div class="panel">
        <div class="panel-title">
          <div>
            <h2>Local-first workspace</h2>
            <p>Projects and dataset versions stay on this machine.</p>
          </div>
          <span class="tag original">SQLite catalog</span>
        </div>
      </div>
    `;

  $("#new-project")?.addEventListener("click", createProject);
  $$("#open-import, #empty-import").forEach((b) => b.addEventListener("click", openImport));
  wireDropTarget("#hub-empty-dropzone", (files) => {
    openImport();
    previewFiles(files);
  });
  $("#hub-view-all")?.addEventListener("click", () => {
    $("#project-search").value = "";
    loadProjects("");
  });
  $$("[data-open-project]").forEach((b) =>
    b.addEventListener("click", () => openProject(b.dataset.openProject))
  );
  $$('[data-project-export]').forEach((button) =>
    button.addEventListener("click", () => downloadProjectArchive(button.dataset.projectExport))
  );
  $("#import-project-archive")?.addEventListener("click", openProjectArchiveImport);
  $$('[data-manage-project]').forEach((button) =>
    button.addEventListener("click", () => manageProject(button.dataset.manageProject))
  );
}

async function openProject(id) {
  state.projectId = id;
  localStorage.setItem("pybi.project", id);
  state.datasetId = "";
  localStorage.removeItem("pybi.dataset");
  await loadDatasets();
  setPage("data");
}

async function openDemoProject(projectId, datasetId, page) {
  state.page = "data";
  await openProject(projectId);
  if (page === "profile") await showProfile(datasetId);
}

async function renderDemoProjects() {
  content.innerHTML = heading("STARTER PROJECTS", "Sample Projects", "Browse the packaged examples. They stay read-only until you choose to edit a copy.") + '<div class="panel"><p class="muted">Loading sample projects…</p></div>';
  try {
    const result = await api("/api/demo-projects");
    if (state.page !== "samples") return;
    const cards = (result.projects || []).map((project) => `
      <article class="project-card sample-project-card">
        <div class="project-card-head">
          <div class="project-title"><span class="folder-icon">${folderIcon}</span><span>${esc(project.project_name)}</span></div>
          <div class="project-path">${esc(project.dataset_name)} · ${Number(project.row_count).toLocaleString()} rows · ${project.column_count} columns</div>
          <p class="sample-project-description">${esc(project.description)}</p>
        </div>
        <div class="project-metrics">${metric("▤", "Datasets", project.dataset_count || 1)}${metric("♧", "Versions", project.version_count)}${metric("▦", "Dashboards", project.dashboard_count)}${metric("⌁", "Analysis runs", project.analysis_count)}${metric("⚗", "Model runs", project.model_count || 0)}</div>
        <div class="project-card-footer"><span>Read-only example</span><div class="project-card-actions">
          <button class="btn small" data-demo-view="${esc(project.key)}">View sample</button>
          <button class="btn primary small" data-demo-copy="${esc(project.key)}">Edit a copy</button>
        </div></div>
      </article>`).join("");
    content.innerHTML = heading("STARTER PROJECTS", "Sample Projects", "Preview each packaged example, then add an editable copy to your Project Hub when you are ready.", '<button class="btn" id="samples-back-hub">← My Project Hub</button>') + (cards ? `<div class="project-grid">${cards}</div>` : empty("No sample projects available", "Try again in a moment."));
    $("#samples-back-hub")?.addEventListener("click", () => setPage("hub"));
    $$('[data-demo-view]').forEach((button) => button.addEventListener("click", () => viewDemoProject(button.dataset.demoView)));
    $$('[data-demo-copy]').forEach((button) => button.addEventListener("click", () => copyDemoProject(button.dataset.demoCopy, button)));
  } catch (error) {
    if (state.page !== "samples") return;
    content.innerHTML = heading("STARTER PROJECTS", "Sample Projects", "The packaged sample projects could not be loaded.") + `<div class="panel"><p class="text-amber">${esc(error.message)}</p><button class="btn primary" id="samples-retry">Try again</button></div>`;
    $("#samples-retry")?.addEventListener("click", renderDemoProjects);
  }
}

async function viewDemoProject(key) {
  showModal("Sample project", "Read-only preview of the packaged example.", '<p class="muted">Loading preview…</p>');
  try {
    const project = await api(`/api/demo-projects/${encodeURIComponent(key)}`);
    const frame = project.original;
    const columns = frame.schema.map((column) => column.name);
    const rows = frame.sample.map((row) => `<tr>${columns.map((column) => `<td>${esc(row[column])}</td>`).join("")}</tr>`).join("");
    const table = `<div class="table-wrap"><table><thead><tr>${columns.map((column) => `<th>${esc(column)}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table></div>`;
    const datasetList = (project.datasets || []).map((dataset) => `<li>${esc(dataset.name)} <span class="muted">(${esc(dataset.file)})</span></li>`).join("");
    const body = `<p>${esc(project.description)}</p><div class="project-metrics">${metric("▤", "Datasets", (project.datasets || []).length || 1)}${metric("▤", "Original", `${Number(frame.rows).toLocaleString()} rows · ${frame.columns} columns`)}${metric("✓", "Prepared preview", `${Number(project.prepared.rows).toLocaleString()} rows · ${project.prepared.columns} columns`)}</div>${datasetList ? `<h3>Included tables</h3><ul>${datasetList}</ul>` : ""}<p class="muted">Original data preview · first ${frame.sample.length} rows</p>${table}<p class="muted">Viewing does not create a project. Choose “Edit a copy” to add this example to your Project Hub.</p>`;
    showModal(project.project_name, `${project.dataset_name} · read-only sample`, body, `<button class="btn primary" id="demo-copy-from-preview" data-key="${esc(key)}">Edit a copy</button>`);
    $("#demo-copy-from-preview")?.addEventListener("click", (event) => copyDemoProject(event.currentTarget.dataset.key));
  } catch (error) {
    showModal("Sample preview unavailable", "Could not read this packaged example.", `<p class="text-amber">${esc(error.message)}</p>`);
  }
}

async function copyDemoProject(key, button) {
  if (button) button.disabled = true;
  try {
    const project = await api(`/api/demo-projects/${encodeURIComponent(key)}/copy`, { method: "POST" });
    closeModal();
    toast("Editable copy added to your Project Hub.");
    await loadProjects();
    await openProject(project.project_id);
  } catch (error) {
    toast(error.message, true);
    if (button) button.disabled = false;
  }
}
// ---------------------------------------------------------------------------
// Data Hub page
// ---------------------------------------------------------------------------

function renderData() {
  const project = currentProject();

  if (!project) {
    content.innerHTML =
      heading(
        "DATA HUB",
        "Choose a project",
        "Open a project workspace or import a dataset to get started."
      ) +
      empty(
        "No active project",
        "Select a project from the hub or import a dataset. The project can be created during import.",
        `<button class="btn primary" id="empty-import">Import data</button>`,
        "data-empty-dropzone-noproject"
      );
    $$("#open-import, #empty-import").forEach((b) => b.addEventListener("click", openImport));
    wireDropTarget("#data-empty-dropzone-noproject", (files) => {
      openImport();
      previewFiles(files);
    });
    return;
  }

  const rows = state.datasets
    .map(
      (d) => `
        <tr>
          <td><input type="checkbox" class="dataset-compare-check" aria-label="Select ${esc(d.name)} for comparison" data-compare-dataset="${d.id}" data-version-id="${d.active_version_id || ""}"></td>
          <td>
            <button class="btn subtle small" data-select-dataset="${d.id}">
              ▤ ${esc(d.name)}
            </button>
            <div class="muted" style="margin:4px 0 0 8px">${esc(d.original_filename)}</div>
          </td>
          <td><span class="tag original">${esc(d.format)}</span></td>
          <td class="mono">${Number(d.row_count).toLocaleString()}</td>
          <td class="mono">${d.column_count}</td>
          <td><span class="version-pill">v${d.active_version_number || 1}</span></td>
          <td class="mono">${d.version_count}</td>
          <td><span class="text-green">● Ready</span></td>
          <td>
            <div class="button-row">
              <button class="btn small" data-versions="${d.id}">Versions</button>
              <button class="btn small" data-profile="${d.id}">Profile</button>
              <button class="btn small" data-export="${d.id}">Export</button>
            </div>
          </td>
        </tr>
      `
    )
    .join("");

  const selectedDataset = state.datasets.find((d) => d.id === state.datasetId);
  const totalVersions = state.datasets.reduce((sum, d) => sum + Number(d.version_count), 0);

  content.innerHTML =
    heading(
      "PROJECT WORKSPACE",
      esc(project.name),
      "Browse datasets, switch versions, and keep imported source files intact.",
      `
        <button class="btn" id="back-hub">← Projects</button>
        <button class="btn" id="open-explorer">⊞ Project Explorer</button>
        <button class="btn" id="open-merge" ${state.datasets.length < 2 ? "disabled title=\"Import at least two datasets to combine them\"" : ""}>⇄ Merge &amp; Combine</button>
        <button class="btn primary" id="open-import">＋ Add datasets</button>
      `
    ) +
    `
      <div class="stats-row">
        <div class="stat-card"><small>Datasets</small><strong>${state.datasets.length}</strong></div>
        <div class="stat-card"><small>Versions</small><strong>${totalVersions}</strong></div>
        <div class="stat-card">
          <small>Active dataset</small>
          <strong style="font-size:13px">${esc(selectedDataset?.name || "None selected")}</strong>
        </div>
        <div class="stat-card"><small>Storage</small><strong>Verified</strong></div>
      </div>

      <div class="panel">
        <div class="panel-title">
          <div>
            <h2>Datasets</h2>
            <p>Original imports are immutable; processing saves versions. Compare keeps datasets separate; merge creates a tracked result.</p>
          </div>
          <div class="button-row">
            <button class="btn" id="compare-datasets" disabled>Compare selected (0)</button>
            <input class="input" id="dataset-search" placeholder="Search datasets…" style="max-width:210px">
          </div>
        </div>
        ${
          state.datasets.length
            ? `
              <div class="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th aria-label="Compare"></th><th>Dataset</th><th>Format</th><th>Rows</th><th>Columns</th>
                      <th>Active</th><th>Versions</th><th>Status</th><th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>${rows}</tbody>
                </table>
              </div>
            `
            : empty(
                "No datasets yet",
                "Use the “Add datasets” button above, or drag and drop files here, to import CSV or Excel files into this project.",
                "",
                "data-empty-dropzone"
              )
        }
      </div>

      ${
        state.datasetId
          ? `
            <div class="panel">
              <div class="panel-title">
                <div>
                  <h2>Selected dataset</h2>
                  <p>Active context for profiling and preparation.</p>
                </div>
                <button class="btn small" id="edit-dataset">Rename</button>
              </div>
              <div class="button-row">
                <span class="version-pill">${esc(selectedDataset?.name || "")}</span>
                <button class="btn small" id="show-profile">Open profiler</button>
                <button class="btn small" id="show-prep">Create processed version</button>
                <button class="btn small danger" id="delete-dataset">Remove dataset</button>
              </div>
            </div>
          `
          : ""
      }
    `;

  $("#back-hub")?.addEventListener("click", () => setPage("hub"));
  $("#open-explorer")?.addEventListener("click", showProjectExplorer);
  $("#open-import")?.addEventListener("click", openImport);
  $("#open-merge")?.addEventListener("click", () => setPage("merge"));
  $("#dataset-search")?.addEventListener("input", (e) => loadDatasets(e.target.value));
  wireDropTarget("#data-empty-dropzone", (files) => {
    openImport();
    previewFiles(files);
  });

  const compareButton = $("#compare-datasets");
  const updateCompareButton = () => {
    const selected = $$(".dataset-compare-check:checked");
    compareButton.disabled = selected.length < 2;
    compareButton.textContent = `Compare selected (${selected.length})`;
  };
  $$(".dataset-compare-check").forEach((checkbox) => checkbox.addEventListener("change", updateCompareButton));
  compareButton?.addEventListener("click", () => {
    const selections = $$(".dataset-compare-check:checked").map((checkbox) => ({
      datasetId: checkbox.dataset.compareDataset,
      versionId: checkbox.dataset.versionId,
    }));
    PybiAnalysisUI.compareSelections(pageContext(), selections);
  });

  $$("[data-select-dataset]").forEach((b) =>
    b.addEventListener("click", () => {
      state.datasetId = b.dataset.selectDataset;
      localStorage.setItem("pybi.dataset", state.datasetId);
      renderData();
      updateCrumb();
    })
  );
  $$("[data-versions]").forEach((b) =>
    b.addEventListener("click", () => showVersions(b.dataset.versions))
  );
  $$("[data-profile]").forEach((b) =>
    b.addEventListener("click", () => showProfile(b.dataset.profile))
  );
  $$("[data-export]").forEach((b) =>
    b.addEventListener("click", () => downloadDataset(b.dataset.export))
  );

  $("#show-profile")?.addEventListener("click", () => showProfile(state.datasetId));
  $("#show-prep")?.addEventListener("click", () => setPage("prep"));
  $("#edit-dataset")?.addEventListener("click", renameDataset);
  $("#delete-dataset")?.addEventListener("click", deleteDataset);
}

// ---------------------------------------------------------------------------
// Project Explorer (datasets + a placeholder view of other project assets)
// ---------------------------------------------------------------------------

function showProjectExplorer() {
  const project = currentProject();
  if (!project) return;

  const datasetRows = state.datasets
    .map(
      (d) => `
        <div class="explorer-row ${d.id === state.datasetId ? "active" : ""}" data-explorer-dataset="${d.id}">
          <span class="explorer-icon">▤</span>
          <div class="explorer-row-main">
            <strong title="${esc(d.name)}">${esc(d.name)}</strong>
            <small>v${d.active_version_number || 1} · ${Number(d.row_count).toLocaleString()} rows</small>
          </div>
          ${d.id === state.datasetId ? `<span class="explorer-check">✓</span>` : ""}
        </div>
      `
    )
    .join("");

  // These categories aren't tracked yet (no models/visualizations/dashboards/reports
  // data exists), so they're shown as empty placeholders rather than invented content.
  const assetFolders = [
    { icon: "⚗", label: "Models" },
    { icon: "▥", label: "Visualizations" },
    { icon: "▦", label: "Dashboards" },
    { icon: "▧", label: "Reports" },
  ]
    .map(
      (f) => `
        <div class="explorer-row explorer-folder">
          <span class="explorer-icon">${f.icon}</span>
          <div class="explorer-row-main">
            <strong>${f.label}</strong>
            <small>Not yet available</small>
          </div>
        </div>
      `
    )
    .join("");

  showModal(
    "Project Explorer",
    project.name,
    `
      <div class="explorer-section">
        <h3 class="section-label">Datasets</h3>
        ${datasetRows || `<p class="help">No datasets yet.</p>`}
      </div>
      <div class="explorer-section">
        <h3 class="section-label">Project assets</h3>
        ${assetFolders}
      </div>
    `,
    "",
    true
  );

  $$("[data-explorer-dataset]").forEach((row) =>
    row.addEventListener("click", () => {
      state.datasetId = row.dataset.explorerDataset;
      localStorage.setItem("pybi.dataset", state.datasetId);
      closeModal();
      renderData();
      updateCrumb();
    })
  );
}

// ---------------------------------------------------------------------------
// Data loading
// ---------------------------------------------------------------------------

async function loadProjects(search = "") {
  try {
    state.projects = await api(`/api/projects?search=${encodeURIComponent(search)}`);
    if (state.page === "hub") renderHub();
  } catch (e) {
    toast(e.message, true);
  }
}

async function loadDatasets(search = "") {
  if (!state.projectId) {
    state.datasets = [];
    render();
    return;
  }
  try {
    state.datasets = await api(
      `/api/projects/${state.projectId}/datasets?search=${encodeURIComponent(search)}`
    );
    const stillValid = state.datasets.some((d) => d.id === state.datasetId);
    if (!state.datasetId || !stillValid) {
      state.datasetId = state.datasets[0]?.id || "";
      if (state.datasetId) localStorage.setItem("pybi.dataset", state.datasetId);
    }
    render();
  } catch (e) {
    toast(e.message, true);
  }
}

// ---------------------------------------------------------------------------
// Modal helper
// ---------------------------------------------------------------------------

function showModal(title, subtitle, body, footer = "", narrow = false) {
  modalRoot.innerHTML = `
    <div class="modal-backdrop" data-dismiss>
      <section class="modal ${narrow ? "narrow" : ""}" role="dialog" aria-modal="true">
        <header class="modal-head">
          <div>
            <h2>${esc(title)}</h2>
            <p>${esc(subtitle)}</p>
          </div>
          <button class="icon-button" data-close aria-label="Close">×</button>
        </header>
        <div class="modal-body">${body}</div>
        ${footer ? `<footer class="modal-foot">${footer}</footer>` : ""}
      </section>
    </div>
  `;
  $("[data-close]")?.addEventListener("click", closeModal);
  $("[data-dismiss]")?.addEventListener("click", (e) => {
    if (e.target === e.currentTarget) closeModal();
  });
}

function closeModal() {
  modalRoot.innerHTML = "";
}

// ---------------------------------------------------------------------------
// Project creation (now a real modal instead of window.prompt)
// ---------------------------------------------------------------------------

function createProject() {
  showModal(
    "New project",
    "Name your local workspace.",
    `
      <div class="form-field">
        <label>Project name</label>
        <input class="input" id="new-project-name-input" placeholder="e.g. Customer Churn Analysis">
      </div>
    `,
    `
      <button class="btn" data-close>Cancel</button>
      <button class="btn primary" id="create-project-confirm">Create project</button>
    `,
    true
  );

  const input = $("#new-project-name-input");
  input.focus();

  const submit = async () => {
    const name = input.value.trim();
    if (!name) return;

    const btn = $("#create-project-confirm");
    btn.disabled = true;
    btn.textContent = "Creating…";

    try {
      const project = await api("/api/projects", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
      toast("Project created");
      closeModal();
      await loadProjects();
      await openProject(project.id);
    } catch (e) {
      btn.disabled = false;
      btn.textContent = "Create project";
      toast(e.message, true);
    }
  };

  $("#create-project-confirm").addEventListener("click", submit);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") submit();
  });
}

// ---------------------------------------------------------------------------
// Dataset import flow
// ---------------------------------------------------------------------------

function openImport() {
  state.previews = [];
  state.previewActiveIndex = -1;

  const options = state.projects
    .map(
      (p) =>
        `<option value="${p.id}" ${p.id === state.projectId ? "selected" : ""}>
          Add to ${esc(p.name)}
        </option>`
    )
    .join("");

  showModal(
    "Safe dataset import & staging",
    "Preview files before they are added to a project.",
    `
      <div class="import-layout">
        <section>
          <h3 class="section-label">Multi-file import queue</h3>
          <div class="dropzone" id="dropzone">
            <div style="font-size:22px">⇧</div>
            <strong>Drag and drop files here</strong>
            <span>or click to browse · CSV, XLSX, XLS · up to 50 MB per file</span>
            <input id="file-input" type="file" accept=".csv,.xlsx,.xls" multiple style="display:none">
          </div>
          <div id="file-list" class="file-list"></div>
        </section>

        <section>
          <h3 class="section-label">Pre-flight preview</h3>
          <div id="preview-area" class="empty-state" style="padding:28px 10px">
            <div class="empty-icon">▤</div>
            <p>Select files to inspect their rows and inferred schema before import.</p>
          </div>
        </section>

        <section class="import-destination">
          <h3 class="section-label" style="grid-column:1/-1">Destination &amp; identification</h3>
          <div class="form-field">
            <label>Destination project</label>
            <select class="select" id="project-choice">
              <option value="">Automatically create a project</option>
              ${options}
            </select>
            <span class="help">You can import multiple datasets into one project.</span>
          </div>
          <div class="form-field" id="new-project-field">
            <label>New project name</label>
            <input class="input" id="new-project-name" placeholder="Generated from the first dataset">
          </div>
          <div class="form-field" style="grid-column:1/-1">
            <label>Import integrity</label>
            <span class="tag original">SHA-256 checksum on import</span>
            <span class="help">Original file is kept immutable. Preparation creates a separate version.</span>
          </div>
        </section>
      </div>
    `,
    `
      <button class="btn" data-close>Cancel</button>
      <button class="btn primary" id="confirm-import" disabled>Confirm import</button>
    `
  );

  const dropzone = $("#dropzone");
  const fileInput = $("#file-input");

  dropzone.addEventListener("click", () => fileInput.click());
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("drag-over");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("drag-over"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("drag-over");
    const files = [...(e.dataTransfer?.files || [])];
    if (files.length) previewFiles(files);
  });

  fileInput.addEventListener("change", (e) => {
    previewFiles([...e.target.files]);
    // Reset so choosing the same file again (or re-opening the dialog to add more) still fires "change".
    e.target.value = "";
  });

  $("#project-choice").addEventListener("change", () => {
    $("#new-project-field").style.display = $("#project-choice").value ? "none" : "block";
  });
  $("#project-choice").dispatchEvent(new Event("change"));
  $("#confirm-import").addEventListener("click", confirmImport);
}

// Adds newly chosen/dropped files to the existing queue instead of replacing it,
// so picking more files (or re-opening the file dialog) never cancels earlier uploads.
async function previewFiles(newFiles) {
  if (!newFiles.length) return;

  const startIndex = state.previews.length;
  newFiles.forEach((file) => state.previews.push({ file }));
  renderFileList();
  $("#confirm-import").disabled = true;

  for (let i = 0; i < newFiles.length; i++) {
    const idx = startIndex + i;
    try {
      const info = await sendPreview(newFiles[i]);
      state.previews[idx] = { file: newFiles[i], ...info };
    } catch (e) {
      state.previews[idx] = { file: newFiles[i], error: e.message };
    }

    if (state.previewActiveIndex === -1 && state.previews[idx].token) {
      state.previewActiveIndex = idx;
    }

    renderFileList();
    if (idx === state.previewActiveIndex) renderActivePreview();
  }

  $("#confirm-import").disabled = !state.previews.some((p) => p.token);
}

async function sendPreview(file, sheet = "") {
  const form = new FormData();
  form.append("file", file);
  if (sheet) form.append("sheet_name", sheet);
  return api("/api/import/preview", { method: "POST", body: form });
}

// Renders every queued file as a selectable card so any of them can be clicked to preview.
function renderFileList() {
  $("#file-list").innerHTML = state.previews
    .map((p, i) => {
      const status = p.error
        ? `<small class="text-amber">⚠ ${esc(p.error)}</small>`
        : p.token
        ? `<small>✓ Validated · ${p.rows.toLocaleString()} rows × ${p.columns} columns</small>`
        : `<small>Reading preview…</small>`;

      return `
        <div
          class="file-card ${p.token ? "ready" : ""} ${p.error ? "error" : ""} ${i === state.previewActiveIndex ? "selected" : ""}"
          data-file-index="${i}"
        >
          <div class="file-card-top">
            <div class="file-card-meta">
              <span>${esc(p.file.name)}</span>
              <span class="muted">${(p.file.size / 1048576).toFixed(1)} MB</span>
            </div>
            <button class="icon-button file-remove" data-remove-index="${i}" aria-label="Remove file" title="Remove">×</button>
          </div>
          ${status}
        </div>
      `;
    })
    .join("");

  $$("[data-file-index]").forEach((card) =>
    card.addEventListener("click", (e) => {
      if (e.target.closest("[data-remove-index]")) return;
      const idx = Number(card.dataset.fileIndex);
      if (!state.previews[idx]?.token) return;
      state.previewActiveIndex = idx;
      renderFileList();
      renderActivePreview();
    })
  );

  $$("[data-remove-index]").forEach((btn) =>
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const idx = Number(btn.dataset.removeIndex);
      state.previews.splice(idx, 1);

      if (state.previewActiveIndex === idx) {
        state.previewActiveIndex = state.previews.findIndex((p) => p.token);
      } else if (state.previewActiveIndex > idx) {
        state.previewActiveIndex -= 1;
      }

      renderFileList();
      renderActivePreview();
      $("#confirm-import").disabled = !state.previews.some((p) => p.token);
    })
  );
}

function renderActivePreview() {
  const item = state.previews[state.previewActiveIndex];
  if (!item || !item.token) {
    $("#preview-area").innerHTML = `
      <div class="empty-state" style="padding:28px 10px">
        <div class="empty-icon">▤</div>
        <p>Select a validated file from the queue to inspect its rows and inferred schema.</p>
      </div>
    `;
    return;
  }
  renderPreview(item, state.previewActiveIndex);
}

function renderPreview(info, index) {
  const cols = info.schema
    .map((c) => `<th>${esc(c.name)}<div class="muted">${esc(c.type)}</div></th>`)
    .join("");

  const rows = info.sample
    .slice(0, 8)
    .map(
      (row) =>
        `<tr>${info.schema.map((c) => `<td>${esc(row[c.name])}</td>`).join("")}</tr>`
    )
    .join("");

  const sheets =
    info.sheets?.length > 1
      ? `
        <div class="form-field">
          <label>Excel sheet</label>
          <select class="select" id="sheet-choice">
            ${info.sheets
              .map((s) => `<option ${s === info.sheet ? "selected" : ""}>${esc(s)}</option>`)
              .join("")}
          </select>
        </div>
      `
      : "";

  $("#preview-area").innerHTML = `
    <div class="preview-meta">
      <span class="tag">${esc(info.filename)}</span>
      <span class="tag">${info.rows.toLocaleString()} rows</span>
      <span class="tag">${info.columns} columns</span>
      <span class="tag">${esc(info.format)}</span>
    </div>
    ${sheets}
    <div class="table-wrap preview-table">
      <table>
        <thead><tr>${cols}</tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
    <div class="muted" style="font-size:9px;margin-top:7px">
      Showing ${Math.min(8, info.rows)} sample rows · ${info.format === "CSV"
        ? `Encoding: ${esc(info.encoding || "unknown")} · Delimiter: ${info.delimiter === "\t" ? "TAB" : esc(info.delimiter || "unknown")}`
        : `Sheet: ${esc(info.sheet || "default")}`}
    </div>
    ${info.warnings?.map((w) => `<div class="preview-warning">⚠ ${esc(w)}</div>`).join("") || ""}
  `;

  $("#sheet-choice")?.addEventListener("change", async (e) => {
    const old = state.previews[index];
    try {
      const fresh = await sendPreview(old.file, e.target.value);
      state.previews[index] = Object.assign({}, old, fresh);
      renderFileList();
      renderPreview(state.previews[index], index);
    } catch (err) {
      toast(err.message, true);
    }
  });
}

async function confirmImport() {
  const button = $("#confirm-import");
  button.disabled = true;
  button.textContent = "Importing…";

  const readyTokens = state.previews.filter((p) => p.token).map((p) => p.token);

  try {
    const result = await api("/api/import/confirm", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        tokens: readyTokens,
        project_id: $("#project-choice").value || null,
        project_name: $("#new-project-name").value || null,
      }),
    });

    state.projectId = result.project_id;
    localStorage.setItem("pybi.project", state.projectId);
    state.datasetId = result.datasets[0]?.id || "";
    if (state.datasetId) localStorage.setItem("pybi.dataset", state.datasetId);

    closeModal();
    toast(
      `${result.datasets.length} dataset${result.datasets.length === 1 ? "" : "s"} imported · original version preserved`
    );

    await loadProjects();
    await loadDatasets();
    setPage("data");
  } catch (e) {
    button.disabled = false;
    button.textContent = "Confirm import";
    toast(e.message, true);
  }
}

// ---------------------------------------------------------------------------
// Dataset versions
// ---------------------------------------------------------------------------

async function showVersions(id) {
  try {
    const versions = await api(`/api/datasets/${id}/versions`);

    const body = `
      <div class="version-list">
        ${versions
          .map(
            (v) => `
              <div class="version-row ${v.active ? "active" : ""}">
                <div class="version-info">
                  <strong>
                    ${esc(v.label)}
                    ${v.active ? "<span class='text-green'>· Active</span>" : ""}
                  </strong>
                  <small>
                    ${v.row_count.toLocaleString()} rows × ${v.column_count} cols ·
                    ${new Date(v.created_at).toLocaleString()}
                  </small>
                  <small class="mono">SHA-256 ${esc(v.sha256.slice(0, 16))}…</small>
                </div>
                <div class="button-row">
                  ${v.active ? "" : `<button class="btn small" data-activate="${v.id}">Set active</button>`}
                  <button class="btn small" data-version-export="${v.id}">Export</button>
                </div>
              </div>
            `
          )
          .join("")}
      </div>
    `;

    showModal(
      "Dataset version history",
      "Prior versions stay available after processing.",
      body,
      "",
      true
    );

    $$("[data-activate]").forEach((b) =>
      b.addEventListener("click", async () => {
        try {
          await api(`/api/datasets/${id}/versions/${b.dataset.activate}/activate`, {
            method: "POST",
          });
          toast("Active version changed");
          closeModal();
          await loadDatasets();
        } catch (e) {
          toast(e.message, true);
        }
      })
    );

    $$("[data-version-export]").forEach((b) =>
      b.addEventListener("click", () => downloadDataset(id, b.dataset.versionExport))
    );
  } catch (e) {
    toast(e.message, true);
  }
}

// ---------------------------------------------------------------------------
// Profiler
// ---------------------------------------------------------------------------

function profileBars(labels, values, ariaLabel) {
  if (!values?.length) return '<p class="muted">No chartable values for this column.</p>';
  const width = 520;
  const height = 190;
  const left = 30;
  const top = 12;
  const plotHeight = 128;
  const plotWidth = width - left - 14;
  const maximum = Math.max(...values, 1);
  const slot = plotWidth / values.length;
  const bars = values.map((value, index) => {
    const barHeight = Math.max(1, (value / maximum) * plotHeight);
    const x = left + index * slot + slot * 0.14;
    const y = top + plotHeight - barHeight;
    return `<g><rect x="${x}" y="${y}" width="${slot * 0.72}" height="${barHeight}" rx="3"><title>${esc(labels[index])}: ${Number(value).toLocaleString()}</title></rect><text x="${left + index * slot + slot / 2}" y="${top + plotHeight + 18}" text-anchor="middle">${esc(String(labels[index]).slice(0, 12))}</text></g>`;
  }).join("");
  return `<svg class="profile-chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(ariaLabel)}"><line x1="${left}" y1="${top + plotHeight}" x2="${width - 12}" y2="${top + plotHeight}" class="profile-chart-axis"/>${bars}</svg>`;
}

function profileVisualizationCards(result) {
  const charts = result.visualizations || { numeric: [], categorical: [] };
  const selected = selectedProfileGraphics();
  const cards = [
    ...(selected.numeric ? charts.numeric || [] : []).map((chart) => ({
      title: `${chart.column} · distribution`,
      subtitle: "Numeric value frequency",
      labels: chart.labels,
      values: chart.after,
    })),
    ...(selected.categorical ? charts.categorical || [] : []).map((chart) => ({
      title: `${chart.column} · top values`,
      subtitle: "Category frequency",
      labels: chart.labels,
      values: chart.after,
    })),
  ];
  const missingChart = selected.missingness && charts.missingness?.length
    ? `<article class="panel profile-chart-card"><div class="panel-title"><div><h3>Missing values by column</h3><p>Percent of rows with missing or blank values</p></div></div>${profileBars(charts.missingness.map((item) => item.column), charts.missingness.map((item) => item.percent), "Missing percentage by column")}</article>`
    : "";
  const dateCharts = (selected.dates ? charts.dates || [] : []).map((chart) => `<article class="panel profile-chart-card"><div class="panel-title"><div><h3>${esc(chart.column)} · monthly trend</h3><p>Rows per month</p></div></div>${profileBars(chart.labels, chart.counts, `${chart.column} monthly record counts`)}</article>`).join("");
  const correlation = selected.correlation ? charts.correlation : null;
  const correlationChart = correlation ? `<article class="panel profile-chart-card profile-correlation-card"><div class="panel-title"><div><h3>Numeric correlation</h3><p>Pearson correlation across up to 12 numeric columns</p></div></div><div class="profile-correlation-wrap"><table class="profile-correlation"><thead><tr><th></th>${correlation.columns.map((name) => `<th title="${esc(name)}">${esc(name.slice(0, 9))}</th>`).join("")}</tr></thead><tbody>${correlation.matrix.map((row, rowIndex) => `<tr><th title="${esc(correlation.columns[rowIndex])}">${esc(correlation.columns[rowIndex].slice(0, 9))}</th>${row.map((value, colIndex) => { const alpha = .12 + Math.abs(value) * .78; const color = value >= 0 ? `rgba(59,130,246,${alpha})` : `rgba(139,92,246,${alpha})`; return `<td style="background:${color}" title="${esc(correlation.columns[rowIndex])} × ${esc(correlation.columns[colIndex])}: ${Number(value).toFixed(3)}">${Number(value).toFixed(2)}</td>`; }).join("")}</tr>`).join("")}</tbody></table></div></article>` : "";
  if (!cards.length && !missingChart && !dateCharts && !correlationChart) return '<div class="panel"><p class="muted">No selected graphics are available for this dataset. Choose graphics in Settings or select a dataset with suitable columns.</p></div>';
  return `<div class="profile-chart-grid">${missingChart}${correlationChart}${dateCharts}${cards.map((chart) => `
    <article class="panel profile-chart-card">
      <div class="panel-title"><div><h3>${esc(chart.title)}</h3><p>${esc(chart.subtitle)}</p></div></div>
      ${profileBars(chart.labels, chart.values, chart.title)}
    </article>`).join("")}</div>`;
}

function formatProfileBytes(bytes) {
  const value = Number(bytes) || 0;
  if (value < 1024) return `${value} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let size = value / 1024;
  let unit = 0;
  while (size >= 1024 && unit < units.length - 1) { size /= 1024; unit += 1; }
  return `${size.toFixed(1)} ${units[unit]}`;
}

function renderQualityIssues(result) {
  const issues = result.quality_issues || [];
  const detail = issues.length
    ? `<ul>${issues.map((item) => `<li class="${item.severity === "warning" ? "text-amber" : "muted"}">${esc(item.message)}</li>`).join("")}</ul>`
    : '<p class="text-green">No notable data quality issues detected.</p>';
  return `<section class="panel profile-quality-panel"><div class="panel-title"><div><h2>Data quality report</h2><p>Automatic checks for missingness, duplicates, invalid values, and low-variation columns.</p></div><strong class="profile-quality-score ${result.quality_score < 70 ? "text-amber" : "text-green"}">${result.quality_score}<small>/100</small></strong></div>${detail}</section>`;
}

async function showProfile(id) {
  try {
    state.datasetId = id;
    localStorage.setItem("pybi.dataset", id);

    const result = await api(`/api/datasets/${id}/profile`);
    const dataset = state.datasets.find((d) => d.id === id);

    state.page = "profile";
    $(".nav-item.active")?.classList.remove("active");
    $(".nav-item[data-page=profile]")?.classList.add("active");
    updateCrumb();

    content.innerHTML =
      heading(
        "DATA PROFILER & QUALITY",
        esc(dataset?.name || "Dataset"),
        "Quality overview for the active immutable dataset version.",
        `
          <button class="btn" id="prof-back">← Data Hub</button>
          <button class="btn" id="prof-report">⇩ Quality report</button>
          <button class="btn" id="prof-export">⇩ Export</button>
        `
      ) +
      `
        <div class="profile-summary-grid">
          <div class="stat-card"><small>Dimensions</small><strong>${result.rows.toLocaleString()} × ${result.columns}</strong><span>${result.type_counts.numerical} numeric · ${result.type_counts.categorical} categorical · ${result.type_counts.datetime} date</span></div>
          <div class="stat-card"><small>File · memory</small><strong>${formatProfileBytes(result.file_size_bytes)}</strong><span>${formatProfileBytes(result.memory_size_bytes)} in memory</span></div>
          <div class="stat-card"><small>Data health</small><strong class="${result.quality_score < 70 ? "text-amber" : "text-green"}">${result.quality_score}/100</strong><span>heuristic quality score</span></div>
          <div class="stat-card"><small>Missing / blank</small><strong class="${result.missing_percent > 5 ? "text-amber" : "text-green"}">${result.missing_percent}%</strong><span>${result.missing_cells.toLocaleString()} cells</span></div>
          <div class="stat-card"><small>Duplicate rows</small><strong>${result.duplicate_rows.toLocaleString()}</strong><span>${result.duplicate_percent}% of rows</span></div>
        </div>

        <section class="profile-visualizations" aria-label="Automatic dataset visualizations">
          <div class="panel-title profile-visualization-heading">
            <div><h2>Automatic visualizations</h2><p>Distribution, missingness, date trends, category frequencies, and numeric relationships where the data supports them.</p></div>
          </div>
          ${profileVisualizationCards(result)}
        </section>

        ${renderQualityIssues(result)}

        <div class="panel">
          <div class="panel-title">
            <div>
              <h2>Column quality audit</h2>
              <p>Completeness, type, unique values, and descriptive statistics.</p>
            </div>
            <button class="btn small" id="profile-versions">Version history</button>
          </div>
          <div class="profile-grid">
            ${result.fields
              .map(
                (f) => `
                  <article class="field-card">
                    <h3>${esc(f.name)}</h3>
                    <p>${esc(f.type)} · ${f.unique.toLocaleString()} unique (${f.cardinality_percent}%)</p>
                    <p>Missing: <span class="${f.missing ? "text-amber" : "text-green"}">${f.missing.toLocaleString()} (${f.missing_percent}%)</span></p>
                    ${f.constant ? '<span class="profile-flag constant">Constant</span>' : f.near_constant ? '<span class="profile-flag near-constant">Near constant</span>' : ""}
                    ${
                      f.mean !== undefined
                        ? `
                          <p>Mean ${f.mean ?? "—"} · Median ${f.median ?? "—"} · Std ${f.std ?? "—"}</p>
                          <p>Min ${f.min ?? "—"} · Q1 ${f.q1 ?? "—"} · Q3 ${f.q3 ?? "—"} · Max ${f.max ?? "—"}</p>
                          <p class="${f.outlier_count ? "text-amber" : "text-green"}">IQR outliers: ${Number(f.outlier_count || 0).toLocaleString()} (${f.outlier_percent || 0}%)</p>
                        `
                        : ""
                    }
                    ${f.invalid_dates ? `<p class="text-amber">Invalid dates: ${f.invalid_dates}</p>` : ""}
                    ${f.frequencies?.length ? `<div class="profile-frequency-list"><strong>Frequent values</strong>${f.frequencies.slice(0, 8).map((entry) => `<span title="${esc(entry.value)}">${esc(entry.value)} <b>${entry.count.toLocaleString()}</b></span>`).join("")}</div>` : ""}
                    ${f.consistency_warnings?.map((warning) => `<p class="text-amber">${esc(warning)}</p>`).join("") || ""}
                    <div class="profile-bar">
                      <i style="width:${Math.max(0, 100 - f.missing_percent)}%"></i>
                    </div>
                  </article>
                `
              )
              .join("")}
          </div>
        </div>
      `;

    $("#prof-back").addEventListener("click", () => setPage("data"));
    $("#prof-export").addEventListener("click", () => downloadDataset(id));
    $("#prof-report").addEventListener("click", () => {
      const report = { generated_at: new Date().toISOString(), dataset: dataset?.name || "Dataset", version_id: result.version_id, ...result };
      const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = `${(dataset?.name || "dataset").replace(/[^a-z0-9_-]+/gi, "-")}-quality-report.json`;
      link.click();
      URL.revokeObjectURL(url);
    });
    $("#profile-versions").addEventListener("click", () => showVersions(id));
  } catch (e) {
    toast(e.message, true);
  }
}

// ---------------------------------------------------------------------------
// Dataset rename / delete (modals instead of window.prompt / confirm)
// ---------------------------------------------------------------------------

function renameDataset() {
  const dataset = state.datasets.find((d) => d.id === state.datasetId);
  if (!dataset) return;

  showModal(
    "Rename dataset",
    "Give this dataset a new display name.",
    `
      <div class="form-field">
        <label>Dataset name</label>
        <input class="input" id="rename-dataset-input" value="${esc(dataset.name)}">
      </div>
    `,
    `
      <button class="btn" data-close>Cancel</button>
      <button class="btn primary" id="rename-dataset-confirm">Save</button>
    `,
    true
  );

  const input = $("#rename-dataset-input");
  input.focus();
  input.select();

  const submit = async () => {
    const name = input.value.trim();
    if (!name) return;

    const btn = $("#rename-dataset-confirm");
    btn.disabled = true;
    btn.textContent = "Saving…";

    const form = new FormData();
    form.append("name", name);

    try {
      await api(`/api/datasets/${dataset.id}`, { method: "PATCH", body: form });
      toast("Dataset renamed");
      closeModal();
      await loadDatasets();
    } catch (e) {
      btn.disabled = false;
      btn.textContent = "Save";
      toast(e.message, true);
    }
  };

  $("#rename-dataset-confirm").addEventListener("click", submit);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") submit();
  });
}

function deleteDataset() {
  const dataset = state.datasets.find((d) => d.id === state.datasetId);
  if (!dataset) return;

  showModal(
    "Remove dataset",
    "This removes the dataset and all its versions. This can't be undone.",
    `<p>Remove <strong>${esc(dataset.name)}</strong> and its stored versions?</p>`,
    `
      <button class="btn" data-close>Cancel</button>
      <button class="btn danger" id="delete-dataset-confirm">Remove dataset</button>
    `,
    true
  );

  const btn = $("#delete-dataset-confirm");
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    btn.textContent = "Removing…";

    try {
      await api(
        `/api/datasets/${dataset.id}?confirm=true`,
        { method: "DELETE" }
      );
      state.datasetId = "";
      localStorage.removeItem("pybi.dataset");
      toast("Dataset removed");
      closeModal();
      await loadDatasets();
    } catch (e) {
      btn.disabled = false;
      btn.textContent = "Remove dataset";
      toast(e.message, true);
    }
  });
}

// ---------------------------------------------------------------------------
// Export / download
// ---------------------------------------------------------------------------

function downloadDataset(id, version = "") {
  const query = version ? `?version_id=${encodeURIComponent(version)}` : "";
  const a = document.createElement("a");
  a.href = `/api/datasets/${id}/export${query}`;
  a.download = "";
  document.body.append(a);
  a.click();
  a.remove();
}

// ---------------------------------------------------------------------------
// Project archive import and export
// ---------------------------------------------------------------------------

function downloadProjectArchive(projectId) {
  const link = document.createElement("a");
  link.href = `/api/projects/${projectId}/archive`;
  link.download = `pybi-project-${projectId.slice(0, 8)}.zip`;
  document.body.append(link);
  link.click();
  link.remove();
}

function openProjectArchiveImport() {
  showModal(
    "Import project archive",
    "Validate the archive before adding it to this local workspace.",
    `
      <div class="form-field">
        <label for="project-archive-file">Project archive (.zip)</label>
        <input class="input" id="project-archive-file" type="file" accept=".zip">
        <span class="help">The archive is checked for unsafe paths, links, size limits, and version checksums.</span>
      </div>
      <p class="help">An archive whose project ID already exists will be rejected. Imported model files are never automatically loaded.</p>
    `,
    `
      <button class="btn" data-close>Cancel</button>
      <button class="btn primary" id="confirm-project-archive" disabled>Validate and import</button>
    `,
    true
  );

  const input = $("#project-archive-file");
  const button = $("#confirm-project-archive");
  input.addEventListener("change", () => {
    button.disabled = !input.files?.length;
  });

  button.addEventListener("click", async () => {
    const file = input.files?.[0];
    if (!file) return;

    button.disabled = true;
    button.textContent = "Validating…";
    const form = new FormData();
    form.append("file", file);

    try {
      const project = await api("/api/projects/archive/import", {
        method: "POST",
        body: form,
      });
      closeModal();
      await loadProjects();
      toast(`Imported ${project.name} with ${project.datasets} dataset(s)`);
    } catch (error) {
      button.disabled = false;
      button.textContent = "Validate and import";
      toast(error.message, true);
    }
  });
}

// ---------------------------------------------------------------------------
// Project management
// ---------------------------------------------------------------------------

function manageProject(projectId) {
  const project = state.projects.find((item) => item.id === projectId);
  if (!project) return;

  showModal(
    "Manage project",
    `Project ID · ${project.id}`,
    `
      <div class="form-field">
        <label for="project-name-input">Project name</label>
        <input class="input" id="project-name-input" maxlength="80" value="${esc(project.name)}">
        <span class="help">Renaming keeps the project and its datasets together.</span>
      </div>
      <section class="project-delete-box">
        <h3>Delete project</h3>
        <p>This permanently removes the project, its datasets, and all stored versions. You’ll confirm once more before deletion.</p>
      </section>
    `,
    `
      <button class="btn" data-close>Cancel</button>
      <button class="btn danger" id="delete-project-confirm">Delete project</button>
      <button class="btn primary" id="rename-project-confirm">Save name</button>
    `,
    true
  );

  const nameInput = $("#project-name-input");
  const deleteButton = $("#delete-project-confirm");
  nameInput.focus();

  $("#rename-project-confirm").addEventListener("click", async () => {
    const name = nameInput.value.trim();
    if (!name) {
      toast("Enter a project name", true);
      return;
    }

    const button = $("#rename-project-confirm");
    button.disabled = true;
    button.textContent = "Saving…";

    try {
      await api(`/api/projects/${projectId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
      closeModal();
      await loadProjects($("#project-search")?.value || "");
      toast("Project renamed");
    } catch (error) {
      button.disabled = false;
      button.textContent = "Save name";
      toast(error.message, true);
    }
  });

  deleteButton.addEventListener("click", () => confirmProjectDeletion(projectId, project.name));
}

function confirmProjectDeletion(projectId, projectName) {
  showModal(
    "Confirm project deletion",
    "This action permanently removes this project and its stored data.",
    `<p>Are you sure you want to delete <strong>${esc(projectName)}</strong>?</p>`,
    '<button class="btn" data-close>Cancel</button><button class="btn danger" id="confirm-project-delete">Delete permanently</button>',
    true
  );

  const button = $("#confirm-project-delete");
  button.addEventListener("click", async () => {
    button.disabled = true;
    button.textContent = "Deleting…";

    try {
      await api(`/api/projects/${projectId}?confirm=true`, { method: "DELETE" });
      if (state.projectId === projectId) {
        state.projectId = "";
        state.datasetId = "";
        state.datasets = [];
        localStorage.removeItem("pybi.project");
        localStorage.removeItem("pybi.dataset");
      }
      closeModal();
      await loadProjects($("#project-search")?.value || "");
      render();
      toast("Project deleted");
    } catch (error) {
      button.disabled = false;
      button.textContent = "Delete permanently";
      toast(error.message, true);
    }
  });
}

// ---------------------------------------------------------------------------
// Global event wiring & startup
// ---------------------------------------------------------------------------

$("#nav").addEventListener("click", (e) => {
  const button = e.target.closest("[data-page]");
  if (!button) return;

  if (button.dataset.page === "data" && state.projectId) {
    loadDatasets().then(() => setPage("data"));
  } else {
    setPage(button.dataset.page);
  }
});

$("#sample-projects-link").addEventListener("click", (event) => {
  event.preventDefault();
  setPage("samples");
});

$("#project-search").addEventListener("input", (e) => {
  if (state.page === "hub") loadProjects(e.target.value);
});

$("#theme-toggle").addEventListener("click", () => {
  setTheme(document.body.classList.contains("light") ? "dark" : "light");
  if (state.page === "settings") renderSettings();
});

if (localStorage.getItem("pybi.theme") === "light") {
  setTheme("light");
}

content.addEventListener("click", async (event) => {
  const themeButton = event.target.closest("[data-theme-set]");
  if (themeButton) {
    setTheme(themeButton.dataset.themeSet);
    renderSettings();
    return;
  }
  if (event.target.closest("[data-settings-hub]")) {
    setPage("hub");
    return;
  }
  if (event.target.closest("[data-settings-signout]")) {
    const button = event.target.closest("[data-settings-signout]");
    button.disabled = true;
    try {
      const auth = await window.pybiAuthReady;
      await auth?.signOut?.();
    } catch (error) {
      toast(error.message || "Sign out failed", true);
    } finally {
      window.location.replace("/login");
    }
  }
});

content.addEventListener("change", (event) => {
  if (event.target.matches('input[name="profile-graphic"]')) {
    const selected = Object.fromEntries(PROFILE_GRAPHIC_OPTIONS.map(([key]) => [key, false]));
    $$('input[name="profile-graphic"]:checked', content).forEach((input) => {
      selected[input.value] = true;
    });
    localStorage.setItem(PROFILE_GRAPHICS_KEY, JSON.stringify(selected));
    toast("Automatic profiler graphics updated");
  }
});

$("#mobile-menu").addEventListener("click", () => $(".sidebar").classList.toggle("open"));

window.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    $("#project-search").focus();
  }
  if (e.key === "Escape") closeModal();
});

(async () => {
  await loadProjects();

  if (state.projectId && state.projects.some((p) => p.id === state.projectId)) {
    if (state.page !== "samples") await loadDatasets();
    setPage(state.page === "hub" ? "hub" : state.page);
  } else {
    state.projectId = "";
    state.datasetId = "";
    localStorage.removeItem("pybi.project");
    localStorage.removeItem("pybi.dataset");
    setPage(state.page);
  }
})();
