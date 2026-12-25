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
  const X = SAT.exam;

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
  st.cuts = st.cuts || {};   // qid -> eliminated choices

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
        st.cuts = st.cuts || {};
        shownQid = null;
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
  const isMath = () => current().section === "math" || T.subject === "math";
  let shownQid = null;   // the question on the screen: its passage is not redrawn when an answer changes
  function questionHtml(q, idx) {
    const given = st.answers[q.qid] || "";
    const cuts = st.cuts[q.qid] || [];
    let html = X.headHtml({ number: idx + 1, marked: !!st.marks[q.qid], canCut: q.type === "mc" });
    html += X.stemHtml(q, isMath());
    if (q.type === "mc") {
      html += q.choices.map((c) => X.choiceRow(c.id, `<button type="button" class="choice${given === c.id ? " selected" : ""}" data-choice="${esc(c.id)}"` +
        ` aria-pressed="${given === c.id}"${locked ? " disabled" : ""}><span class="letter">${esc(c.id)}</span><span class="ctext">${SAT.richText(c.text)}${c.figure}</span></button>`, cuts.includes(c.id), true, c.figure)).join("");
    } else {
      html += `<div class="gridin"><label for="numAnswer">Your answer (up to 6 characters, e.g. 3.5, 7/2, -1/3)</label>
        <input id="numAnswer" maxlength="6" autocomplete="off" inputmode="decimal" value="${esc(given)}"${locked ? " disabled" : ""}>
        <div class="preview" id="numPreview"></div></div>`;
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
    const changed = !q || q.qid !== shownQid;
    if (changed) {
      $("passageArea").innerHTML = q ? X.passageHtml(q, isMath()) : '<div class="empty">This module has no questions.</div>';
      SAT.renderMath($("passageArea"));
      if (q) X.bindFigures($("passageArea"), q.qid);
      shownQid = q ? q.qid : null;
    }
    area.innerHTML = q ? questionHtml(q, st.q) : "";
    SAT.renderMath(area);
    if (q) {
      book.show(q.qid, document.querySelectorAll("#split [data-pane]"), !isMath());
      X.bindCuts(area, (id) => cut(q.qid, id), render);
      X.bindFigures(area, q.qid);
    }
    if (q && q.type === "mc") {
      area.querySelectorAll("[data-choice]").forEach((b) => b.addEventListener("click", () => answer(q.qid, b.dataset.choice)));
    } else if (q) {
      const input = $("numAnswer");
      const preview = () => { $("numPreview").innerHTML = input.value ? `Answer preview: <b>${esc(input.value)}</b>` : ""; };
      input.addEventListener("input", () => { input.value = input.value.replace(/[^0-9./-]/g, ""); preview(); answer(q.qid, input.value, true); });
      preview();
    }
    if (q) area.querySelector("[data-mark]").addEventListener("click", toggleMark);
    if (changed) $("paneLeft").scrollTop = $("paneRight").scrollTop = $("split").scrollTop = 0;
    renderNav();
    if ($("desmosToggle")) $("desmosToggle").classList.toggle("d-none", !isMath());
    if (!isMath()) calc.close();
    ref.allow(isMath());
    $("qpillText").textContent = `Question ${st.q + 1} of ${qs.length}`;
    $("prevBtn").disabled = st.q === 0;
    const atEnd = st.q >= qs.length - 1;
    $("nextBtn").classList.toggle("d-none", atEnd);
    $("moduleBtn").classList.toggle("d-none", !atEnd || isLastModule());
    $("submitBtn").classList.toggle("d-none", !atEnd || !isLastModule());
  }

  // ---------- all questions, and "Check your work" ----------
  const nav = X.navigator({
    go(i) { st.q = i; save(); render(); },
    tiles() {
      const qs = current().questions, n = qs.filter((x) => st.answers[x.qid]).length;
      return [["Answered", n], ["Unanswered", qs.length - n, n < qs.length ? "t-bad" : ""], ["For review", qs.filter((x) => st.marks[x.qid]).length]];
    },
    actions: () => [isLastModule() ? { label: "Submit", primary: true, run: () => $("submitBtn").click() }
      : { label: "Next module", primary: true, run: () => $("moduleBtn").click() }],
  });
  function renderNav() {
    nav.draw(current().questions.map((x, i) => ({
      cls: [st.answers[x.qid] ? "answered" : "", st.marks[x.qid] ? "marked" : "", i === st.q ? "current" : ""].join(" "),
      state: (st.answers[x.qid] ? "answered" : "unanswered") + (st.marks[x.qid] ? ", for review" : ""),
    })), $("moduleName").textContent);
  }

  function answer(qid, value, typing) {
    if (locked) return;
    if (value) st.answers[qid] = value; else delete st.answers[qid];
    if (value && (st.cuts[qid] || []).includes(value)) setCuts(qid, X.toggleCut(st.cuts[qid], value));   // choosing brings it back
    save();
    if (!typing) render();
    else renderNav();
  }

  // ---------- eliminating choices ----------
  function setCuts(qid, list) { if (list.length) st.cuts[qid] = list; else delete st.cuts[qid]; }
  function cut(qid, id) {
    if (locked) return;
    setCuts(qid, X.toggleCut(st.cuts[qid], id));
    if ((st.cuts[qid] || []).includes(st.answers[qid])) delete st.answers[qid];
    save();
    render();
  }

  // ---------- notes and highlights; new words (Reading & Writing) have their own sheet ----------
  const textOf = (qid) => T.modules.flatMap((m) => m.questions).find((q) => q.qid === qid).text;
  const book = X.notebook({
    user: cfg.user, data: read("question-notes"), urls: { question: cfg.noteUrl, words: cfg.wordUrl },
    wordsPanel: $("wordsPanel"), textOf,
    onWords: (n) => { if ($("wordsToggle")) $("wordsToggle").classList.toggle("has", n > 0); },
  });
  if ($("wordsToggle")) {
    const sheet = (open) => {
      $("wordsSheet").classList.toggle("open", open);
      $("wordsSheet").inert = !open;
      $("wordsToggle").classList.toggle("on", open);
      $("wordsToggle").setAttribute("aria-pressed", open);
    };
    $("wordsToggle").addEventListener("click", () => sheet(!$("wordsSheet").classList.contains("open")));
    $("wordsClose").addEventListener("click", () => sheet(false));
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
    nav.close();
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

  let onConfirm = null;
  $("confirmOk").addEventListener("click", () => { bootstrap.Modal.getInstance($("confirmModal")).hide(); if (onConfirm) onConfirm(); });
  function confirmBox(title, body, fn) {
    $("confirmTitle").textContent = title;
    $("confirmBody").innerHTML = body;
    onConfirm = fn;
    if (window.bootstrap) bootstrap.Modal.getOrCreateInstance($("confirmModal")).show();
    else if (confirm(`${title}\n${$("confirmBody").textContent}`)) fn();   // the library did not load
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
  const clock = X.clock($("timerToggle"), () => showTime());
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
  function showTime() {
    const left = secondsLeft();
    const el = $("timer");
    el.textContent = clock.hidden ? "" : fmt(left === null ? st.activeSec || 0 : left);
    el.classList.toggle("low", left !== null && left < 5 * 60);
    el.title = left === null ? "Active time" : "";
  }
  function tick() {
    if (locked) return;
    const left = secondsLeft();
    if (left === null) {
      const now = Date.now();
      if (document.visibilityState === "visible" && now - lastInput < IDLE_MS) {
        st.activeSec = (st.activeSec || 0) + 1;
        if (st.activeSec % 15 === 0) save();
      }
      showTime();
      return;
    }
    showTime();
    if (left <= 0) {
      if (mode === "module" && !isLastModule()) nextModule(true);
      else submit();
    }
  }

  // ---------- buttons ----------
  $("prevBtn").addEventListener("click", () => { st.q -= 1; save(); render(); });
  $("nextBtn").addEventListener("click", () => { st.q += 1; save(); render(); });
  function toggleMark() {
    const q = current().questions[st.q];
    if (!q) return;
    if (st.marks[q.qid]) delete st.marks[q.qid]; else st.marks[q.qid] = true;
    save();
    render();
  }
  $("moduleBtn").addEventListener("click", () => confirmBox("Go to the next module?",
    unansweredText(current().questions) + "<p>You can't come back to this module.</p>", () => nextModule(false)));
  $("submitBtn").addEventListener("click", () => confirmBox("Submit the test?",
    unansweredText(current().questions) + "<p>You can submit only once.</p>", submit));

  const calc = SAT.calculator();
  const ref = X.reference();
  X.marksHelp();
  X.panes();

  document.addEventListener("visibilitychange", () => {
    lastInput = Date.now(); // time away is never counted as active
    if (document.visibilityState === "hidden") { writeLocal(st); push(true); }
  });
  window.addEventListener("pagehide", () => { writeLocal(st); push(true); });

  // ---------- start ----------
  X.ready(() => {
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
  }, () => { shownQid = null; render(); });
})();
