/*
 * AI receptionist chat widget. Embed on any website with one line:
 *
 *   <script src="https://YOUR-SERVICE/widget.js" defer
 *           data-name="Bright Smile Dental" data-color="#0f766e"></script>
 *
 * Optional attributes: data-api (backend URL; defaults to where this script is served from),
 * data-greeting, data-color, data-name. Open it from your own button with
 * window.ReceptionistChat.open("optional first message").
 *
 * Renders inside a Shadow DOM so the host site's CSS can't break it (and it can't break theirs).
 */
(function () {
  "use strict";
  if (window.ReceptionistChat) return; // loaded twice

  const script = document.currentScript;
  const cfg = {
    api: (script && script.dataset.api) || (script ? new URL(script.src).origin : ""),
    name: (script && script.dataset.name) || "Bright Smile Dental",
    color: (script && script.dataset.color) || "#0f766e",
    greeting:
      (script && script.dataset.greeting) ||
      "Hi! I'm the virtual receptionist. I can answer questions about treatments, prices and insurance, or book, move and cancel appointments.",
  };
  const SUGGESTIONS = ["Book a check-up", "How much is whitening?", "Do you take my insurance?", "I have a toothache"];
  const STORE_KEY = "receptionist-chat-v1";

  // ---- state (sessionStorage so the chat survives page navigation; may be unavailable) ----
  let state = { sessionId: null, messages: [], open: false };
  try {
    const saved = JSON.parse(sessionStorage.getItem(STORE_KEY) || "null");
    if (saved && Array.isArray(saved.messages)) state = saved;
  } catch (_) { /* storage blocked: keep in memory only */ }
  const persist = () => { try { sessionStorage.setItem(STORE_KEY, JSON.stringify(state)); } catch (_) {} };

  // ---- safe markdown: escape everything, then allow bold, lists and source badges ----
  const escapeHtml = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  const inline = (s) => s
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/(?:\[|【)\s*([\w-]+\.(?:md|pdf))\s*(?:\]|】)|\b([\w-]+\.(?:md|pdf))\b/g,
      (_, a, b) => `<span class="src" title="Source: ${a || b}">${docLabel(a || b)}</span>`);
  // "check-ups-and-cleaning.md" -> "Check-ups and cleaning"; "price-list.pdf" -> "Price list"
  function docLabel(file) {
    const words = file.replace(/\.(md|pdf)$/, "").split("-");
    let label = words[0];
    for (let i = 1; i < words.length; i++) {
      // keep hyphenated compounds like check-ups / x-rays / after-care together
      label += (/^(ups|rays|care)$/.test(words[i]) ? "-" : " ") + words[i];
    }
    return label.charAt(0).toUpperCase() + label.slice(1);
  }
  function renderMarkdown(text) {
    let html = "", list = null;
    const close = () => { if (list) { html += `</${list}>`; list = null; } };
    for (const raw of escapeHtml(text).split(/\r?\n/)) {
      const line = raw.trim();
      const b = line.match(/^[-*•]\s+(.*)$/), n = line.match(/^\d+[.)]\s+(.*)$/);
      if (b || n) {
        const type = b ? "ul" : "ol";
        if (list !== type) { close(); html += `<${type}>`; list = type; }
        html += `<li>${inline((b || n)[1])}</li>`;
      } else { close(); if (line) html += `<p>${inline(line)}</p>`; }
    }
    close();
    return html;
  }

  // ---- DOM ----
  const host = document.createElement("div");
  host.id = "receptionist-chat";
  document.body.appendChild(host);
  const root = host.attachShadow({ mode: "open" });
  const initials = cfg.name.split(/\s+/).map((w) => w[0]).join("").slice(0, 2).toUpperCase();

  root.innerHTML = `
  <style>
    :host { all: initial; --brand: ${cfg.color}; }
    * { box-sizing: border-box; font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
    .launcher { position: fixed; right: 24px; bottom: 24px; width: 60px; height: 60px; border-radius: 50%;
      border: 0; background: var(--brand); color: #fff; cursor: pointer; z-index: 2147483000;
      box-shadow: 0 8px 24px rgba(0,0,0,.22); display: grid; place-items: center; transition: transform .15s; }
    .launcher:hover { transform: scale(1.06); }
    .launcher svg { width: 28px; height: 28px; }
    .badge { position: absolute; top: 2px; right: 2px; width: 14px; height: 14px; border-radius: 50%;
      background: #f97316; border: 2px solid #fff; }
    .panel { position: fixed; right: 24px; bottom: 96px; width: 390px; height: min(640px, calc(100vh - 120px));
      background: #fff; border-radius: 18px; box-shadow: 0 18px 60px rgba(15,23,42,.28); z-index: 2147483000;
      display: flex; flex-direction: column; overflow: hidden; opacity: 0; transform: translateY(12px) scale(.98);
      pointer-events: none; transition: opacity .18s, transform .18s; }
    .panel.open { opacity: 1; transform: none; pointer-events: auto; }
    .head { background: var(--brand); color: #fff; padding: 16px 16px 14px; display: flex; align-items: center; gap: 12px; }
    .avatar { width: 40px; height: 40px; border-radius: 50%; background: rgba(255,255,255,.2); display: grid;
      place-items: center; font-weight: 700; font-size: 15px; position: relative; }
    .avatar::after { content: ""; position: absolute; right: 0; bottom: 0; width: 11px; height: 11px;
      border-radius: 50%; background: #4ade80; border: 2px solid var(--brand); }
    .title { font-weight: 650; font-size: 15px; line-height: 1.2; }
    .sub { font-size: 12px; opacity: .85; margin-top: 2px; }
    .x { margin-left: auto; background: transparent; border: 0; color: #fff; cursor: pointer; padding: 6px;
      border-radius: 8px; opacity: .85; }
    .x:hover { background: rgba(255,255,255,.15); opacity: 1; }
    .msgs { flex: 1; overflow-y: auto; padding: 16px; background: #f7f8fa; display: flex; flex-direction: column; gap: 10px; }
    .msg { max-width: 86%; padding: 10px 13px; border-radius: 16px; font-size: 14.5px; line-height: 1.45;
      color: #1d2433; word-wrap: break-word; }
    .bot { background: #fff; border: 1px solid #e6e8ee; align-self: flex-start; border-bottom-left-radius: 5px; }
    .user { background: var(--brand); color: #fff; align-self: flex-end; border-bottom-right-radius: 5px; white-space: pre-wrap; }
    .bot p { margin: 0 0 6px; } .bot p:last-child { margin: 0; }
    .bot ul, .bot ol { margin: 4px 0 6px; padding-left: 20px; } .bot li { margin: 2px 0; }
    .bot code { background: #f1f5f9; padding: 1px 5px; border-radius: 5px; font-size: 13px; }
    .src { display: inline-block; font-size: 11px; font-weight: 600; color: var(--brand);
      background: color-mix(in srgb, var(--brand) 12%, #fff); border-radius: 6px; padding: 1px 7px;
      margin: 0 2px; white-space: nowrap; vertical-align: 1px; }
    .src::before { content: "📄 "; }
    .err { background: #fef2f2; border-color: #fecaca; color: #991b1b; }
    .typing { display: inline-flex; gap: 4px; padding: 14px 14px; }
    .typing span { width: 7px; height: 7px; border-radius: 50%; background: #94a3b8; animation: b 1.2s infinite; }
    .typing span:nth-child(2) { animation-delay: .15s; } .typing span:nth-child(3) { animation-delay: .3s; }
    @keyframes b { 0%, 60%, 100% { transform: translateY(0); opacity: .5; } 30% { transform: translateY(-4px); opacity: 1; } }
    .chips { display: flex; flex-wrap: wrap; gap: 6px; padding: 0 16px 10px; background: #f7f8fa; }
    .chip { border: 1px solid #d7dbe3; background: #fff; border-radius: 999px; padding: 6px 11px; font-size: 13px;
      cursor: pointer; color: #1d2433; }
    .chip:hover { border-color: var(--brand); color: var(--brand); }
    form { display: flex; gap: 8px; padding: 12px; border-top: 1px solid #e6e8ee; background: #fff; }
    input { flex: 1; border: 1px solid #d7dbe3; border-radius: 12px; padding: 11px 13px; font-size: 14.5px; outline: none; color: #1d2433; }
    input:focus { border-color: var(--brand); box-shadow: 0 0 0 3px color-mix(in srgb, var(--brand) 18%, transparent); }
    .send { width: 44px; border: 0; border-radius: 12px; background: var(--brand); color: #fff; cursor: pointer;
      display: grid; place-items: center; }
    .send:disabled { opacity: .45; cursor: default; }
    .foot { text-align: center; font-size: 11px; color: #94a3b8; padding: 0 0 10px; background: #fff; }
    @media (max-width: 480px) {
      .panel { right: 0; bottom: 0; width: 100vw; height: 100dvh; border-radius: 0; }
      .launcher.hide { display: none; }
    }
  </style>
  <button class="launcher" aria-label="Chat with ${escapeHtml(cfg.name)}">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>
    <span class="badge"></span>
  </button>
  <section class="panel" role="dialog" aria-label="${escapeHtml(cfg.name)} assistant">
    <div class="head">
      <div class="avatar">${escapeHtml(initials)}</div>
      <div><div class="title">${escapeHtml(cfg.name)}</div><div class="sub">Virtual receptionist · replies instantly</div></div>
      <button class="x" aria-label="Close chat"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M18 6 6 18M6 6l12 12"/></svg></button>
    </div>
    <div class="msgs" aria-live="polite"></div>
    <div class="chips"></div>
    <form>
      <input placeholder="Type your message…" maxlength="2000" aria-label="Message" autocomplete="off" />
      <button class="send" type="submit" aria-label="Send"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 2 11 13M22 2l-7 20-4-9-9-4z"/></svg></button>
    </form>
    <div class="foot">AI assistant · can make mistakes · for emergencies call (555) 010-2020</div>
  </section>`;

  const $ = (sel) => root.querySelector(sel);
  const msgs = $(".msgs"), input = $("input"), send = $(".send"), panel = $(".panel");
  const launcher = $(".launcher"), chips = $(".chips");

  function bubble(role, text, extra = "") {
    const el = document.createElement("div");
    el.className = `msg ${role} ${extra}`.trim();
    if (role === "bot") el.innerHTML = renderMarkdown(text); // escaped inside renderMarkdown
    else el.textContent = text;
    msgs.appendChild(el);
    msgs.scrollTop = msgs.scrollHeight;
    return el;
  }

  function renderChips() {
    chips.innerHTML = "";
    if (state.messages.some((m) => m.role === "user")) return; // only before the first question
    for (const text of SUGGESTIONS) {
      const c = document.createElement("button");
      c.type = "button"; c.className = "chip"; c.textContent = text;
      c.onclick = () => sendMessage(text);
      chips.appendChild(c);
    }
  }

  function renderAll() {
    msgs.innerHTML = "";
    bubble("bot", cfg.greeting);
    for (const m of state.messages) bubble(m.role, m.text, m.error ? "err" : "");
    renderChips();
  }

  async function sendMessage(text) {
    text = (text || "").trim();
    if (!text || send.disabled) return;
    state.messages.push({ role: "user", text });
    bubble("user", text);
    chips.innerHTML = "";
    input.value = "";
    send.disabled = true;
    const typing = document.createElement("div");
    typing.className = "msg bot typing";
    typing.innerHTML = "<span></span><span></span><span></span>";
    msgs.appendChild(typing);
    msgs.scrollTop = msgs.scrollHeight;
    let reply, error = false;
    try {
      const res = await fetch(`${cfg.api}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, session_id: state.sessionId }),
      });
      if (res.status === 429) { reply = "You're sending messages quickly. Please wait a moment and try again."; error = true; }
      else if (!res.ok) throw new Error(String(res.status));
      else { const data = await res.json(); state.sessionId = data.session_id; reply = data.reply; }
    } catch (_) {
      reply = "Sorry, I can't connect right now. Please try again, or call us on (555) 010-2020.";
      error = true;
    }
    typing.remove();
    state.messages.push({ role: "bot", text: reply, error });
    bubble("bot", reply, error ? "err" : "");
    persist();
    send.disabled = false;
    input.focus();
  }

  function setOpen(open) {
    state.open = open;
    panel.classList.toggle("open", open);
    launcher.classList.toggle("hide", open);
    $(".badge").style.display = "none";
    persist();
    if (open) setTimeout(() => input.focus(), 150);
  }

  launcher.addEventListener("click", () => setOpen(!state.open));
  $(".x").addEventListener("click", () => setOpen(false));
  $("form").addEventListener("submit", (e) => { e.preventDefault(); sendMessage(input.value); });

  window.ReceptionistChat = {
    open(message) { setOpen(true); if (message) sendMessage(message); },
    close() { setOpen(false); },
    reset() { state = { sessionId: null, messages: [], open: state.open }; persist(); renderAll(); },
  };

  renderAll();
  if (state.open) setOpen(true);
})();
