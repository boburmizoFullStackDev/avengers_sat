/* Pieces shared by the question screens (mock tests, practice, homework): the two panes with a draggable divider,
   figures that can be zoomed, the question header, eliminating choices, Hide/Show for the clock, the pop-up with all
   questions and the summary, highlights + notes, and the reference sheet of the Math section.

   Highlights are stored as character positions in the shown text of a pane; one formula counts as one character.
*/
(function () {
  "use strict";
  const esc = SAT.escapeHtml;
  const keep = {
    get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set(k, v) { try { if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) { /* private mode */ } },
  };

  // ---------- what goes in which pane ----------
  // Reading and Writing: "passage, empty line, question". Math: the whole question is on the left, the answers on the right.
  function split(q, isMath) {
    if (isMath) return [q.text, ""];
    const m = /^([\s\S]*\S)\s*\n[ \t]*\n\s*(\S[\s\S]*)$/.exec(q.text);
    return m ? [m[1], m[2]] : [q.text, ""];
  }
  const passageHtml = (q, isMath) =>
    `${figureCard(q.figure)}<div class="q-text" id="passageText" data-pane="l">${SAT.richText(split(q, isMath)[0])}</div>`;
  function stemHtml(q, isMath) {
    const stem = split(q, isMath)[1];
    return stem ? `<div class="q-text q-stem" data-pane="r">${SAT.richText(stem)}</div>` : "";
  }

  // ---------- figures: smaller, larger, 100%, full screen (tables stay as they are) ----------
  const ZOOMS = [50, 75, 100, 125, 150, 175, 200, 250, 300, 400];
  const svgIcon = (d) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;
  const LENS = "M10.5 4a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13zM15.5 15.5 20 20M8 10.5h5";
  const I_LESS = svgIcon(LENS), I_MORE = svgIcon(LENS + "M10.5 8v5"), I_FULL = svgIcon("M14 5h5v5M19 5l-6 6M10 19H5v-5M5 19l6-6"), I_X = svgIcon("M6 6l12 12M18 6 6 18");
  const figButtons = (last) => `<button type="button" data-z="-1" title="Zoom out" aria-label="Zoom out">${I_LESS}</button>` +
    `<button type="button" data-z="1" title="Zoom in" aria-label="Zoom in">${I_MORE}</button>` +
    `<output aria-live="polite">100%</output><button type="button" data-z="0" class="fig-reset">Reset</button><i></i>${last}`;
  const isDrawing = (figure) => !!figure && figure.includes("<svg");
  const figureCard = (figure) => !isDrawing(figure) ? figure || "" :
    `<div class="figcard" data-figcard><div class="figbar" role="toolbar" aria-label="Figure size">` +
    figButtons(`<button type="button" data-full title="Full screen" aria-label="Show the figure full screen">${I_FULL}</button>`) +
    `</div><div class="figview" tabindex="0" aria-label="Figure">${figure}</div></div>`;

  // Buttons, percent and drag-to-move for one figure. fit() gives the width of the drawing at 100%, in CSS.
  function zoomable(bar, view, start, fit, onChange) {
    let z = start;
    const drawings = [...view.querySelectorAll("svg")];
    const show = () => {
      drawings.forEach((d) => { d.style.maxWidth = "none"; d.style.height = "auto"; d.style.width = `calc(${fit(d)} * ${z / 100})`; });
      bar.querySelector("output").textContent = z + "%";
      bar.querySelector('[data-z="-1"]').disabled = z === ZOOMS[0];
      bar.querySelector('[data-z="1"]').disabled = z === ZOOMS[ZOOMS.length - 1];
      view.classList.toggle("can-pan", view.scrollWidth > view.clientWidth + 1 || view.scrollHeight > view.clientHeight + 1);
    };
    const set = (next) => {   // the middle of the picture stays in the middle
      const cx = (view.scrollLeft + view.clientWidth / 2) / view.scrollWidth, cy = (view.scrollTop + view.clientHeight / 2) / view.scrollHeight;
      z = next;
      show();
      view.scrollLeft = cx * view.scrollWidth - view.clientWidth / 2;
      view.scrollTop = cy * view.scrollHeight - view.clientHeight / 2;
      if (onChange) onChange(z);
    };
    const step = (d) => set(d ? ZOOMS[Math.max(0, Math.min(ZOOMS.length - 1, ZOOMS.indexOf(z) + d))] : 100);
    bar.querySelectorAll("[data-z]").forEach((b) => b.addEventListener("click", () => step(+b.dataset.z)));
    let from = null;
    view.addEventListener("pointerdown", (e) => {
      if (e.pointerType !== "mouse" || e.button || !view.classList.contains("can-pan")) return;
      from = { x: e.clientX + view.scrollLeft, y: e.clientY + view.scrollTop };
      view.setPointerCapture(e.pointerId);
      e.preventDefault();
    });
    view.addEventListener("pointermove", (e) => { if (from) { view.scrollLeft = from.x - e.clientX; view.scrollTop = from.y - e.clientY; } });
    ["pointerup", "pointercancel"].forEach((ev) => view.addEventListener(ev, () => { from = null; }));
    show();
    return { step, show };
  }
  const widthOf = (d) => parseFloat(d.getAttribute("width")) || 360;
  const heightOf = (d) => parseFloat(d.getAttribute("height")) || 300;

  const zooms = {};   // qid -> percent, so a figure keeps its size when the student comes back to it
  function bindFigures(area, qid) {
    area.querySelectorAll("[data-figcard]").forEach((card) => {
      const view = card.querySelector(".figview");
      zoomable(card.querySelector(".figbar"), view, zooms[qid] || 100, (d) => `min(100%, ${widthOf(d)}px)`, (z) => { zooms[qid] = z; });
      card.querySelector("[data-full]").addEventListener("click", (e) => fullScreen(view.innerHTML, e.currentTarget));
    });
    area.querySelectorAll("[data-figopen]").forEach((b) => b.addEventListener("click", () =>
      fullScreen(b.closest(".choice-row").querySelector(".ctext .figure-wrap").outerHTML, b)));
  }

  // Dims the question only: the calculator beside it can still be used.
  let closeFull = () => {};
  function fullScreen(html, opener) {
    closeFull();
    const box = document.createElement("div");
    box.className = "figfull";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-label", "Figure, full screen");
    box.innerHTML = `<div class="figbar" role="toolbar" aria-label="Figure size">${figButtons(`<button type="button" data-close title="Close" aria-label="Close full screen">${I_X}</button>`)}</div><div class="figview" tabindex="0"><div class="figpaper">${html}</div></div>`;
    document.querySelector(".exam-body").appendChild(box);
    const view = box.querySelector(".figview");
    const all = [...view.querySelectorAll("svg")];
    const fit = (d) => {
      const w = Math.max(...all.map(widthOf)), h = all.reduce((t, x) => t + heightOf(x) + 16, 0);
      return Math.round(widthOf(d) * Math.max(.2, Math.min((view.clientWidth - 96) / w, (view.clientHeight - 96) / h, 3))) + "px";
    };
    const zoom = zoomable(box.querySelector(".figbar"), view, 100, fit);
    const onKey = (e) => {
      if (e.key === "Escape") { e.stopPropagation(); closeFull(); }
      if (e.key === "+" || e.key === "=") zoom.step(1);
      if (e.key === "-") zoom.step(-1);
    };
    closeFull = () => {
      box.remove();
      watch.disconnect();
      document.removeEventListener("keydown", onKey, true);
      closeFull = () => {};
      if (opener && opener.isConnected) opener.focus({ preventScroll: true });
    };
    const watch = new ResizeObserver(() => zoom.show());
    watch.observe(box);
    document.addEventListener("keydown", onKey, true);
    box.querySelector("[data-close]").addEventListener("click", () => closeFull());
    box.addEventListener("click", (e) => { if (e.target === view || e.target === box) closeFull(); });
    box.querySelector("[data-close]").focus();
  }

  // ---------- divider ----------
  function panes() {
    const box = document.getElementById("split");
    const bar = document.getElementById("divider");
    if (!box || !bar) return;
    const MIN = 25, MAX = 75;
    let at = 50;
    const set = (pct, save) => {
      at = Math.max(MIN, Math.min(MAX, pct));
      box.style.setProperty("--split", at.toFixed(2));
      bar.setAttribute("aria-valuenow", Math.round(at));
      if (save) keep.set("zc-split", at.toFixed(2));
    };
    set(parseFloat(keep.get("zc-split")) || 50, false);
    let dragging = false;
    bar.addEventListener("pointerdown", (e) => {
      dragging = true;
      bar.setPointerCapture(e.pointerId);
      box.classList.add("dragging");
      e.preventDefault();
    });
    bar.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      const r = box.getBoundingClientRect();
      const pad = parseFloat(getComputedStyle(box).paddingLeft) || 0;   // room kept for the calculator
      set((100 * (e.clientX - r.left - pad - bar.offsetWidth / 2)) / (r.width - pad), false);
    });
    const stop = () => {
      if (!dragging) return;
      dragging = false;
      box.classList.remove("dragging");
      set(at, true);
    };
    bar.addEventListener("pointerup", stop);
    bar.addEventListener("pointercancel", stop);
    bar.addEventListener("dblclick", () => set(50, true));
    bar.addEventListener("keydown", (e) => {
      const step = { ArrowLeft: -3, ArrowRight: 3 }[e.key];
      if (step) { e.preventDefault(); set(at + step, true); }
      if (e.key === "Home") { e.preventDefault(); set(50, true); }
    });
  }

  // ---------- header and choices ----------
  let cutMode = keep.get("zc-cut") === "1";
  function headHtml({ number, marked, extra = "", canCut }) {
    return `<div class="qhead"><span class="qnum">${number}</span>` +
      `<button type="button" class="qmark${marked ? " on" : ""}" data-mark aria-pressed="${marked}">${SAT.ICON_MARK} <span>Mark for Review</span></button>${extra}` +
      (canCut ? `<button type="button" class="abc${cutMode ? " on" : ""}" data-cutmode aria-pressed="${cutMode}" title="Eliminate choices" aria-label="Eliminate choices"><s>ABC</s></button>` : "") +
      '</div><div class="qhead-rule"></div>';
  }
  // `button` is the finished <button class="choice">; the round letter beside it eliminates the choice or brings it back.
  function choiceRow(id, button, isCut, canCut, figure) {
    const strike = canCut && cutMode ? `<button type="button" class="strike${isCut ? " undo" : ""}" data-cut="${esc(id)}" ` +
      `aria-label="${isCut ? "Bring back" : "Eliminate"} choice ${esc(id)}">${isCut ? "Undo" : `<span>${esc(id)}</span>`}</button>` : "";
    const open = isDrawing(figure) ? `<button type="button" class="figopen" data-figopen title="Full screen" aria-label="Show the figure of choice ${esc(id)} full screen">${I_FULL}</button>` : "";
    return `<div class="choice-row${isCut && canCut ? " is-cut" : ""}">${button}${open}${strike}</div>`;
  }
  function bindCuts(area, onCut, redraw) {
    const mode = area.querySelector("[data-cutmode]");
    if (mode) mode.addEventListener("click", () => { cutMode = !cutMode; keep.set("zc-cut", cutMode ? "1" : "0"); redraw(); });
    area.querySelectorAll("[data-cut]").forEach((b) => b.addEventListener("click", () => onCut(b.dataset.cut)));
  }
  // Returns the new list of eliminated letters after pressing `id`.
  const toggleCut = (list, id) => (list || []).includes(id) ? list.filter((x) => x !== id) : [...(list || []), id].sort();

  // ---------- Hide / Show for the clock (remembered on this device) ----------
  function clock(button, onChange) {
    let hidden = keep.get("zc-clock-hidden") === "1";
    const show = () => { button.textContent = hidden ? "Show" : "Hide"; button.setAttribute("aria-label", hidden ? "Show the time" : "Hide the time"); };
    show();
    button.addEventListener("click", () => { hidden = !hidden; keep.set("zc-clock-hidden", hidden ? "1" : "0"); show(); onChange(); });
    return { get hidden() { return hidden; } };
  }

  // ---------- the pop-up with all questions, and the summary ----------
  /* opts: go(i), tiles() -> [[label, number, class]], actions() -> [{label, run, primary}]
     draw(items, title): items = [{cls, level, state}] in the order of the questions */
  const LEVELS = [["easy", "Easy"], ["medium", "Medium"], ["hard", "Hard"], ["", "Not labelled"]];
  function navigator(opts) {
    const pop = SAT.navPopup();
    const $ = (id) => document.getElementById(id);
    const tabs = [...document.querySelectorAll("#navPop [data-view]")];
    let view = tabs.length && keep.get("zc-nav-view") === "level" ? "level" : "status";
    let items = [], at = -1;
    const button = (x, i) => `<button type="button" class="nav-q ${x.cls}" data-go="${i}" aria-label="Question ${i + 1}, ${x.state}"${/\bcurrent\b/.test(x.cls) ? ' aria-current="true"' : ""}>${i + 1}</button>`;
    const grid = () => `<div class="nav-grid">${items.map(button).join("")}</div>`;
    const byLevel = () => LEVELS.map(([key, name]) => {
      const list = items.map((x, i) => [x, i]).filter(([x]) => (LEVELS.some(([k]) => k === x.level) ? x.level : "") === key);
      return !list.length ? "" : `<div class="nav-level"><div class="nav-level-head"><span class="diff diff-${key || "none"}">${name}</span>` +
        `<small>${list.length} question${list.length === 1 ? "" : "s"}</small></div><div class="nav-grid">${list.map(([x, i]) => button(x, i)).join("")}</div></div>`;
    }).join("");
    function fill() {
      $("navigator").innerHTML = view === "level" ? byLevel() : grid();
      tabs.forEach((t) => { const on = t.dataset.view === view; t.classList.toggle("on", on); t.setAttribute("aria-selected", on); });
      if (!$("summaryView").hidden) fillSummary();
    }
    function fillSummary() {
      $("summaryGrid").innerHTML = tabs.length ? byLevel() : grid();
      $("summaryTiles").innerHTML = opts.tiles().map(([label, n, cls]) => `<div class="tile"><small>${label}</small><b class="${cls || ""}">${n}</b></div>`).join("");
      $("summaryActions").innerHTML = "";
      opts.actions().forEach((a) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = `zb ${a.primary ? "zb-primary" : "zb-ghost"}`;
        b.textContent = a.label;
        b.addEventListener("click", a.run);
        $("summaryActions").appendChild(b);
      });
    }
    function summary(open) {
      $("summaryView").hidden = !open;
      $("split").inert = open;
      if (open) { closeFull(); fillSummary(); $("summaryView").scrollTop = 0; $("summaryView").focus(); }
    }
    tabs.forEach((t) => t.addEventListener("click", () => { view = t.dataset.view; keep.set("zc-nav-view", view); fill(); }));
    [$("navigator"), $("summaryGrid")].forEach((box) => box.addEventListener("click", (e) => {
      const b = e.target.closest("[data-go]");
      if (!b) return;
      pop.close();
      summary(false);
      opts.go(+b.dataset.go);
    }));
    $("summaryOpen").addEventListener("click", () => { pop.close(); summary(true); });
    $("summaryClose").addEventListener("click", () => summary(false));
    return {
      draw(list, title) {
        items = list;
        const now = list.findIndex((x) => /\bcurrent\b/.test(x.cls));
        if (now !== at) { at = now; if (!$("summaryView").hidden) summary(false); closeFull(); }   // another question is on the screen
        $("navPopTitle").textContent = title;
        fill();
      },
      close() { pop.close(); summary(false); closeFull(); },
    };
  }

  // ---------- text positions ----------
  // The text of a pane as units: text nodes, and whole formulas (each one character long).
  function unitsOf(root) {
    const out = [];
    let at = 0;
    (function walk(node) {
      for (const n of node.childNodes) {
        if (n.nodeType === 3) { if (n.data) { out.push({ node: n, at, len: n.data.length }); at += n.data.length; } }
        else if (n.nodeType === 1) {
          if (n.classList.contains("katex")) { out.push({ node: n, at, len: 1, math: true }); at += 1; }
          else walk(n);
        }
      }
    })(root);
    return out;
  }
  const texOf = (el) => { const a = el.querySelector("annotation"); return a ? `$${a.textContent.trim()}$` : el.textContent; };
  function quoteOf(units, s, e) {
    let t = "";
    for (const u of units) {
      const from = Math.max(s, u.at), to = Math.min(e, u.at + u.len);
      if (from >= to) continue;
      t += u.math ? texOf(u.node) : u.node.data.slice(from - u.at, to - u.at).replace(/\$/g, "\\$");
    }
    return t.replace(/\s+/g, " ").trim().slice(0, 600);
  }
  function selectedSpan(root, range) {
    let s = Infinity, e = -1;
    for (const u of unitsOf(root)) {
      if (!range.intersectsNode(u.node)) continue;
      const from = !u.math && u.node === range.startContainer ? range.startOffset : 0;
      const to = !u.math && u.node === range.endContainer ? range.endOffset : u.len;
      if (to > from) { s = Math.min(s, u.at + from); e = Math.max(e, u.at + to); }
    }
    return e > s ? { s, e } : null;
  }
  // The question text may be corrected later: find the quote again when it is no longer at its old place.
  function locate(units, h) {
    if (!h.q || quoteOf(units, h.s, h.e) === h.q) return h;
    const plain = units.map((u) => (u.math ? "\uFFFC" : u.node.data.replace(/\s/g, " "))).join("");
    const i = h.q.includes("$") ? -1 : plain.indexOf(h.q);
    return i < 0 ? null : { s: i, e: i + h.q.length };
  }

  // ---------- highlights and notes ----------
  const COLOURS = [["yellow", "Yellow"], ["blue", "Blue"], ["pink", "Pink"]];
  const LINES = [["solid", "Solid underline"], ["dashed", "Dashed underline"], ["dotted", "Dotted underline"]];
  const DROP = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4s6 6.3 6 10.5a6 6 0 0 1-12 0C6 10.3 12 4 12 4z"/></svg>';
  const BIN = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 7h14M10 7V4.5h4V7M7 7l1 12.5h8L17 7M10.5 10.5v6M13.5 10.5v6"/></svg>';
  const NOTE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 12V5.5A1.5 1.5 0 0 0 18.5 4h-13A1.5 1.5 0 0 0 4 5.5v13A1.5 1.5 0 0 0 5.5 20H12M8 9h8M8 13h4M17.5 14.5v6M14.5 17.5h6"/></svg>';

  /* opts: user, urls {question, words}, data {qid: {text, hl, words}}, textOf(qid), wordsPanel (element or null), onWords(count)
     The notes live under the question in the left pane (part='notes' of exam_parts.html) and stay closed until the button is pressed. */
  function notebook(opts) {
    const BACKUP = `zc-notes:${opts.user}`;
    let data = {};
    let unsent = {};
    let qid = null, roots = [], withWords = false, timer = null;
    const panel = document.getElementById("notesPanel"), toggle = document.getElementById("notesToggle"), badge = document.getElementById("notesCount");
    const wordsPanel = opts.wordsPanel;
    const entry = () => (data[qid] = data[qid] || { text: "", hl: [], words: [] });
    function counts() {
      const d = entry(), n = (d.text.trim() ? 1 : 0) + d.hl.filter((h) => h.n).length;
      badge.hidden = !n;
      badge.textContent = n;
      toggle.setAttribute("aria-label", n ? `Notes (${n})` : "Notes");
      if (opts.onWords) opts.onWords(d.words.length);
    }
    function setOpen(open) {
      panel.hidden = !open;
      toggle.classList.toggle("on", open);
      toggle.setAttribute("aria-expanded", open);
    }
    const reveal = () => panel.scrollIntoView({ block: "nearest" });
    toggle.addEventListener("click", () => { setOpen(panel.hidden); if (!panel.hidden) { panel.querySelector("#nbText").focus({ preventScroll: true }); reveal(); } });
    panel.addEventListener("keydown", (e) => { if (e.key === "Escape") { setOpen(false); toggle.focus({ preventScroll: true }); } });

    // --- saving: kept on this device until the server has it ---
    const backup = () => keep.set(BACKUP, Object.keys(unsent).length ? JSON.stringify(unsent) : null);
    function load(fromServer) {
      data = fromServer || {};
      try { unsent = JSON.parse(keep.get(BACKUP)) || {}; } catch (e) { unsent = {}; }
      Object.entries(unsent).forEach(([id, d]) => { data[id] = Object.assign({ words: [] }, data[id], d); });
      if (Object.keys(unsent).length) timer = setTimeout(send, 500);
    }
    function state(text) { const el = panel.querySelector("[data-state]"); if (el) el.textContent = text; }
    function changed() {
      unsent[qid] = { text: entry().text, hl: entry().hl };
      backup();
      clearTimeout(timer);
      timer = setTimeout(send, 700);
      state("Saving…");
      counts();
    }
    async function send(keepalive) {
      clearTimeout(timer);
      timer = null;
      for (const [id, d] of Object.entries(unsent)) {
        try {
          await SAT.api(opts.urls.question, { body: { qid: id, text: d.text, hl: d.hl }, keepalive: keepalive === true });
          if (unsent[id] === d) delete unsent[id];
          if (id === qid) state(badge.hidden ? "Saved" : "Saved to My notes");
        } catch (e) {
          if (e && e.status === 400) { if (unsent[id] === d) delete unsent[id]; state("This note could not be saved"); continue; }
          state("Saved on this device, will retry");
          if (keepalive !== true) timer = setTimeout(send, 8000);
          break;
        }
      }
      backup();
    }
    window.addEventListener("pagehide", () => { if (Object.keys(unsent).length) send(true); });

    // --- drawing the highlights ---
    function paint(root) {
      if (root._plain === undefined) root._plain = root.innerHTML; else root.innerHTML = root._plain;
      const units = unitsOf(root);
      const pieces = new Map();
      entry().hl.forEach((h, i) => {
        if (h.p !== root.dataset.pane) return;
        const pos = locate(units, h);
        if (!pos) return;
        Object.assign(h, { s: pos.s, e: pos.e });
        for (const u of units) {
          const from = Math.max(pos.s, u.at) - u.at, to = Math.min(pos.e, u.at + u.len) - u.at;
          if (from < to) { if (!pieces.has(u)) pieces.set(u, []); pieces.get(u).push({ from, to, h, i }); }
        }
      });
      pieces.forEach((list, u) => list.sort((a, b) => b.from - a.from).forEach(({ from, to, h, i }) => {
        const mark = document.createElement("mark");
        mark.className = `hl hl-${h.c}${h.n ? " has-note" : ""}`;
        mark.dataset.i = i;
        let node = u.node;
        if (!u.math) { if (to < node.length) node.splitText(to); if (from) node = node.splitText(from); }
        node.replaceWith(mark);
        mark.appendChild(node);
      }));
    }
    const paintAll = () => roots.forEach(paint);

    // Takes the span out of the older highlights; what is left of them on either side stays. Returns their lost notes.
    function clear(p, s, e) {
      const notes = [];
      entry().hl = entry().hl.flatMap((h) => {
        if (h.p !== p || h.e <= s || h.s >= e) return [h];
        const units = unitsOf(roots.find((r) => r.dataset.pane === p));
        const parts = [[h.s, s], [e, h.e]].filter(([a, b]) => a < b)
          .map(([a, b], i) => Object.assign({}, h, { s: a, e: b, q: quoteOf(units, a, b), n: i ? "" : h.n }));
        if (!parts.length && h.n) notes.push(h.n);
        return parts;
      });
      return notes;
    }

    // --- the toolbar ---
    const bar = document.createElement("div");
    bar.className = "hlbar";
    bar.setAttribute("role", "toolbar");
    bar.setAttribute("aria-label", "Highlight");
    bar.innerHTML = COLOURS.map(([c, name]) => `<button type="button" class="hlc hlc-${c}" data-c="${c}" title="${name}" aria-label="${name}">${DROP}</button>`).join("") +
      '<span class="hlu"><button type="button" class="hlline" data-lines aria-haspopup="true" aria-expanded="false" title="Underline" aria-label="Underline"><b>U</b><svg viewBox="0 0 12 12" aria-hidden="true"><path d="m2.5 4.5 3.5 3.5 3.5-3.5"/></svg></button>' +
      `<span class="hlmenu" hidden>${LINES.map(([c, name]) => `<button type="button" data-c="${c}" title="${name}" aria-label="${name}"><b class="ln-${c}">U</b></button>`).join("")}<button type="button" data-noline title="No underline">None</button></span></span>` +
      `<i></i><button type="button" class="hlicon hl-del" data-del title="Remove highlight" aria-label="Remove highlight">${BIN}</button>` +
      `<button type="button" class="hlicon hl-add" data-note title="Add a note" aria-label="Add a note">${NOTE}</button>`;
    document.body.appendChild(bar);
    const menu = bar.querySelector(".hlmenu");
    const setMenu = (open) => { menu.hidden = !open; bar.querySelector("[data-lines]").setAttribute("aria-expanded", open); };
    let target = null;   // {p, s, e, h?}: the selection, or the highlight that was clicked

    const light = (h) => document.querySelectorAll("mark.hl").forEach((m) => m.classList.toggle("on", !!h && entry().hl[+m.dataset.i] === h));   // the one being edited
    function hideBar() { bar.classList.remove("open"); setMenu(false); if (target && target.h) light(null); target = null; }
    function showBar(rect, t) {
      target = t;
      light(t.h);
      setMenu(false);
      const c = t.h && t.h.c;
      bar.querySelectorAll("[data-c]").forEach((b) => b.classList.toggle("on", b.dataset.c === c));
      bar.querySelector("[data-lines]").classList.toggle("on", LINES.some(([x]) => x === c));
      bar.querySelector("[data-del]").disabled = !entry().hl.some((h) => h.p === t.p && h.s < t.e && h.e > t.s);
      bar.classList.add("open");
      const w = bar.offsetWidth, h = bar.offsetHeight;
      const below = rect.top - h - 10 < 8 || matchMedia("(pointer: coarse)").matches;   // phones show their own menu above
      bar.style.left = Math.max(8, Math.min(innerWidth - w - 8, rect.left + rect.width / 2 - w / 2)) + "px";
      bar.style.top = Math.max(8, Math.min(innerHeight - h - 8, below ? rect.bottom + 10 : rect.top - h - 10)) + "px";
    }
    function apply(c) {
      const t = target;
      if (!t) return null;
      let h = t.h;
      if (h) h.c = c;
      else {
        const notes = clear(t.p, t.s, t.e);
        const units = unitsOf(roots.find((r) => r.dataset.pane === t.p));
        h = { p: t.p, s: t.s, e: t.e, c, q: quoteOf(units, t.s, t.e), n: notes.join("\n").slice(0, 1000) };
        entry().hl.push(h);
        entry().hl.sort((a, b) => (a.p < b.p ? -1 : a.p > b.p ? 1 : a.s - b.s));
      }
      finish();
      return h;
    }
    function finish() {
      const sel = window.getSelection();
      if (sel) sel.removeAllRanges();
      hideBar();
      paintAll();
      drawCards();
      changed();
    }
    bar.addEventListener("pointerdown", (e) => e.preventDefault());   // keeps the selection
    bar.addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b || !target) return;
      if (b.dataset.lines !== undefined) return setMenu(menu.hidden);
      if (b.dataset.c) return void apply(b.dataset.c);
      if (b.dataset.noline !== undefined) {   // an underline with a note becomes a highlight, so the note keeps its text
        if (!target.h || !LINES.some(([c]) => c === target.h.c)) return setMenu(false);
        if (target.h.n) return void apply("yellow");
        clear(target.p, target.s, target.e);
        return finish();
      }
      if (b.dataset.del !== undefined) { clear(target.p, target.s, target.e); return finish(); }
      if (b.dataset.note !== undefined) {
        const h = target.h || apply("yellow");
        hideBar();
        setOpen(true);
        drawCards(h);
        reveal();
      }
    });

    let pointerDown = false;
    function fromSelection() {
      const sel = window.getSelection();
      if (!sel || !sel.rangeCount || sel.isCollapsed) { if (target && !target.h) hideBar(); return; }
      const range = sel.getRangeAt(0);
      for (const root of roots) {
        if (!range.intersectsNode(root)) continue;
        const span = selectedSpan(root, range);
        if (!span || !quoteOf(unitsOf(root), span.s, span.e)) continue;
        fillWord(sel.toString());
        const rects = range.getClientRects();
        showBar(rects.length ? rects[0] : range.getBoundingClientRect(), { p: root.dataset.pane, s: span.s, e: span.e });
        return;
      }
    }
    let wait = null;
    document.addEventListener("pointerdown", (e) => { pointerDown = true; if (!bar.contains(e.target)) hideBar(); });
    ["pointerup", "pointercancel"].forEach((ev) => document.addEventListener(ev, (e) => {
      pointerDown = false;
      if (bar.contains(e.target)) return;
      const mark = e.target.closest && e.target.closest("mark.hl");
      setTimeout(() => {
        const sel = window.getSelection();
        if (sel && !sel.isCollapsed) return fromSelection();
        const h = mark && mark.isConnected && entry().hl[+mark.dataset.i];
        if (h) showBar(mark.getBoundingClientRect(), { p: h.p, s: h.s, e: h.e, h });
      }, 0);
    }));
    document.addEventListener("selectionchange", () => {
      clearTimeout(wait);
      wait = setTimeout(() => { if (!pointerDown && !bar.contains(document.activeElement)) fromSelection(); }, 200);
    });
    document.addEventListener("scroll", hideBar, true);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") hideBar(); });

    // --- the notes panel ---
    function drawPanel() {
      const d = entry();
      panel.innerHTML = '<div class="nb-cards" data-cards></div>' +
        '<div class="nb-box"><div class="nb-head"><label for="nbText">My notes</label></div>' +
        `<textarea id="nbText" class="nb-text" rows="4" maxlength="5000" placeholder="Write anything you want to remember about this question.">${esc(d.text)}</textarea></div>` +
        '<div class="nb-save"><button type="button" class="zb zb-primary zb-sm" data-save>Save note</button><small data-state role="status"></small></div>';
      if (wordsPanel) wordsPanel.innerHTML = withWords ? '<form class="nb-box nb-words"><div class="nb-head"><b>New words</b><small data-wstate>select a word in the passage to add it</small></div>' +
          '<div class="nb-row"><input name="word" maxlength="100" placeholder="Unfamiliar word" aria-label="Unfamiliar word" autocomplete="off" required>' +
          '<input name="meaning" maxlength="500" placeholder="Meaning / translation" aria-label="Meaning or translation" autocomplete="off">' +
          '<button class="zb zb-primary zb-sm">Add</button></div><div data-words></div></form>' : "";
      const text = panel.querySelector("#nbText");
      text.addEventListener("input", () => { entry().text = text.value; changed(); });
      // Typing is saved by itself too; the button saves at once and says where the note went.
      panel.querySelector("[data-save]").addEventListener("click", () => {
        if (unsent[qid]) { state("Saving…"); send(); }
        else state(badge.hidden ? "Write a note first" : "Saved to My notes");
      });
      if (withWords) { wordsPanel.querySelector("form").addEventListener("submit", addWord); drawWords(); }
      drawCards();
    }
    // One card for every highlight with a note; `open` is a highlight whose note is about to be written.
    function drawCards(open) {
      const box = panel.querySelector("[data-cards]");
      if (!box) return;
      box.innerHTML = "";
      entry().hl.filter((h) => h.n || h === open).forEach((h) => {
        const card = document.createElement("div");
        card.className = `nb-card nb-${h.c}`;
        card.innerHTML = `<blockquote>${SAT.richText(h.q)}</blockquote><textarea rows="2" maxlength="1000" placeholder="Your note on this text" aria-label="Note on the highlighted text">${esc(h.n)}</textarea>` +
          `<button type="button" class="nb-x" title="Delete this note" aria-label="Delete this note">${BIN}</button>`;
        const area = card.querySelector("textarea");
        area.addEventListener("input", () => { h.n = area.value; changed(); });
        area.addEventListener("change", paintAll);
        card.querySelector("button").addEventListener("click", () => { h.n = ""; card.remove(); paintAll(); changed(); });
        box.appendChild(card);
        SAT.renderMath(card.querySelector("blockquote"));
        if (h === open) area.focus();
      });
    }
    function fillWord(selected) {
      const input = wordsPanel && wordsPanel.querySelector("[name=word]");
      const word = selected.trim().replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "");
      if (input && word && word.length <= 60 && word.split(/\s+/).length <= 3) input.value = word;
    }
    const wordState = (text) => { const el = wordsPanel.querySelector("[data-wstate]"); if (el) el.textContent = text; };
    function drawWords() {
      const box = wordsPanel.querySelector("[data-words]");
      const words = entry().words;
      box.innerHTML = words.length ? words.map((w) => `<div class="nb-word"><b>${esc(w.word)}</b><span>${esc(w.meaning)}</span>` +
        `<button type="button" class="nb-x" data-id="${w.id}" title="Delete" aria-label="Delete ${esc(w.word)}">${BIN}</button></div>`).join("")
        : '<div class="nb-none">No words saved for this question yet.</div>';
      box.querySelectorAll("[data-id]").forEach((b) => b.addEventListener("click", async () => {
        try {
          await SAT.api(`${opts.urls.words}${b.dataset.id}/`, { method: "DELETE" });
          const i = words.findIndex((w) => w.id === +b.dataset.id);
          if (i >= 0) words.splice(i, 1);
          if (words === entry().words && wordsPanel.contains(box)) { drawWords(); counts(); }
        } catch (e) { wordState("Could not delete. Try again."); }
      }));
    }
    async function addWord(e) {
      e.preventDefault();
      const form = e.target, id = qid, d = entry();
      const word = form.word.value.trim();
      if (!word) return;
      const text = SAT.plainText(opts.textOf(id)).replace(/\s+/g, " ");
      const context = (text.split(/(?<=[.!?])\s+/).find((x) => x.toLowerCase().includes(word.toLowerCase())) || "").slice(0, 1000);
      try {
        const { note } = await SAT.api(opts.urls.words, { body: { word, meaning: form.meaning.value, context, qid: id } });
        d.words.push({ id: note.id, word: note.word, meaning: note.meaning });
        form.reset();
        if (qid === id) { drawWords(); wordState("Saved to My notes"); counts(); }
      } catch (err) { wordState((err.data && err.data.error) || "Could not save the word."); }
    }

    load(opts.data);
    return {
      load,
      /* Call after the question is drawn and its formulas are rendered. */
      show(id, elements, words) {
        const same = id === qid;
        qid = id;
        roots = mathReady() ? [...elements] : [];   // a formula counts as one character, so positions need KaTeX
        withWords = words && !!wordsPanel;
        if (!same) setOpen(false);   // every question starts with its notes closed
        hideBar();
        paintAll();
        if (!same || !panel.firstChild) drawPanel();
        counts();
      },
    };
  }

  // The question is drawn at once, even when the KaTeX server is slow; redraw() runs when the formulas can be shown.
  const mathReady = () => !!window.renderMathInElement || document.readyState === "complete";
  function ready(start, redraw) {
    start();
    if (window.renderMathInElement) return;
    const timer = setInterval(() => {
      if (!mathReady()) return;
      clearInterval(timer);
      redraw();
    }, 50);
  }

  // ---------- top bar: the reference sheet (Math) and the help text for highlights ----------
  function reference() {
    const btn = document.getElementById("refToggle"), win = document.getElementById("refPanel");
    if (!btn || !win) return { allow() {} };
    const wide = win.querySelector("[data-wide]");
    const set = (open) => {
      win.classList.toggle("open", open);
      win.inert = !open;
      btn.classList.toggle("on", open);
      btn.setAttribute("aria-pressed", open);
    };
    btn.addEventListener("mousedown", (e) => e.preventDefault());   // the focus stays in the answer box
    btn.addEventListener("click", () => set(!win.classList.contains("open")));
    wide.addEventListener("click", () => wide.setAttribute("aria-pressed", win.classList.toggle("wide")));
    win.querySelector("[data-close]").addEventListener("click", () => { set(false); btn.focus(); });
    win.addEventListener("keydown", (e) => { if (e.key === "Escape") { set(false); btn.focus(); } });
    return { allow(isMath) { btn.classList.toggle("d-none", !isMath); if (!isMath) set(false); } };
  }
  function marksHelp() {
    const btn = document.getElementById("marksToggle"), pop = document.getElementById("marksPop");
    const set = (open) => { pop.hidden = !open; btn.classList.toggle("on", open); btn.setAttribute("aria-expanded", open); };
    btn.addEventListener("click", () => set(pop.hidden));
    document.addEventListener("pointerdown", (e) => { if (!pop.hidden && !btn.contains(e.target) && !pop.contains(e.target)) set(false); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") set(false); });
  }

  SAT.exam = { reference, marksHelp, ready, panes, passageHtml, stemHtml, headHtml, choiceRow, bindCuts, toggleCut, clock, notebook, bindFigures, navigator };
})();
