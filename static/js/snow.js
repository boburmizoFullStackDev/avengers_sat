/* New Year snow: ❄ text flakes falling over the page (only while the New Year season is on).

Each flake: random size 12–24px, colour #C6D2F3 at 75% opacity, random start across the full width just above
the screen (top: -24px), one fall in 12–24s at a steady speed, starting at a random point of its fall so the
screen is never empty; it drifts -60..+60px sideways, turns 360° and falls to 112% of the screen height, then repeats.
*/
(function () {
  "use strict";
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const COUNT = window.innerWidth < 600 ? 16 : 30;
  const rand = (a, b) => a + Math.random() * (b - a);
  const layer = document.createElement("div");
  layer.className = "snow";
  layer.setAttribute("aria-hidden", "true");
  for (let i = 0; i < COUNT; i++) {
    const f = document.createElement("span");
    const duration = rand(12, 24);
    f.textContent = "❄";
    f.style.fontSize = `${rand(12, 24).toFixed(1)}px`;
    f.style.left = `${rand(0, 100).toFixed(2)}%`;
    f.style.setProperty("--dx", `${rand(-60, 60).toFixed(0)}px`);
    f.style.animationDuration = `${duration.toFixed(2)}s`;
    f.style.animationDelay = `-${rand(0, duration).toFixed(2)}s`;
    layer.appendChild(f);
  }
  document.body.appendChild(layer);
})();
