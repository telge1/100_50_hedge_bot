/** Manual Long Box V1 — read-only marker list (isolated research; no drawing writes). */
(function () {
  "use strict";

  async function fetchBundle(symbol) {
    const sym = String(symbol || "DOGEUSDT").toUpperCase();
    const res = await fetch(
      "/api/research/manual-long-box-v1/bundle?symbol=" + encodeURIComponent(sym),
      { credentials: "same-origin" }
    );
    if (!res.ok) return null;
    const body = await res.json();
    if (!body || !body.available || !body.bundle) return body;
    return body;
  }

  function renderList(el, bundle) {
    if (!el) return;
    if (!bundle || !bundle.bundle) {
      el.textContent = (bundle && bundle.message) || "Kein Manual-Long-Box-V1 Overlay.";
      return;
    }
    const b = bundle.bundle;
    const lines = [
      "drawing_id: " + b.drawing_id,
      "E=" + b.entry_price + " SL=" + b.stop_price + " TP=" + b.target_price,
      "status: " + (b.trade_status || "—"),
      ""
    ];
    (b.markers || []).forEach(function (m) {
      lines.push(m.label + " · " + m.time_utc + " · " + (m.price != null ? m.price : "—"));
    });
    el.textContent = lines.join("\n");
  }

  function bind() {
    const cb = document.getElementById("manualLongBoxV1Overlay");
    const list = document.getElementById("manualLongBoxV1MarkerList");
    const symEl = document.getElementById("researchSymbol");
    if (!cb || !list) return;

    async function refresh() {
      if (!cb.checked) {
        list.textContent = "";
        return;
      }
      const sym = symEl && symEl.value ? symEl.value : "DOGEUSDT";
      if (String(sym).toUpperCase() !== "DOGEUSDT") {
        list.textContent = "Nur DOGEUSDT (V1 Einzelbox).";
        return;
      }
      try {
        const data = await fetchBundle(sym);
        renderList(list, data);
      } catch (e) {
        list.textContent = "Overlay laden fehlgeschlagen.";
      }
    }

    cb.addEventListener("change", refresh);
    if (symEl) symEl.addEventListener("change", refresh);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bind);
  } else {
    bind();
  }
})();
