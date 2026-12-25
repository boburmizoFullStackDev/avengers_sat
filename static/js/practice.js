/* Practice and homework sessions: check each answer, try again, or reveal; attempts panel; explanation and notes tabs.

An unsaved session lives only in this browser (localStorage). "Save to Results" stores it on the server;
after that every change is synced (debounced 1.2 s, plus keepalive when the page is closed).
*/
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const read = (id) => JSON.parse($(id).textContent);
  const esc = SAT.escapeHtml;
  const rich = SAT.richText;
  const X = SAT.exam;
  const cfg = read("practice-config");
  const urls = read("practice-urls");
  let questions = read("practice-questions");
  const fromServer = read("practice-session");
  // A single question opened from My notes must not replace the unsaved session.
  const LOCAL_KEY = `avsat-${cfg.mode === "single" ? "single" : "practice"}-v1:${cfg.user}`;
  const HW_KEY = `avsat-hw-v1:${cfg.user}:${cfg.homework}`;
  const SYNC_MS = 1200;

  const load = (key) => { try { return JSON.parse(localStorage.getItem(key)); } catch (e) { return null; } };
  const store = (key, v) => { try { if (v === null) localStorage.removeItem(key); else localStorage.setItem(key, JSON.stringify(v)); } catch (e) {} };

  let history = cfg.history || {};
  let flags = cfg.flags || {};   // qid -> {marked, redo}, remembered for the question bank filters
  let s;           // the session
  let byId = {};   // qid -> question
  const reveals = {}; // qid -> answer/solution payload
  let shownAt = Date.now();
  let pending = {}; // qid -> chosen but not yet checked answer

  function newSession(ids) {
    return { subject: cfg.subject, title: cfg.title, homework: cfg.homework || "", ids, i: 0, marked: {}, st: {},
             saved: false, createdAt: Date.now(),
             limit: (fromServer && fromServer.limit) || 0, left: (fromServer && fromServer.left) || 0 };
  }

  async function init() {
    if (cfg.mode === "single") {
      s = newSession(fromServer.ids);
    } else if (cfg.mode === "new") {
      s = newSession(fromServer.ids);
      store(LOCAL_KEY, { current: s });
      window.history.replaceState(null, "", urls.local);
    } else if (cfg.mode === "local") {
      s = (load(LOCAL_KEY) || {}).current;
      if (!s || !s.ids || !s.ids.length) { location.href = urls.practice; return; }
      try {
        const data = await (await fetch(`${urls.questions}?ids=${encodeURIComponent(s.ids.join(","))}`, { credentials: "same-origin" })).json();
        questions = data.questions || [];
        history = data.history || {};
        flags = data.flags || {};
        book.load(data.notes);
      } catch (e) {
        $("passageArea").innerHTML = '<div class="alert alert-danger">Could not load the questions. Check your connection and reload.</div>';
        return;
      }
      $("sessionTitle").textContent = s.title || "Practice session";
    } else if (cfg.mode === "homework") {
      const local = load(HW_KEY);
      s = local && local.ids ? Object.assign(local, { ids: fromServer.ids }) : newSession(fromServer.ids);
      store(HW_KEY, s);
    } else {
      s = fromServer;
    }
    byId = Object.fromEntries(questions.map((q) => [q.qid, q]));
    s.ids = s.ids.filter((id) => byId[id]);
    s.st = s.st || {};
    s.marked = s.marked || {};
    s.i = Math.min(s.i || 0, Math.max(s.ids.length - 1, 0));
    if (!s.ids.length) {
      $("passageArea").innerHTML = '<div class="alert alert-info">These questions are no longer available.</div>';
      return;
    }
    if (cfg.mode === "new") s.ids.forEach((id) => { if (flags[id] && flags[id].marked) s.marked[id] = true; });
    startClock();
    started = true;
    render();
  }

  // ---------- clock (timed sessions) ----------
  // Counts down while the page is open; leaving the page pauses it. At 0:00 the student may still finish.
  function startClock() {
    if (!s.limit) return;
    const el = $("practiceTimer");
    const clock = X.clock($("timerToggle"), () => show());
    const show = () => {
      const t = Math.max(0, s.left);
      el.textContent = clock.hidden ? "" : `${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}`;
      el.classList.toggle("low", t <= 60);
      $("timeUp").classList.toggle("d-none", t > 0);
    };
    $("clockRow").classList.remove("d-none");
    show();
    let last = Date.now();
    const timer = setInterval(() => {
      if (s.ids.every((id) => done(s.st[id] || {}))) return;   // finished: the clock stops
      const passed = Math.floor((Date.now() - last) / 1000);
      if (passed < 1) return;
      last += passed * 1000;
      s.left = Math.max(0, s.left - passed);
      show();
      if (s.left % 5 === 0) keepLocal();
      if (!s.left) { clearInterval(timer); persist(); }
    }, 250);
  }
  // Keeps the time on this device without a server request; saved sessions are sent when the page closes.
  function keepLocal() {
    if (!s.saved) store(cfg.mode === "homework" ? HW_KEY : LOCAL_KEY, cfg.mode === "homework" ? s : { current: s });
  }

  // ---------- persistence ----------
  let syncTimer = null;
  function persist() {
    s.updatedAt = Date.now();
    if (s.saved) {
      clearTimeout(syncTimer);
      syncTimer = setTimeout(() => sync(false), SYNC_MS);
      setSave("Saving…");
    } else if (cfg.mode === "homework") {
      store(HW_KEY, s);
      setSave("Saved on this device");
    } else {
      store(LOCAL_KEY, { current: s });
      setSave("Saved on this device · not in Results yet");
    }
  }
  async function sync(keepalive) {
    clearTimeout(syncTimer);
    syncTimer = null;
    try {
      await SAT.api(urls.sessions, { method: "PUT", body: s, keepalive });
      setSave("Saved to Results");
    } catch (e) {
      setSave("Offline: will retry");
      if (!keepalive) syncTimer = setTimeout(() => sync(false), SYNC_MS * 5);
    }
  }
  function setSave(t) { $("saveState").textContent = t; }

  $("saveBtn").addEventListener("click", async () => {
    if (s.saved) { sync(false); return; }
    try {
      const data = await SAT.api(urls.sessions, { body: s });
      if (cfg.mode === "homework") store(HW_KEY, null); else store(LOCAL_KEY, null);
      s = Object.assign(s, data.session);
      window.history.replaceState(null, "", `${urls.saved}${s.serverId}/`);
      setSave("Saved to Results");
      render();
    } catch (e) {
      setSave((e.data && e.data.error) || "Could not save. Try again.");
    }
  });
  window.addEventListener("pagehide", () => { if (s && s.saved && (syncTimer || s.limit)) sync(true); else if (s && s.ids) keepLocal(); });
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden" && s && s.saved && syncTimer) sync(true); });

  // ---------- rendering ----------
  const stateOf = (qid) => (s.st[qid] = s.st[qid] || { w: [], s: false, r: false, a: "" });
  const done = (st) => st.s || st.r;

  const ICON_REDO = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10a6 6 0 1 0 2-4.5M4 3.5V7h3.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  let shownQid = null; // the question on the screen: its passage is not redrawn when an answer changes
  let started = false;
  let flash = null; // {qid, kind: "wrong"|"right", answer}: animate that choice once

  function render() {
    const qid = s.ids[s.i];
    const q = byId[qid];
    const st = stateOf(qid);
    const chosen = st.s ? st.a : pending[qid] || "";
    const fx = flash && flash.qid === qid ? flash : null;
    flash = null;
    const isMath = q.subject === "math";
    const canCut = q.type === "mc" && !done(st);
    const redo = !!(flags[qid] && flags[qid].redo);
    const changed = shownQid !== qid;
    if (changed) {
      $("passageArea").innerHTML = (q.skill ? `<div class="qskill">${esc(q.skill)}</div>` : "") + X.passageHtml(q, isMath);
      SAT.renderMath($("passageArea"));
      X.bindFigures($("passageArea"), qid);
      shownQid = qid;
      tab = done(st) ? "explain" : "notes";
    }
    let html = X.headHtml({ number: s.i + 1, marked: !!s.marked[qid], canCut,
      extra: `<button type="button" class="qmark qredo${redo ? " on" : ""}" data-redo aria-pressed="${redo}" aria-label="Redo list" title="Redo list">${ICON_REDO} <span>Redo list</span></button>` });
    html += X.stemHtml(q, isMath);
    if (q.type === "mc") {
      const answer = reveals[qid] && reveals[qid].answer;
      html += q.choices.map((c) => {
        let cls = "choice";
        if (done(st) && c.id === answer) cls += " correct" + (fx && fx.kind === "right" ? " pulse-ok" : "");
        else if (st.w.includes(c.id)) cls += " wrong" + (fx && fx.kind === "wrong" && fx.answer === c.id ? " shake" : "");
        else if (c.id === chosen) cls += " selected";
        const why = done(st) && reveals[qid] && reveals[qid].why[c.id];
        const mark = done(st) && c.id === answer ? '<span class="tag" style="background:var(--good-soft);color:var(--good)">✓ Correct</span>'
          : st.w.includes(c.id) ? '<span class="tag" style="background:var(--bad-soft);color:var(--bad)">✗</span>' : "";
        return X.choiceRow(c.id, `<button type="button" class="${cls}" data-choice="${esc(c.id)}"${done(st) ? " disabled" : ""}>` +
          `<span class="letter">${esc(c.id)}</span><span class="ctext">${rich(c.text)}${c.figure}` +
          `${why ? `<div class="why">${rich(why)}</div>` : ""}</span>${mark}</button>`, (st.x || []).includes(c.id), canCut, c.figure);
      }).join("");
    } else {
      html += `<div class="gridin"><label for="numAnswer">Your answer (e.g. 3.5 or 7/2), then press Enter</label>
        <input id="numAnswer" maxlength="6" inputmode="decimal" autocomplete="off" value="${esc(chosen)}"${done(st) ? " disabled" : ""}>`;
      if (st.w.length) html += `<div class="tried">Tried: ${st.w.map(esc).join(", ")}</div>`;
      html += "</div>";
    }
    const area = $("questionArea");
    area.innerHTML = html;
    area.querySelector("[data-mark]").addEventListener("click", toggleMark);
    area.querySelector("[data-redo]").addEventListener("click", () => setFlag(qid, "redo", !redo));
    if (fx && fx.kind === "wrong" && $("numAnswer")) $("numAnswer").animate(
      [{ transform: "translateX(0)" }, { transform: "translateX(-6px)" }, { transform: "translateX(6px)" }, { transform: "translateX(0)" }], 420);
    if (changed) $("paneLeft").scrollTop = $("paneRight").scrollTop = $("split").scrollTop = 0;
    X.bindCuts(area, (id) => cut(qid, id), render);
    X.bindFigures(area, qid);
    area.querySelectorAll("[data-choice]").forEach((b) => b.addEventListener("click", () => {
      pending[qid] = b.dataset.choice;
      if ((st.x || []).includes(b.dataset.choice)) { st.x = X.toggleCut(st.x, b.dataset.choice); persist(); }   // choosing brings it back
      render();
    }));
    const input = $("numAnswer");
    if (input) {
      input.addEventListener("input", () => { input.value = input.value.replace(/[^0-9./-]/g, ""); pending[qid] = input.value; });
      input.addEventListener("keydown", (e) => { if (e.key === "Enter") check(); });
    }
    $("checkRow").classList.toggle("d-none", done(st));
    renderFeedback(qid);
    renderNav();
    renderHistory(qid);
    $("desmosToggle").classList.toggle("d-none", !isMath);
    if (!isMath) calc.close();
    $("saveBtn").classList.toggle("d-none", !!s.saved);
    $("prevBtn").disabled = s.i === 0;
    $("nextBtn").disabled = s.i >= s.ids.length - 1;
    $("qpillText").textContent = `Question ${s.i + 1} of ${s.ids.length}`;
    SAT.renderMath(area);
    book.show(qid, document.querySelectorAll("#split [data-pane]"), !isMath);
    if (done(st) && !reveals[qid]) loadSolution(qid);
  }

  // ---------- eliminating choices ----------
  function cut(qid, id) {
    const st = stateOf(qid);
    st.x = X.toggleCut(st.x, id);
    if (st.x.includes(pending[qid])) delete pending[qid];
    persist();
    render();
  }

  // ---------- tabs under the answers: explanation (after answering) and notes ----------
  let tab = "notes";
  function showTab(name) {
    if (name) tab = name;
    const ready = done(stateOf(s.ids[s.i]));
    const now = tab === "explain" && ready ? "explain" : "notes";
    $("tabExplain").disabled = !ready;
    $("tabExplain").title = ready ? "" : "Answer the question first";
    [["tabExplain", "explainPanel", now === "explain"], ["tabNotes", "notesPanel", now === "notes"]].forEach(([t, p, on]) => {
      $(t).classList.toggle("on", on);
      $(t).setAttribute("aria-selected", on);
      $(p).hidden = !on;
    });
  }
  function openNotes() {
    showTab("notes");
    $("notesPanel").scrollIntoView({ block: "nearest", behavior: "smooth" });
  }
  const book = X.notebook({
    user: cfg.user, data: cfg.notes, urls: { question: urls.note, words: urls.words },
    panel: $("notesPanel"), openPanel: openNotes, textOf: (qid) => byId[qid].text,
    onChange: (any) => ["tabNotes", "notesToggle"].forEach((id) => $(id).classList.toggle("has", any)),
  });
  $("tabExplain").addEventListener("click", () => showTab("explain"));
  $("tabNotes").addEventListener("click", () => showTab("notes"));
  $("notesToggle").addEventListener("click", () => { openNotes(); book.focus(); });

  function renderFeedback(qid, message) {
    const st = stateOf(qid);
    const r = reveals[qid];
    let html = "";
    $("feedback").innerHTML = message || "";
    if (done(st) && r) {
      const ok = '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="m8 12.3 2.7 2.7L16 9.5"/></svg>';
      const head = st.s ? `<div class="explain-head ok">${ok} ${st.w.length ? `Correct after ${st.w.length} wrong ${st.w.length === 1 ? "try" : "tries"}` : "Correct on the first try!"}</div>`
        : '<div class="explain-head bad"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7.5v5M12 16h.01"/></svg> Answer shown (counts as incorrect)</div>';
      html += `<div class="explain">${head}<div class="key-line">Correct answer: <strong>${esc(r.key)}</strong></div>` +
        (r.solution ? `<h4>Solution</h4><div class="q-text">${rich(r.solution)}</div>` : "") +
        (r.mistakes && r.mistakes.length ? `<details><summary>Common mistakes</summary><ul>` +
          r.mistakes.map((m) => `<li><strong>${esc(m.show || m.answer)}</strong>: ${rich(m.why)}</li>`).join("") + "</ul></details>" : "") +
        (r.desmos_steps && r.desmos_steps.length ? `<details><summary>Solve it with Desmos</summary><ol>` +
          r.desmos_steps.map((x) => `<li>${esc(x)}</li>`).join("") + "</ol></details>" : "") + "</div>";
    }
    $("explainPanel").innerHTML = html || '<div class="muted">Loading the explanation…</div>';
    SAT.renderMath($("explainPanel"));
    showTab();
  }

  const count = () => {
    const all = s.ids.map((id) => s.st[id] || {});
    const first = all.filter((st) => st.s && !(st.w || []).length).length;
    const mixed = all.filter((st) => st.s && (st.w || []).length).length;
    const wrong = all.filter((st) => st.r).length;
    return { first, mixed, wrong, left: s.ids.length - first - mixed - wrong };
  };
  const nav = X.navigator({
    go,
    tiles: () => {
      const n = count();
      return [["Correct", n.first, "t-ok"], ["After retries", n.mixed, "t-mix"], ["Incorrect", n.wrong, "t-bad"], ["Unanswered", n.left], ["For review", s.ids.filter((id) => s.marked[id]).length]];
    },
    actions: () => (s.saved || cfg.mode === "single" ? [] : [{ label: "Save to Results", primary: true, run: () => $("saveBtn").click() }]),
  });
  function renderNav() {
    nav.draw(s.ids.map((id, i) => {
      const st = s.st[id] || {};
      const w = (st.w || []).length;
      const [cls, state] = st.s ? (w ? ["mixed", "correct after retries"] : ["correct", "correct"]) : st.r ? ["wrong", "incorrect"] : w ? ["tried", "not solved yet"] : ["", "unanswered"];
      return { cls: `${cls}${s.marked[id] ? " marked" : ""}${i === s.i ? " current" : ""}`, state: state + (s.marked[id] ? ", for review" : ""), level: byId[id].difficulty };
    }), s.title || "Practice");
    const n = count();
    $("sessionStats").innerHTML = `<span class="ok" title="Right on the first try"><i></i>✓ ${n.first}</span>` +
      `<span class="mix" title="Right after retries"><i></i>${n.mixed}</span>` +
      `<span class="bad" title="Answer shown"><i></i>✗ ${n.wrong}</span>` +
      `<span title="Done">${s.ids.length - n.left}/${s.ids.length}</span>`;
  }

  function renderHistory(qid) {
    const h = history[qid] || [];
    $("attemptsToggle").classList.toggle("d-none", !h.length);
    if (!h.length) $("attemptsPanel").classList.remove("open");
    $("attemptsList").innerHTML = h.slice().reverse().map((a) =>
      `<div class="history-row"><span class="${a.ok ? "h-ok" : "h-bad"}">${a.revealed ? "shown" : a.ok ? "✓" : "✗"}</span>` +
      `<span>${esc(a.answer || "")}</span><span class="muted">${a.seconds ? a.seconds + " s" : ""}</span>` +
      `<span class="muted ms-auto">${new Date(a.at).toLocaleString()}</span></div>`).join("");
  }

  function go(i) {
    s.i = Math.max(0, Math.min(i, s.ids.length - 1));
    shownAt = Date.now();
    persist();
    render();
  }

  // ---------- checking ----------
  async function check() {
    const qid = s.ids[s.i];
    const answer = (pending[qid] || "").trim();
    if (!answer) { renderFeedback(qid, '<div class="feedback-msg muted">Choose or type an answer first.</div>'); return; }
    const st = stateOf(qid);
    if (st.w.includes(answer)) { renderFeedback(qid, '<div class="feedback-msg warn">You already tried this answer.</div>'); return; }
    $("checkBtn").disabled = true;
    try {
      const r = await SAT.api(urls.check, { body: { qid, answer, clean: !st.w.length,
        seconds: Math.round((Date.now() - shownAt) / 1000) } });
      history[qid] = r.history;
      noteRedo(qid, !r.correct || st.w.length > 0);   // the server keeps the same rule
      if (r.correct) {
        st.s = true;
        st.a = answer;
        reveals[qid] = r;
        delete pending[qid];
        flash = { qid, kind: "right" };
        tab = "explain";
      } else {
        st.w.push(answer);
        flash = { qid, kind: "wrong", answer };
      }
      shownAt = Date.now();
      persist();
      render();
      if (!r.correct) renderFeedback(qid, '<div class="feedback-msg bad">✗ Not quite. Try again, or show the answer.</div>');
      $(r.correct ? "explainPanel" : "feedback").scrollIntoView({ block: "nearest", behavior: "smooth" });
    } catch (e) {
      renderFeedback(qid, `<div class="feedback-msg bad">${esc((e.data && e.data.error) || "Could not check. Try again.")}</div>`);
    } finally {
      $("checkBtn").disabled = false;
    }
  }

  async function reveal() {
    if (!confirm("Show the answer? This question will count as incorrect.")) return;
    const qid = s.ids[s.i];
    try {
      const r = await SAT.api(urls.check, { body: { qid, reveal: true, seconds: Math.round((Date.now() - shownAt) / 1000) } });
      history[qid] = r.history;
      stateOf(qid).r = true;
      tab = "explain";
      noteRedo(qid, true);
      reveals[qid] = r;
      persist();
      render();
    } catch (e) {
      renderFeedback(qid, '<div class="feedback-msg bad">Could not load the answer. Try again.</div>');
    }
  }

  async function loadSolution(qid) {
    try {
      reveals[qid] = await SAT.api(urls.check, { body: { qid, solution: true } });
      if (s.ids[s.i] === qid) render();
    } catch (e) { /* the solution stays hidden */ }
  }

  $("checkBtn").addEventListener("click", check);
  $("revealBtn").addEventListener("click", reveal);
  $("prevBtn").addEventListener("click", () => go(s.i - 1));
  $("nextBtn").addEventListener("click", () => go(s.i + 1));
  function toggleMark() {
    const qid = s.ids[s.i];
    if (s.marked[qid]) delete s.marked[qid]; else s.marked[qid] = true;
    persist();
    setFlag(qid, "marked", !!s.marked[qid]);
  }
  function setFlag(qid, name, value) {
    flags[qid] = Object.assign({}, flags[qid], { [name]: value });
    render();
    SAT.api(urls.flag, { body: { qid, [name]: value } }).catch(() => setSave("Offline: the mark was not saved to the question bank"));
  }
  const noteRedo = (qid, on) => { flags[qid] = Object.assign({}, flags[qid], { redo: on }); };
  const calc = SAT.calculator();
  X.panes();
  $("attemptsToggle").addEventListener("click", () => $("attemptsPanel").classList.toggle("open"));
  $("attemptsClose").addEventListener("click", () => $("attemptsPanel").classList.remove("open"));

  X.ready(init, () => { if (started) { shownQid = null; render(); } });
})();
