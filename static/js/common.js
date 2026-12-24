/* Shared helpers for every page: CSRF-aware JSON fetch, KaTeX rendering, support form. */
(function () {
  "use strict";

  function getCookie(name) {
    const m = document.cookie.match(new RegExp("(^|; )" + name + "=([^;]*)"));
    return m ? decodeURIComponent(m[2]) : "";
  }

  // POST/PUT JSON with the CSRF token. Returns the parsed body; throws {status, data} on HTTP errors.
  async function api(url, { method = "POST", body, keepalive = false } = {}) {
    const res = await fetch(url, {
      method,
      keepalive,
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": getCookie("csrftoken") },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    let data = {};
    try { data = await res.json(); } catch (e) { /* empty body */ }
    if (!res.ok) throw { status: res.status, data };
    return data;
  }

  function renderMath(el) {
    if (!window.renderMathInElement) return;
    window.renderMathInElement(el || document.body, {
      delimiters: [
        { left: "$$", right: "$$", display: true },
        { left: "\\(", right: "\\)", display: false },
        { left: "$", right: "$", display: false },
      ],
      throwOnError: false,
    });
  }

  function escapeHtml(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  // Question text: escaped, except <u>, <b>, <i>. "\\$" is a real dollar sign, kept away from KaTeX in its own span.
  // Same rules as exams/richtext.py.
  function richText(s) {
    return escapeHtml(s).replace(/&lt;(\/?)([ubi])&gt;/g, "<$1$2>")
      .replace(/\\\$|\$\$[\s\S]*?\$\$|\$(?:\\.|[^$\\])*\$/g, (m) => (m === "\\$" ? "<span>$</span>" : m));
  }
  const plainText = (s) => String(s ?? "").replace(/<\/?[ubi]>/g, "").replace(/\\\$/g, "$");

  // Exam screen: Desmos as a floating window (drag by its bar, resize from the corner).
  const DESMOS_URL = "https://www.desmos.com/testing/collegeboard/graphing";
  function calculator() {
    const btn = document.getElementById("desmosToggle");
    const win = document.getElementById("desmosPanel");
    if (!btn || !win) return;
    const body = win.parentElement;
    const frame = win.querySelector(".desmos-frame");
    const set = (open) => {
      if (open && !frame.firstChild) {
        frame.outerHTML = `<iframe class="desmos-frame" title="Desmos calculator" src="${DESMOS_URL}" allow="clipboard-write"></iframe>`;
      }
      win.classList.toggle("open", open);
      body.classList.toggle("calc-open", open);
      btn.classList.toggle("on", open);
      btn.setAttribute("aria-pressed", open);
    };
    btn.addEventListener("click", () => set(!win.classList.contains("open")));
    win.querySelector("[data-close]").addEventListener("click", () => set(false));
    const bar = win.querySelector(".desmos-bar");
    let start = null;
    bar.addEventListener("pointerdown", (e) => {
      if (e.target.closest("button")) return;
      start = { x: e.clientX, y: e.clientY, left: win.offsetLeft, top: win.offsetTop };
      bar.setPointerCapture(e.pointerId);
    });
    bar.addEventListener("pointermove", (e) => {
      if (!start) return;
      const maxL = body.clientWidth - 80, maxT = body.clientHeight - 40;
      win.style.left = Math.max(0, Math.min(maxL, start.left + e.clientX - start.x)) + "px";
      win.style.top = Math.max(0, Math.min(maxT, start.top + e.clientY - start.y)) + "px";
    });
    const stop = () => { start = null; };
    bar.addEventListener("pointerup", stop);
    bar.addEventListener("pointercancel", stop);
  }

  // Exam screen: the "Question 4 of 22" pill opens the navigator pop-up.
  function navPopup() {
    const btn = document.getElementById("navToggle");
    const pop = document.getElementById("navPop");
    if (!btn || !pop) return { close() {} };
    const set = (open) => { pop.classList.toggle("open", open); btn.setAttribute("aria-expanded", open); };
    btn.addEventListener("click", (e) => { e.stopPropagation(); set(!pop.classList.contains("open")); });
    pop.addEventListener("click", (e) => e.stopPropagation());
    document.addEventListener("click", () => set(false));
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") set(false); });
    pop.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => set(false)));
    return { close: () => set(false) };
  }

  const ICON_MARK = '<svg viewBox="0 0 18 22" aria-hidden="true"><path d="M2 2.5A1.5 1.5 0 0 1 3.5 1h11A1.5 1.5 0 0 1 16 2.5V20l-7-4.5L2 20z" stroke-linejoin="round"/></svg>';

  window.SAT = { api, getCookie, renderMath, escapeHtml, richText, plainText, calculator, navPopup, ICON_MARK };

  window.addEventListener("load", () => renderMath(document.body));

  // Bars and rings start at 0 (html.js-anim) and fill once the page is drawn.
  requestAnimationFrame(() => requestAnimationFrame(() => document.documentElement.classList.remove("js-anim")));

  // App shell: collapsible sidebar (desktop), drawer (phones), closable messages.
  document.addEventListener("DOMContentLoaded", () => {
    const root = document.documentElement;
    const toggle = document.getElementById("sideToggle");
    if (toggle) toggle.addEventListener("click", () => {
      const on = root.classList.toggle("side-collapsed");
      try { localStorage.setItem("zc-side", on ? "1" : "0"); } catch (e) { /* private mode */ }
    });
    const open = document.getElementById("drawerOpen");
    const scrim = document.getElementById("scrim");
    const close = () => root.classList.remove("drawer-open");
    if (open) open.addEventListener("click", () => root.classList.add("drawer-open"));
    if (scrim) scrim.addEventListener("click", close);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
    document.querySelectorAll("[data-close-flash]").forEach((b) => b.addEventListener("click", () => b.parentElement.remove()));
  });

  // Support form: sent with fetch so the student stays on the page; falls back to a normal POST.
  document.addEventListener("DOMContentLoaded", () => {
    const form = document.getElementById("supportForm");
    if (!form) return;
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const status = document.getElementById("supportStatus");
      const data = Object.fromEntries(new FormData(form).entries());
      status.className = "help mt-2";
      status.textContent = "Sending…";
      try {
        await api(form.action, { body: data });
        status.className = "flash flash-success mt-3 mb-0";
        status.textContent = "Thank you! Your message was sent.";
        form.querySelector("[name=message]").value = "";
      } catch (err) {
        status.className = "err mt-2";
        status.textContent = (err.data && err.data.error) || "Could not send. Please try again.";
      }
    });
  });
})();
