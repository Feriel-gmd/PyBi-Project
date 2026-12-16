"use strict";

(function registerMergeUI(global) {
  const escapeHtml = (value) => String(value ?? "").replace(/[&<>\"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);

  const state = { context: null, sources: {}, preview: null };

  function render(context) {
    state.context = context;
    const datasets = context.state.datasets || [];
    if (!context.state.projectId || datasets.length < 2) {
      context.content.innerHTML = context.heading("DATA WORKSPACE", "Merge & Combine", "Join datasets by keys or append rows with schema alignment.") + context.empty(
        "Two datasets are required",
        "Import at least two datasets into this project before combining them.",
        '<button class="btn primary" id="merge-back-data">Open Data Hub</button>'
      );
      document.querySelector("#merge-back-data")?.addEventListener("click", () => context.setPage("data"));
      return;
    }

    const first = datasets.find((item) => item.id === context.state.datasetId) || datasets[0];
    const second = datasets.find((item) => item.id !== first.id) || datasets[1];
    state.sources = {
      left: { datasetId: first.id, versionId: first.active_version_id, schema: first.schema || [], versions: [] },
      right: { datasetId: second.id, versionId: second.active_version_id, schema: second.schema || [], versions: [] },
    };
    state.preview = null;

    const datasetOptions = (selectedId) => datasets.map((item) =>
      `<option value="${escapeHtml(item.id)}" ${item.id === selectedId ? "selected" : ""}>${escapeHtml(item.name)}</option>`
    ).join("");

    context.content.innerHTML = context.heading(
      "DATA WORKSPACE", "Merge & Combine",
      "Preview join or append results before saving. Source datasets and versions remain unchanged.",
      '<button class="btn" id="merge-back-data">← Data Hub</button>'
    ) + `
      <section class="panel merge-builder">
        <div class="panel-title"><div><h2>Combine datasets</h2><p>Select source versions and inspect key compatibility before saving.</p></div></div>
        <div class="form-field merge-operation"><label for="merge-operation">Operation</label><select class="select" id="merge-operation"><option value="join">Join columns by key</option><option value="append">Append rows</option></select></div>
        <div class="merge-source-grid">
          ${sourceCard("left", "Left dataset", datasetOptions(first.id))}
          ${sourceCard("right", "Right dataset", datasetOptions(second.id))}
        </div>
        <div class="merge-join-options" id="merge-join-options">
          <h3>Join configuration</h3>
          <p class="muted">Select matching key columns in the same order. Multiple keys create a composite key.</p>
          <div class="merge-key-grid">
            <div class="form-field"><label for="merge-left-keys">Left join keys</label><select id="merge-left-keys" class="select" multiple size="5"></select></div>
            <div class="form-field"><label for="merge-right-keys">Right join keys</label><select id="merge-right-keys" class="select" multiple size="5"></select></div>
          </div>
          <div class="merge-options-grid">
            <div class="form-field"><label for="merge-join-type">Join type</label><select id="merge-join-type" class="select"><option value="inner">Inner</option><option value="left" selected>Left</option><option value="right">Right</option><option value="outer">Outer</option></select></div>
            <div class="form-field"><label for="merge-relationship">Key relationship validation</label><select id="merge-relationship" class="select"><option value="many_to_many" selected>Allow many-to-many</option><option value="one_to_one">One-to-one</option><option value="one_to_many">One-to-many</option><option value="many_to_one">Many-to-one</option></select></div>
            <div class="form-field"><label for="merge-conflicts">Same-name columns</label><select id="merge-conflicts" class="select"><option value="suffix" selected>Keep both with suffixes</option><option value="keep_left">Keep left value</option><option value="keep_right">Keep right value</option><option value="error">Reject conflicts</option></select></div>
          </div>
          <div class="merge-options-grid merge-suffix-grid">
            <div class="form-field"><label for="merge-left-suffix">Left suffix</label><input class="input" id="merge-left-suffix" value="__left" maxlength="24"></div>
            <div class="form-field"><label for="merge-right-suffix">Right suffix</label><input class="input" id="merge-right-suffix" value="__right" maxlength="24"></div>
          </div>
        </div>
        <div class="button-row merge-actions"><button class="btn primary" id="merge-preview">Preview combine</button><span class="muted" id="merge-preview-status">Choose settings, then preview the expected result.</span></div>
      </section>
      <section id="merge-preview-panel"></section>
      <section class="panel" id="merge-save-panel" hidden>
        <div class="panel-title"><div><h2>Save result</h2><p>Save as a derived dataset or as a new immutable version of an existing dataset.</p></div></div>
        <div class="merge-options-grid">
          <div class="form-field"><label for="merge-save-mode">Save as</label><select class="select" id="merge-save-mode"><option value="derived_dataset">New derived dataset</option><option value="new_version">New version of a dataset</option></select></div>
          <div class="form-field" id="merge-name-field"><label for="merge-result-name">New dataset name</label><input class="input" id="merge-result-name" value="${escapeHtml(first.name)} combined" maxlength="80"></div>
          <div class="form-field" id="merge-target-field" hidden><label for="merge-target-dataset">Target dataset</label><select class="select" id="merge-target-dataset">${datasetOptions(first.id)}</select></div>
        </div>
        <div class="button-row merge-actions"><button class="btn primary" id="merge-save" disabled>Save merge result</button></div>
      </section>
      <section class="panel"><div class="panel-title"><div><h2>Merge history</h2><p>Recorded source identities, versions, operation settings, and result versions.</p></div></div><div id="merge-history" class="run-list">Loading merge history…</div></section>
    `;

    document.querySelector("#merge-back-data").addEventListener("click", () => context.setPage("data"));
    document.querySelector("#merge-operation").addEventListener("change", () => {
      const appendMode = document.querySelector("#merge-operation").value === "append";
      document.querySelector("#merge-join-options").hidden = appendMode;
      const status = document.querySelector("#merge-preview-status");
      if (appendMode) {
        status.textContent = "Append mode aligns the union of both schemas and fills absent columns with missing values.";
        status.className = "muted";
      } else {
        renderKeyCompatibility();
      }
      invalidatePreview();
    });
    for (const side of ["left", "right"]) {
      document.querySelector(`#merge-${side}-dataset`).addEventListener("change", (event) => loadSource(side, event.target.value));
      document.querySelector(`#merge-${side}-version`).addEventListener("change", (event) => {
        const source = state.sources[side];
        source.versionId = event.target.value;
        const version = source.versions.find((item) => item.id === source.versionId);
        source.schema = version?.schema || [];
        renderKeyOptions();
        invalidatePreview();
      });
    }
    ["#merge-left-keys", "#merge-right-keys"].forEach((selector) => document.querySelector(selector).addEventListener("change", () => { renderKeyCompatibility(); invalidatePreview(); }));
    document.querySelectorAll("#merge-join-type,#merge-relationship,#merge-conflicts,#merge-left-suffix,#merge-right-suffix").forEach((input) => input.addEventListener("change", invalidatePreview));
    document.querySelectorAll("#merge-left-suffix,#merge-right-suffix").forEach((input) => input.addEventListener("input", invalidatePreview));
    document.querySelector("#merge-preview").addEventListener("click", previewMerge);
    document.querySelector("#merge-save-mode").addEventListener("change", updateSaveMode);
    document.querySelector("#merge-save").addEventListener("click", saveMerge);
    renderKeyOptions();
    renderKeyCompatibility();
    loadSource("left", first.id);
    loadSource("right", second.id);
    loadHistory();
  }

  function sourceCard(side, title, options) {
    const source = state.sources[side];
    const version = source.versionId || "";
    return `<article class="merge-source-card"><h3>${escapeHtml(title)}</h3>
      <div class="form-field"><label for="merge-${side}-dataset">Dataset</label><select class="select" id="merge-${side}-dataset">${options}</select></div>
      <div class="form-field"><label for="merge-${side}-version">Version</label><select class="select" id="merge-${side}-version"><option value="${escapeHtml(version)}">Active version</option></select></div>
      <div class="merge-schema-summary" id="merge-${side}-summary">${source.schema.length} columns · choose another version to inspect its schema</div>
    </article>`;
  }

  async function loadSource(side, datasetId) {
    const context = state.context;
    const dataset = context.state.datasets.find((item) => item.id === datasetId);
    if (!dataset) return;
    const source = state.sources[side];
    source.datasetId = datasetId;
    try {
      const versions = await context.api(`/api/datasets/${encodeURIComponent(datasetId)}/versions`);
      if (source.datasetId !== datasetId) return;
      source.versions = versions;
      const active = source.versions.find((item) => item.active) || source.versions[0];
      source.versionId = active?.id || dataset.active_version_id;
      source.schema = active?.schema || dataset.schema || [];
      const select = document.querySelector(`#merge-${side}-version`);
      select.innerHTML = source.versions.map((version) => `<option value="${escapeHtml(version.id)}" ${version.id === source.versionId ? "selected" : ""}>${escapeHtml(version.label)}${version.active ? " · active" : ""}</option>`).join("");
      document.querySelector(`#merge-${side}-summary`).textContent = `${source.schema.length} columns · ${Number(active?.row_count || dataset.row_count).toLocaleString()} rows`;
      renderKeyOptions();
      renderKeyCompatibility();
      invalidatePreview();
    } catch (error) {
      context.toast(error.message, true);
    }
  }

  function renderKeyOptions() {
    for (const side of ["left", "right"]) {
      const select = document.querySelector(`#merge-${side}-keys`);
      if (!select) continue;
      const current = new Set([...select.selectedOptions].map((option) => option.value));
      const schema = state.sources[side].schema || [];
      select.innerHTML = schema.map((field) => `<option value="${escapeHtml(field.name)}" ${current.has(field.name) ? "selected" : ""}>${escapeHtml(field.name)} · ${escapeHtml(field.semantic_type || field.type)}</option>`).join("");
      document.querySelector(`#merge-${side}-summary`).textContent = `${schema.length} columns`;
    }
    const left = document.querySelector("#merge-left-keys");
    const right = document.querySelector("#merge-right-keys");
    if (!left.selectedOptions.length && !right.selectedOptions.length) {
      const rightNames = new Set(state.sources.right.schema.map((field) => field.name));
      const common = state.sources.left.schema.find((field) => rightNames.has(field.name));
      if (common) {
        [...left.options].find((option) => option.value === common.name).selected = true;
        [...right.options].find((option) => option.value === common.name).selected = true;
      }
    }
  }

  function selectedKeys(side) {
    return [...document.querySelector(`#merge-${side}-keys`).selectedOptions].map((option) => option.value);
  }

  function renderKeyCompatibility() {
    const target = document.querySelector("#merge-preview-status");
    if (!target) return;
    const leftKeys = selectedKeys("left");
    const rightKeys = selectedKeys("right");
    if (!leftKeys.length || leftKeys.length !== rightKeys.length) {
      target.textContent = "Select the same number of join keys on both datasets.";
      target.className = "text-amber";
      return;
    }
    const rightFields = new Map(state.sources.right.schema.map((field) => [field.name, field]));
    const compatibility = leftKeys.map((name, index) => {
      const leftField = state.sources.left.schema.find((field) => field.name === name);
      const rightField = rightFields.get(rightKeys[index]);
      const leftType = leftField?.semantic_type || leftField?.type;
      const rightType = rightField?.semantic_type || rightField?.type;
      return { label: `${name} ↔ ${rightKeys[index]}: ${leftType} / ${rightType}`, compatible: leftType === rightType };
    });
    target.textContent = compatibility.map((pair) => pair.label).join(" · ");
    target.className = compatibility.every((pair) => pair.compatible) ? "text-green" : "text-amber";
  }

  function buildPayload() {
    return {
      project_id: state.context.state.projectId,
      operation: document.querySelector("#merge-operation").value,
      left_dataset_id: state.sources.left.datasetId,
      left_version_id: state.sources.left.versionId,
      right_dataset_id: state.sources.right.datasetId,
      right_version_id: state.sources.right.versionId,
      join_type: document.querySelector("#merge-join-type").value,
      left_keys: selectedKeys("left"),
      right_keys: selectedKeys("right"),
      relationship: document.querySelector("#merge-relationship").value,
      conflict_policy: document.querySelector("#merge-conflicts").value,
      left_suffix: document.querySelector("#merge-left-suffix").value.trim() || "__left",
      right_suffix: document.querySelector("#merge-right-suffix").value.trim() || "__right",
    };
  }

  function invalidatePreview() {
    state.preview = null;
    const panel = document.querySelector("#merge-preview-panel");
    if (panel) panel.innerHTML = "";
    const savePanel = document.querySelector("#merge-save-panel");
    if (savePanel) savePanel.hidden = true;
  }

  async function previewMerge() {
    const button = document.querySelector("#merge-preview");
    const status = document.querySelector("#merge-preview-status");
    button.disabled = true;
    button.textContent = "Previewing…";
    try {
      const result = await state.context.api("/api/merge/preview", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(buildPayload()),
      });
      state.preview = result.can_save ? result : null;
      renderPreview(result);
      status.textContent = result.can_save ? "Preview ready. Source datasets are unchanged." : result.error;
      status.className = result.can_save ? "text-green" : "text-amber";
      document.querySelector("#merge-save-panel").hidden = !result.can_save;
      updateSaveMode();
    } catch (error) {
      state.context.toast(error.message, true);
    } finally {
      button.disabled = false;
      button.textContent = "Preview combine";
    }
  }

  function renderPreview(result) {
    const panel = document.querySelector("#merge-preview-panel");
    if (!result.can_save) {
      panel.innerHTML = `<div class="panel merge-warning"><strong>Cannot preview this operation</strong><p>${escapeHtml(result.error)}</p></div>`;
      return;
    }
    const validation = (result.validation || []).map((item) => `<li class="merge-validation ${escapeHtml(item.status)}"><b>${escapeHtml(item.check)}</b><span>${escapeHtml(item.detail)}</span></li>`).join("");
    const warnings = (result.warnings || []).map((warning) => `<p class="text-amber">⚠ ${escapeHtml(warning)}</p>`).join("");
    const columns = result.schema.map((field) => `<th>${escapeHtml(field.name)}<small>${escapeHtml(field.type)}</small></th>`).join("");
    const rows = result.sample.map((row) => `<tr>${result.schema.map((field) => `<td>${escapeHtml(row[field.name])}</td>`).join("")}</tr>`).join("");
    const rowDelta = Number(result.row_delta_from_left || 0);
    const deltaText = `${rowDelta > 0 ? "+" : ""}${rowDelta.toLocaleString()} rows vs left source`;
    panel.innerHTML = `<section class="panel merge-preview-panel"><div class="panel-title"><div><h2>${result.operation === "append" ? "Append preview" : "Join preview"}</h2><p>${escapeHtml(result.left_dataset)} (${Number(result.left_rows).toLocaleString()} rows) + ${escapeHtml(result.right_dataset)} (${Number(result.right_rows).toLocaleString()} rows)</p></div><span class="tag processed">${Number(result.result_rows).toLocaleString()} output rows · ${escapeHtml(deltaText)} · ${result.result_columns} columns</span></div><div class="merge-validation-grid"><ul>${validation}</ul></div>${warnings}<div class="table-wrap"><table><thead><tr>${columns}</tr></thead><tbody>${rows}</tbody></table></div><p class="muted">Showing ${result.sample.length} preview rows. Confirm settings below to save the result.</p></section>`;
  }

  function updateSaveMode() {
    const mode = document.querySelector("#merge-save-mode")?.value;
    const nameField = document.querySelector("#merge-name-field");
    const targetField = document.querySelector("#merge-target-field");
    const saveButton = document.querySelector("#merge-save");
    if (!nameField || !targetField || !saveButton) return;
    nameField.hidden = mode !== "derived_dataset";
    targetField.hidden = mode !== "new_version";
    saveButton.disabled = !state.preview;
  }

  async function saveMerge() {
    if (!state.preview) return;
    const button = document.querySelector("#merge-save");
    button.disabled = true;
    button.textContent = "Saving…";
    try {
      const body = {
        ...buildPayload(),
        save_mode: document.querySelector("#merge-save-mode").value,
        result_name: document.querySelector("#merge-result-name").value.trim(),
        target_dataset_id: document.querySelector("#merge-target-dataset").value || null,
      };
      const result = await state.context.api("/api/merge/save", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      state.context.toast(`Saved ${result.dataset_name} · v${result.version_number}`);
      state.context.state.datasets = await state.context.api(`/api/projects/${state.context.state.projectId}/datasets`);
      state.context.state.projects = await state.context.api("/api/projects");
      state.context.state.datasetId = result.dataset_id;
      localStorage.setItem("pybi.dataset", result.dataset_id);
      state.context.setPage("data");
    } catch (error) {
      state.context.toast(error.message, true);
      button.disabled = false;
      button.textContent = "Save merge result";
    }
  }

  async function loadHistory() {
    const container = document.querySelector("#merge-history");
    try {
      const records = await state.context.api(`/api/projects/${state.context.state.projectId}/merges`);
      if (!container) return;
      container.innerHTML = records.length ? records.map((record) => {
        const params = record.parameters || {};
        const detail = params.operation === "join"
          ? `${escapeHtml(params.join_type)} join · ${escapeHtml((params.left_keys || []).join(", "))} ↔ ${escapeHtml((params.right_keys || []).join(", "))}`
          : "Append rows · schemas aligned";
        return `<article class="run-row"><div><strong>${escapeHtml(record.result_name || "Result dataset")} · ${escapeHtml(record.operation)}</strong><small>${escapeHtml(record.left_name || record.left_dataset_id)} v${escapeHtml(record.left_version_id.slice(0, 8))} + ${escapeHtml(record.right_name || record.right_dataset_id)} v${escapeHtml(record.right_version_id.slice(0, 8))}</small><small>${detail} · result version ${escapeHtml(record.result_version_id.slice(0, 8))} · ${new Date(record.created_at).toLocaleString()}</small></div></article>`;
      }).join("") : '<p class="muted">No merge history for this project yet.</p>';
    } catch (error) {
      if (container) container.innerHTML = `<p class="text-amber">${escapeHtml(error.message)}</p>`;
    }
  }

  global.PybiMergeUI = { render };
})(window);
