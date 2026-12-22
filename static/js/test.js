/* Test screen: one question at a time, navigator, mark for review, timer, Desmos, autosave, adaptive routing.

Progress is written to localStorage on every change and sent to the server in a batch every 4 s
(and with keepalive when the page is hidden or closed). The newer copy (savedAt) wins.
*/
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const read = (id) => JSON.parse($(id).textContent);
  const T = read("test-bundle");
  const server = read("server-state");
  const cfg = read("test-config");
  const LS_KEY = `avsat-progress-v1:${cfg.user}`;
  const IDLE_MS = 5 * 60 * 1000;
  const PUSH_MS = 4000;
  const esc = SAT.escapeHtml;

  // ---------- local storage ----------
  const readLocal = () => { try { return JSON.parse(localStorage.getItem(LS_KEY)) || {}; } catch (e) { return {}; } };
  const writeLocal = (st) => {
    const all = readLocal();
    if (st) all[T.slug] = st; else delete all[T.slug];
    try { localStorage.setItem(LS_KEY, JSON.stringify(all)); } catch (e) { /* storage full: the server copy still works */ }
  };

  // ---------- state ----------
  function freshState() {
    const now = Date.now();
    const st = { test: T.slug, answers: {}, marks: {}, module: 0, q: 0, moduleStart: {}, moduleEnd: {},
                 routes: {}, activeSec: 0, startedAt: now, savedAt: 0 };
    st.moduleStart[T.modules[0].order] = now;
    return st;
  }

  const local = readLocal()[T.slug];
  let st;
  let needPush = false;
  // The newer copy wins. On a tie keep the local one: it also remembers the current question.
  if (local && (!server || (local.savedAt || 0) >= (server.savedAt || 0))) {
    st = local;
    needPush = !server || local.savedAt > server.savedAt;
  } else {
    st = server || freshState();
    if (!server) needPush = true;
  }
  if (server) st.routes = Object.assign({}, st.routes || {}, server.routes || {}); // routes come from the server
  st.q = st.q || 0;
  st.moduleStart = st.moduleStart || {};
  st.moduleEnd = st.moduleEnd || {};

  // ---------- modules (adaptive: Module 2 appears once the server has chosen easy or hard) ----------
  const path = () => T.modules.filter((m) => m.route === "none" || st.routes[m.section] === m.route);
  const current = () => path()[Math.min(st.module, path().length - 1)];
  const needsRoute = (m) => T.isAdaptive && m.route === "none" && !st.routes[m.section] &&
    T.modules.some((x) => x.section === m.section && x.route !== "none");
  const isLastModule = () => {
    const m = current();
    return !needsRoute(m) && st.module >= path().length - 1;
  };
  const mode = T.minutes ? "test" : T.modules.some((m) => m.minutes) ? "module" : "untimed";

  // ---------- saving ----------
  let pushTimer = null;
  let locked = false;
  function save() {
    st.savedAt = Date.now();
    writeLocal(st);
    setSaveState("Saved on this device");
    if (!pushTimer) pushTimer = setTimeout(() => push(false), PUSH_MS);
  }
  async function push(keepalive) {
    clearTimeout(pushTimer);
    pushTimer = null;
    if (locked && !keepalive) return;
    try {
      const data = await SAT.api(cfg.progressUrl, { method: "PUT", body: { items: [st] }, keepalive });
      const r = (data.results || {})[T.slug] || {};
      if (r.status === "submitted") { writeLocal(null); location.href = cfg.reviewUrl; return; }
      if (r.status === "stale" && r.state && r.state.savedAt > st.savedAt) { // newer copy from another device
        st = Object.assign(r.state, { q: 0 });
        writeLocal(st);
        render();
      }
      setSaveState("All changes saved");
    } catch (err) {
      if (err && err.status === 401) { setSaveState("Session ended: log in again. Your answers are kept on this device."); return; }
      setSaveState("Offline: saved on this device, will retry");
      if (!keepalive && !pushTimer) pushTimer = setTimeout(() => push(false), PUSH_MS * 3);
    }
  }
  function setSaveState(text) { $("saveState").textContent = text; }

  // ---------- rendering ----------
  function questionHtml(q, idx, total) {
    const given = st.answers[q.qid] || "";
    let html = `<div class="d-flex justify-content-between text-muted small mb-2"><span>Question ${idx + 1} of ${total}</span>` +
      (st.marks[q.qid] ? '<span class="text-warning"><i class="bi bi-bookmark-fill"></i> Marked</span>' : "") + "</div>";
    html += q.figure;
    html += `<div class="q-text mb-3">${esc(q.text)}</div>`;
    if (q.type === "mc") {
      html += q.choices.map((c) => `<button type="button" class="choice${given === c.id ? " selected" : ""}" data-choice="${esc(c.id)}"` +
        `${locked ? " disabled" : ""}><span class="letter">${esc(c.id)}</span><span class="flex-grow-1">${esc(c.text)}${c.figure}</span></button>`).join("");
    } else {
      html += `<label class="form-label small text-muted" for="numAnswer">Your answer (up to 6 characters, e.g. 3.5, 7/2, -1/3)</label>
        <input id="numAnswer" class="form-control form-control-lg" style="max-width: 220px" maxlength="6" autocomplete="off"
               inputmode="decimal" value="${esc(given)}"${locked ? " disabled" : ""}>
        <div class="small mt-2 text-muted" id="numPreview"></div>`;
    }
    return html;
  }

  function render() {
    const m = current();
    const qs = m.questions;
    st.q = Math.max(0, Math.min(st.q, qs.length - 1));
    const q = qs[st.q];
    $("moduleName").textContent = path().length > 1 || T.modules.length > 1 ? `${m.name}` : T.title;
    const area = $("questionArea");
    area.innerHTML = q ? questionHtml(q, st.q, qs.length) : '<div class="alert alert-info">This module has no questions.</div>';
    SAT.renderMath(area);
    if (q && q.type === "mc") {
      area.querySelectorAll("[data-choice]").forEach((b) => b.addEventListener("click", () => answer(q.qid, b.dataset.choice)));
    } else if (q) {
      const input = $("numAnswer");
      const preview = () => { $("numPreview").textContent = input.value ? `You entered: ${input.value}` : ""; };
      input.addEventListener("input", () => { input.value = input.value.replace(/[^0-9./-]/g, ""); preview(); answer(q.qid, input.value, true); });
      preview();
    }
    $("navigator").innerHTML = qs.map((x, i) => {
      const cls = ["nav-q", st.answers[x.qid] ? "answered" : "", st.marks[x.qid] ? "marked" : "", i === st.q ? "current" : ""].join(" ");
      return `<button type="button" class="${cls}" data-go="${i}" title="Question ${i + 1}">${i + 1}</button>`;
    }).join("");
    $("navigator").querySelectorAll("[data-go]").forEach((b) => b.addEventListener("click", () => { st.q = +b.dataset.go; save(); render(); }));
    $("markBtn").innerHTML = q && st.marks[q.qid] ? '<i class="bi bi-bookmark-fill"></i> Marked' : '<i class="bi bi-bookmark"></i> Mark for review';
    $("prevBtn").disabled = st.q === 0;
    const atEnd = st.q >= qs.length - 1;
    $("nextBtn").classList.toggle("d-none", atEnd);
    $("moduleBtn").classList.toggle("d-none", !atEnd || isLastModule());
    $("submitBtn").classList.toggle("d-none", !atEnd || !isLastModule());
  }

  function answer(qid, value, typing) {
    if (locked) return;
    if (value) st.answers[qid] = value; else delete st.answers[qid];
    save();
    if (!typing) render();
    else $("navigator").querySelector(`[data-go="${st.q}"]`).classList.toggle("answered", !!value);
  }

  // ---------- modules and submitting ----------
  async function nextModule(forced) {
    const m = current();
    if (needsRoute(m)) {
      setSaveState("Preparing the next module…");
      const ids = new Set(m.questions.map((q) => q.qid));
      const answers = Object.fromEntries(Object.entries(st.answers).filter(([k]) => ids.has(k)));
      try {
        const r = await SAT.api(cfg.routeUrl, { body: { section: m.section, answers } });
        st.routes[m.section] = r.route;
      } catch (err) {
        setSaveState("Could not reach the server. Check your connection and try again.");
        if (forced) setTimeout(() => nextModule(true), 5000);
        return;
      }
    }
    const now = Date.now();
    st.moduleEnd[m.order] = now;
    st.module += 1;
    st.q = 0;
    const next = current();
    if (!st.moduleStart[next.order]) st.moduleStart[next.order] = now;
    save();
    push(false);
    render();
    tick();
  }

  function moduleSeconds() {
    return path().slice(0, st.module + 1).map((m) => {
      const start = st.moduleStart[m.order];
      const end = st.moduleEnd[m.order] || Date.now();
      return start ? Math.max(0, Math.round((end - start) / 1000)) : 0;
    });
  }

  async function submit() {
    if (locked === "submitting") return;
    locked = "submitting";
    clearInterval(timerId);
    st.moduleEnd[current().order] = st.moduleEnd[current().order] || Date.now();
    writeLocal(st);
    setSaveState("Submitting…");
    try {
      await SAT.api(cfg.submitUrl, { body: { answers: st.answers, startedAt: st.startedAt, activeSec: st.activeSec, moduleSec: moduleSeconds() } });
      writeLocal(null);
      location.href = cfg.reviewUrl;
    } catch (err) {
      locked = true;
      setSaveState("Could not submit. Retrying in 5 seconds… (your answers are safe on this device)");
      setTimeout(() => { locked = false; submit(); }, 5000);
    }
  }

  const modal = new bootstrap.Modal($("confirmModal"));
  let onConfirm = null;
  $("confirmOk").addEventListener("click", () => { modal.hide(); if (onConfirm) onConfirm(); });
  function confirmBox(title, body, fn) {
    $("confirmTitle").textContent = title;
    $("confirmBody").innerHTML = body;
    onConfirm = fn;
    modal.show();
  }
  function unansweredText(qs) {
    const missing = qs.map((q, i) => (st.answers[q.qid] ? null : i + 1)).filter(Boolean);
    const marked = qs.map((q, i) => (st.marks[q.qid] ? i + 1 : null)).filter(Boolean);
    let s = missing.length ? `<p>Unanswered: <strong>${missing.join(", ")}</strong>.</p>` : "<p>You answered every question.</p>";
    if (marked.length) s += `<p>Marked for review: ${marked.join(", ")}.</p>`;
    return s;
  }

  // ---------- timer and active time ----------
  let lastInput = Date.now();
  let timerHidden = false;
  ["pointerdown", "keydown", "scroll", "touchstart"].forEach((ev) =>
    window.addEventListener(ev, () => { lastInput = Date.now(); }, { passive: true }));
  const fmt = (sec) => {
    sec = Math.max(0, Math.floor(sec));
    const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    return (h ? `${h}:${String(m).padStart(2, "0")}` : `${m}`) + `:${String(s).padStart(2, "0")}`;
  };
  function secondsLeft() {
    const now = Date.now();
    if (mode === "test") return T.minutes * 60 - (now - st.startedAt) / 1000;
    if (mode === "module") {
      const m = current();
      if (!m.minutes) return null;
      return m.minutes * 60 - (now - (st.moduleStart[m.order] || now)) / 1000;
    }
    return null;
  }
  let timerId = null;
  function tick() {
    if (locked) return;
    const left = secondsLeft();
    const el = $("timer");
    if (left === null) {
      const now = Date.now();
      if (document.visibilityState === "visible" && now - lastInput < IDLE_MS) {
        st.activeSec = (st.activeSec || 0) + 1;
        if (st.activeSec % 15 === 0) save();
      }
      el.textContent = fmt(st.activeSec || 0);
      el.title = "Active time";
      return;
    }
    el.textContent = timerHidden ? "" : fmt(left);
    el.classList.toggle("low", left < 5 * 60);
    if (left <= 0) {
      if (mode === "module" && !isLastModule()) nextModule(true);
      else submit();
    }
  }
  $("timerToggle").addEventListener("click", () => {
    timerHidden = !timerHidden;
    $("timerToggle").textContent = timerHidden ? "Show" : "Hide";
    tick();
  });

  // ---------- buttons ----------
  $("prevBtn").addEventListener("click", () => { st.q -= 1; save(); render(); });
  $("nextBtn").addEventListener("click", () => { st.q += 1; save(); render(); });
  $("markBtn").addEventListener("click", () => {
    const q = current().questions[st.q];
    if (!q) return;
    if (st.marks[q.qid]) delete st.marks[q.qid]; else st.marks[q.qid] = true;
    save();
    render();
  });
  $("moduleBtn").addEventListener("click", () => confirmBox("Go to the next module?",
    unansweredText(current().questions) + "<p>You can't come back to this module.</p>", () => nextModule(false)));
  $("submitBtn").addEventListener("click", () => confirmBox("Submit the test?",
    unansweredText(current().questions) + "<p>You can submit only once.</p>", submit));

  const desmosBtn = $("desmosToggle");
  if (desmosBtn) desmosBtn.addEventListener("click", () => {
    const panel = $("desmosPanel");
    if (!panel.firstChild) {
      panel.innerHTML = '<iframe title="Desmos calculator" src="https://www.desmos.com/testing/collegeboard/graphing" ' +
        'style="width:100%;height:100%;border:0" allow="clipboard-write"></iframe>';
    }
    panel.classList.toggle("open");
  });

  document.addEventListener("visibilitychange", () => {
    lastInput = Date.now(); // time away is never counted as active
    if (document.visibilityState === "hidden") { writeLocal(st); push(true); }
  });
  window.addEventListener("pagehide", () => { writeLocal(st); push(true); });

  // ---------- start ----------
  if (!st.moduleStart[current().order]) st.moduleStart[current().order] = Date.now();
  render();
  writeLocal(st);
  if (needPush) push(false);
  const left = secondsLeft();
  if (left !== null && left <= 0 && (mode === "test" || isLastModule())) {
    setSaveState("Time ran out while you were away: submitting your answers…");
    submit();
  } else {
    tick();
    timerId = setInterval(tick, 1000);
    if (!needPush) setSaveState("All changes saved");
  }
})();
