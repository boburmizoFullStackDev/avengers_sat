/* Dashboard "Score progress" chart: the estimated section score (200–800) after each submitted mock test.

One line per subject (Math blue, Reading & Writing amber; colours in app.css), a dashed "target pace" line at half the
target score, the latest value labelled at the end of each line, and a crosshair + tooltip on hover / arrow keys.
Data comes from json_script tags written by exams/views.home (attempts.services.score_progress); the table under the
chart has the same numbers.
*/
(function () {
  "use strict";
  const plot = document.getElementById("spPlot");
  if (!plot) return;
  const points = JSON.parse(document.getElementById("score-points").textContent) || [];
  const target = JSON.parse(document.getElementById("score-target").textContent);
  if (!points.length) return;

  const NS = "http://www.w3.org/2000/svg";
  const NAMES = { math: "Math", english: "Reading & Writing" };
  const Y0 = 200, Y1 = 800;
  const pace = target ? Math.min(Y1, Math.max(Y0, Math.round(target / 2))) : null;
  const subjects = [...new Set(points.map((p) => p.subject))];
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let drawn = false, active = -1, geo = null;

  const el = (name, attrs, parent) => {
    const n = document.createElementNS(NS, name);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  };

  const tip = document.createElement("div");
  tip.className = "sp-tip";
  tip.hidden = true;
  plot.appendChild(tip);
  plot.tabIndex = 0;

  function draw() {
    const w = plot.clientWidth;
    if (!w) return;
    const h = w < 520 ? 190 : 230;
    const m = { l: 38, r: 18, t: 14, b: 30 };
    const iw = w - m.l - m.r, ih = h - m.t - m.b;
    const pad = Math.min(28, iw / 8);
    const x = (i) => m.l + (points.length === 1 ? iw / 2 : pad + (i * (iw - 2 * pad)) / (points.length - 1));
    const y = (v) => m.t + ih - ((v - Y0) / (Y1 - Y0)) * ih;
    geo = { x, y, m, ih, h };

    const old = plot.querySelector("svg");
    if (old) old.remove();
    const svg = el("svg", { viewBox: `0 0 ${w} ${h}`, width: w, height: h, "aria-hidden": "true" });
    plot.insertBefore(svg, tip);

    // Recessive grid and y labels.
    const grid = el("g", { class: "sp-grid" }, svg);
    [200, 400, 600, 800].forEach((v) => {
      el("line", { x1: m.l, x2: w - m.r, y1: y(v), y2: y(v) }, grid);
      el("text", { x: m.l - 8, y: y(v) + 4, "text-anchor": "end" }, grid).textContent = v;
    });

    // X labels: every point when they fit, otherwise thinned (first and last always shown).
    const every = Math.max(1, Math.ceil(points.length / Math.max(1, Math.floor(iw / 64))));
    const xl = el("g", { class: "sp-xlab" }, svg);
    points.forEach((p, i) => {
      if (i % every && i !== points.length - 1) return;
      el("text", { x: x(i), y: h - 8, "text-anchor": "middle" }, xl).textContent = p.label;
    });

    // Target pace: half the target score per section.
    if (pace) {
      const g = el("g", { class: "sp-pace" }, svg);
      el("line", { x1: m.l, x2: w - m.r, y1: y(pace), y2: y(pace) }, g);
      el("text", { x: w - m.r, y: y(pace) - 6, "text-anchor": "end" }, g).textContent = `Target pace ${pace}`;
    }

    // Crosshair (under the lines).
    const cross = el("line", { class: "sp-cross", x1: 0, x2: 0, y1: m.t, y2: m.t + ih, visibility: "hidden" }, svg);

    const defs = el("defs", {}, svg);
    subjects.forEach((sub) => {
      const idx = points.map((p, i) => (p.subject === sub ? i : -1)).filter((i) => i >= 0);
      const g = el("g", { class: `sp-series s-${sub}` }, svg);
      const d = idx.map((i, k) => `${k ? "L" : "M"}${x(i).toFixed(1)},${y(points[i].score).toFixed(1)}`).join("");
      if (subjects.length === 1 && idx.length > 1) {
        const gid = `spFill-${sub}`;
        const lg = el("linearGradient", { id: gid, x1: 0, x2: 0, y1: 0, y2: 1 }, defs);
        el("stop", { offset: "0%", class: "stop-a" }, lg);
        el("stop", { offset: "100%", class: "stop-b" }, lg);
        const last = idx[idx.length - 1], first = idx[0];
        el("path", { class: "sp-area", d: `${d}L${x(last)},${m.t + ih}L${x(first)},${m.t + ih}Z`, fill: `url(#${gid})` }, g);
      }
      if (idx.length > 1) {
        const line = el("path", { class: "sp-line", d }, g);
        if (!drawn && !reduce) {
          const len = line.getTotalLength();
          line.style.strokeDasharray = `${len} ${len}`;
          line.style.strokeDashoffset = len;
          line.getBoundingClientRect();
          line.style.transition = "stroke-dashoffset 1s cubic-bezier(.2,.7,.2,1)";
          line.style.strokeDashoffset = 0;
        }
      }
      idx.forEach((i) => el("circle", { class: "sp-dot", cx: x(i), cy: y(points[i].score), r: 4.5, "data-i": i }, g));
      // Direct label on the latest point of each line.
      const li = idx[idx.length - 1];
      const above = y(points[li].score) - 12 > m.t + 4;
      el("text", { class: "sp-end", x: x(li), y: above ? y(points[li].score) - 12 : y(points[li].score) + 22, "text-anchor": "middle" }, g)
        .textContent = points[li].score;
    });

    geo.cross = cross;
    geo.svg = svg;
    drawn = true;
    if (active >= 0) show(active);
  }

  function show(i) {
    if (!geo || i < 0) return;
    active = i;
    const p = points[i];
    const px = geo.x(i);
    geo.cross.setAttribute("x1", px);
    geo.cross.setAttribute("x2", px);
    geo.cross.setAttribute("visibility", "visible");
    geo.svg.querySelectorAll(".sp-dot").forEach((c) => c.classList.toggle("on", +c.dataset.i === i));
    tip.replaceChildren();
    const head = document.createElement("div");
    head.className = "sp-tip-date";
    head.textContent = p.label;
    const val = document.createElement("div");
    val.className = `sp-tip-val k-${p.subject}`;
    const strong = document.createElement("b");
    strong.textContent = p.score;
    val.append(strong, document.createTextNode(` ${NAMES[p.subject] || p.subject}`));
    const meta = document.createElement("div");
    meta.className = "sp-tip-meta";
    meta.textContent = `${p.title} · ${p.correct}/${p.total} correct`;
    tip.append(head, val, meta);
    tip.hidden = false;
    const tw = tip.offsetWidth, pw = plot.clientWidth;
    let left = px + 14;
    if (left + tw > pw - 4) left = px - tw - 14;
    tip.style.left = `${Math.max(4, left)}px`;
    tip.style.top = `${Math.max(0, Math.min(geo.y(p.score) - 30, geo.h - tip.offsetHeight - 4))}px`;
  }

  function hide() {
    active = -1;
    tip.hidden = true;
    if (geo) {
      geo.cross.setAttribute("visibility", "hidden");
      geo.svg.querySelectorAll(".sp-dot.on").forEach((c) => c.classList.remove("on"));
    }
  }

  function nearest(clientX) {
    const r = plot.getBoundingClientRect();
    const px = clientX - r.left;
    let best = 0;
    points.forEach((_, i) => { if (Math.abs(geo.x(i) - px) < Math.abs(geo.x(best) - px)) best = i; });
    return best;
  }

  plot.addEventListener("pointermove", (e) => { if (geo) show(nearest(e.clientX)); });
  plot.addEventListener("pointerleave", hide);
  plot.addEventListener("focus", () => show(active >= 0 ? active : points.length - 1));
  plot.addEventListener("blur", hide);
  plot.addEventListener("keydown", (e) => {
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
      e.preventDefault();
      const i = active < 0 ? points.length - 1 : active + (e.key === "ArrowRight" ? 1 : -1);
      show(Math.max(0, Math.min(points.length - 1, i)));
    } else if (e.key === "Escape") hide();
  });

  draw();
  if ("ResizeObserver" in window) {
    let last = plot.clientWidth;
    new ResizeObserver(() => { if (plot.clientWidth !== last) { last = plot.clientWidth; draw(); } }).observe(plot);
  }
})();
