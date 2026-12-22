/* Shared helpers for every page: CSRF-aware JSON fetch, KaTeX rendering, support form. */
(function () {
  "use strict";

  function getCookie(name) {
    const m = document.cookie.match(new RegExp("(^|; )" + name + "=([^;]*)"));
    return m ? decodeURIComponent(m[2]) : "";
  }

  // POST/PUT JSON with the CSRF token. Returns the parsed body; throws {status, data} on HTTP errors.
  async function api(url, { method = "POST", body, keepalive = false } = {}) {
    const res = await fetch(url, {
      method,
      keepalive,
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": getCookie("csrftoken") },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    let data = {};
    try { data = await res.json(); } catch (e) { /* empty body */ }
    if (!res.ok) throw { status: res.status, data };
    return data;
  }

  function renderMath(el) {
    if (!window.renderMathInElement) return;
    window.renderMathInElement(el || document.body, {
      delimiters: [
        { left: "$$", right: "$$", display: true },
        { left: "\\(", right: "\\)", display: false },
        { left: "$", right: "$", display: false },
      ],
      throwOnError: false,
    });
  }

  function escapeHtml(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  window.SAT = { api, getCookie, renderMath, escapeHtml };

  window.addEventListener("load", () => renderMath(document.body));

  // Support form: sent with fetch so the student stays on the page; falls back to a normal POST.
  document.addEventListener("DOMContentLoaded", () => {
    const form = document.getElementById("supportForm");
    if (!form) return;
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const status = document.getElementById("supportStatus");
      const data = Object.fromEntries(new FormData(form).entries());
      status.className = "small mt-2 text-muted";
      status.textContent = "Sending…";
      try {
        await api(form.action, { body: data });
        status.className = "small mt-2 text-success";
        status.textContent = "Thank you! Your message was sent.";
        form.querySelector("[name=message]").value = "";
      } catch (err) {
        status.className = "small mt-2 text-danger";
        status.textContent = (err.data && err.data.error) || "Could not send. Please try again.";
      }
    });
  });
})();
