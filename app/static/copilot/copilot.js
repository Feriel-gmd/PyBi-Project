const config = window.PYBI_COPILOT;

if (config) {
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
      <div><strong>PyBI Copilot</strong><span>Data assistant · read-only</span></div>
      <button class="copilot-close" type="button" aria-label="Close chat">×</button>
    </header>
    <div class="copilot-messages" aria-live="polite">
      <div class="copilot-message copilot-assistant">Ask about your selected dataset, its quality, or data science. I use aggregate summaries only.</div>
    </div>
    <form class="copilot-form">
      <textarea class="copilot-input" maxlength="6000" rows="2" aria-label="Message PyBI Copilot" placeholder="Ask a question…" required></textarea>
      <button class="copilot-send" type="submit" aria-label="Send message">Send</button>
    </form>
    <div class="copilot-footnote">Dataset name and aggregate summaries are used for context; raw rows are not sent.</div>
  `;
  document.body.append(launcher, panel);

  const messages = panel.querySelector(".copilot-messages");
  const form = panel.querySelector(".copilot-form");
  const input = panel.querySelector(".copilot-input");
  const send = panel.querySelector(".copilot-send");
  const history = [];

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

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message || send.disabled) return;

    addMessage("user", message);
    input.value = "";
    send.disabled = true;
    send.textContent = "…";
    try {
      const token = await config.getAccessToken();
      if (!token) throw new Error("Your session expired. Sign in again, then reopen Copilot.");
      const response = await fetch(config.endpoint, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          ...(config.getContext?.() || {}),
          message,
          history: history.slice(-12),
        }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || "Copilot could not answer. Check its setup and try again.");
      const reply = String(data.reply || "");
      addMessage("assistant", reply);
      history.push({ role: "user", content: message }, { role: "assistant", content: reply });
      if (history.length > 12) history.splice(0, history.length - 12);
    } catch (error) {
      addMessage("error", error.message || "Could not reach PyBI Copilot.");
    } finally {
      send.disabled = false;
      send.textContent = "Send";
      input.focus();
    }
  });
}
