// DarijaNLP web client: no framework, no build step.
(() => {
  const $ = (id) => document.getElementById(id);
  const chat = $("chat"), input = $("input"), form = $("composer"), sendBtn = $("send");
  const langSel = $("lang"), counter = $("counter");
  const LANG_LABEL = { darija_ar: "الدارجة", darija_latin: "Darija (latin)", msa: "الفصحى", fr: "FR", en: "EN" };

  // Browser storage may be unavailable (private mode, sandbox): keep state in memory then.
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch { return null; } },
    set(k, v) { try { v === null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch {} },
  };
  let conversationId = store.get("darijanlp.conv");
  langSel.value = store.get("darijanlp.lang") || "auto";

  fetch("/api/config").then((r) => r.json()).then((c) => { $("issues-link").href = c.issues_url; }).catch(() => {});

  const escapeHtml = (s) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  // Minimal, safe Markdown: escape first, then bold, lists, line breaks, links.
  function render(md) {
    const lines = escapeHtml(md).split("\n");
    let html = "", inList = false;
    for (const raw of lines) {
      let line = raw.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
        .replace(/(https?:\/\/[^\s)]+)/g, '<a href="$1" target="_blank" rel="noopener">$1</a>');
      const item = line.match(/^\s*(?:[-*•]|\d+[.)])\s+(.*)/);
      if (item) {
        if (!inList) { html += "<ul>"; inList = true; }
        html += `<li dir="auto">${item[1]}</li>`;
      } else {
        if (inList) { html += "</ul>"; inList = false; }
        if (line.trim()) html += `<p dir="auto">${line}</p>`;
      }
    }
    return html + (inList ? "</ul>" : "");
  }

  function addMessage(role, html) {
    $("welcome")?.remove();
    const row = document.createElement("div");
    row.className = `msg ${role}`;
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.setAttribute("dir", "auto");
    bubble.innerHTML = html;
    row.appendChild(bubble);
    chat.appendChild(row);
    chat.scrollTop = chat.scrollHeight;
    row.scrollIntoView({ behavior: "smooth", block: "end" });
    return bubble;
  }

  function addMeta(bubble, data) {
    const meta = document.createElement("div");
    meta.className = "meta";
    for (const s of data.sources || []) {
      const a = document.createElement("a");
      a.className = "chip"; a.href = s.url; a.target = "_blank"; a.rel = "noopener";
      a.textContent = `📄 ${s.label} · ${s.title}`; a.dir = "auto"; a.title = s.title;
      meta.appendChild(a);
    }
    const tag = document.createElement("span");
    tag.className = "tag";
    tag.textContent = `${LANG_LABEL[data.reply_language] || data.reply_language} · ${(data.latency_ms / 1000).toFixed(1)}s`;
    meta.appendChild(tag);
    for (const [val, label] of [[1, "👍"], [-1, "👎"]]) {
      const b = document.createElement("button");
      b.className = "fb"; b.textContent = label; b.title = val > 0 ? "Utile" : "Pas utile";
      b.onclick = () => sendFeedback(data.message_id, val, b, meta);
      meta.appendChild(b);
    }
    bubble.appendChild(meta);
  }

  async function sendFeedback(messageId, rating, btn, meta) {
    let comment = null;
    if (rating < 0) comment = prompt("Qu'est-ce qui n'allait pas ? / شنو ماكانش مزيان؟ (optionnel)") || null;
    try {
      const r = await fetch("/api/feedback", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message_id: messageId, rating, comment }),
      });
      if (!r.ok) throw new Error();
      meta.querySelectorAll(".fb").forEach((b) => { b.disabled = true; });
      btn.classList.add("chosen");
    } catch { alert("Feedback non envoyé, réessayez."); }
  }

  async function send(text) {
    addMessage("user", render(text));
    const typing = addMessage("bot", '<span class="typing"><span></span><span></span><span></span></span>');
    sendBtn.disabled = true;
    try {
      const r = await fetch("/api/chat", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, conversation_id: conversationId, lang: langSel.value }),
      });
      const data = await r.json().catch(() => ({}));
      typing.parentElement.remove();
      if (!r.ok) {
        addMessage("error", render(data.detail || "Erreur réseau / مشكل فالاتصال."));
        return;
      }
      conversationId = data.conversation_id;
      store.set("darijanlp.conv", conversationId);
      const bubble = addMessage("bot", render(data.answer));
      addMeta(bubble, data);
    } catch {
      typing.parentElement.remove();
      addMessage("error", render("Le serveur ne répond pas (il redémarre peut-être, ~1 min). Réessayez. / السيرفر ما جاوبش، عاود من بعد شوية."));
    } finally {
      sendBtn.disabled = false;
      input.focus();
    }
  }

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text || sendBtn.disabled) return;
    input.value = ""; autosize(); send(text);
  });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); }
  });
  function autosize() {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 160) + "px";
    counter.textContent = `${input.value.length} / 1000`;
  }
  input.addEventListener("input", autosize);
  document.querySelectorAll(".example").forEach((b) => b.addEventListener("click", () => send(b.textContent)));
  langSel.addEventListener("change", () => store.set("darijanlp.lang", langSel.value));
  $("new-chat").onclick = () => { conversationId = null; store.set("darijanlp.conv", null); location.reload(); };

  const dialog = $("report-dialog");
  $("report-btn").onclick = () => dialog.showModal();
  $("report-form").addEventListener("submit", async (e) => {
    if (e.submitter?.value !== "default") return;
    e.preventDefault();
    const description = $("report-text").value.trim();
    if (description.length < 3) return;
    try {
      const r = await fetch("/api/report", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ conversation_id: conversationId, category: $("report-category").value, description }),
      });
      if (!r.ok) throw new Error();
      dialog.close(); $("report-text").value = "";
      alert("Merci, problème signalé ✔ / شكرا، توصلنا بالبلاغ ديالك.");
    } catch { alert("Envoi impossible, réessayez."); }
  });
})();
