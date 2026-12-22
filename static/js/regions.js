/* Country -> region dropdowns. The server validates too, so the form works without JavaScript. */
(function () {
  "use strict";
  const country = document.getElementById("id_country");
  const region = document.getElementById("id_region");
  const wrap = document.getElementById("regionWrap");
  if (!country || !region) return;

  country.addEventListener("change", async () => {
    region.innerHTML = '<option value="">Loading…</option>';
    region.disabled = true;
    try {
      const res = await fetch(`/accounts/regions/${encodeURIComponent(country.value)}/`);
      const data = await res.json();
      const list = data.regions || [];
      region.innerHTML = '<option value="">Choose a region</option>' +
        list.map((r) => `<option value="${SAT.escapeHtml(r.code)}">${SAT.escapeHtml(r.name)}</option>`).join("");
      wrap.classList.toggle("d-none", list.length === 0);
    } catch (e) {
      region.innerHTML = '<option value="">Choose a region</option>';
    } finally {
      region.disabled = false;
    }
  });
})();
