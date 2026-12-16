const config = window.PYBI_COPILOT;

if (config) {
  const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
  const launcher = document.createElement("button");
  launcher.type = "button";
  launcher.className = "copilot-launcher";
  launcher.setAttribute("aria-label", "Open PyBI Copilot chat");
  launcher.setAttribute("aria-expanded", "false");
  launcher.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5.75A2.75 2.75 0 0 1 6.75 3h10.5A2.75 2.75 0 0 1 20 5.75v7.5A2.75 2.75 0 0 1 17.25 16H10l-5.5 4v-4.6A2.74 2.74 0 0 1 4 13.25z"/></svg>';

  const panel = document.createElement("section");
  panel.className = "copilot-panel";
  panel.setAttribute("aria-label", "PyBI Copilot");
  panel.hidden = true;
  panel.innerHTML = `
    <header class="copilot-header">
      <div class="copilot-heading"><strong>PyBI Copilot</strong><span class="copilot-status">Ollama Cloud · checking setup…</span></div>
      <div class="copilot-header-actions"><select class="copilot-history" aria-label="Conversation history"><option value="">Recent conversations</option></select><button class="copilot-new" type="button">New chat</button><button class="copilot-close" type="button" aria-label="Close chat">×</button></div>
    </header>
    <div class="copilot-messages" aria-live="polite">
      <div class="copilot-message copilot-assistant">Ask about your selected dataset, its quality, or data science. I use aggregate summaries only.</div>
    </div>
    <form class="copilot-form">
      <textarea class="copilot-input" maxlength="6000" rows="2" aria-label="Message PyBI Copilot" placeholder="Ask a question…" required></textarea>
      <button class="copilot-send" type="submit" aria-label="Send message">Send</button>
    </form>
    <div class="copilot-footnote">Authorized project summaries, profiling, and saved analysis metrics provide context; raw dataset rows are not sent.</div>
  `;
  document.body.append(launcher, panel);

  const messages = panel.querySelector(".copilot-messages");
  const form = panel.querySelector(".copilot-form");
  const input = panel.querySelector(".copilot-input");
  const send = panel.querySelector(".copilot-send");
  const contextKey = (context) => `pybi.copilot.v1:${JSON.stringify({ project_id: context?.project_id || null, dataset_id: context?.dataset_id || null })}`;
  let activeContextKey = contextKey(config.getContext?.() || {});
  let conversationId = localStorage.getItem(activeContextKey) || "";
  const historySelect = panel.querySelector(".copilot-history");
  const statusLabel = panel.querySelector(".copilot-status");

  async function request(path, options = {}) {
    const token = await config.getAccessToken();
    if (!token) throw new Error("Your session expired. Sign in again, then reopen Copilot.");
    const response = await fetch(path, {
      ...options,
      headers: { ...(options.headers || {}), Authorization: `Bearer ${token}` },
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Copilot request failed.");
    return data;
  }

  function showInitialMessage() {
    messages.replaceChildren();
    addMessage("assistant", "Ask about your selected dataset, its quality, or data science. I use aggregate summaries only.");
  }

  async function loadConversation(id) {
    if (!id) return;
    const data = await request(`${config.endpoint.replace(/\/chat$/, "")}/conversations/${encodeURIComponent(id)}`);
    const context = config.getContext?.() || {};
    if (data.project_id !== (context.project_id || null) || data.dataset_id !== (context.dataset_id || null)) {
      throw new Error("This conversation belongs to a different project or dataset.");
    }
    messages.replaceChildren();
    for (const item of data.messages || []) addMessage(item.role, item.content);
    conversationId = data.id;
    localStorage.setItem(activeContextKey, conversationId);
  }

  async function loadConversationList() {
    try {
      const context = config.getContext?.() || {};
      const query = context.project_id ? `?project_id=${encodeURIComponent(context.project_id)}` : "";
      const rows = await request(`${config.endpoint.replace(/\/chat$/, "")}/conversations${query}`);
      const allowed = rows.filter((item) => item.dataset_id === (context.dataset_id || null));
      historySelect.innerHTML = '<option value="">Recent conversations</option>' + allowed.map((item) => `<option value="${escapeHtml(item.id)}" ${item.id === conversationId ? "selected" : ""}>${escapeHtml(item.title || "Conversation")}</option>`).join("");
    } catch (error) {
      statusLabel.textContent = error.message;
    }
  }

  async function restoreSavedConversation() {
    showInitialMessage();
    conversationId = localStorage.getItem(activeContextKey) || "";
    if (!conversationId) return;
    try { await loadConversation(conversationId); }
    catch { localStorage.removeItem(activeContextKey); conversationId = ""; showInitialMessage(); }
  }

  async function activateCurrentContext() {
    const nextKey = contextKey(config.getContext?.() || {});
    if (nextKey === activeContextKey) return;
    activeContextKey = nextKey;
    await restoreSavedConversation();
    await loadConversationList();
  }

  async function refreshProviderStatus() {
    try {
      const result = await request(`${config.endpoint.replace(/\/chat$/, "")}/status`);
      statusLabel.textContent = result.configured ? `${result.provider} · ${result.model} · ready` : `${result.provider} · server key required`;
    } catch (error) { statusLabel.textContent = error.message; }
  }

  function setOpen(open) {
    panel.hidden = !open;
    launcher.setAttribute("aria-expanded", String(open));
    if (open) input.focus();
  }

  function addMessage(role, text) {
    const item = document.createElement("div");
    item.className = `copilot-message copilot-${role}`;
    item.textContent = text;
    messages.append(item);
    messages.scrollTop = messages.scrollHeight;
  }

  launcher.addEventListener("click", () => setOpen(panel.hidden));
  panel.querySelector(".copilot-close").addEventListener("click", () => setOpen(false));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !panel.hidden) setOpen(false);
  });

  panel.querySelector(".copilot-new").addEventListener("click", () => {
    conversationId = "";
    localStorage.removeItem(activeContextKey);
    historySelect.value = "";
    showInitialMessage();
    input.focus();
  });
  historySelect.addEventListener("change", async () => {
    if (!historySelect.value) return;
    try { await loadConversation(historySelect.value); }
    catch (error) { addMessage("error", error.message); }
  });

  restoreSavedConversation();
  loadConversationList();
  refreshProviderStatus();

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message || send.disabled) return;

    await activateCurrentContext();
    addMessage("user", message);
    input.value = "";
    send.disabled = true;
    send.textContent = "…";
    try {
      const data = await request(config.endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...(config.getContext?.() || {}),
          conversation_id: conversationId || null,
          message,
        }),
      });
      const reply = String(data.reply || "");
      addMessage("assistant", reply);
      conversationId = data.conversation_id || conversationId;
      if (conversationId) localStorage.setItem(activeContextKey, conversationId);
      await loadConversationList();
    } catch (error) {
      addMessage("error", error.message || "Could not reach PyBI Copilot.");
    } finally {
      send.disabled = false;
      send.textContent = "Send";
      input.focus();
    }
  });
}
