/* Practice and homework sessions: check each answer, try again, or reveal; attempts panel; vocabulary notes.

An unsaved session lives only in this browser (localStorage). "Save to Results" stores it on the server;
after that every change is synced (debounced 1.2 s, plus keepalive when the page is closed).
*/
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const read = (id) => JSON.parse($(id).textContent);
  const esc = SAT.escapeHtml;
  const cfg = read("practice-config");
  const urls = read("practice-urls");
  let questions = read("practice-questions");
  const fromServer = read("practice-session");
  const LOCAL_KEY = `avsat-practice-v1:${cfg.user}`;
  const HW_KEY = `avsat-hw-v1:${cfg.user}:${cfg.homework}`;
  const SYNC_MS = 1200;

  const load = (key) => { try { return JSON.parse(localStorage.getItem(key)); } catch (e) { return null; } };
  const store = (key, v) => { try { if (v === null) localStorage.removeItem(key); else localStorage.setItem(key, JSON.stringify(v)); } catch (e) {} };

  let history = cfg.history || {};
  let s;           // the session
  let byId = {};   // qid -> question
  const reveals = {}; // qid -> answer/solution payload
  let shownAt = Date.now();
  let pending = {}; // qid -> chosen but not yet checked answer

  function newSession(ids) {
    return { subject: cfg.subject, title: cfg.title, homework: cfg.homework || "", ids, i: 0, marked: {}, st: {},
             saved: false, createdAt: Date.now() };
  }

  async function init() {
    if (cfg.mode === "new") {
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
      } catch (e) {
        $("questionArea").innerHTML = '<div class="alert alert-danger">Could not load the questions. Check your connection and reload.</div>';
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
      $("questionArea").innerHTML = '<div class="alert alert-info">These questions are no longer available.</div>';
      return;
    }
    render();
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
  window.addEventListener("pagehide", () => { if (s && s.saved && syncTimer) sync(true); });
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden" && s && s.saved && syncTimer) sync(true); });

  // ---------- rendering ----------
  const stateOf = (qid) => (s.st[qid] = s.st[qid] || { w: [], s: false, r: false, a: "" });
  const done = (st) => st.s || st.r;

  function render() {
    const qid = s.ids[s.i];
    const q = byId[qid];
    const st = stateOf(qid);
    const chosen = st.s ? st.a : pending[qid] || "";
    let html = `<div class="d-flex justify-content-between text-muted small mb-2"><span>Question ${s.i + 1} of ${s.ids.length}` +
      `${q.skill ? " · " + esc(q.skill) : ""}</span>${s.marked[qid] ? '<span class="text-warning"><i class="bi bi-bookmark-fill"></i> Marked</span>' : ""}</div>`;
    html += q.figure + `<div class="q-text mb-3" id="qText">${esc(q.text)}</div>`;
    if (q.type === "mc") {
      const answer = reveals[qid] && reveals[qid].answer;
      html += q.choices.map((c) => {
        let cls = "choice";
        if (done(st) && c.id === answer) cls += " correct";
        else if (st.w.includes(c.id)) cls += " wrong";
        else if (c.id === chosen) cls += " selected";
        const why = done(st) && reveals[qid] && reveals[qid].why[c.id];
        return `<button type="button" class="${cls}" data-choice="${esc(c.id)}"${done(st) ? " disabled" : ""}>` +
          `<span class="letter">${esc(c.id)}</span><span class="flex-grow-1">${esc(c.text)}${c.figure}` +
          `${why ? `<div class="small text-muted mt-1">${esc(why)}</div>` : ""}</span></button>`;
      }).join("");
    } else {
      html += `<input id="numAnswer" class="form-control form-control-lg" style="max-width:220px" maxlength="6" inputmode="decimal"
        autocomplete="off" placeholder="e.g. 3.5 or 7/2" value="${esc(chosen)}"${done(st) ? " disabled" : ""}>`;
      if (st.w.length) html += `<div class="small text-muted mt-2">Tried: ${st.w.map(esc).join(", ")}</div>`;
    }
    const area = $("questionArea");
    area.innerHTML = html;
    area.querySelectorAll("[data-choice]").forEach((b) => b.addEventListener("click", () => {
      pending[qid] = b.dataset.choice;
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
    $("desmosToggle").classList.toggle("d-none", q.subject !== "math");
    $("noteBtn").classList.toggle("d-none", q.subject !== "english");
    $("markBtn").innerHTML = s.marked[qid] ? '<i class="bi bi-bookmark-fill"></i> Marked' : '<i class="bi bi-bookmark"></i> Mark';
    $("saveBtn").classList.toggle("d-none", !!s.saved);
    $("prevBtn").disabled = s.i === 0;
    $("nextBtn").disabled = s.i >= s.ids.length - 1;
    SAT.renderMath(document.querySelector(".q-card"));
    if (done(st) && !reveals[qid]) loadSolution(qid);
  }

  function renderFeedback(qid, message) {
    const st = stateOf(qid);
    const r = reveals[qid];
    let html = "";
    if (message) html += message;
    if (done(st) && r) {
      const head = st.s ? (st.w.length ? '<div class="text-success fw-semibold mb-1"><i class="bi bi-check-circle"></i> Correct (after ' +
        st.w.length + (st.w.length === 1 ? " wrong try" : " wrong tries") + ")</div>"
        : '<div class="text-success fw-semibold mb-1"><i class="bi bi-check-circle"></i> Correct on the first try!</div>')
        : '<div class="text-danger fw-semibold mb-1"><i class="bi bi-eye"></i> Answer shown (counts as incorrect)</div>';
      html += `<div class="solution-box">${head}<div>Answer: <strong>${esc(r.key)}</strong></div>` +
        (r.solution ? `<div class="q-text mt-2">${esc(r.solution)}</div>` : "") +
        (r.mistakes && r.mistakes.length ? `<details class="mt-2"><summary class="small">Common mistakes</summary><ul class="small mt-2">` +
          r.mistakes.map((m) => `<li><strong>${esc(m.show || m.answer)}</strong>: ${esc(m.why)}</li>`).join("") + "</ul></details>" : "") +
        (r.desmos_steps && r.desmos_steps.length ? `<details class="mt-2"><summary class="small"><i class="bi bi-calculator"></i> Solve it with Desmos</summary><ol class="small mt-2">` +
          r.desmos_steps.map((x) => `<li>${esc(x)}</li>`).join("") + "</ol></details>" : "") + "</div>";
    }
    $("feedback").innerHTML = html;
    SAT.renderMath($("feedback"));
  }

  function renderNav() {
    $("navigator").innerHTML = s.ids.map((id, i) => {
      const st = s.st[id] || {};
      const cls = ["nav-q", st.s ? "correct" : st.r ? "wrong" : (st.w || []).length ? "tried" : "",
                   s.marked[id] ? "marked" : "", i === s.i ? "current" : ""].join(" ");
      return `<button type="button" class="${cls}" data-go="${i}">${i + 1}</button>`;
    }).join("");
    $("navigator").querySelectorAll("[data-go]").forEach((b) => b.addEventListener("click", () => go(+b.dataset.go)));
    const solved = s.ids.filter((id) => (s.st[id] || {}).s).length;
    const first = s.ids.filter((id) => { const st = s.st[id] || {}; return st.s && !(st.w || []).length && !st.r; }).length;
    $("sessionStats").textContent = `Solved ${solved}/${s.ids.length} · first try ${first}`;
  }

  function renderHistory(qid) {
    const h = history[qid] || [];
    $("attemptsPanel").classList.toggle("d-none", !h.length);
    $("attemptsList").innerHTML = h.slice().reverse().map((a) =>
      `<div class="history-row"><span>${a.revealed ? '<i class="bi bi-eye text-danger"></i> revealed' : a.ok ?
        '<i class="bi bi-check-lg text-success"></i>' : '<i class="bi bi-x-lg text-danger"></i>'} ${esc(a.answer || "")}</span>` +
      `<span class="text-muted">${a.seconds ? a.seconds + " s" : ""}</span><span class="text-muted ms-auto">${new Date(a.at).toLocaleString()}</span></div>`).join("");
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
    if (!answer) { renderFeedback(qid, '<div class="text-muted">Choose or type an answer first.</div>'); return; }
    const st = stateOf(qid);
    if (st.w.includes(answer)) { renderFeedback(qid, '<div class="text-warning">You already tried this answer.</div>'); return; }
    $("checkBtn").disabled = true;
    try {
      const r = await SAT.api(urls.check, { body: { qid, answer, seconds: Math.round((Date.now() - shownAt) / 1000) } });
      history[qid] = r.history;
      if (r.correct) {
        st.s = true;
        st.a = answer;
        reveals[qid] = r;
        delete pending[qid];
      } else {
        st.w.push(answer);
      }
      shownAt = Date.now();
      persist();
      render();
      if (!r.correct) renderFeedback(qid, '<div class="alert alert-danger py-2 mb-0"><i class="bi bi-x-circle"></i> Incorrect. Try again.</div>');
    } catch (e) {
      renderFeedback(qid, `<div class="text-danger">${esc((e.data && e.data.error) || "Could not check. Try again.")}</div>`);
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
      reveals[qid] = r;
      persist();
      render();
    } catch (e) {
      renderFeedback(qid, '<div class="text-danger">Could not load the answer. Try again.</div>');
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
  $("markBtn").addEventListener("click", () => {
    const qid = s.ids[s.i];
    if (s.marked[qid]) delete s.marked[qid]; else s.marked[qid] = true;
    persist();
    render();
  });
  $("desmosToggle").addEventListener("click", () => {
    const panel = $("desmosPanel");
    if (!panel.firstChild) panel.innerHTML = '<iframe title="Desmos calculator" src="https://www.desmos.com/testing/collegeboard/graphing" style="width:100%;height:100%;border:0"></iframe>';
    panel.classList.toggle("open");
  });

  // ---------- vocabulary notes ----------
  const noteModal = new bootstrap.Modal($("noteModal"));
  $("noteBtn").addEventListener("click", () => {
    const word = String(window.getSelection() || "").trim().split(/\s+/).slice(0, 4).join(" ");
    const text = byId[s.ids[s.i]].text.replace(/\s+/g, " ");
    const sentence = word ? (text.split(/(?<=[.!?])\s+/).find((x) => x.toLowerCase().includes(word.toLowerCase())) || "") : "";
    $("noteWord").value = word;
    $("noteMeaning").value = "";
    $("noteContext").value = sentence;
    $("noteStatus").textContent = word ? "" : "Tip: select a word in the question first.";
    noteModal.show();
  });
  $("noteForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await SAT.api(urls.notes, { body: { word: $("noteWord").value, meaning: $("noteMeaning").value,
                                          context: $("noteContext").value, qid: s.ids[s.i] } });
      noteModal.hide();
      setSave(`Saved "${$("noteWord").value}" to Vocabulary`);
    } catch (err) {
      $("noteStatus").textContent = (err.data && err.data.error) || "Could not save.";
    }
  });

  init();
})();
