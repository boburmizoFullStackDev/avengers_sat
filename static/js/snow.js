/* New Year snow: ❄ text flakes, with the New Year stickers falling among them (only while the season is on).

Each flake: random size 12–24px, colour #C6D2F3 at 75% opacity, random start across the full width just above
the screen (top: -24px), one fall in 12–24s at a steady speed, starting at a random point of its fall so the
screen is never empty; it drifts -60..+60px sideways, turns 360° and falls to 112% of the screen height, then repeats.
Stickers (from <template id="zcStickers">, partials/stickers.html) fall the same way at the same 12–24px height.
*/
(function () {
  "use strict";
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const phone = window.innerWidth < 600;
  const COUNT = phone ? 16 : 30;
  const STICKER_COPIES = phone ? 1 : 2;
  const rand = (a, b) => a + Math.random() * (b - a);
  const layer = document.createElement("div");
  layer.className = "snow";
  layer.setAttribute("aria-hidden", "true");

  function fall(el) {
    const duration = rand(12, 24);
    el.style.left = `${rand(0, 100).toFixed(2)}%`;
    el.style.setProperty("--dx", `${rand(-60, 60).toFixed(0)}px`);
    el.style.animationDuration = `${duration.toFixed(2)}s`;
    el.style.animationDelay = `-${rand(0, duration).toFixed(2)}s`;
    layer.appendChild(el);
  }

  for (let i = 0; i < COUNT; i++) {
    const f = document.createElement("span");
    f.textContent = "❄";
    f.style.fontSize = `${rand(12, 24).toFixed(1)}px`;
    fall(f);
  }

  const tpl = document.getElementById("zcStickers");
  if (tpl) {
    const stickers = Array.from(tpl.content.children);
    for (let c = 0; c < STICKER_COPIES; c++) {
      stickers.forEach((src) => {
        const s = src.cloneNode(true);
        const size = rand(12, 24);
        s.className = "sticker-flake";
        s.style.height = `${size.toFixed(1)}px`;
        s.style.width = `${(size * (parseFloat(src.dataset.r) || 1)).toFixed(1)}px`;
        fall(s);
      });
    }
  }
  document.body.appendChild(layer);
})();
