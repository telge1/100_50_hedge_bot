/**
 * HLM preview UI — metadata and floating panel only (no order execution).
 */
(function () {
  "use strict";

  function $(id) {
    return document.getElementById(id);
  }

  function hlmAssignLog(step, detail) {
    if (!window.__HLM_ASSIGN_DEBUG) return;
    try {
      console.info("[hlm-assign] " + step, detail || "");
    } catch (e) {
      /* ignore */
    }
  }

  function reportHlmFailure(prefix, body, httpStatus) {
    const msg =
      (body && (body.message || body.error || body.reason)) ||
      (body && body.detail) ||
      (httpStatus ? "HTTP " + httpStatus : "unbekannt");
    if (window.__researchSetStatus) {
      window.__researchSetStatus(prefix + ": " + msg, "error");
    }
    hlmAssignLog("error", { httpStatus: httpStatus, body: body });
  }

  async function sendJson(url, method, payload) {
    const opts = {
      method: method,
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
    };
    if (payload !== undefined) opts.body = JSON.stringify(payload);
    const res = await fetch(url, opts);
    let body = {};
    try {
      body = await res.json();
    } catch (e) {
      body = {};
    }
    if (!res.ok) {
      return {
        success: false,
        http_status: res.status,
        message: body.detail || body.message || res.statusText || "HTTP " + res.status,
        raw: body,
      };
    }
    return body;
  }

  function activeSymbol() {
    const el = $("researchSymbol");
    return el && el.value ? String(el.value).toUpperCase() : "";
  }

  async function loadStatus(sym) {
    const symbol = (sym || activeSymbol() || "").toUpperCase();
    if (!symbol) return null;
    return sendJson("/api/research/hlm/status?symbol=" + encodeURIComponent(symbol), "GET");
  }

  function fmtPrice(v) {
    if (v == null || v === "") return "—";
    const n = Number(v);
    return Number.isFinite(n) ? String(n) : "—";
  }

  function renderPanel(data) {
    const panel = $("hlmManagerPanel");
    if (!panel || !data) return;
    const sym = data.symbol || activeSymbol() || "—";
    $("hlmPanelSymbol").textContent = sym;
    $("hlmPanelSetup").textContent = data.hedge_setup_id || "—";
    $("hlmPanelMode").textContent = data.mode || "DRAFT";
    const pos = data.position || {};
    $("hlmLongSize").textContent = pos.long_size != null ? pos.long_size : "—";
    $("hlmShortSize").textContent = pos.short_size != null ? pos.short_size : "—";
    $("hlmNetExp").textContent = pos.net_exposure != null ? pos.net_exposure : "—";
    const pnl = data.pnl || {};
    $("hlmLongPnl").textContent = pnl.long_pnl != null ? pnl.long_pnl : "—";
    $("hlmShortPnl").textContent = pnl.short_pnl != null ? pnl.short_pnl : "—";
    $("hlmHedgePnl").textContent = pnl.realized_hedge_pnl != null ? pnl.realized_hedge_pnl : "—";
    $("hlmFees").textContent = pnl.fees_funding != null ? pnl.fees_funding : "—";
    $("hlmTotalPnl").textContent = pnl.total_net_pnl != null ? pnl.total_net_pnl : "—";
    $("hlmBreakEven").textContent = pnl.break_even != null ? pnl.break_even : "—";
    const list = $("hlmLinesList");
    if (!list) return;
    list.innerHTML = "";
    (data.lines || []).forEach(function (row) {
      const li = document.createElement("li");
      li.className = "hlm-line-row";
      li.dataset.drawingId = row.drawing_id;
      li.dataset.overlayId = row.overlay_id || "";
      li.innerHTML =
        "<span class='hlm-line-action'>" +
        (row.action_label || row.hedge_action) +
        "</span>" +
        "<span class='hlm-line-price'>" +
        fmtPrice(row.price) +
        "</span>" +
        "<span class='hlm-line-dir'>" +
        (row.trigger_direction_label || row.trigger_direction || "") +
        "</span>" +
        "<span class='hlm-line-st'>" +
        (row.execution_status || "DRAFT") +
        "</span>";
      li.addEventListener("click", function () {
        selectDrawingRow(row.overlay_id || (row.drawing_id ? row.drawing_id + ":line" : ""));
      });
      list.appendChild(li);
    });
  }

  async function selectDrawingRow(overlayId) {
    if (!overlayId) return;
    const body = await sendJson("/api/research/drawings/event", "POST", {
      type: "hit",
      overlay_id: overlayId,
    });
    if (body && window.__researchApplyWorkspace) window.__researchApplyWorkspace(body);
    if (typeof window.__researchRefreshOverlays === "function") await window.__researchRefreshOverlays();
  }

  async function persistPanelState(patch) {
    return sendJson("/api/research/hlm/panel-state", "POST", patch || {});
  }

  function applyPanelGeometry(st) {
    const panel = $("hlmManagerPanel");
    if (!panel || !st) return;
    panel.style.left = (st.left != null ? st.left : 24) + "px";
    panel.style.top = (st.top != null ? st.top : 120) + "px";
    panel.style.width = (st.width != null ? st.width : 340) + "px";
    panel.hidden = !st.visible;
    panel.classList.toggle("hlm-minimized", !!st.minimized);
  }

  async function refresh(sym) {
    const data = await loadStatus(sym);
    if (!data || data.success === false) return;
    renderPanel(data);
    if (data.panel) applyPanelGeometry(data.panel);
  }

  async function handleAssign(blob) {
    let payload = {};
    try {
      payload = typeof blob === "string" ? JSON.parse(blob) : blob || {};
    } catch (e) {
      return;
    }
    hlmAssignLog("bridge", payload);
    const req = {
      drawing_id: payload.drawing_id,
      hedge_action: payload.hedge_action,
      trigger_direction: payload.trigger_direction || null,
    };
    hlmAssignLog("request", req);
    const body = await sendJson("/api/research/hlm/hedge/assign", "POST", req);
    hlmAssignLog("response", body);
    if (!body || body.success === false) {
      reportHlmFailure("Hedge-Zuweisung", body, body && body.http_status);
      return;
    }
    if (body && window.__researchApplyWorkspace) window.__researchApplyWorkspace(body);
    if (body && body.hlm) {
      renderPanel(body.hlm);
      hlmAssignLog("persistence", { lines: (body.hlm.lines || []).length });
    }
    if (typeof window.__researchRefreshOverlays === "function") {
      await window.__researchRefreshOverlays();
      hlmAssignLog("overlay-refresh", "ok");
    }
  }

  async function handleClear(blob) {
    let payload = {};
    try {
      payload = typeof blob === "string" ? JSON.parse(blob) : blob || {};
    } catch (e) {
      return;
    }
    const body = await sendJson("/api/research/hlm/hedge/clear", "POST", {
      drawing_id: payload.drawing_id,
    });
    if (!body || body.success === false) {
      reportHlmFailure("Hedge entfernen", body, body && body.http_status);
      return;
    }
    if (body && window.__researchApplyWorkspace) window.__researchApplyWorkspace(body);
    if (body && body.hlm) renderPanel(body.hlm);
    if (typeof window.__researchRefreshOverlays === "function") await window.__researchRefreshOverlays();
  }

  function bindDrag() {
    const panel = $("hlmManagerPanel");
    const head = $("hlmPanelDragHandle");
    if (!panel || !head) return;
    let drag = null;
    head.addEventListener("pointerdown", function (ev) {
      if (ev.button !== 0) return;
      drag = {
        pid: ev.pointerId,
        x0: ev.clientX,
        y0: ev.clientY,
        left: panel.offsetLeft,
        top: panel.offsetTop,
      };
      head.setPointerCapture(ev.pointerId);
      ev.preventDefault();
    });
    head.addEventListener("pointermove", function (ev) {
      if (!drag || ev.pointerId !== drag.pid) return;
      const left = Math.max(0, drag.left + (ev.clientX - drag.x0));
      const top = Math.max(0, drag.top + (ev.clientY - drag.y0));
      panel.style.left = left + "px";
      panel.style.top = top + "px";
    });
    head.addEventListener("pointerup", function (ev) {
      if (!drag || ev.pointerId !== drag.pid) return;
      drag = null;
      persistPanelState({
        visible: !panel.hidden,
        minimized: panel.classList.contains("hlm-minimized"),
        left: panel.offsetLeft,
        top: panel.offsetTop,
        width: panel.offsetWidth,
      });
    });
  }

  function bindChrome() {
    const panel = $("hlmManagerPanel");
    const btn = $("trpHlmManagerBtn");
    if (btn) {
      btn.addEventListener("click", async function () {
        if (!panel) return;
        const show = panel.hidden;
        panel.hidden = !show;
        await persistPanelState({ visible: show });
        if (show) await refresh();
      });
    }
    const minBtn = $("hlmPanelMinimize");
    if (minBtn && panel) {
      minBtn.addEventListener("click", async function () {
        panel.classList.toggle("hlm-minimized");
        await persistPanelState({
          visible: !panel.hidden,
          minimized: panel.classList.contains("hlm-minimized"),
          left: panel.offsetLeft,
          top: panel.offsetTop,
          width: panel.offsetWidth,
        });
      });
    }
    const closeBtn = $("hlmPanelClose");
    if (closeBtn && panel) {
      closeBtn.addEventListener("click", async function () {
        panel.hidden = true;
        await persistPanelState({ visible: false });
      });
    }
    const sym = $("researchSymbol");
    if (sym) sym.addEventListener("change", function () { refresh(); });
  }

  function init() {
    bindDrag();
    bindChrome();
    loadStatus().then(function (data) {
      if (!data) return;
      if (data.panel) applyPanelGeometry(data.panel);
      if (data.panel && data.panel.visible) renderPanel(data);
    });
  }

  window.HlmHedgeManager = {
    init: init,
    refresh: refresh,
    renderFromSnap: renderPanel,
    handleAssign: handleAssign,
    handleClear: handleClear,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();