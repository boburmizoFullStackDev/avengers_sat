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

  /* Exam screen: Desmos (College Board version) as a floating window.

     Opening it slides the question to the right (`--calc-push` on .exam-body); dragging the window never moves the
     question, resizing moves it once, when the pointer is released. The iframe is created on the first opening and then
     only hidden, so the graphs survive closing the window and going to the next question. */
  const DESMOS_URL = "https://www.desmos.com/testing/collegeboard/graphing";
  const CALC = { key: "zc-calc-box", w: 600, h: 450, minW: 400, minH: 300, gap: 16, push: 24, minQuestion: 420, twoPanes: 860 };
  function calculator() {
    const btn = document.getElementById("desmosToggle");
    const win = document.getElementById("desmosPanel");
    if (!btn || !win) return { close() {} };
    const body = document.querySelector(".exam-body");
    const split = document.getElementById("split");
    const panes = [...split.querySelectorAll(".pane")];
    const frame = win.querySelector(".calc-frame");
    const bar = win.querySelector(".calc-bar");
    const wide = () => innerWidth >= 1024;
    let box = null, isOpen = false, push = 0, kept = null;

    // --- where the window is ---
    const topEdge = () => body.getBoundingClientRect().top + 12;
    function clamp() {
      const maxW = innerWidth - 2 * CALC.gap, maxH = innerHeight - 2 * CALC.gap;
      box.w = innerWidth < 768 ? maxW : Math.min(Math.max(box.w, Math.min(CALC.minW, maxW)), maxW);
      box.h = Math.min(Math.max(box.h, Math.min(CALC.minH, maxH)), maxH);
      box.x = Math.min(Math.max(box.x, 0), innerWidth - box.w);
      box.y = Math.min(Math.max(box.y, 0), innerHeight - box.h);
      if (innerWidth < 768) box.x = CALC.gap;
    }
    function place() {
      clamp();
      Object.assign(win.style, { left: box.x + "px", top: box.y + "px", width: box.w + "px", height: box.h + "px" });
    }
    function startBox() {
      let b = null;
      try { b = JSON.parse(localStorage.getItem(CALC.key)); } catch (e) { /* private mode */ }
      if (b && ["x", "y", "w", "h"].every((k) => Number.isFinite(b[k]))) return b;
      const w = Math.min(CALC.w, innerWidth - 2 * CALC.gap);
      return { x: wide() || innerWidth < 768 ? CALC.gap : (innerWidth - w) / 2, y: topEdge(), w, h: CALC.h };
    }
    const remember = () => { try { localStorage.setItem(CALC.key, JSON.stringify(box)); } catch (e) { /* private mode */ } };

    // --- room for the question ---
    // Two panes need space: with less of it the question and the answers become one column that scrolls as a whole.
    function setPush(px) {
      if (!wide() || innerWidth - px < CALC.minQuestion) px = 0;   // no room: the window floats over the page
      push = px;
      const stack = px > 0 && innerWidth - px < CALC.twoPanes;
      if (stack && !split.classList.contains("stacked")) {
        kept = panes.map((p) => p.scrollTop);
        split.classList.add("stacked");
        split.scrollTop = kept[0];
      } else if (!stack && split.classList.contains("stacked")) {
        const now = split.scrollTop;
        split.classList.remove("stacked");
        panes[0].scrollTop = now;
        panes[1].scrollTop = kept ? kept[1] : 0;
      }
      body.style.setProperty("--calc-push", px + "px");
    }
    const wanted = () => Math.round(box.x + box.w + CALC.push);
    const onLeft = () => box.x + box.w / 2 < innerWidth / 2;

    function set(open) {
      if (open === isOpen) return;
      isOpen = open;
      if (open) {
        if (!frame.firstChild) {
          const typing = document.activeElement;
          const el = document.createElement("iframe");
          el.title = "Desmos graphing calculator";
          el.allow = "clipboard-write";
          el.src = DESMOS_URL;
          // The page inside may take the focus while it loads: give it back to a half-typed answer.
          el.addEventListener("load", () => { if (typing && typing.matches("input, textarea") && typing.isConnected && document.activeElement === el) typing.focus(); });
          frame.appendChild(el);
        }
        box = box || startBox();
        place();
        setPush(onLeft() ? wanted() : 0);
      } else setPush(0);
      win.classList.toggle("open", open);
      win.inert = !open;
      btn.classList.toggle("on", open);
      btn.setAttribute("aria-pressed", open);
    }
    win.inert = true;
    btn.addEventListener("mousedown", (e) => e.preventDefault());   // the focus stays in the answer box
    btn.addEventListener("click", () => set(!isOpen));
    win.querySelector("[data-close]").addEventListener("click", () => set(false));
    win.addEventListener("keydown", (e) => { if (e.key === "Escape") { set(false); btn.focus(); } });

    // --- moving and resizing: the iframe lets the pointer through meanwhile ---
    function track(handle, move, done) {
      let from = null;
      handle.addEventListener("pointerdown", (e) => {
        if (e.button || e.target.closest("button")) return;
        from = { px: e.clientX, py: e.clientY, ...box };
        handle.setPointerCapture(e.pointerId);
        win.classList.add("dragging");
        e.preventDefault();
      });
      handle.addEventListener("pointermove", (e) => { if (from) { move(from, e.clientX - from.px, e.clientY - from.py); place(); } });
      const stop = () => {
        if (!from) return;
        from = null;
        win.classList.remove("dragging");
        remember();
        if (done) done();
      };
      handle.addEventListener("pointerup", stop);
      handle.addEventListener("pointercancel", stop);
    }
    const resized = () => { remember(); if (onLeft()) setPush(wanted()); };
    track(bar, (f, dx, dy) => { box.x = f.x + dx; box.y = f.y + dy; });
    track(win.querySelector(".calc-grip"), (f, dx, dy) => {
      box.w = Math.min(Math.max(f.w + dx, CALC.minW), innerWidth - f.x);
      box.h = Math.min(Math.max(f.h + dy, CALC.minH), innerHeight - f.y);
    }, resized);
    bar.addEventListener("keydown", (e) => {   // arrows move the window, Shift + arrows resize it
      const [dx, dy] = { ArrowLeft: [-20, 0], ArrowRight: [20, 0], ArrowUp: [0, -20], ArrowDown: [0, 20] }[e.key] || [0, 0];
      if ((!dx && !dy) || e.target !== bar) return;
      e.preventDefault();
      if (e.shiftKey) { box.w += dx; box.h += dy; } else { box.x += dx; box.y += dy; }
      place();
      if (e.shiftKey) resized(); else remember();
    });
    win.querySelector("[data-size]").addEventListener("click", () => {
      const big = box.w > CALC.w || box.h > CALC.h;
      if (big) Object.assign(box, { w: CALC.w, h: CALC.h });
      else {
        box.x = Math.min(box.x, CALC.gap);
        box.y = Math.min(box.y, topEdge());
        box.w = wide() ? Math.max(CALC.w, Math.min(900, innerWidth - CALC.minQuestion - CALC.push - box.x)) : innerWidth;
        box.h = innerHeight - box.y - 88;
      }
      place();
      resized();
    });
    window.addEventListener("resize", () => {
      if (!box) return;
      place();
      if (isOpen) setPush(push || onLeft() ? wanted() : 0);
    });
    return { close: () => set(false) };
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
