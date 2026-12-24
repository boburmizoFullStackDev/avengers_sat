/* Question bank page: the topic tree (tri-state checkboxes), the advanced filter, the volume and the live
"questions match" count. The server filters again on submit (practice/services.py: Filters, row_matches). */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const form = $("startForm");
  const info = $("bankInfo").dataset;
  const facets = JSON.parse($("bank-facets").textContent);
  const boxes = [...document.querySelectorAll("#topics input[name=topic]")];
  const isUnder = (path, parent) => path.startsWith(parent + facets.sep);

  // ---------- open and close ----------
  document.querySelectorAll("#topics [data-toggle]").forEach((btn) => {
    const holder = btn.closest(".topic-node, [data-node]");
    const panel = holder.querySelector("[data-panel]");
    if (!panel) return;
    btn.addEventListener("click", () => {
      const open = btn.getAttribute("aria-expanded") !== "true";
      btn.setAttribute("aria-expanded", open);
      panel.classList.toggle("hidden", !open);
    });
  });

  // ---------- checkboxes ----------
  const children = new Map(boxes.map((b) => [b, boxes.filter((c) => isUnder(c.value, b.value))]));
  const leaves = boxes.filter((b) => !children.get(b).length);
  function paint() {
    boxes.forEach((b) => {
      const under = children.get(b).filter((c) => !children.get(c).length);
      if (!under.length) return;
      const on = under.filter((c) => c.checked).length;
      b.checked = on === under.length;
      b.indeterminate = on > 0 && on < under.length;
    });
  }
  // The shortest list of paths for what is ticked: a full parent stands for its children; everything = no filter.
  function chosen() {
    if (leaves.every((b) => b.checked) || !leaves.some((b) => b.checked)) return [];
    const full = boxes.filter((b) => b.checked);
    return full.filter((b) => !full.some((p) => isUnder(b.value, p.value)));
  }
  boxes.forEach((b) => b.addEventListener("change", () => {
    children.get(b).forEach((c) => { c.checked = b.checked; });
    paint();
    update();
  }));
  $("clearTopics").addEventListener("click", () => {
    leaves.forEach((b) => { b.checked = false; });
    boxes.forEach((b) => { b.checked = false; b.indeterminate = false; });
    update();
  });

  // ---------- live count ----------
  const val = (name) => (form.querySelector(`[name=${name}]:checked`) || form.querySelector(`select[name=${name}]`) || {}).value || "";
  function matches() {
    const topics = chosen().map((b) => b.value);
    const picked = [...form.querySelectorAll("[name=difficulty]:checked")].map((x) => x.value);
    const levels = picked.length === form.querySelectorAll("[name=difficulty]").length ? [] : picked;
    const solved = facets.states[val("solved")];
    const marked = val("marked"), redo = val("redo"), exclude = val("in_tests") === "exclude";
    return facets.rows.reduce((sum, [path, level, inTests, state, isMarked, isRedo, n]) => {
      const ok = (!topics.length || topics.some((t) => path === t || isUnder(path, t) || t === path + facets.sep + facets.unsorted)) &&
        (!levels.length || levels.includes(level)) && !(exclude && inTests) && (!solved || solved.includes(state)) &&
        (!marked || isMarked === (marked === "yes")) && (!redo || isRedo === (redo === "yes"));
      return ok ? sum + n : sum;
    }, 0);
  }
  function update() {
    const topics = chosen();
    const names = topics.map((b) => b.value.split(facets.sep).pop());
    $("picked").textContent = !names.length ? "All topics" : names.length <= 3 ? names.join(", ") : `${names.length} topics chosen`;
    $("clearTopics").classList.toggle("hidden", !boxes.some((b) => b.checked || b.indeterminate));

    const n = matches();
    const custom = val("count") === "custom";
    $("customRow").classList.toggle("hidden", !custom);
    $("customCount").required = custom;
    $("customCount").disabled = !custom;
    const want = Math.min(custom ? +$("customCount").value || 0 : +val("count"), +info.max);
    const get = Math.min(n, want);
    $("matchCount").textContent = n.toLocaleString("en-US");
    $("matchText").textContent = `question${n === 1 ? "" : "s"} match${n === 1 ? "es" : ""}` + (n && get && get < want ? `: you get ${get}` : "");
    $("startBtn").disabled = !n;
    $("startBtn").textContent = n && get ? `Start practice (${get})` : "Start practice";

    const timed = val("timing") === "timed";
    const minutes = Math.round((get * info.pace) / 60);
    $("timeHelp").classList.toggle("hidden", !timed);
    $("timeHelp").textContent = `${get ? `${minutes} min for ${get} question${get === 1 ? "" : "s"}. ` : ""}Same pace as the real test: ${info.pace} s per question.`;
  }
  form.addEventListener("change", update);
  $("customCount").addEventListener("input", update);

  // ---------- start ----------
  let local = null;
  try { local = (JSON.parse(localStorage.getItem(`avsat-practice-v1:${info.user}`)) || {}).current; } catch (e) { /* no session */ }
  const hasLocal = !!(local && local.ids && local.ids.length);
  if (hasLocal) {
    const done = Object.values(local.st || {}).filter((v) => v.s || v.r).length;
    $("localTitle").textContent = local.title || "Practice";
    $("localDone").textContent = `${done} of ${local.ids.length} done`;
    $("localSession").classList.remove("hidden");
  }
  form.addEventListener("submit", (e) => {
    if (hasLocal && !confirm("Starting a new session replaces your unsaved one. Continue?")) { e.preventDefault(); return; }
    const keep = chosen();
    boxes.forEach((b) => { b.disabled = !keep.includes(b); });   // keeps the address short
    setTimeout(() => boxes.forEach((b) => { b.disabled = false; }), 0);
  });
  window.addEventListener("pageshow", () => { paint(); update(); });   // the browser may restore the boxes after "Back"
  paint();
  update();
})();
