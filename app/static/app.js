// DarijaNLP web client: no framework, no build step.
(() => {
  const $ = (id) => document.getElementById(id);
  const chat = $("chat"), input = $("input"), form = $("composer"), sendBtn = $("send");
  const langSel = $("lang"), counter = $("counter"), toastEl = $("toast");
  const LANG_LABEL = {
    darija_ar: "Répondu en darija", darija_latin: "Répondu en darija (3arbiya)",
    msa: "Répondu en arabe standard", fr: "Répondu en français", en: "Répondu en anglais",
  };

  // Browser storage may be unavailable (private mode, sandbox): keep state in memory then.
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch { return null; } },
    set(k, v) { try { v === null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch {} },
  };
  let conversationId = store.get("darijanlp.conv");
  langSel.value = store.get("darijanlp.lang") || "auto";

  fetch("/api/config").then((r) => r.json()).then((c) => { $("issues-link").href = c.issues_url; }).catch(() => {});

  let toastTimer;
  function toast(text) {
    toastEl.textContent = text;
    toastEl.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toastEl.hidden = true; }, 3500);
  }

  const escapeHtml = (s) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  // Minimal, safe Markdown: escape first, then bold, citations, lists, links.
  function render(md) {
    const lines = escapeHtml(md).split("\n");
    let html = "", inList = false;
    for (const raw of lines) {
      const line = raw.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
        .replace(/\[(P\d+(?:,\s*P\d+)*)\]/g, '<span class="cite">$1</span>')
        .replace(/(https?:\/\/[^\s)<]+)/g, '<a href="$1" target="_blank" rel="noopener">$1</a>');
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
    row.scrollIntoView({ behavior: "smooth", block: "end" });
    return bubble;
  }

  function addStamps(bubble, sources) {
    if (!sources || !sources.length) return;
    const wrap = document.createElement("div");
    wrap.className = "stamps";
    wrap.setAttribute("aria-label", "Fiches officielles utilisées");
    for (const s of sources) {
      const a = document.createElement("a");
      a.className = "stamp fresh"; a.href = s.url; a.target = "_blank"; a.rel = "noopener";
      a.title = `${s.title} (fiche officielle idarati.ma)`;
      const b = document.createElement("b"); b.textContent = s.label;
      const span = document.createElement("span"); span.dir = "auto"; span.textContent = s.title;
      a.append(b, span);
      wrap.appendChild(a);
    }
    bubble.appendChild(wrap);
  }

  function addFooter(bubble, data) {
    const foot = document.createElement("div");
    foot.className = "answer-foot";
    const info = document.createElement("span");
    info.textContent = `${LANG_LABEL[data.reply_language] || ""} en ${(data.latency_ms / 1000).toFixed(1).replace(".", ",")} s`;
    const rate = document.createElement("div");
    rate.className = "rate";
    const q = document.createElement("span"); q.textContent = "Réponse utile ?";
    const yes = document.createElement("button"); yes.type = "button"; yes.textContent = "Oui";
    const no = document.createElement("button"); no.type = "button"; no.textContent = "Non";
    [yes, no].forEach((b) => b.setAttribute("aria-pressed", "false"));
    yes.onclick = () => sendFeedback(data.message_id, 1, null, yes, rate);
    no.onclick = () => openComment(foot, data.message_id, no, rate);
    rate.append(q, yes, no);
    foot.append(info, rate);
    bubble.appendChild(foot);
  }

  function openComment(foot, messageId, btn, rate) {
    if (foot.querySelector(".fb-form")) return;
    const f = document.createElement("form");
    f.className = "fb-form";
    const field = document.createElement("input");
    field.placeholder = "Qu'est-ce qui n'allait pas ? (facultatif)"; field.maxLength = 1000; field.dir = "auto";
    field.setAttribute("aria-label", "Ce qui n'allait pas");
    const send = document.createElement("button"); send.type = "submit"; send.textContent = "Envoyer l'avis";
    f.append(field, send);
    f.onsubmit = (e) => { e.preventDefault(); sendFeedback(messageId, -1, field.value.trim() || null, btn, rate, f); };
    foot.appendChild(f);
    field.focus();
  }

  async function sendFeedback(messageId, rating, comment, btn, rate, formEl) {
    try {
      const r = await fetch("/api/feedback", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message_id: messageId, rating, comment }),
      });
      if (!r.ok) throw new Error();
      rate.querySelectorAll("button").forEach((b) => { b.disabled = true; });
      btn.setAttribute("aria-pressed", "true");
      formEl?.remove();
      toast("Avis envoyé. Merci !");
    } catch { toast("L'avis n'a pas été envoyé. Réessayez."); }
  }

  async function send(text) {
    addMessage("user", render(text));
    const typing = addMessage("bot", '<span class="typing" aria-label="Recherche dans les fiches officielles"><i></i><i></i><i></i></span>');
    sendBtn.disabled = true;
    try {
      const r = await fetch("/api/chat", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, conversation_id: conversationId, lang: langSel.value }),
      });
      const data = await r.json().catch(() => ({}));
      typing.parentElement.remove();
      if (!r.ok) {
        addMessage("error", render(data.detail || "La connexion a échoué. Vérifiez votre réseau puis renvoyez la question."));
        return;
      }
      conversationId = data.conversation_id;
      store.set("darijanlp.conv", conversationId);
      const bubble = addMessage("bot", render(data.answer));
      addStamps(bubble, data.sources);
      addFooter(bubble, data);
    } catch {
      typing.parentElement.remove();
      addMessage("error", render("Le serveur ne répond pas. Il démarre peut-être : renvoyez la question dans quelques secondes. / السيرفر ما جاوبش، عاود من بعد شوية."));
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
    if (description.length < 3) { $("report-text").focus(); return; }
    try {
      const r = await fetch("/api/report", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ conversation_id: conversationId, category: $("report-category").value, description }),
      });
      if (!r.ok) throw new Error();
      dialog.close(); $("report-text").value = "";
      toast("Signalement envoyé. Merci, on le lit. / توصلنا بالبلاغ ديالك.");
    } catch { toast("Le signalement n'a pas été envoyé. Réessayez."); }
  });
})();
