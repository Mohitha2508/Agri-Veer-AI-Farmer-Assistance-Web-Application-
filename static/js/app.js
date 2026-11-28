/* Agri Veer shared frontend helpers */
(function () {
  "use strict";

  function getCookie(name) {
    const m = document.cookie.match(new RegExp("(^|;\\s*)" + name + "=([^;]*)"));
    return m ? decodeURIComponent(m[2]) : null;
  }

  /** Escape text for safe insertion into HTML. */
  function esc(v) {
    return String(v === null || v === undefined ? "" : v)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  class ApiError extends Error {
    constructor(message, code, details, status) { super(message); this.code = code; this.details = details; this.status = status; }
  }

  /** Call an Agri Veer API endpoint and unwrap the {success, data} envelope. */
  async function api(url, opts = {}) {
    const init = { method: opts.method || "GET", headers: { "Accept": "application/json" }, credentials: "same-origin" };
    if (init.method !== "GET") init.headers["X-CSRFToken"] = getCookie("csrftoken");
    if (opts.form) { init.body = opts.form; }
    else if (opts.body !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(opts.body); }
    let res;
    try { res = await fetch(url, init); }
    catch (e) { throw new ApiError("Network error - please check your connection.", "network", null, 0); }
    let payload = null;
    try { payload = await res.json(); } catch (e) { /* non-JSON */ }
    if (!res.ok || !payload || payload.success === false) {
      const err = (payload && payload.error) || {};
      let msg = err.message || ("Request failed (" + res.status + ")");
      if (err.details && typeof err.details === "object") {
        const parts = [];
        for (const [k, v] of Object.entries(err.details)) parts.push((k === "non_field_errors" ? "" : k + ": ") + [].concat(v).join(" "));
        if (parts.length) msg = parts.join(" · ");
      }
      throw new ApiError(msg, err.code || "error", err.details, res.status);
    }
    return payload;
  }

  function toast(message, type = "success") {
    let c = document.getElementById("toastContainer");
    if (!c) return alert(message);
    const el = document.createElement("div");
    const icon = type === "success" ? "check-circle" : type === "danger" ? "exclamation-octagon" : "info-circle";
    el.className = "toast align-items-center border-0 text-bg-" + (type === "success" ? "success" : type);
    el.setAttribute("role", "alert");
    el.innerHTML = '<div class="d-flex"><div class="toast-body"><i class="bi bi-' + icon + ' me-2"></i>' + esc(message) +
      '</div><button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button></div>';
    c.appendChild(el);
    const t = new bootstrap.Toast(el, { delay: 5000 });
    t.show();
    el.addEventListener("hidden.bs.toast", () => el.remove());
  }

  function setLoading(btn, loading, text) {
    if (!btn) return;
    if (loading) {
      btn.dataset.label = btn.innerHTML;
      btn.disabled = true;
      btn.innerHTML = '<span class="spinner-border spinner-inline me-2"></span>' + esc(text || "Working...");
    } else {
      btn.disabled = false;
      if (btn.dataset.label) btn.innerHTML = btn.dataset.label;
    }
  }

  function formJSON(form) {
    const out = {};
    new FormData(form).forEach((v, k) => {
      const el = form.elements[k];
      if (el && el.type === "checkbox") { out[k] = el.checked; return; }
      if (el && el.type === "number") { out[k] = v === "" ? null : Number(v); return; }
      out[k] = v;
    });
    form.querySelectorAll('input[type="checkbox"]').forEach(cb => { out[cb.name] = cb.checked; });
    return out;
  }

  function errorBox(el, message) {
    el.innerHTML = '<div class="notice-missing"><i class="bi bi-exclamation-triangle me-2"></i>' + esc(message) + "</div>";
  }

  const fmt = {
    pct: (x, d = 0) => (x * 100).toFixed(d) + "%",
    num: (x, d = 0) => Number(x).toLocaleString("en-IN", { maximumFractionDigits: d, minimumFractionDigits: d }),
    title: s => String(s || "").replace(/_/g, " ").replace(/\b\w/g, c => c.toUpperCase()),
    date: s => new Date(s).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }),
  };

  // Mobile sidebar toggle
  document.addEventListener("DOMContentLoaded", () => {
    const sb = document.getElementById("avSidebar"), bd = document.getElementById("sidebarBackdrop");
    document.querySelectorAll("[data-toggle-sidebar]").forEach(b => b.addEventListener("click", () => {
      sb && sb.classList.toggle("open"); bd && bd.classList.toggle("show");
    }));
    bd && bd.addEventListener("click", () => { sb.classList.remove("open"); bd.classList.remove("show"); });
    if (window.Chart) {
      Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
      Chart.defaults.color = "#5d6b61";
    }
  });

  window.AV = { api, esc, toast, setLoading, formJSON, errorBox, fmt, ApiError };
})();
