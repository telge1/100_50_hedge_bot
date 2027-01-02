/**
 * HLM preview UI — metadata and floating panel only (no order execution).
 */
(function () {
  "use strict";

  var HLM_LINE_COLORS = {
    hedge_open_50: "#e53935",
    hedge_close_25: "#ff9800",
    hedge_close_rest: "#43a047",
    re_hedge_50: "#9c27b0",
    initial_long_tp: "#1565c0",
    combined_tp: "#9c27b0",
    emergency_exit: "#8b0000",
  };

  var HLM_SHORT_LABELS = {
    hedge_open_50: "Hedge Open 50%",
    hedge_close_25: "Close 25%",
    hedge_close_rest: "Close Rest",
    re_hedge_50: "Re-Hedge",
    initial_long_tp: "Initial Take Profit",
    combined_tp: "Combined TP",
    emergency_exit: "Emergency Exit",
  };

  var DIR_TOOLTIP = {
    down: "Trigger: Preis kreuzt von oben nach unten",
    up: "Trigger: Preis kreuzt von unten nach oben",
  };

  function $(id) {
    return document.getElementById(id);
  }

  var _hlmPreviewInflight = null;
  var _hlmPreviewInflightSym = "";
  var _hlmPreviewDebounceTimer = null;
  var _hlmPreviewRevision = {};
  var _hlmPreviewIdentity = {};
  var _hlmPreviewDiscardedId = {};

  function previewDocFromResponse(body) {
    if (!body) return null;
    return body.preview || null;
  }

  function previewRevisionFromResponse(body) {
    if (!body) return null;
    if (body.preview_revision != null) return body.preview_revision;
    const prev = previewDocFromResponse(body);
    return prev && prev.revision != null ? prev.revision : null;
  }

  function v2ChartDashboardIntegrationEnabled() {
    const f = window.__HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION;
    return f === true || f === 1 || f === "1";
  }

  function hlmPreviewRevisionTraceActive() {
    try {
      const tr = window.HlmExecutionTrace;
      return !!(tr && tr.isActive && tr.isActive());
    } catch (_e) {
      return false;
    }
  }

  function hlmPreviewRevisionWatermark(symU) {
    const s = String(symU || "").toUpperCase();
    return _hlmPreviewRevision[s];
  }

  function hlmPreviewRevisionReadGlobals(symU) {
    if (!hlmPreviewRevisionTraceActive()) return null;
    const s = String(symU || focusSymbol() || "").toUpperCase();
    const prevDoc = window.__HLM_LIVE_LAST_PREVIEW || null;
    return {
      symbol: s || null,
      previous_global_revision: window.__HLM_LIVE_PREVIEW_REVISION,
      previous_watermark: hlmPreviewRevisionWatermark(s),
      preview_id: prevDoc && prevDoc.preview_id ? prevDoc.preview_id : null,
      live_setup_id: prevDoc && prevDoc.live_setup_id ? prevDoc.live_setup_id : null,
      trace_id:
        window.HlmExecutionTrace && window.HlmExecutionTrace.ensureTraceId
          ? window.HlmExecutionTrace.ensureTraceId()
          : null,
      mono_ms: typeof performance !== "undefined" && performance.now ? performance.now() : null,
    };
  }

  function hlmEmitPreviewRevisionWrite(meta) {
    if (!hlmPreviewRevisionTraceActive()) return;
    hlmTrace("hlm_preview_revision_write", meta || {});
  }

  function hlmPreviewRevisionWriteDiag(symU, fields) {
    const snap = hlmPreviewRevisionReadGlobals(symU);
    if (!snap) return;
    hlmEmitPreviewRevisionWrite(
      Object.assign(snap, fields || {}, {
        resulting_global_revision: window.__HLM_LIVE_PREVIEW_REVISION,
        resulting_watermark: hlmPreviewRevisionWatermark(snap.symbol),
      })
    );
  }

  function livePreviewResponseStale(symU, body) {
    const prev = previewDocFromResponse(body);
    const rev = previewRevisionFromResponse(body);
    const pid = prev && prev.preview_id;
    const discarded = _hlmPreviewDiscardedId[symU];
    if (pid && discarded && pid === discarded) return true;
    const v2Wm = window.__HLM_V2_CLIENT_REVISION_WATERMARK;
    if (v2ChartDashboardIntegrationEnabled() && v2Wm != null && rev != null && Number(rev) < Number(v2Wm)) {
      return true;
    }
    const knownPid = _hlmPreviewIdentity[symU];
    const knownRev = _hlmPreviewRevision[symU];
    const activePid = (window.__HLM_LIVE_LAST_PREVIEW || {}).preview_id;
    if (knownPid == null && knownRev == null) return false;
    if (pid && knownPid && pid !== knownPid) {
      if (activePid && pid !== activePid) return true;
      if (!activePid && discarded && pid === discarded) return true;
    }
    if (knownRev != null && rev != null && rev < knownRev) {
      if (!pid || !knownPid || pid === knownPid) return true;
    }
    return false;
  }

  function noteAcceptedLivePreviewRevision(symU, body) {
    const snap = hlmPreviewRevisionReadGlobals(symU);
    const prev = previewDocFromResponse(body);
    const rev = previewRevisionFromResponse(body);
    if (prev && prev.preview_id) _hlmPreviewIdentity[symU] = prev.preview_id;
    if (rev != null) _hlmPreviewRevision[symU] = rev;
    if (snap && rev != null && snap.previous_watermark !== rev) {
      hlmEmitPreviewRevisionWrite(
        Object.assign(snap, {
          source_file: "hlm_hedge_manager_v1.js",
          source_function: "noteAcceptedLivePreviewRevision",
          incoming_revision: rev,
          preview_id: (prev && prev.preview_id) || snap.preview_id,
          live_setup_id: (prev && prev.live_setup_id) || snap.live_setup_id,
          acceptance_result: "watermark_updated",
          resulting_global_revision: window.__HLM_LIVE_PREVIEW_REVISION,
          resulting_watermark: hlmPreviewRevisionWatermark(symU),
        })
      );
    }
    if (prev && prev.preview_id && _hlmPreviewDiscardedId[symU] === prev.preview_id) {
      delete _hlmPreviewDiscardedId[symU];
    }
  }

  function applyAcceptedLivePreviewRevision(symU, body, opts) {
    opts = opts || {};
    const symKey = String(
      symU || (previewDocFromResponse(body) || {}).symbol || focusSymbol() || ""
    ).toUpperCase();
    if (!symKey || !body) return false;
    const prev = previewDocFromResponse(body);
    if (prev && prev.preview_id && _hlmPreviewDiscardedId[symKey] === prev.preview_id) {
      if (!opts.silent) {
        hlmTrace("hlm_preview_revision_accept_skipped", {
          symbol: symKey,
          reason: "discarded_preview_id",
          preview_id: prev.preview_id,
          source: opts.source || "unknown",
        });
      }
      return false;
    }
    if (livePreviewResponseStale(symKey, body)) {
      if (!opts.silent) {
        hlmTrace("hlm_preview_revision_accept_skipped", {
          symbol: symKey,
          reason: "stale_response",
          revision: previewRevisionFromResponse(body),
          watermark: _hlmPreviewRevision[symKey],
          source: opts.source || "unknown",
        });
      }
      const snapRej = hlmPreviewRevisionReadGlobals(symKey);
      if (snapRej) {
        hlmEmitPreviewRevisionWrite(
          Object.assign(snapRej, {
            source_file: "hlm_hedge_manager_v1.js",
            source_function: "applyAcceptedLivePreviewRevision",
            incoming_revision: previewRevisionFromResponse(body),
            preview_id: prev && prev.preview_id,
            live_setup_id: prev && prev.live_setup_id,
            acceptance_result: "rejected_stale_response",
            acceptance_reason: "stale_response",
            resulting_global_revision: window.__HLM_LIVE_PREVIEW_REVISION,
            resulting_watermark: hlmPreviewRevisionWatermark(symKey),
          })
        );
      }
      return false;
    }
    const snapAcc = hlmPreviewRevisionReadGlobals(symKey);
    noteAcceptedLivePreviewRevision(symKey, body);
    const rev = previewRevisionFromResponse(body);
    if (rev != null) {
      window.__HLM_LIVE_PREVIEW_REVISION = rev;
    }
    if (snapAcc && rev != null) {
      hlmEmitPreviewRevisionWrite(
        Object.assign(snapAcc, {
          source_file: "hlm_hedge_manager_v1.js",
          source_function: "applyAcceptedLivePreviewRevision",
          incoming_revision: rev,
          preview_id: (prev && prev.preview_id) || snapAcc.preview_id,
          live_setup_id: (prev && prev.live_setup_id) || snapAcc.live_setup_id,
          acceptance_result: "accepted",
          acceptance_reason: opts.source || "unknown",
          resulting_global_revision: window.__HLM_LIVE_PREVIEW_REVISION,
          resulting_watermark: hlmPreviewRevisionWatermark(symKey),
        })
      );
    }
    if (prev) {
      window.__HLM_LIVE_PREVIEW_ACTIVE = true;
      window.__HLM_LIVE_LAST_PREVIEW = prev;
    }
    if (!opts.silent) {
      hlmTrace("hlm_preview_revision_accepted", {
        symbol: symKey,
        revision: rev,
        preview_id: prev && prev.preview_id,
        setup_reset_epoch: window.__HLM_SETUP_RESET_EPOCH || null,
        source: opts.source || "unknown",
      });
    }
    return true;
  }

  function invalidateLivePreviewClientState(sym, opts) {
    opts = opts || {};
    const symU = String(sym || focusSymbol()).toUpperCase();
    const snapInv = hlmPreviewRevisionReadGlobals(symU);
    delete _hlmPreviewRevision[symU];
    delete _hlmPreviewIdentity[symU];
    if (opts.discarded_preview_id) {
      _hlmPreviewDiscardedId[symU] = opts.discarded_preview_id;
    } else if (opts.clear_discarded_preview_id) {
      delete _hlmPreviewDiscardedId[symU];
    }
    clearTimeout(_hlmPreviewDebounceTimer);
    _hlmPreviewDebounceTimer = null;
    clearTimeout(_hlmCanonicalSyncTimer);
    _hlmCanonicalSyncTimer = null;
    _hlmCanonicalSyncEpoch += 1;
    _hlmPreviewInflight = null;
    _hlmPreviewInflightSym = "";
    _hlmCanonicalSyncQtyBlocked = false;
    window.__HLM_LIVE_PREVIEW_ACTIVE = false;
    window.__HLM_LIVE_PREVIEW_REVISION = null;
    window.__HLM_LIVE_LAST_PREVIEW = null;
    window.__HLM_LIVE_LAST_VALIDATION = {
      valid: false,
      ready_for_start: false,
      structural_valid: false,
    };
    if (snapInv) {
      hlmEmitPreviewRevisionWrite(
        Object.assign(snapInv, {
          source_file: "hlm_hedge_manager_v1.js",
          source_function: "invalidateLivePreviewClientState",
          incoming_revision: null,
          acceptance_result: "invalidated",
          acceptance_reason: opts.discarded_preview_id ? "discarded_preview_id" : "invalidate",
          resulting_global_revision: window.__HLM_LIVE_PREVIEW_REVISION,
          resulting_watermark: hlmPreviewRevisionWatermark(symU),
        })
      );
    }
  }

  function clearTradingBoxAfterReset(sym) {
    const symU = String(sym || focusSymbol()).toUpperCase();
    ["hlmHedgeOpenPx", "hlmHedgeTpPx", "hlmReHedgePx", "hlmCloseRestPx"].forEach(function (id) {
      const el = $(id);
      if (!el) return;
      el.textContent = "—";
      el.removeAttribute("title");
    });
    ["hlmHedgeOpenSt", "hlmHedgeTpSt", "hlmReHedgeSt", "hlmCloseRestSt"].forEach(function (id) {
      const el = $(id);
      if (el) el.textContent = "nicht zugewiesen";
    });
    ["hlmHedgeOpenQty", "hlmHedgeTpQty", "hlmReHedgeQty", "hlmCloseRestQty"].forEach(function (id) {
      const el = $(id);
      if (el) el.textContent = "—";
    });
    const crCard = $("hlmCloseRestCard");
    if (crCard) crCard.hidden = false;
    const crPrev = $("hlmCloseRestTriggerPreview");
    const crSigned = $("hlmCloseRestSignedPctPreview");
    const crErr = $("hlmCloseRestOffsetError");
    if (crPrev) crPrev.textContent = "—";
    if (crSigned) crSigned.textContent = "—";
    if (crErr) {
      crErr.hidden = true;
      crErr.textContent = "";
    }
    const ts = $("hlmTradingStatus");
    if (ts) ts.textContent = "Entwurf";
    const ops = $("hlmOpsBlockers");
    if (ops) ops.textContent = "Setup unvollständig";
    const plan = $("hlmLiveOrderPlan");
    if (plan) plan.innerHTML = "";
    const lines = $("hlmLinesList");
    if (lines) lines.innerHTML = "";
    window.__HLM_LAST_CLOSE_REST_OFFSET = null;
    setLiveSyncStatus("error", "Kein Preview");
    if (typeof window.__researchBumpHlmOverlayFetch === "function") {
      window.__researchBumpHlmOverlayFetch(symU);
    }
  }

  function hlmAssignLog(step, detail) {
    if (!window.__HLM_ASSIGN_DEBUG) return;
    try {
      console.info("[hlm-assign] " + step, detail || "");
    } catch (e) {
      /* ignore */
    }
  }

  function hlmAssignPerf(step, detail) {
    try {
      console.info("[hlm-assign-perf] " + step, detail || "");
    } catch (e) {
      /* ignore */
    }
    hlmAssignLog(step, detail);
  }

  function hlmTraceDedup(key, eventType, payload, fingerprint) {
    try {
      const tr = window.HlmExecutionTrace;
      if (!tr || !tr.isActive || !tr.isActive()) return;
      if (tr.emitDedup) tr.emitDedup(key, "hlm_ui", eventType, payload || {}, fingerprint);
      else if (tr.emit) tr.emit("hlm_ui", eventType, payload || {});
    } catch (_e) {
      /* passive */
    }
  }

  function hlmTrace(eventType, payload) {
    try {
      const tr = window.HlmExecutionTrace;
      if (!tr || !tr.isActive || !tr.isActive()) return;
      tr.emit("hlm_ui", eventType, payload || {});
    } catch (_e) {
      /* passive */
    }
  }

  function pushStartDiag(phase, extra) {
  const row = Object.assign({ phase: phase, client_ms: Date.now() }, extra || {});
  try {
    const buf = window.__HLM_START_DIAG;
    if (Array.isArray(buf)) buf.push(row);
    else window.__HLM_START_DIAG = [row];
  } catch (_e) {}
    hlmTrace("hlm_live_start_trace", row);
  }

  function emitStartButtonState(validation, source) {
    const val = validation || {};
    const btn = $("hlmLiveStartBtn");
    const allowed = hlmLiveStartButtonEnabled(val);
    const row = {
      source: source || "render",
      rendered: !!btn,
      disabled: btn ? !!btn.disabled : null,
      enabled_effective: allowed,
      ready_for_start: val.ready_for_start === true,
      real_start_allowed: realStartAllowed(),
      preview_revision: window.__HLM_LIVE_PREVIEW_REVISION,
      live_setup_id: (window.__HLM_LIVE_LAST_PREVIEW || {}).live_setup_id || null,
      blockers: {
        drag_pending: !!(_hlmDragLive && _hlmDragLive.pending),
        real_session: !!window.__HLM_REAL_SESSION_ACTIVE,
        pending_entry: !!window.__HLM_PENDING_ENTRY_SESSION,
        cancel_inflight: !!(window.__HLM_ENTRY_CANCEL_INFLIGHT || _realCancelInFlight),
        trade_direction_short: getTradeDirection(focusSymbol()) === "SHORT",
      },
    };
    if (btn) row.disabled = !!btn.disabled;
    hlmTraceDedup("hlm_start_btn", "hlm_live_start_button_state", row, String(allowed) + "|" + String(val.ready_for_start));
  }

  function recordDashboardAssetIdentity() {
    const scripts = [];
    try {
      document.querySelectorAll("script[src]").forEach(function (s) {
        if (s.src && (s.src.indexOf("research_charts.js") !== -1 || s.src.indexOf("hlm_hedge_manager") !== -1)) {
          scripts.push(s.src.split("?")[0]);
        }
      });
    } catch (_e) {}
    let chartAsset = null;
    try {
      const fr = document.querySelector(".trp-pane iframe");
      const loc = fr && fr.src ? fr.src.split("?")[0] : null;
      chartAsset = loc;
    } catch (_e) {}
    hlmTrace("hlm_dashboard_asset_identity", {
      research_charts_js: scripts.find(function (u) {
        return u.indexOf("research_charts.js") !== -1;
      }),
      hlm_hedge_manager_v1_js: scripts.find(function (u) {
        return u.indexOf("hlm_hedge_manager") !== -1;
      }),
      chart_iframe: chartAsset,
      symbol: focusSymbol(),
      browser_session_id: window.HlmExecutionTrace && window.HlmExecutionTrace.ensureTraceId
        ? window.HlmExecutionTrace.ensureTraceId()
        : null,
      operator_ui_mode: window.__HLM_OPERATOR_UI_MODE || null,
    });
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

  function dashUrl(path) {
    if (typeof path !== "string") return path;
    const p = typeof window.DASH_URL_PREFIX === "string" ? window.DASH_URL_PREFIX : "";
    return path.charAt(0) === "/" && p ? p + path : path;
  }

  const _sendJsonCore = async function (url, method, payload) {
    url = dashUrl(url);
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
  };
  const sendJson =
    window.HlmExecutionTrace && typeof window.HlmExecutionTrace.wrapSendJson === "function"
      ? window.HlmExecutionTrace.wrapSendJson(_sendJsonCore)
      : _sendJsonCore;

  function focusSymbol() {
    if (typeof window.__researchHlmFocusSymbol === "function") {
      return String(window.__researchHlmFocusSymbol() || "").toUpperCase();
    }
    const el = $("researchSymbol");
    return el && el.value ? String(el.value).toUpperCase() : "";
  }

  var HLM_UI_MODE_STORAGE_PREFIX = "hlm_operator_ui_mode:";
  var HLM_TRADE_DIRECTION_STORAGE_PREFIX = "hlm_trade_direction:";
  window.__HLM_OPERATOR_UI_MODE = "real";
  window.__HLM_TRADE_DIRECTION = "LONG";

  function tradeDirectionStorageKey(sym) {
    return HLM_TRADE_DIRECTION_STORAGE_PREFIX + String(sym || focusSymbol() || "").toUpperCase();
  }

  function getTradeDirection(sym) {
    try {
      const stored = sessionStorage.getItem(tradeDirectionStorageKey(sym));
      if (stored === "LONG" || stored === "SHORT") return stored;
    } catch (dirErr) {
      /* ignore */
    }
    return "LONG";
  }
  window.__HLM_GET_TRADE_DIRECTION = getTradeDirection;

  function setTradeDirection(direction, sym) {
    const d = direction === "SHORT" ? "SHORT" : "LONG";
    try {
      sessionStorage.setItem(tradeDirectionStorageKey(sym), d);
    } catch (dirStoreErr) {
      /* ignore */
    }
    window.__HLM_TRADE_DIRECTION = d;
    markEntrySyncPending();
    applyTradeDirectionUi();
    scheduleCanonicalLiveSync(sym || focusSymbol(), "trade_direction");
  }

  function tradeDirectionSelectionLocked() {
    if (window.__HLM_REAL_SESSION_ACTIVE || window.__HLM_PENDING_ENTRY_SESSION) return true;
    if (_hlmDragLive.pending) return true;
    if (_realCancelInFlight || window.__HLM_ENTRY_CANCEL_INFLIGHT === true) return true;
    if (window.__HLM_ENTRY_COORDINATION_ACTIVE === true) return true;
    return false;
  }

  function parseAuthoritativePnlNumber(val) {
    if (val == null || val === "") return null;
    const n = Number(val);
    return Number.isFinite(n) ? n : null;
  }

  function fmtCumulativeOpenPnlUsdt(combined) {
    if (!Number.isFinite(combined)) return "n/v";
    if (Math.abs(combined) < 0.005) return "+0.00 USDT";
    const sign = combined > 0 ? "+" : "";
    return sign + combined.toFixed(2) + " USDT";
  }

  function setCumulativeOpenPnl(longVal, shortVal) {
    const el = $("hlmCumulativePnl");
    if (!el) return;
    const l = parseAuthoritativePnlNumber(longVal);
    const s = parseAuthoritativePnlNumber(shortVal);
    el.classList.remove("hlm-pnl-pos", "hlm-pnl-neg", "hlm-cumulative-neutral", "hlm-cumulative-na");
    if (l == null || s == null) {
      el.textContent = "n/v";
      el.classList.add("hlm-cumulative-na");
      return;
    }
    const combined = l + s;
    el.textContent = fmtCumulativeOpenPnlUsdt(combined);
    if (Math.abs(combined) < 0.005) el.classList.add("hlm-cumulative-neutral");
    else if (combined > 0) el.classList.add("hlm-pnl-pos");
    else el.classList.add("hlm-pnl-neg");
  }
  window.__HLM_SET_CUMULATIVE_OPEN_PNL = setCumulativeOpenPnl;

  function applyTradeDirectionUi() {
    const sym = focusSymbol();
    const dir = getTradeDirection(sym);
    const locked = tradeDirectionSelectionLocked();
    const btnL = $("hlmTradeDirLong");
    const btnS = $("hlmTradeDirShort");
    if (btnL) {
      btnL.classList.toggle("hlm-trade-dir-active", dir === "LONG");
      btnL.setAttribute("aria-pressed", dir === "LONG" ? "true" : "false");
      btnL.disabled = locked;
    }
    if (btnS) {
      btnS.classList.toggle("hlm-trade-dir-active", dir === "SHORT");
      btnS.setAttribute("aria-pressed", dir === "SHORT" ? "true" : "false");
      btnS.disabled = locked;
    }
    window.__HLM_TRADE_DIRECTION = dir;
    refreshLiveDragStartButton(window.__HLM_LIVE_LAST_VALIDATION);
  }

  function operatorUiModeStorageKey(sym) {
    return HLM_UI_MODE_STORAGE_PREFIX + String(sym || focusSymbol() || "").toUpperCase();
  }

  function getOperatorUiMode(sym) {
    try {
      const stored = sessionStorage.getItem(operatorUiModeStorageKey(sym));
      if (stored === "sim" || stored === "real") return stored;
    } catch (modeErr) {
      /* ignore */
    }
    return "real";
  }

  function applyOperatorUiMode(opts) {
    opts = opts || {};
    const mode = window.__HLM_OPERATOR_UI_MODE === "sim" ? "sim" : "real";
    const realPanel = $("hlmTabPanelReal");
    const simPanel = $("hlmTabPanelSim");
    const btnReal = $("hlmTabBtnReal");
    const btnSim = $("hlmTabBtnSim");
    const banner = $("hlmRealActiveAwayBanner");
    const realActive = !!(window.__HLM_REAL_SESSION_ACTIVE || window.__HLM_PENDING_ENTRY_SESSION);
    if (realPanel) realPanel.hidden = mode !== "real";
    if (simPanel) simPanel.hidden = mode !== "sim";
    if (btnReal) {
      btnReal.classList.toggle("hlm-operator-tab-active", mode === "real");
      btnReal.setAttribute("aria-selected", mode === "real" ? "true" : "false");
    }
    if (btnSim) {
      btnSim.classList.toggle("hlm-operator-tab-active", mode === "sim");
      btnSim.setAttribute("aria-selected", mode === "sim" ? "true" : "false");
    }
    if (banner) banner.hidden = !(realActive && mode === "sim");
    const modeChip = $("hlmPanelMode");
    if (modeChip && !modeChip.dataset.lifecycleMode) {
      modeChip.textContent = mode === "sim" ? "SIMULATOR" : "REAL UI";
    }
    if (!opts.skip_overlay_refresh && typeof window.__researchRefreshOverlays === "function") {
      void window.__researchRefreshOverlays(focusSymbol());
    }
    if (
      _hlmDragLive.pending &&
      mode === "sim" &&
      _hlmDragLive.role &&
      String(_hlmDragLive.role).indexOf("real") >= 0
    ) {
      rejectLiveDragPriceDisplay("operator_tab_sim");
    }
  }

  function setOperatorUiMode(mode, sym, opts) {
    const m = mode === "sim" ? "sim" : "real";
    try {
      sessionStorage.setItem(operatorUiModeStorageKey(sym), m);
    } catch (storeErr) {
      /* ignore */
    }
    window.__HLM_OPERATOR_UI_MODE = m;
    applyOperatorUiMode(opts || {});
    if (m === "real" && livePreviewEnabled()) {
      void ensurePrivateWsBackend(sym || focusSymbol(), "real_ui_mode_selected");
    }
  }

  function bindOperatorTabs() {
    const btnReal = $("hlmTabBtnReal");
    const btnSim = $("hlmTabBtnSim");
    const ret = $("hlmReturnRealTabBtn");
    if (btnReal) {
      btnReal.addEventListener("click", function () {
        setOperatorUiMode("real");
      });
    }
    if (btnSim) {
      btnSim.addEventListener("click", function () {
        setOperatorUiMode("sim");
      });
    }
    if (ret) {
      ret.addEventListener("click", function () {
        setOperatorUiMode("real");
      });
    }
    setOperatorUiMode(getOperatorUiMode(focusSymbol()), focusSymbol(), { skip_overlay_refresh: true });
  }

  function fmtPrice(v, sym, minPrec) {
    if (v == null || v === "") return "—";
    if (typeof window.__researchFormatDisplayPrice === "function") {
      const s = window.__researchFormatDisplayPrice(v, sym);
      if (s) return s;
    }
    if (typeof window.__researchFormatPriceFixed === "function") {
      const s = window.__researchFormatPriceFixed(v, minPrec || 0);
      if (s) return s;
    }
    const n = Number(v);
    if (!Number.isFinite(n)) return "—";
    return String(n);
  }

  function fmtBePrice(v, sym) {
    if (v == null || v === "") return "n/v";
    const raw = String(v).trim();
    if (/^\d+\.\d{6,}$/.test(raw)) return raw;
    return fmtPrice(v, sym, 8);
  }

  function fmtMaybe(v) {
    return v != null && v !== "" ? String(v) : "—";
  }

  function setPnlEl(el, val) {
    if (!el) return;
    if (val == null || val === "") {
      el.textContent = "—";
      el.classList.remove("hlm-pnl-pos", "hlm-pnl-neg");
      return;
    }
    const n = Number(val);
    el.textContent = Number.isFinite(n) ? String(val) : String(val);
    el.classList.remove("hlm-pnl-pos", "hlm-pnl-neg");
    if (Number.isFinite(n)) {
      if (n > 0) el.classList.add("hlm-pnl-pos");
      else if (n < 0) el.classList.add("hlm-pnl-neg");
    }
  }

  function fmtPnl2(val) {
    const n = Number(val);
    if (!Number.isFinite(n)) return String(val);
    if (Math.abs(n) < 0.005) return "0.00";
    return n.toFixed(2);
  }

  function fmtFee4(val) {
    const n = Number(val);
    return Number.isFinite(n) ? n.toFixed(4) : String(val);
  }

  function fmtPct2(val) {
    const n = Number(val);
    return Number.isFinite(n) ? n.toFixed(2) + " %" : String(val);
  }

  function fmtPctSigned(val) {
    const n = Number(val);
    if (!Number.isFinite(n)) return "—";
    return (n >= 0 ? "+" : "") + n.toFixed(2) + " %";
  }

  function setPnlElFmt(el, val, fmt) {
    if (!el) return;
    if (val == null || val === "") {
      el.textContent = "—";
      el.classList.remove("hlm-pnl-pos", "hlm-pnl-neg");
      return;
    }
    const n = Number(val);
    el.textContent = fmt ? fmt(val) : String(val);
    el.classList.remove("hlm-pnl-pos", "hlm-pnl-neg");
    if (Number.isFinite(n)) {
      if (n > 0) el.classList.add("hlm-pnl-pos");
      else if (n < 0) el.classList.add("hlm-pnl-neg");
    }
  }

  function setFeeEl(el, val) {
    setPnlElFmt(el, val, fmtFee4);
    if (el && val != null && val !== "" && el.textContent !== "—") {
      el.classList.add("hlm-pnl-neg");
    }
  }

  function compactLineLabel(row) {
    const action = row.hedge_action;
    return HLM_SHORT_LABELS[action] || row.action_label || action || "—";
  }

  function directionArrow(dir) {
    return dir === "up" ? "↑" : "↓";
  }

  function priceNumericEqual(a, b) {
    const na = Number(a);
    const nb = Number(b);
    if (Number.isFinite(na) && Number.isFinite(nb)) return na === nb;
    return String(a || "") === String(b || "");
  }

  function canonicalPreviewLineExchangePrice(line) {
    if (!line) return null;
    if (line.exchange_trigger_price != null && line.exchange_trigger_price !== "") {
      return line.exchange_trigger_price;
    }
    if (line.trigger_price_exchange != null && line.trigger_price_exchange !== "") {
      return line.trigger_price_exchange;
    }
    if (line.trigger_price_raw != null && line.trigger_price_raw !== "") {
      return line.trigger_price_raw;
    }
    return null;
  }

  function formatHlmStatusLinePrices(row, sym) {
    const chartPx = row && row.price;
    const exchPx = row && row.exchange_trigger_price;
    const chartStr = fmtPrice(chartPx, sym);
    if (exchPx == null || exchPx === "") return chartStr;
    if (!priceNumericEqual(chartPx, exchPx)) {
      return chartStr + " · Exch " + fmtPrice(exchPx, sym);
    }
    return chartStr;
  }

  function formatHlmStatusLinePriceTitle(row) {
    if (!row) return "";
    var parts = ["Chart " + (row.price != null ? row.price : "—")];
    if (row.exchange_trigger_price != null && row.exchange_trigger_price !== "") {
      parts.push("Exchange " + row.exchange_trigger_price);
    }
    return parts.join(" · ");
  }

  async function loadStatus(sym) {
    const symbol = (sym || focusSymbol() || "").toUpperCase();
    if (!symbol) return null;
    return sendJson("/api/research/hlm/status?symbol=" + encodeURIComponent(symbol), "GET");
  }

  var _privateWsPollTimer = null;
  var _privateWsEnsureInflight = null;

  async function fetchWorkerStatus() {
    return sendJson("/api/research/hlm/worker/status", "GET");
  }

  function renderPrivateWsReadiness(body) {
    const host = $("hlmPrivateWsReadiness");
    if (!host) return;
    const r = (body && body.private_ws_readiness) || {};
    const exec = (body && body.execution_subscription) || {};
    const chips = host.querySelectorAll(".hlm-ws-chip");
    const labels = {
      connection: r.connected ? "Conn OK" : "Conn —",
      auth: r.authenticated ? "Auth OK" : "Auth —",
      position: r.position_subscribed ? "Pos OK" : "Pos —",
      order: r.order_subscribed ? "Ord OK" : "Ord —",
      heartbeat: r.heartbeat_ok ? "HB OK" : "HB —",
      sync: r.exchange_synced ? "Sync OK" : r.sync_conflict ? "Sync !" : "Sync —",
      overall: r.overall === "READY" ? "WS READY" : "WS N/R",
      exec:
        exec.execution_linear || exec.execution_fast_linear
          ? "Exec " +
            (exec.execution_linear ? "full" : "") +
            (exec.execution_fast_linear ? "+fast" : "")
          : "Exec —",
    };
    chips.forEach(function (chip) {
      const key = chip.getAttribute("data-ws-key");
      if (!key || labels[key] == null) return;
      chip.textContent = labels[key];
      if (key === "exec") chip.hidden = false;
    });
  }

  async function ensurePrivateWsBackend(sym, reason) {
    if (!livePreviewEnabled()) return null;
    const symU = String(sym || focusSymbol() || "").toUpperCase();
    const ensureReason = String(reason || "panel_open").slice(0, 120);
    if (_privateWsEnsureInflight) return _privateWsEnsureInflight;
    _privateWsEnsureInflight = sendJson("/api/research/hlm/private-ws/ensure", "POST", {
      symbol: symU,
      reason: ensureReason,
    })
      .then(function () {
        return fetchWorkerStatus();
      })
      .then(function (st) {
        renderPrivateWsReadiness(st);
        return st;
      })
      .finally(function () {
        _privateWsEnsureInflight = null;
      });
    return _privateWsEnsureInflight;
  }

  function startPrivateWsReadinessPoll() {
    if (_privateWsPollTimer) return;
    _privateWsPollTimer = setInterval(function () {
      const panel = $("hlmManagerPanel");
      if (!panel || panel.hasAttribute("hidden")) return;
      void fetchWorkerStatus().then(renderPrivateWsReadiness);
    }, 12000);
  }

  function renderPanel(data) {
    const panel = $("hlmManagerPanel");
    if (!panel || !data) return;
    if (typeof window.__researchCacheInstrument === "function") {
      window.__researchCacheInstrument(data);
    }
    const sym = (data.symbol || focusSymbol() || "—").toUpperCase();
    const symEl = $("hlmPanelSymbol");
    if (symEl) {
      symEl.textContent = sym;
      const setup = data.hedge_setup_id;
      symEl.title = setup ? "Setup: " + setup : "";
    }
    let modeLabel = data.mode || "DRAFT";
    if (modeLabel === "REAL_ACTIVE" && !data.real_session_active) {
      modeLabel = data.pending_entry_session_active
        ? "REAL_PENDING"
        : window.__HLM_LIVE_PREVIEW_ACTIVE
          ? "PREPARED"
          : "DRAFT";
    }
    const modeEl = $("hlmPanelMode");
    if (modeEl) modeEl.textContent = modeLabel;
    const simChip = $("hlmDataSourceChip");
    if (simChip) {
      const sim = data.simulation === true || data.data_source === "SIMULATION";
      simChip.hidden = !sim;
      simChip.textContent = sim ? "SIMULATION" : "";
    }
    const biasEl = $("hlmBias");
    const markEl = $("hlmMarkPrice");
    const snapSt = $("hlmSnapshotStatus");
    if (biasEl) biasEl.textContent = data.bias ? String(data.bias).toUpperCase() : "—";
    const pos = data.position || {};
    if (markEl) {
      markEl.textContent =
        pos.mark_price != null && pos.mark_price !== ""
          ? fmtPrice(pos.mark_price, sym)
          : "—";
    }
    if (snapSt) {
      snapSt.textContent =
        data.snapshot_status != null && data.snapshot_status !== ""
          ? String(data.snapshot_status)
          : "—";
    }
    $("hlmLongSize").textContent = fmtMaybe(pos.long_size);
    $("hlmShortSize").textContent = fmtMaybe(pos.short_size);
    const longEntry = $("hlmLongEntry");
    const shortEntry = $("hlmShortEntry");
    const primaryEntryPx =
      pos.primary_entry_avg != null && pos.primary_entry_avg !== ""
        ? pos.primary_entry_avg
        : pos.long_entry_avg;
    if (longEntry) {
      if (primaryEntryPx != null && primaryEntryPx !== "" && primaryEntryPx !== "—") {
        longEntry.textContent = fmtPrice(primaryEntryPx, sym);
      } else if (pos.primary_entry_resolution === "unresolved") {
        longEntry.textContent = "—";
      } else {
        longEntry.textContent = fmtPrice(pos.long_entry_avg, sym);
      }
    }
    if (shortEntry) shortEntry.textContent = fmtPrice(pos.short_entry_avg, sym);
    const hedgePct = pos.current_hedge_pct;
    const pctEl = $("hlmHedgePct");
    const meter = $("hlmHedgeMeter");
    if (pctEl) {
      pctEl.textContent =
        hedgePct != null && hedgePct !== "" ? String(hedgePct) + " %" : "—";
    }
    if (meter) {
      const pct = Number(hedgePct);
      const w = Number.isFinite(pct) ? Math.max(0, Math.min(100, pct)) : 0;
      meter.style.width = w + "%";
    }
    const pnl = data.pnl || {};
    setPnlElFmt($("hlmLongPnl"), pnl.long_pnl, fmtPnl2);
    setPnlElFmt($("hlmShortPnl"), pnl.short_pnl, fmtPnl2);
    setCumulativeOpenPnl(pnl.long_pnl, pnl.short_pnl);
    applyTradeDirectionUi();
    setPnlElFmt($("hlmHedgePnl"), pnl.realized_hedge_pnl, fmtPnl2);
    setFeeEl($("hlmFeesPaid"), pnl.fees_paid);
    setFeeEl($("hlmFeesExit"), pnl.fees_exit_expected);
    setPnlElFmt(
      $("hlmTotalPnl"),
      pnl.combined_net_at_mark != null ? pnl.combined_net_at_mark : pnl.total_net_pnl,
      fmtPnl2
    );
    const exp = pnl.expected_exit || {};
    setPnlElFmt($("hlmExpLongPnl"), exp.long_exit_pnl, fmtPnl2);
    setPnlElFmt($("hlmExpShortPnl"), exp.short_exit_pnl, fmtPnl2);
    setFeeEl($("hlmExpFeesTotal"), exp.fees_total);
    setPnlElFmt($("hlmExpNetPnl"), exp.expected_net_pnl, fmtPnl2);
    const expPctEl = $("hlmExpNetPct");
    if (expPctEl) {
      if (exp.expected_net_pct_long_notional != null && exp.expected_net_pct_long_notional !== "") {
        expPctEl.textContent = fmtPct2(exp.expected_net_pct_long_notional);
        expPctEl.title = "Bezug: Long Entry Notional (Größe × Ø Entry)";
        const pn = Number(exp.expected_net_pct_long_notional);
        expPctEl.classList.remove("hlm-pnl-pos", "hlm-pnl-neg");
        if (Number.isFinite(pn)) {
          if (pn > 0) expPctEl.classList.add("hlm-pnl-pos");
          else if (pn < 0) expPctEl.classList.add("hlm-pnl-neg");
        }
      } else {
        expPctEl.textContent = "—";
        expPctEl.classList.remove("hlm-pnl-pos", "hlm-pnl-neg");
      }
    }
    const ex = data.exit_levels || {};
    const exitSt = $("hlmExitStatus");
    if (exitSt) exitSt.textContent = ex.exit_status ? String(ex.exit_status) : "—";
    const ord = data.exit_orders || {};
    const legs = ord.legs || {};
    const lt = legs.long_tp || {};
    const ss = legs.short_sl || {};
    const posSrc = $("hlmPosSource");
    if (posSrc) {
      const pe = data.real_pending_entry;
      if (pe && pe.active) {
        posSrc.textContent = "EXCHANGE_PENDING_ENTRY";
      } else {
        posSrc.textContent = ord.position_source || data.data_source || (data.simulation ? "SIMULATION" : "—");
      }
    }
    const snapSt2 = $("hlmSnapshotStatus");
    if (snapSt2 && data.real_pending_entry && data.real_pending_entry.active) {
      snapSt2.textContent = "active";
    }
    const syncTp = $("hlmLongTpSync");
    const syncSl = $("hlmShortSlSync");
    if (syncTp) syncTp.textContent = lt.sync_status || "—";
    if (syncSl) syncSl.textContent = ss.sync_status || "—";
    const tpOrdPx = $("hlmLongTpOrderPx");
    const slOrdPx = $("hlmShortSlOrderPx");
    if (tpOrdPx) tpOrdPx.textContent = lt.confirmed_price != null ? fmtPrice(lt.confirmed_price, sym) : "—";
    if (slOrdPx) slOrdPx.textContent = ss.confirmed_price != null ? fmtPrice(ss.confirmed_price, sym) : "n/v";
    const tsEl = $("hlmExitOrderTs");
    const errEl = $("hlmExitOrderErr");
    const ts = lt.updated_at || ss.updated_at || "";
    if (tsEl) tsEl.textContent = ts || "—";
    if (errEl) {
      const err = lt.last_error || ss.last_error || ord.error || "";
      errEl.textContent = err ? String(err) : "—";
      errEl.classList.toggle("hlm-pnl-neg", !!err);
    }
    const tpPx = $("hlmLongTpPrice");
    const tpPct = $("hlmLongTpPct");
    const slPx = $("hlmShortSlPrice");
    const slPct = $("hlmShortSlPct");
    if (tpPx) tpPx.textContent = ex.long_tp_price != null ? fmtPrice(ex.long_tp_price, sym) : "—";
    if (slPx) slPx.textContent = ex.short_sl_price != null ? fmtPrice(ex.short_sl_price, sym) : "n/v";
    if (tpPct) {
      tpPct.textContent =
        ex.long_tp_distance_pct != null && ex.long_tp_distance_pct !== ""
          ? fmtPctSigned(ex.long_tp_distance_pct)
          : "—";
    }
    if (slPct) {
      slPct.textContent =
        ex.short_sl_distance_pct != null && ex.short_sl_distance_pct !== ""
          ? fmtPctSigned(ex.short_sl_distance_pct)
          : "—";
    }
    const beEl = $("hlmBreakEven");
    if (beEl) {
      const bev = pnl.break_even;
      if (bev == null || bev === "") {
        beEl.textContent = "n/v";
        beEl.classList.remove("hlm-pnl-pos", "hlm-pnl-neg");
      } else {
        beEl.textContent = fmtBePrice(bev, sym);
        beEl.classList.remove("hlm-pnl-pos", "hlm-pnl-neg");
        beEl.classList.add("hlm-be-val");
      }
    }
    const list = $("hlmLinesList");
    if (!list) return;
    list.innerHTML = "";
    (data.lines || []).forEach(function (row) {
      const li = document.createElement("li");
      li.className = "hlm-line-row";
      li.dataset.drawingId = row.drawing_id;
      li.dataset.overlayId = row.overlay_id || "";
      const color = HLM_LINE_COLORS[row.hedge_action] || "#8b93a7";
      const label = compactLineLabel(row) + " " + directionArrow(row.trigger_direction);
      const tip =
        DIR_TOOLTIP[row.trigger_direction] ||
        (row.trigger_direction_label ? String(row.trigger_direction_label) : "");
      li.innerHTML =
        "<span class='hlm-line-swatch' style='background:" +
        color +
        "'></span>" +
        "<span class='hlm-line-label' title='" +
        tip.replace(/'/g, "&#39;") +
        "'>" +
        label +
        "</span>" +
        "<span class='hlm-line-price' title='" +
        formatHlmStatusLinePriceTitle(row).replace(/'/g, "&#39;") +
        "'>" +
        formatHlmStatusLinePrices(row, sym) +
        "</span>" +
        "<span class='hlm-line-st'>" +
        (row.execution_status || "DRAFT") +
        (row.exchange_order_id ? " · " + String(row.exchange_order_id).slice(0, 10) : "") +
        "</span>";
      li.addEventListener("click", function () {
        if (row.symbol && window.__researchFocusPaneForSymbol) {
          window.__researchFocusPaneForSymbol(row.symbol);
        }
        selectDrawingRow(row.overlay_id || (row.drawing_id ? row.drawing_id + ":line" : ""));
      });
      list.appendChild(li);
    });
    const lineRows = (data.lines || []).map(function (row) {
      return {
        hedge_action: row.hedge_action,
        price: row.price,
        execution_status: row.execution_status,
        source: row.drawing_lane === "live" ? "REAL_order_map_or_status" : row.drawing_lane || "status",
        exchange_order_id: row.exchange_order_id || null,
      };
    });
    const panelFp =
      String(modeLabel) +
      "|" +
      String(pos.long_size) +
      "|" +
      String(pos.short_size) +
      "|" +
      lineRows.map(function (r) {
        return r.hedge_action + ":" + r.execution_status + ":" + r.price;
      }).join(";");
    window.__HLM_LAST_STATUS_SNAPSHOT = {
      symbol: sym,
      mode: modeLabel,
      hedge_setup_id: data.hedge_setup_id,
      live_setup_id: liveSetupIdFromStatusData(data),
      trade_generation: (data.exit_levels && data.exit_levels.trade_generation) || data.trade_generation,
      real_session_active: data.real_session_active === true,
      lines: data.lines || [],
      hedge_lifecycle_p1hfg: data.hedge_lifecycle_p1hfg || null,
      exit_levels: data.exit_levels || null,
    };
    applyOperatorPanelV2Extensions(data);
    if (data.initial_long_tp_chart && (data.real_session_active || modeLabel === "REAL_ACTIVE")) {
      applyInitialLongTpChartBindingFromRealState(
        {
          symbol: sym,
          live_setup_id: liveSetupIdFromStatusData(data),
          initial_long_tp_chart: data.initial_long_tp_chart,
          real_session_active: data.real_session_active,
          pending_entry_session_active: data.pending_entry_session_active,
        },
        {
          symbol: sym,
          live_setup_id: liveSetupIdFromStatusData(data),
          trade_generation:
            (data.exit_levels && data.exit_levels.trade_generation) || data.trade_generation,
          real_session_active: data.real_session_active,
        }
      );
    }
    hlmTraceDedup(
      "hlm_panel:" + sym,
      "hlm_panel_render",
      {
        symbol: sym,
        mode: modeLabel,
        real_session_active: data.real_session_active === true,
        pending_entry: !!(data.real_pending_entry && data.real_pending_entry.active),
        long_qty_displayed: $("hlmLongSize") ? $("hlmLongSize").textContent : null,
        short_qty_displayed: $("hlmShortSize") ? $("hlmShortSize").textContent : null,
        position_source: posSrc ? posSrc.textContent : null,
        action_rows: lineRows,
        start_enabled: window.__HLM_LIVE_START_BUTTON_ENABLED_FN
          ? window.__HLM_LIVE_START_BUTTON_ENABLED_FN(window.__HLM_LIVE_LAST_VALIDATION)
          : null,
      },
      panelFp
    );
    if (data.manual_sim_lab) renderSimHistory(data.manual_sim_lab);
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

  var HLM_PANEL_MIN_WIDTH = 300;
  var HLM_PANEL_MAX_WIDTH = 640;
  var HLM_PANEL_MIN_BODY_HEIGHT = 180;

  function panelBodyChromeHeight(panel, body) {
    if (!panel || !body) return 0;
    return Math.max(0, panel.offsetHeight - body.offsetHeight);
  }

  function viewportPanelLimits(panel, body) {
    const chrome = panelBodyChromeHeight(panel, body);
    const left = panel.offsetLeft;
    const top = panel.offsetTop;
    const maxWidth = Math.max(
      HLM_PANEL_MIN_WIDTH,
      Math.min(HLM_PANEL_MAX_WIDTH, window.innerWidth - left - 8)
    );
    const maxBodyHeight = Math.max(HLM_PANEL_MIN_BODY_HEIGHT, window.innerHeight - top - chrome - 8);
    return { maxWidth: maxWidth, maxBodyHeight: maxBodyHeight };
  }

  function clampPanelWidth(panel, body, desiredWidth) {
    const lim = viewportPanelLimits(panel, body);
    const w = Math.min(lim.maxWidth, Math.max(HLM_PANEL_MIN_WIDTH, desiredWidth));
    panel.style.width = w + "px";
    return w;
  }

  function clampBodyScrollHeight(panel, body, desiredBodyHeight) {
    if (!body) return 0;
    const lim = viewportPanelLimits(panel, body);
    const h = Math.min(lim.maxBodyHeight, Math.max(HLM_PANEL_MIN_BODY_HEIGHT, desiredBodyHeight));
    body.style.maxHeight = h + "px";
    return h;
  }

  function reconcilePanelBodyHeightToViewport(panel) {
    const body = $("hlmPanelBody");
    if (!panel || !body || !body.style.maxHeight) return;
    const parsed = parseInt(body.style.maxHeight, 10);
    if (Number.isFinite(parsed) && parsed > 0) {
      clampBodyScrollHeight(panel, body, parsed);
    }
  }

  function clampPanelToViewport(panel) {
    if (!panel) return;
    const w = panel.offsetWidth;
    const h = panel.offsetHeight;
    const maxL = Math.max(4, window.innerWidth - w - 4);
    const maxT = Math.max(4, window.innerHeight - h - 4);
    const left = Math.min(Math.max(4, panel.offsetLeft), maxL);
    const top = Math.min(Math.max(4, panel.offsetTop), maxT);
    panel.style.left = left + "px";
    panel.style.top = top + "px";
    reconcilePanelBodyHeightToViewport(panel);
  }

  function collectPanelState(panel) {
    const body = $("hlmPanelBody");
    return {
      visible: !panel.hidden,
      minimized: panel.classList.contains("hlm-minimized"),
      left: panel.offsetLeft,
      top: panel.offsetTop,
      width: panel.offsetWidth,
      height: body ? body.offsetHeight : 0,
    };
  }

  async function persistPanelState(patch) {
    return sendJson("/api/research/hlm/panel-state", "POST", patch || {});
  }

  function applyPanelGeometry(st) {
    const panel = $("hlmManagerPanel");
    const body = $("hlmPanelBody");
    if (!panel || !st) return;
    panel.style.left = (st.left != null ? st.left : 24) + "px";
    panel.style.top = (st.top != null ? st.top : 120) + "px";
    clampPanelWidth(panel, body, st.width != null ? st.width : 360);
    if (body && st.height && st.height > 120) {
      clampBodyScrollHeight(panel, body, st.height);
    } else if (body) {
      body.style.maxHeight = "";
    }
    panel.hidden = !st.visible;
    panel.classList.toggle("hlm-minimized", !!st.minimized);
    clampPanelToViewport(panel);
  }

  function renderTradeEntrySymbol() {
    const el = $("hlmTradeEntrySymbol");
    if (el) el.textContent = focusSymbol() || "—";
  }

  async function refresh(sym) {
    renderTradeEntrySymbol();
    const data = await loadStatus(sym);
    if (!data || data.success === false) return;
    renderPanel(data);
    if (data.panel) applyPanelGeometry(data.panel);
  }

  function onFocusSymbolChange(sym) {
    renderTradeEntrySymbol();
    const panel = $("hlmManagerPanel");
    if (!panel || panel.hidden) return;
    setOperatorUiMode(getOperatorUiMode(sym), sym, { skip_overlay_refresh: true });
    applyTradeDirectionUi();
    void refresh(sym);
    void refreshLivePreview(sym, { finalize: "light" });
  }

  var _hlmCanonicalSyncTimer = null;
  var _hlmCloseRestTriggerTimer = null;
  var _hlmCloseRestTriggerInflight = null;
  var _hlmCanonicalSyncInflight = null;
  var _hlmCanonicalSyncEpoch = 0;
  var _hlmPreviewMutationTailBySym = {};

  function capturePreviewMutationCommandSnapshot(symU) {
    symU = String(symU || focusSymbol() || "").toUpperCase();
    const last = window.__HLM_LIVE_LAST_PREVIEW || {};
    return {
      symbol: symU,
      preview_id: last.preview_id || null,
      live_setup_id: last.live_setup_id || null,
      setup_reset_epoch: window.__HLM_SETUP_RESET_EPOCH || last.setup_reset_epoch || null,
    };
  }

  function previewMutationCommandStillValid(symU, cmdSnap, opts) {
    opts = opts || {};
    symU = String(symU || "").toUpperCase();
    if (!cmdSnap || String(cmdSnap.symbol || "").toUpperCase() !== symU) return false;
    const discarded = _hlmPreviewDiscardedId[symU];
    const curId =
      _hlmPreviewIdentity[symU] ||
      (window.__HLM_LIVE_LAST_PREVIEW && window.__HLM_LIVE_LAST_PREVIEW.preview_id) ||
      null;
    const curSid = (window.__HLM_LIVE_LAST_PREVIEW && window.__HLM_LIVE_LAST_PREVIEW.live_setup_id) || null;
    const curEpoch =
      window.__HLM_SETUP_RESET_EPOCH ||
      (window.__HLM_LIVE_LAST_PREVIEW && window.__HLM_LIVE_LAST_PREVIEW.setup_reset_epoch) ||
      null;
    if (opts.requirePreviewId && !cmdSnap.preview_id) return false;
    if (cmdSnap.preview_id && discarded && cmdSnap.preview_id === discarded) return false;
    if (
      cmdSnap.setup_reset_epoch != null &&
      curEpoch != null &&
      String(cmdSnap.setup_reset_epoch) !== String(curEpoch)
    ) {
      return false;
    }
    if (cmdSnap.live_setup_id && curSid && cmdSnap.live_setup_id !== curSid) return false;
    if (cmdSnap.preview_id) {
      if (!curId) return false;
      if (cmdSnap.preview_id !== curId) return false;
    } else if (!opts.allowNoPreviewId) {
      if (curId) return false;
    }
    return true;
  }

  function livePreviewPresentationPayloadSafe(symU, payload) {
    if (!payload) return false;
    const prev = payload.preview;
    if (!prev) return !!(payload.validation && !prev);
    const symKey = String(symU || prev.symbol || focusSymbol() || "").toUpperCase();
    if (prev.preview_id && _hlmPreviewDiscardedId[symKey] === prev.preview_id) return false;
    const curId =
      _hlmPreviewIdentity[symKey] ||
      (window.__HLM_LIVE_LAST_PREVIEW && window.__HLM_LIVE_LAST_PREVIEW.preview_id) ||
      null;
    if (curId && prev.preview_id && prev.preview_id !== curId) return false;
    return !livePreviewResponseStale(symKey, {
      preview: prev,
      preview_revision: prev.revision,
    });
  }

  function finalizePreviewMutationAccept(symU, body, meta) {
    meta = meta || {};
    if (!body) return { accepted: false };
    const idOpts = meta.identityOpts || {};
    if (!previewMutationCommandStillValid(symU, meta.cmdSnap, idOpts)) {
      return { accepted: false, aborted: "identity_post_http" };
    }
    if (livePreviewResponseStale(symU, body)) {
      return { accepted: false, stale: true };
    }
    if (
      !applyAcceptedLivePreviewRevision(symU, body, {
        source: meta.source || "preview_mutation",
        silent: meta.silent === true,
      })
    ) {
      return { accepted: false, accept_rejected: true };
    }
    return { accepted: true, body: body };
  }

  function previewMutationOutcome(fin, fields) {
    fields = fields || {};
    const accepted = !!(fin && fin.accepted);
    return Object.assign(
      {
        mutation_accepted: accepted,
        acceptance: fin || { accepted: false },
      },
      fields
    );
  }

  function enqueuePreviewMutation(symU, run, cmdSnap, identityOpts) {
    symU = String(symU || focusSymbol() || "").toUpperCase();
    if (!symU) return Promise.resolve({ aborted: "no_symbol" });
    cmdSnap = cmdSnap || capturePreviewMutationCommandSnapshot(symU);
    identityOpts = identityOpts || {};
    const prev = _hlmPreviewMutationTailBySym[symU] || Promise.resolve();
    const job = prev
      .catch(function () {
        return null;
      })
      .then(async function () {
        if (!previewMutationCommandStillValid(symU, cmdSnap, identityOpts)) {
          return { aborted: "identity", cmdSnap: cmdSnap };
        }
        const ctx = {
            symU: symU,
            cmdSnap: cmdSnap,
            identityOpts: identityOpts,
            readRevision: function () {
              return _hlmPreviewRevision[symU];
            },
            finalizeAccept: function (body, acceptOpts) {
              return finalizePreviewMutationAccept(symU, body, {
                cmdSnap: cmdSnap,
                identityOpts: identityOpts,
                source: (acceptOpts && acceptOpts.source) || "preview_mutation",
                silent: acceptOpts && acceptOpts.silent,
              });
            },
            renderAccepted: function (body, renderOpts) {
              const fin = finalizePreviewMutationAccept(symU, body, {
                cmdSnap: cmdSnap,
                identityOpts: identityOpts,
                source: (renderOpts && renderOpts.revision_source) || "preview_mutation",
              });
              if (!fin.accepted) return fin;
              if (!livePreviewPresentationPayloadSafe(symU, body)) {
                return { accepted: true, presentation_skipped: true, body: body };
              }
              renderLivePreviewState(body, {
                skip_revision_accept: true,
                revision_source: (renderOpts && renderOpts.revision_source) || "preview_mutation",
              });
              return fin;
            },
          };
        return await run(ctx);
      });
    _hlmPreviewMutationTailBySym[symU] = job.catch(function () {
      return null;
    });
    return job;
  }
  var _hlmCanonicalSyncTimeoutMs =
    typeof window !== "undefined" &&
    window.__HLM_PREVIEW_MUTATION_LIFECYCLE_TEST &&
    window.__HLM_TEST_CANONICAL_SYNC_TIMEOUT_MS != null
      ? Number(window.__HLM_TEST_CANONICAL_SYNC_TIMEOUT_MS)
      : 120000;
  var _hlmEntrySyncPending = false;
  var _hlmCanonicalSyncQtyBlocked = false;

  function isRealTradeQtyUninitialized(tq) {
    if (!tq) return true;
    if (tq.dataset.hlmQtyClearedByUser === "1") return false;
    if (tq.dataset.hlmRealFormHydrated === "1") return false;
    return String(tq.value || "").trim() === "";
  }

  function hydrateRealOperatorFieldsFromStrategy(strat) {
    if (!strat) return;
    const te = $("hlmTradeEntryType");
    const tq = $("hlmTradeQty");
    const tl = $("hlmTradeLimitPrice");
    const offIn = $("hlmCloseRestOffsetPct");
    if (te && !te.dataset.userEditing && strat.entry_type != null) {
      const want = String(strat.entry_type || "Market").toLowerCase() === "limit" ? "Limit" : "Market";
      if (!String(te.value || "").trim()) te.value = want;
    }
    if (tq && !tq.dataset.userEditing && strat.planned_long_qty != null && isRealTradeQtyUninitialized(tq)) {
      tq.value = String(strat.planned_long_qty);
      tq.dataset.hlmRealFormHydrated = "1";
      _hlmCanonicalSyncQtyBlocked = false;
    }
    if (tl && !tl.dataset.userEditing && strat.limit_price != null && !String(tl.value || "").trim()) {
      tl.value = String(strat.limit_price);
    }
    if (
      offIn &&
      !offIn.dataset.userEditing &&
      strat.close_rest_offset_pct != null &&
      !String(offIn.value || "").trim()
    ) {
      offIn.value = String(strat.close_rest_offset_pct);
    }
  }

  function markEntrySyncPending() {
    _hlmEntrySyncPending = true;
  }

  function clearEntrySyncPending() {
    _hlmEntrySyncPending = false;
  }

  function entryFieldSyncPending() {
    return _hlmEntrySyncPending === true || _hlmCanonicalSyncInflight != null;
  }

  function entryFieldsDriftFromStrategy(strat) {
    if (!strat) return false;
    const te = $("hlmTradeEntryType");
    const tq = $("hlmTradeQty");
    const tl = $("hlmTradeLimitPrice");
    const offIn = $("hlmCloseRestOffsetPct");
    const wantOt = String(strat.entry_type || "Market").toLowerCase() === "limit" ? "Limit" : "Market";
    if (te && String(te.value || "").trim() && String(te.value).trim() !== wantOt) return true;
    if (tq && isRealTradeQtyUninitialized(tq)) return false;
    if (
      tq &&
      strat.planned_long_qty != null &&
      String(tq.value || "").trim() !== String(strat.planned_long_qty).trim()
    ) {
      return true;
    }
    if (tl && strat.limit_price != null && String(tl.value || "").trim() !== String(strat.limit_price).trim()) {
      return true;
    }
    if (
      offIn &&
      strat.close_rest_offset_pct != null &&
      String(offIn.value || "").trim() !== String(strat.close_rest_offset_pct).trim()
    ) {
      return true;
    }
    return false;
  }

  function syncStatusFromPreview(prev, val) {
    if (!prev) return { state: "error", detail: "Kein Preview" };
    const st = (prev.sync_state && prev.sync_state.status) || "";
    const reasons = (prev.sync_state && prev.sync_state.reasons) || [];
    if (st === "STALE" || (reasons && reasons.length)) {
      return {
        state: "error",
        detail: reasons.length ? reasons.join(" · ") : "Chart/Setup abweichend",
      };
    }
    if (val && val.valid === false && val.display_reasons && val.display_reasons.length) {
      return { state: "error", detail: val.display_reasons.join(" · ") };
    }
    if (st && st !== "SYNCED") {
      return { state: "error", detail: "Sync: " + st };
    }
    return { state: "ok", detail: "" };
  }

  function setLiveSyncStatus(state, detail) {
    const el = $("hlmSyncStatus");
    const det = $("hlmSyncDetail");
    if (!el) return;
    const prevBusy = el.classList.contains("hlm-sync-busy");
    el.classList.remove("hlm-sync-ok", "hlm-sync-busy", "hlm-sync-err");
    if (state === "busy") {
      el.textContent = "Aktualisierung läuft";
      el.classList.add("hlm-sync-busy");
      if (!prevBusy && window.HlmExecutionTrace && window.HlmExecutionTrace.busyTransition) {
        window.HlmExecutionTrace.busyTransition("set", "live_preview_sync", { detail: detail || "" });
      }
    } else if (state === "error") {
      el.textContent = "Nicht synchron";
      el.classList.add("hlm-sync-err");
    } else {
      el.textContent = "Synchronisiert";
      el.classList.add("hlm-sync-ok");
    }
    if (prevBusy && state !== "busy" && window.HlmExecutionTrace && window.HlmExecutionTrace.busyTransition) {
      window.HlmExecutionTrace.busyTransition("clear", "live_preview_sync", {
        outcome: state,
        detail: detail || "",
      });
    }
    if (det) {
      if (detail) {
        det.hidden = false;
        det.textContent = String(detail);
      } else {
        det.hidden = true;
        det.textContent = "";
      }
    }
  }

  function reconcileLiveSyncUiFromPreview(opts) {
    opts = opts || {};
    if (_hlmCanonicalSyncInflight != null && !opts.force) return;
    if (isLiveDragUiLockActive() && !opts.force) return;
    const prev = opts.preview || window.__HLM_LIVE_LAST_PREVIEW;
    const val = opts.validation || window.__HLM_LIVE_LAST_VALIDATION;
    const syncUi = syncStatusFromPreview(prev, val);
    setLiveSyncStatus(syncUi.state, syncUi.detail);
  }

  function applyCanonicalSyncStatus(epoch, state, detail) {
    if (epoch !== _hlmCanonicalSyncEpoch) {
      hlmTrace("hlm_canonical_sync_superseded", {
        epoch: epoch,
        current_epoch: _hlmCanonicalSyncEpoch,
        state: state,
      });
      return;
    }
    setLiveSyncStatus(state, detail);
  }

  function withCanonicalSyncTimeout(promise, epoch) {
    return new Promise(function (resolve, reject) {
      const timer = setTimeout(function () {
        const err = new Error("canonical_live_sync_timeout");
        err.code = "canonical_live_sync_timeout";
        if (epoch === _hlmCanonicalSyncEpoch) {
          hlmTrace("hlm_canonical_sync_timeout", { epoch: epoch, ms: _hlmCanonicalSyncTimeoutMs });
        }
        reject(err);
      }, _hlmCanonicalSyncTimeoutMs);
      Promise.resolve(promise).then(
        function (v) {
          clearTimeout(timer);
          resolve(v);
        },
        function (e) {
          clearTimeout(timer);
          reject(e);
        }
      );
    });
  }

  function resolvedTradeLimitPrice() {
    const tl = $("hlmTradeLimitPrice");
    const raw = tl && tl.value ? String(tl.value).trim() : "";
    if (raw) return raw;
    const sp = $("hlmSimPrice");
    if (sp && sp.value && String(sp.value).trim()) return String(sp.value).trim();
    const prev = window.__HLM_LIVE_LAST_PREVIEW;
    const strat = prev && prev.strategy;
    if (strat && strat.limit_price != null && String(strat.limit_price).trim()) {
      return String(strat.limit_price).trim();
    }
    if (typeof window.__researchPreparedEntryLimitPrice === "function") {
      const fromChart = window.__researchPreparedEntryLimitPrice(focusSymbol());
      if (fromChart) return String(fromChart).trim();
    }
    return "";
  }

  var _hlmDragLive = {
    active: false,
    pending: false,
    role: null,
    sym: null,
    overlayId: null,
    confirmedPrice: null,
    displayPrice: null,
    overlayGuard: null,
    pendingCommandRef: null,
  };

  function liveDragPendingOwnedBy(commandRef) {
    if (commandRef == null) return _hlmDragLive.pendingCommandRef == null;
    return _hlmDragLive.pendingCommandRef === commandRef;
  }

  function clearLiveDragPresentationOwned(commandRef) {
    if (!liveDragPendingOwnedBy(commandRef)) return false;
    _hlmDragLive.active = false;
    _hlmDragLive.pending = false;
    _hlmDragLive.pendingCommandRef = null;
    clearLiveDragDatasetFlags();
    return true;
  }

  function hlmDragRoleToExitKinds(role) {
    const r = String(role || "");
    if (r === "hedge_close_25") return ["hedge_close_25_real", "hedge_close_25"];
    if (r === "hedge_open_50") return ["hedge_open_real", "hedge_open_50"];
    if (r === "re_hedge_50") return ["re_hedge_real", "re_hedge_50"];
    if (r === "long_limit") return ["long_limit_real", "long_limit_prepared"];
    if (r === "long_tp") return ["long_tp", "initial_long_tp"];
    if (r === "short_sl") return ["short_sl"];
    return [];
  }

  function beginNativeAmendOverlayGuard(sym, role, price, meta) {
    meta = meta || {};
    const symU = String(sym || focusSymbol() || "").toUpperCase();
    if (!symU || !role || price == null) return;
    const idn = window.__HLM_REAL_SESSION_IDENTITY || {};
    const prevSeq =
      _hlmDragLive.overlayGuard && _hlmDragLive.overlayGuard.sym === symU
        ? Number(_hlmDragLive.overlayGuard.amendSeq || 0)
        : 0;
    _hlmDragLive.overlayGuard = {
      sym: symU,
      role: String(role),
      overlayId: meta.overlayId ? String(meta.overlayId) : null,
      orderId: meta.orderId ? String(meta.orderId) : null,
      exitKind: meta.exitKind ? String(meta.exitKind) : null,
      tradeGeneration: idn.trade_generation,
      liveSetupId: idn.live_setup_id,
      amendSeq: prevSeq + 1,
      commandRef: meta.commandRef,
      requestedPrice: price,
      confirmedBaseline:
        _hlmDragLive.confirmedPrice != null && _hlmDragLive.confirmedPrice !== ""
          ? _hlmDragLive.confirmedPrice
          : null,
      outcome: "pending",
      confirmedPrice: null,
    };
  }

  function syncNativeAmendConfirmedBinding(role, confirmedPx) {
    if (confirmedPx == null || confirmedPx === "") return;
    const px = String(confirmedPx);
    if (role === "hedge_close_25") {
      window.__HLM_REAL_PARTIAL_TP_CONFIRMED_TRIGGER = px;
    } else if (role === "hedge_open_50") {
      window.__HLM_REAL_HEDGE_CONFIRMED_TRIGGER = px;
    } else if (role === "re_hedge_50") {
      window.__HLM_REAL_REHEDGE_CONFIRMED_TRIGGER = px;
    }
  }

  function noteLiveNativeAmendOutcome(opts) {
    opts = opts || {};
    const g = _hlmDragLive.overlayGuard;
    if (!g) return null;
    if (
      g.role === "hedge_close_25" &&
      g.commandRef !== undefined &&
      g.commandRef !== opts.commandRef
    ) {
      return g;
    }
    const symU = String(opts.symbol || g.sym || "").toUpperCase();
    if (symU && g.sym !== symU) return g;
    const ok = opts.ok === true;
    if (ok) {
      const px = opts.confirmed_price != null ? opts.confirmed_price : g.requestedPrice;
      g.outcome = "confirmed";
      g.confirmedPrice = px;
      g.requestedPrice = px;
      if (px != null) {
        _hlmDragLive.confirmedPrice = String(px);
        _hlmDragLive.displayPrice = px;
        syncNativeAmendConfirmedBinding(g.role, px);
      }
    } else if (opts.needs_reconcile === true || opts.uncertain === true) {
      g.outcome = "uncertain";
    } else {
      g.outcome = "rejected";
      const rev =
        opts.revert_price != null && opts.revert_price !== ""
          ? opts.revert_price
          : g.confirmedBaseline;
      if (rev != null) {
        g.confirmedPrice = rev;
        g.requestedPrice = rev;
        _hlmDragLive.displayPrice = rev;
        syncNativeAmendConfirmedBinding(g.role, rev);
      }
    }
    return g;
  }

  function getLiveNativeAmendOverlayGuard(sym) {
    const g = _hlmDragLive.overlayGuard;
    if (!g) return null;
    const symU = String(sym || "").toUpperCase();
    if (symU && g.sym !== symU) return null;
    const idn = window.__HLM_REAL_SESSION_IDENTITY || {};
    if (
      g.tradeGeneration != null &&
      idn.trade_generation != null &&
      Number(g.tradeGeneration) !== Number(idn.trade_generation)
    ) {
      _hlmDragLive.overlayGuard = null;
      return null;
    }
    if (g.liveSetupId && idn.live_setup_id && String(g.liveSetupId) !== String(idn.live_setup_id)) {
      _hlmDragLive.overlayGuard = null;
      return null;
    }
    return g;
  }

  function clearLiveNativeAmendOverlayGuardIfConverged(serverPrice, sym) {
    const g = getLiveNativeAmendOverlayGuard(sym);
    if (!g || g.outcome !== "confirmed" || g.confirmedPrice == null) return;
    if (priceNumericEqual(g.confirmedPrice, serverPrice)) {
      _hlmDragLive.overlayGuard = null;
    }
  }

  function clearLiveNativeAmendOverlayGuard() {
    _hlmDragLive.overlayGuard = null;
  }

  function liveDragBoxElementId(role) {
    if (role === "hedge_open_50") return "hlmHedgeOpenPx";
    if (role === "hedge_close_25") return "hlmHedgeTpPx";
    if (role === "re_hedge_50") return "hlmReHedgePx";
    if (role === "hedge_close_rest") return "hlmCloseRestPx";
    return null;
  }

  function formatLiveDragTradePrice(price, sym) {
    if (price == null || price === "") return "—";
    if (typeof window.__researchFormatTradePrice === "function") {
      const trade = window.__researchFormatTradePrice(price, sym);
      if (trade) return trade;
    }
    return fmtPrice(price, sym);
  }

  function readConfirmedDragPriceFromBox(role, sym) {
    if (role === "long_limit") {
      const tl = $("hlmTradeLimitPrice");
      return tl && tl.value ? String(tl.value).trim() : null;
    }
    const el = $(liveDragBoxElementId(role));
    return el && el.textContent && el.textContent !== "—" ? String(el.textContent).trim() : null;
  }

  function applyLiveDragDisplay(role, sym, price) {
    if (!role || price == null || price === "") return;
    const disp = formatLiveDragTradePrice(price, sym);
    if (role === "long_limit") {
      const tl = $("hlmTradeLimitPrice");
      const sp = $("hlmSimPrice");
      if (tl) {
        tl.value = disp;
        tl.dataset.hlmLiveDrag = "1";
      }
      if (sp) sp.value = disp;
      return;
    }
    const el = $(liveDragBoxElementId(role));
    if (el) {
      el.textContent = disp;
      el.dataset.hlmLiveDrag = "1";
    }
    if (role === "hedge_open_50") {
      scheduleCloseRestTriggerPreviewRefresh(sym, "hedge_open_drag");
    }
  }

  function clearLiveDragDatasetFlags() {
    ["hlmHedgeOpenPx", "hlmHedgeTpPx", "hlmReHedgePx", "hlmCloseRestPx"].forEach(function (id) {
      const el = $(id);
      if (el) delete el.dataset.hlmLiveDrag;
    });
    const tl = $("hlmTradeLimitPrice");
    if (tl) delete tl.dataset.hlmLiveDrag;
  }

  function hlmDragRejectMessage(errBody, errMsg) {
    const code = errBody && (errBody.error || errBody.reason);
    if (code === "trigger_already_crossed") {
      return "Hedge-Trigger muss unter dem aktuellen Last Price liegen.";
    }
    if (errBody && errBody.message) return String(errBody.message);
    if (errMsg) {
      const m = String(errMsg);
      if (m.indexOf("trigger_already_crossed") >= 0) {
        return "Hedge-Trigger muss unter dem aktuellen Last Price liegen.";
      }
      if (m.indexOf("stale preview revision") >= 0) {
        return "Preview-Revision veraltet — bitte erneut versuchen.";
      }
      return m.slice(0, 200);
    }
    return "Linienänderung abgelehnt.";
  }

  function showLiveDragRejectInBox(message) {
    const msg = message || "Linienänderung abgelehnt.";
    const ops = $("hlmOpsBlockers");
    if (ops) ops.textContent = msg;
    const vr = $("hlmLiveValidationReasons");
    if (vr) vr.textContent = msg;
  }

  function refreshLiveDragStartButton(validation) {
    const startBtn = $("hlmLiveStartBtn");
    if (!startBtn) return;
    if (_hlmDragLive.pending) {
      startBtn.disabled = true;
      startBtn.title = "LIVE-Preis wird bestätigt …";
      return;
    }
    if (validation && startBtn) {
      const allowed = hlmLiveStartButtonEnabled(validation);
      startBtn.disabled = !allowed;
    }
  }

  function resolveTradingDragRoleFromEvent(data) {
    const meta = data && data.metadata ? data.metadata : {};
    if (meta.hlm_trading_drag_role) return String(meta.hlm_trading_drag_role);
    const exitKind =
      meta.hlm_exit_kind ||
      (String(data.overlay_id || "").indexOf("long_limit_prepared") >= 0
        ? "long_limit_prepared"
        : String(data.overlay_id || "").indexOf("long_limit_real") >= 0
          ? "long_limit_real"
          : String(data.overlay_id || "").indexOf("hedge_open_real") >= 0
            ? "hedge_open_real"
            : "");
    if (exitKind === "long_limit_prepared" || exitKind === "long_limit_real") return "long_limit";
    if (exitKind === "hedge_open_real") return "hedge_open_50";
    if (exitKind === "long_tp") return "long_tp";
    if (exitKind === "short_sl") return "short_sl";
    if (String(data.overlay_id || "").indexOf(":hedge_close_25_real") >= 0) return "hedge_close_25";
    if (String(data.overlay_id || "").indexOf(":long_tp") >= 0) return "long_tp";
    if (String(data.overlay_id || "").indexOf(":short_sl") >= 0) return "short_sl";
    if (String(data.overlay_id || "").indexOf(":re_hedge_real") >= 0) return "re_hedge_50";
    if (String(data.overlay_id || "").indexOf(":hedge_close_rest_real") >= 0) return "hedge_close_rest";
    const action = String(meta.hedge_action || "");
    if (action === "hedge_open_50") return "hedge_open_50";
    if (action === "re_hedge_50") return "re_hedge_50";
    if (action === "hedge_close_25") return "hedge_close_25";
    if (action === "hedge_close_rest") return "hedge_close_rest";
    return null;
  }

  function beginLiveDragPriceDisplay(opts) {
    opts = opts || {};
    const sym = String(opts.sym || focusSymbol() || "").toUpperCase();
    const role = opts.role;
    if (!role || !sym) return;
    const confirmed =
      opts.confirmedPrice != null && opts.confirmedPrice !== ""
        ? String(opts.confirmedPrice)
        : readConfirmedDragPriceFromBox(role, sym);
    _hlmDragLive.active = true;
    _hlmDragLive.pending = false;
    _hlmDragLive.role = role;
    _hlmDragLive.sym = sym;
    _hlmDragLive.overlayId = opts.overlayId || null;
    _hlmDragLive.confirmedPrice = confirmed;
    _hlmDragLive.displayPrice = opts.price != null ? opts.price : confirmed;
    clearLiveDragDatasetFlags();
    if (_hlmDragLive.displayPrice != null) applyLiveDragDisplay(role, sym, _hlmDragLive.displayPrice);
    refreshLiveDragStartButton(window.__HLM_LIVE_LAST_VALIDATION);
  }

  function updateLiveDragPriceDisplay(sym, role, price) {
    const symU = String(sym || focusSymbol() || "").toUpperCase();
    const r = role || _hlmDragLive.role;
    if (!r || !symU || price == null) return;
    if (!_hlmDragLive.active) beginLiveDragPriceDisplay({ sym: symU, role: r, price: price });
    _hlmDragLive.displayPrice = price;
    applyLiveDragDisplay(r, symU, price);
  }

  function setLiveDragPending(sym, role, price, meta) {
    const symU = String(sym || focusSymbol() || "").toUpperCase();
    if (role && (!_hlmDragLive.active || _hlmDragLive.role !== role)) {
      beginLiveDragPriceDisplay({ sym: symU, role: role, price: price, overlayId: meta && meta.overlayId });
    }
    _hlmDragLive.pending = true;
    _hlmDragLive.active = true;
    if (meta && meta.overlayId) {
      _hlmDragLive.overlayId = String(meta.overlayId);
    }
    if (price != null) {
      _hlmDragLive.displayPrice = price;
      applyLiveDragDisplay(_hlmDragLive.role || role, symU, price);
    }
    if (meta && meta.commandRef !== undefined) {
      _hlmDragLive.pendingCommandRef = meta.commandRef;
    }
    beginNativeAmendOverlayGuard(symU, role, price, meta || {});
    setLiveSyncStatus("busy", "Aktualisierung läuft …");
    refreshLiveDragStartButton(window.__HLM_LIVE_LAST_VALIDATION);
  }

  function confirmLiveDragPriceDisplay(prev, val, commandRef) {
    const dragRole = _hlmDragLive.role;
    const dragSym = _hlmDragLive.sym || focusSymbol();
    if (!clearLiveDragPresentationOwned(commandRef)) return;
    if (dragRole === "hedge_open_50") {
      scheduleCloseRestTriggerPreviewRefresh(dragSym, "hedge_open_drag_confirm");
    }
    reconcileLiveSyncUiFromPreview({ preview: prev, validation: val });
    refreshLiveDragStartButton(window.__HLM_LIVE_LAST_VALIDATION);
  }

  function finishHlmExitDragSyncUi(opts) {
    opts = opts || {};
    if (!clearLiveDragPresentationOwned(opts.commandRef)) return;
    if (_hlmDragLive.role === "hedge_open_50" && !opts.error) {
      scheduleCloseRestTriggerPreviewRefresh(_hlmDragLive.sym || focusSymbol(), "hlm_exit_drag_confirm");
    }
    if (opts.error) {
      setLiveSyncStatus("error", String(opts.error).slice(0, 200));
    } else if (opts.preview || opts.validation) {
      reconcileLiveSyncUiFromPreview({
        preview: opts.preview,
        validation: opts.validation,
        force: true,
      });
    } else {
      reconcileLiveSyncUiFromPreview({ force: true });
    }
    refreshLiveDragStartButton(window.__HLM_LIVE_LAST_VALIDATION);
  }

  function rejectLiveDragPriceDisplay(message, revertPrice, sym, commandRef) {
    if (!liveDragPendingOwnedBy(commandRef) && commandRef !== undefined) return;
    const symU = String(sym || _hlmDragLive.sym || focusSymbol() || "").toUpperCase();
    const role = _hlmDragLive.role;
    const back = revertPrice != null && revertPrice !== "" ? revertPrice : _hlmDragLive.confirmedPrice;
    if (role && back != null) applyLiveDragDisplay(role, symU, back);
    showLiveDragRejectInBox(message);
    clearLiveDragPresentationOwned(commandRef);
    setLiveSyncStatus("error", message || "Linienänderung abgelehnt.");
    refreshLiveDragStartButton(window.__HLM_LIVE_LAST_VALIDATION);
  }

  function isLiveDragUiLockActive() {
    return _hlmDragLive.active === true || _hlmDragLive.pending === true;
  }

  function buildLivePreparePayload(sym, opts) {
    opts = opts || {};
    const tradeFieldsOnly =
      opts.trade_fields_only === true ||
      (opts.trade_fields_only !== false && getOperatorUiMode(sym) !== "sim");
    const ot = tradeFieldsOnly
      ? ($("hlmTradeEntryType") && $("hlmTradeEntryType").value) || "Market"
      : ($("hlmTradeEntryType") && $("hlmTradeEntryType").value) ||
        ($("hlmSimOrderType") && $("hlmSimOrderType").value) ||
        "Market";
    const qty = tradeFieldsOnly
      ? ($("hlmTradeQty") && $("hlmTradeQty").value) || ""
      : ($("hlmTradeQty") && $("hlmTradeQty").value) ||
        ($("hlmSimQty") && $("hlmSimQty").value) ||
        "";
    const px = resolvedTradeLimitPrice();
    const structural = opts.structural === true;
    const payload = {
      symbol: sym || focusSymbol(),
      primary_side: getTradeDirection(sym || focusSymbol()).toLowerCase(),
      planned_long_qty: qty,
      entry_type: ot || "Market",
      force_refresh: structural,
    };
    if (String(ot).toLowerCase() === "limit" && px) payload.limit_price = px;
    const offTrim = readCloseRestOffsetFromTradingBox();
    if (offTrim) {
      payload.close_rest_offset_pct = offTrim;
    }
    return payload;
  }

  function readCloseRestOffsetFromTradingBox() {
    const offIn = $("hlmCloseRestOffsetPct");
    if (!offIn) return "";
    return String(offIn.value || "").trim();
  }

  function closeRestOffsetFromPayload(payload) {
    if (payload && payload.close_rest_offset) return payload.close_rest_offset;
    return window.__HLM_LAST_CLOSE_REST_OFFSET || null;
  }

  function readHedgeOpenPxFromTradingBox() {
    const el = $("hlmHedgeOpenPx");
    if (!el || !el.textContent) return null;
    const t = String(el.textContent).trim();
    if (!t || t === "—" || t.indexOf("fehlt") >= 0) return null;
    return t;
  }

  function normalizePxForCompare(price, sym) {
    if (price == null || price === "") return "";
    if (typeof window.__researchFormatTradePrice === "function") {
      const t = window.__researchFormatTradePrice(price, sym);
      if (t) return String(t).trim();
    }
    return String(price).trim().replace(",", ".");
  }

  function closeRestTriggerDriftsFromHedgeBox(off, sym) {
    if (!off || !off.trigger_preview || !off.hedge_open_price) return false;
    const box = readHedgeOpenPxFromTradingBox();
    if (!box) return false;
    return normalizePxForCompare(box, sym) !== normalizePxForCompare(off.hedge_open_price, sym);
  }

  function paintCloseRestTriggerPreview(off, sym) {
    const prevEl = $("hlmCloseRestTriggerPreview");
    const errEl = $("hlmCloseRestOffsetError");
    if (errEl) {
      if (off && off.ok === false && off.error) {
        errEl.hidden = false;
        errEl.textContent = "Close Rest %: " + String(off.error).replace(/_/g, " ");
      } else {
        errEl.hidden = true;
        errEl.textContent = "";
      }
    }
    if (!prevEl) return;
    const signedEl = $("hlmCloseRestSignedPctPreview");
    if (signedEl) {
      if (off && off.signed_percent_display != null && off.signed_percent_display !== "") {
        signedEl.textContent = String(off.signed_percent_display) + "%";
      } else if (off && off.signed_percent != null) {
        signedEl.textContent = String(off.signed_percent) + "%";
      } else {
        signedEl.textContent = "—";
      }
    }
    if (off && off.trigger_preview) {
      if (closeRestTriggerDriftsFromHedgeBox(off, sym)) {
        scheduleCloseRestTriggerPreviewRefresh(sym || focusSymbol(), "hedge_open_drift");
        return;
      }
      prevEl.textContent = fmtPrice(off.trigger_preview, sym);
      return;
    }
    const openPx = readHedgeOpenPxFromTradingBox();
    if (openPx) {
      scheduleCloseRestTriggerPreviewRefresh(sym || focusSymbol(), "missing_trigger");
      return;
    }
    if (off && off.reason === "missing_hedge_open_line") {
      prevEl.textContent = "— (Hedge Open fehlt)";
      return;
    }
    prevEl.textContent = "—";
  }

  function scheduleCloseRestTriggerPreviewRefresh(sym, reason) {
    if (!livePreviewEnabled()) return;
    clearTimeout(_hlmCloseRestTriggerTimer);
    _hlmCloseRestTriggerTimer = setTimeout(function () {
      void refreshCloseRestTriggerPreview(sym || focusSymbol(), reason);
    }, reason === "hedge_open_drag" ? 60 : 120);
  }

  async function refreshCloseRestTriggerPreview(sym, reason) {
    if (!livePreviewEnabled()) return null;
    const symU = String(sym || focusSymbol()).toUpperCase();
    const openPx = readHedgeOpenPxFromTradingBox();
    if (!openPx) return null;
    const offset = readCloseRestOffsetFromTradingBox();
    if (!offset) {
      paintCloseRestTriggerPreview({ ok: false, error: "close_rest_offset_required" }, symU);
      return null;
    }
    if (_hlmCloseRestTriggerInflight) return _hlmCloseRestTriggerInflight;
    const req = sendJson("/api/research/hlm/live/close_rest/trigger_preview", "POST", {
      symbol: symU,
      hedge_open_price: openPx,
      close_rest_offset_pct: offset,
    }).then(function (body) {
      if (body && body.close_rest_offset) {
        window.__HLM_LAST_CLOSE_REST_OFFSET = body.close_rest_offset;
        paintCloseRestTriggerPreview(body.close_rest_offset, symU);
      }
      return body;
    });
    _hlmCloseRestTriggerInflight = req.finally(function () {
      if (_hlmCloseRestTriggerInflight === req) _hlmCloseRestTriggerInflight = null;
    });
    return _hlmCloseRestTriggerInflight;
  }

  function liveSetupIdFromStatusData(data) {
    if (!data) return "";
    if (data.live_setup_id) return String(data.live_setup_id);
    const hs = data.hedge_setup_id ? String(data.hedge_setup_id) : "";
    if (!hs) return "";
    return hs.endsWith("-live") ? hs : hs + "-live";
  }

  function pickAuthoritativeStatusLine(statusData, hedgeAction) {
    const lines = (statusData && statusData.lines) || [];
    const sym = String((statusData && statusData.symbol) || focusSymbol() || "").toUpperCase();
    const gen =
      (statusData && statusData.exit_levels && statusData.exit_levels.trade_generation) ||
      (statusData && statusData.trade_generation);
    const setupBase = String((statusData && statusData.hedge_setup_id) || "").replace(/-live$/, "");
    const bound = lines.filter(function (row) {
      if (!row || row.hedge_action !== hedgeAction) return false;
      if (!row.exchange_order_id) return false;
      if (row.symbol && String(row.symbol).toUpperCase() !== sym) return false;
      if (row.hedge_setup_id && setupBase) {
        const rowSetup = String(row.hedge_setup_id).replace(/-live$/, "");
        if (rowSetup !== setupBase) return false;
      }
      return true;
    });
    if (!bound.length) return null;
    if (bound.length === 1) return bound[0];
    bound.sort(function (a, b) {
      const ga = a.generation != null ? Number(a.generation) : 0;
      const gb = b.generation != null ? Number(b.generation) : 0;
      if (gb !== ga) return gb - ga;
      const la = String(a.live_line_ref || "");
      const lb = String(b.live_line_ref || "");
      return lb.localeCompare(la);
    });
    const picked = bound[0];
    if (gen != null && bound.length > 1) {
      const withGen = bound.filter(function (r) {
        return r.generation != null && Number(r.generation) === Number(gen);
      });
      if (withGen.length === 1) return withGen[0];
    }
    return picked;
  }

  function mapExecutionStatusLabel(st) {
    const u = String(st || "").toUpperCase();
    if (!u || u === "DRAFT") return "vorbereitet";
    if (u === "REPLACING") return "wird aktualisiert";
    if (u === "FILLED") return "ausgeführt";
    if (u === "ACTIVE") return "aktiv";
    if (u === "UNKNOWN") return "unbekannt";
    if (u === "REJECTED") return "abgelehnt";
    return u;
  }

  function hlmLifecycleQtyPositive(val) {
    if (val == null || String(val).trim() === "") return false;
    const n = Number(val);
    return Number.isFinite(n) ? n > 0 : true;
  }

  function hedgeOpenTradingBoxOrderQty(lc, auth) {
    lc = lc || {};
    const st = String((auth && auth.execution_status) || "").toUpperCase();
    if (st === "FILLED") {
      return lc.hedge_cum_filled_qty;
    }
    if (hlmLifecycleQtyPositive(lc.hedge_cum_filled_qty)) return lc.hedge_cum_filled_qty;
    if (lc.hedge_submitted_qty != null && String(lc.hedge_submitted_qty).trim() !== "") {
      return lc.hedge_submitted_qty;
    }
    return null;
  }

  function mergeTradingBoxCardsWithAuthoritativeStatus(prev, sym) {
    const statusData = window.__HLM_LAST_STATUS_SNAPSHOT;
    if (!statusData || statusData.mode !== "REAL_ACTIVE") return;
    const lc = statusData.hedge_lifecycle_p1hfg || {};
    const roles = [
      {
        action: "hedge_open_50",
        pxId: "hlmHedgeOpenPx",
        stId: "hlmHedgeOpenSt",
        qtyId: "hlmHedgeOpenQty",
        lcQty: null,
        fillPx: lc.hedge_avg_fill_price,
      },
      {
        action: "hedge_close_25",
        pxId: "hlmHedgeTpPx",
        stId: "hlmHedgeTpSt",
        qtyId: "hlmHedgeTpQty",
        lcQty: lc.tp_submitted_qty || lc.tp_filled_qty,
        fillPx: lc.tp_avg_fill_price,
      },
      {
        action: "re_hedge_50",
        pxId: "hlmReHedgePx",
        stId: "hlmReHedgeSt",
        qtyId: "hlmReHedgeQty",
        lcQty: lc.rehedge_submitted_qty || lc.rehedge_filled_qty,
        fillPx: lc.rehedge_avg_fill_price,
      },
    ];
    roles.forEach(function (role) {
      const auth = pickAuthoritativeStatusLine(statusData, role.action);
      const prevLine = (prev && prev.action_lines || []).find(function (l) {
        return l && l.hedge_action === role.action;
      });
      const useAuth = !!(auth && auth.exchange_order_id);
      const pxEl = $(role.pxId);
      const stEl = $(role.stId);
      const qtyEl = $(role.qtyId);
      if (useAuth && pxEl) {
        const trig = auth.exchange_trigger_price;
        if (trig != null && trig !== "") {
          pxEl.textContent = fmtPrice(trig, sym);
          if (
            prevLine &&
            prevLine.trigger_price_exchange &&
            !priceNumericEqual(prevLine.trigger_price_exchange, trig)
          ) {
            pxEl.title =
              "Exchange " + fmtPrice(trig, sym) + " · Preview " + fmtPrice(prevLine.trigger_price_exchange, sym);
          } else {
            pxEl.removeAttribute("title");
          }
        }
      } else if (!useAuth && prevLine && pxEl) {
        const canon = canonicalPreviewLineExchangePrice(prevLine);
        if (canon != null) pxEl.textContent = fmtPrice(canon, sym);
      }
      if (useAuth && stEl) {
        stEl.textContent = mapExecutionStatusLabel(auth.execution_status);
      } else if (!useAuth && prevLine && stEl) {
        stEl.textContent = mapExecutionStatusLabel(prevLine.exchange_status);
      } else if (!useAuth && !prevLine && stEl) {
        stEl.textContent = "nicht zugewiesen";
      }
      if (qtyEl && useAuth) {
        let displayQty = role.lcQty;
        if (role.action === "hedge_open_50") {
          displayQty = hedgeOpenTradingBoxOrderQty(lc, auth);
        }
        if (displayQty != null && String(displayQty).trim() !== "" && hlmLifecycleQtyPositive(displayQty)) {
          qtyEl.textContent = String(displayQty);
        }
      }
      if (useAuth && role.fillPx != null && String(role.fillPx).trim() !== "" && stEl) {
        const cur = stEl.textContent || "";
        if (String(auth.execution_status || "").toUpperCase() === "FILLED") {
          stEl.title = "Fill " + fmtPrice(role.fillPx, sym);
        } else {
          stEl.title = cur;
        }
      }
    });
  }

  function applyCloseRestOffsetUi(payload) {
    const prev = payload && payload.preview;
    const strat = (prev && prev.strategy) || {};
    const off = closeRestOffsetFromPayload(payload);
    const sym = (prev && prev.symbol) || focusSymbol();
    const offIn = $("hlmCloseRestOffsetPct");
    if (offIn && !offIn.dataset.userEditing) {
      if (strat.close_rest_offset_pct != null && String(strat.close_rest_offset_pct).trim() !== "") {
        offIn.value = String(strat.close_rest_offset_pct);
      }
    }
    paintCloseRestTriggerPreview(off, sym);
  }

  const TB_V2_DOM = {
    hedge_open_50: { px: "hlmHedgeOpenPx", qty: "hlmHedgeOpenQty", st: "hlmHedgeOpenSt" },
    hedge_close_25: { px: "hlmHedgeTpPx", qty: "hlmHedgeTpQty", st: "hlmHedgeTpSt" },
    re_hedge_50: { px: "hlmReHedgePx", qty: "hlmReHedgeQty", st: "hlmReHedgeSt" },
    hedge_close_rest: {
      px: "hlmCloseRestPx",
      qty: "hlmCloseRestQty",
      st: "hlmCloseRestSt",
      card: "hlmCloseRestCard",
    },
  };

  function tradingBoxV2DragSkipMap() {
    const skip = {};
    if (!isLiveDragUiLockActive() || !_hlmDragLive.role) return skip;
    const role = String(_hlmDragLive.role || "");
    if (role === "hedge_open_50") skip.hedge_open_50 = true;
    if (role === "hedge_close_25") skip.hedge_close_25 = true;
    if (role === "re_hedge_50") skip.re_hedge_50 = true;
    if (role === "hedge_close_rest") skip.hedge_close_rest = true;
    if (role === "long_limit") skip.long_limit = true;
    return skip;
  }

  function clearTradingBoxV2Card(action, sym) {
    const map = TB_V2_DOM[action];
    if (!map) return;
    if (map.card) {
      const wrap = $(map.card);
      if (wrap) wrap.hidden = action === "hedge_close_rest";
    }
    const pxEl = $(map.px);
    if (pxEl) {
      pxEl.textContent = "—";
      pxEl.removeAttribute("title");
    }
    const qtyEl = $(map.qty);
    if (qtyEl) qtyEl.textContent = "—";
    const stEl = $(map.st);
    if (stEl) {
      stEl.textContent = "—";
      stEl.removeAttribute("title");
    }
  }

  function paintTradingBoxV2(tbv2, opts) {
    if (!tbv2 || !tbv2.cards) return;
    opts = opts || {};
    const skip = opts.skip || {};
    const sym = String(opts.symbol || focusSymbol() || "").toUpperCase();
    window.__HLM_LAST_TRADING_BOX_V2 = tbv2;
    Object.keys(TB_V2_DOM).forEach(function (action) {
      if (skip[action]) return;
      const map = TB_V2_DOM[action];
      const card = tbv2.cards[action];
      if (!card || card.visible === false) {
        clearTradingBoxV2Card(action, sym);
        return;
      }
      if (map.card) {
        const wrap = $(map.card);
        if (wrap) wrap.hidden = false;
      }
      const pxEl = $(map.px);
      if (pxEl) {
        if (card.trigger_price != null && String(card.trigger_price).trim() !== "") {
          pxEl.textContent = fmtPrice(card.trigger_price, sym);
          pxEl.removeAttribute("title");
        } else {
          pxEl.textContent = "—";
        }
      }
      const qtyEl = $(map.qty);
      if (qtyEl) {
        qtyEl.textContent =
          card.remaining_qty != null && String(card.remaining_qty).trim() !== ""
            ? String(card.remaining_qty)
            : "—";
      }
      const stEl = $(map.st);
      if (stEl) {
        stEl.textContent =
          card.status != null && String(card.status).trim() !== "" ? String(card.status) : "—";
        if (card.defer_reason && String(card.defer_reason).trim() !== "") {
          stEl.title = String(card.defer_reason).replace(/_/g, " ");
        } else {
          stEl.removeAttribute("title");
        }
      }
    });
  }

  function applyTradingBoxV2FromPayload(payload) {
    if (!v2ChartDashboardIntegrationEnabled() || !payload) return;
    const tb = payload.trading_box_v2;
    if (!tb) return;
    paintTradingBoxV2(tb, { skip: tradingBoxV2DragSkipMap(), symbol: payload.symbol || focusSymbol() });
  }

  function applyOperatorPanelV2Extensions(data) {
    if (!v2ChartDashboardIntegrationEnabled() || !data) return;
    const op = data.operator_panel_v2;
    if (!op) return;
    const hps = op.hedge_panel_status || data.hedge_panel_status;
    if (hps && hps.close_rest_trading_box) {
      paintCloseRestTradingBoxCard(hps);
    }
    const ts = $("hlmTradingStatus");
    if (ts && hps && hps.primary_label && window.__HLM_REAL_SESSION_ACTIVE) {
      ts.textContent = hps.primary_label;
    }
    const beEl = $("hlmBreakEven");
    const bev = (op.pnl && op.pnl.break_even) || (op.combined_be && op.combined_be.price);
    if (beEl && bev != null && bev !== "" && !window.__HLM_PENDING_ENTRY_SESSION) {
      beEl.textContent = fmtBePrice(bev, focusSymbol());
      beEl.classList.remove("hlm-pnl-pos", "hlm-pnl-neg");
      beEl.classList.add("hlm-be-val");
    }
  }

  function noteV2ChartResetWatermark(sym, body) {
    if (!v2ChartDashboardIntegrationEnabled() || !body) return;
    const cr = body.chart_reset_v2;
    if (!cr || cr.client_revision_watermark == null) return;
    const symU = String(sym || focusSymbol() || "").toUpperCase();
    const wm = Number(cr.client_revision_watermark);
    if (!Number.isFinite(wm)) return;
    const snapWm = hlmPreviewRevisionReadGlobals(symU);
    _hlmPreviewRevision[symU] = wm;
    window.__HLM_V2_CLIENT_REVISION_WATERMARK = wm;
    window.__HLM_LIVE_PREVIEW_REVISION = wm;
    if (snapWm) {
      hlmEmitPreviewRevisionWrite(
        Object.assign(snapWm, {
          source_file: "hlm_hedge_manager_v1.js",
          source_function: "noteV2ChartResetWatermark",
          incoming_revision: wm,
          acceptance_result: "v2_chart_reset_watermark",
          resulting_global_revision: window.__HLM_LIVE_PREVIEW_REVISION,
          resulting_watermark: hlmPreviewRevisionWatermark(symU),
        })
      );
    }
  }

  function paintCloseRestTradingBoxCard(panel) {
    const card = $("hlmCloseRestCard");
    const pxEl = $("hlmCloseRestPx");
    const qtyEl = $("hlmCloseRestQty");
    const stEl = $("hlmCloseRestSt");
    const box = panel && panel.close_rest_trading_box;
    if (!card || !pxEl || !stEl) return;
    card.hidden = false;
    if (!box || box.visible === false) {
      return;
    }
    const sym = focusSymbol();
    pxEl.textContent =
      box.trigger_price != null && String(box.trigger_price).trim() !== ""
        ? fmtPrice(box.trigger_price, sym)
        : "—";
    if (qtyEl) {
      qtyEl.textContent =
        box.remaining_qty != null && String(box.remaining_qty).trim() !== "" ? String(box.remaining_qty) : "—";
    }
    stEl.textContent = box.status_label_de || "—";
    if (box.defer_reason && String(box.defer_reason).trim() !== "") {
      stEl.title = String(box.defer_reason).replace(/_/g, " ");
    } else {
      stEl.removeAttribute("title");
    }
  }

  function renderTradingBoxFromPreview(prev, val) {
    if (!prev) return;
    const sym = String(prev.symbol || focusSymbol() || "").toUpperCase();
    const strat = prev.strategy || {};
    hydrateRealOperatorFieldsFromStrategy(strat);
    const skipOpen = isLiveDragUiLockActive() && _hlmDragLive.role === "hedge_open_50";
    const skipTp = isLiveDragUiLockActive() && _hlmDragLive.role === "hedge_close_25";
    const skipReHedge = isLiveDragUiLockActive() && _hlmDragLive.role === "re_hedge_50";
    const skipCloseRest = isLiveDragUiLockActive() && _hlmDragLive.role === "hedge_close_rest";
    const skipLimit = isLiveDragUiLockActive() && _hlmDragLive.role === "long_limit";
    const ot = String(strat.entry_type || "Market");
    const te = $("hlmTradeEntryType");
    const tq = $("hlmTradeQty");
    const tl = $("hlmTradeLimitPrice");
    const entryDrift = entryFieldsDriftFromStrategy(strat);
    const skipEntryFields = entryFieldSyncPending() || entryDrift;
    if (entryDrift && !entryFieldSyncPending()) {
      markEntrySyncPending();
      scheduleCanonicalLiveSync(sym, "entry_field_drift");
    }
    if (te && !te.dataset.userEditing && !skipEntryFields) te.value = ot === "Limit" ? "Limit" : "Market";
    if (
      tq &&
      !tq.dataset.userEditing &&
      !skipEntryFields &&
      !tq.dataset.hlmQtyClearedByUser &&
      isRealTradeQtyUninitialized(tq)
    ) {
      tq.value = strat.planned_long_qty || "";
    }
    if (tl && !tl.dataset.userEditing && !skipLimit && !skipEntryFields) {
      const lp =
        strat.limit_price != null
          ? String(strat.limit_price)
          : typeof window.__researchPreparedEntryLimitPrice === "function"
            ? window.__researchPreparedEntryLimitPrice(sym)
            : "";
      if (lp) tl.value = lp;
    }
    const offIn = $("hlmCloseRestOffsetPct");
    if (offIn && !offIn.dataset.userEditing && strat.close_rest_offset_pct != null) {
      offIn.value = String(strat.close_rest_offset_pct);
    }
    const lines = prev.action_lines || [];
    function findLastLine(action) {
      for (let i = lines.length - 1; i >= 0; i--) {
        if (lines[i] && lines[i].hedge_action === action) return lines[i];
      }
      return null;
    }
    const openL = findLastLine("hedge_open_50");
    const tpL = findLastLine("hedge_close_25");
    const q0 = Number(strat.planned_long_qty || 0);
    const fmtQ = function (frac) {
      if (!Number.isFinite(q0) || q0 <= 0) return "—";
      return String(Math.floor(q0 * frac));
    };
    const reL = findLastLine("re_hedge_50");
    const crL = findLastLine("hedge_close_rest");
    const pxEl = function (id, line) {
      const el = $(id);
      if (!el) return;
      const canon = canonicalPreviewLineExchangePrice(line);
      el.textContent = canon != null ? fmtPrice(canon, sym) : "—";
      if (line && line.trigger_price_exchange && line.exchange_trigger_price) {
        if (!priceNumericEqual(line.trigger_price_exchange, line.exchange_trigger_price)) {
          el.title =
            "Preview " +
            fmtPrice(line.trigger_price_exchange, sym) +
            " · Exchange " +
            fmtPrice(line.exchange_trigger_price, sym);
        } else {
          el.removeAttribute("title");
        }
      } else {
        el.removeAttribute("title");
      }
    };
    if (!skipOpen) pxEl("hlmHedgeOpenPx", openL);
    if (!skipTp) pxEl("hlmHedgeTpPx", tpL);
    if (!skipOpen && openL) {
      scheduleCloseRestTriggerPreviewRefresh(sym, "trading_box_hedge_open");
    }
    const oq = $("hlmHedgeOpenQty");
    if (oq) oq.textContent = fmtQ(0.5);
    const tqEl = $("hlmHedgeTpQty");
    if (tqEl) tqEl.textContent = fmtQ(0.25);
    const rqEl = $("hlmReHedgeQty");
    if (rqEl) rqEl.textContent = reL ? fmtQ(0.25) : "—";
    if (!skipReHedge) pxEl("hlmReHedgePx", reL);
    const crCard = $("hlmCloseRestCard");
    if (crCard) crCard.hidden = false;
    if (crL) {
      if (!skipCloseRest) pxEl("hlmCloseRestPx", crL);
      const crQty = $("hlmCloseRestQty");
      if (crQty) {
        const planned =
          crL.planned_qty != null
            ? String(crL.planned_qty)
            : crL.qty != null
              ? String(crL.qty)
              : fmtQ(0.25);
        crQty.textContent = planned;
      }
    }
    const st = function (id, line) {
      const el = $(id);
      if (!el) return;
      if (!line) {
        el.textContent = "nicht zugewiesen";
        return;
      }
      const ex = line.exchange_status;
      const realLive = window.__HLM_REAL_SESSION_ACTIVE === true;
      if (!realLive && (ex === "REPLACING" || ex === "ACTIVE")) {
        el.textContent = "vorbereitet";
        return;
      }
      el.textContent = ex && ex !== "DRAFT" ? String(ex) : "vorbereitet";
    };
    st("hlmHedgeOpenSt", openL);
    st("hlmHedgeTpSt", tpL);
    st("hlmReHedgeSt", reL);
    st("hlmCloseRestSt", crL);
    if (v2ChartDashboardIntegrationEnabled() && window.__HLM_LAST_TRADING_BOX_V2) {
      paintTradingBoxV2(window.__HLM_LAST_TRADING_BOX_V2, {
        skip: tradingBoxV2DragSkipMap(),
        symbol: sym,
      });
    } else {
      mergeTradingBoxCardsWithAuthoritativeStatus(prev, sym);
    }
    if (
      isLiveDragUiLockActive() &&
      _hlmDragLive.displayPrice != null &&
      _hlmDragLive.role
    ) {
      applyLiveDragDisplay(_hlmDragLive.role, sym, _hlmDragLive.displayPrice);
    }
    const ops = $("hlmOpsBlockers");
    if (ops && val && !isLiveDragUiLockActive()) {
      const parts = [];
      if (val.display_reasons && val.display_reasons.length) parts.push(val.display_reasons.join(" · "));
      else {
        if (val.exchange_blockers && val.exchange_blockers.length) parts.push(val.exchange_blockers.join(", "));
        if (val.policy_blockers && val.policy_blockers.length) parts.push(val.policy_blockers.join(", "));
        if (val.real_arm_blockers && val.real_arm_blockers.length) parts.push(val.real_arm_blockers.join(", "));
      }
      ops.textContent = parts.length ? parts.join(" · ") : val.valid ? "Keine Blocker" : "Setup unvollständig";
    }
    const ts = $("hlmTradingStatus");
    if (ts) {
      if (window.__HLM_REAL_SESSION_ACTIVE) ts.textContent = "REAL aktiv";
      else if (window.__HLM_PENDING_ENTRY_SESSION) ts.textContent = "REAL Entry ausstehend";
      else if (val && val.valid) ts.textContent = "Bereit für START";
      else if (prev.execution_locked) ts.textContent = "Vorbereitet";
      else ts.textContent = "Entwurf";
    }
  }

  function schedulePreviewExchangeSync(sym, reason) {
    scheduleCanonicalLiveSync(sym, reason);
  }

  function scheduleCanonicalLiveSync(sym, reason) {
    if (!livePreviewEnabled()) return;
    if (
      _hlmCanonicalSyncQtyBlocked &&
      (reason === "entry_field_drift" || reason === "entry_field" || String(reason || "").indexOf("entry_blur_") === 0)
    ) {
      return;
    }
    clearTimeout(_hlmCanonicalSyncTimer);
    _hlmCanonicalSyncTimer = setTimeout(function () {
      runCanonicalLiveSync(sym || focusSymbol(), reason);
    }, 420);
  }

  async function runCanonicalLiveSyncWorker(symU, reason, epoch, ctx) {
    epoch = epoch != null ? epoch : _hlmCanonicalSyncEpoch;
    hlmTrace("hlm_canonical_sync_start", {
      symbol: symU,
      reason: reason || "",
      epoch: epoch,
      real_active: !!window.__HLM_REAL_SESSION_ACTIVE,
    });
    if (epoch === _hlmCanonicalSyncEpoch) {
      applyCanonicalSyncStatus(epoch, "busy");
    }
    const t0 = typeof performance !== "undefined" ? performance.now() : Date.now();
    try {
      if (window.__HLM_REAL_SESSION_ACTIVE || window.__HLM_PENDING_ENTRY_SESSION) {
        const light = await refreshLivePreview(symU, {
          finalize: "light",
          _previewMutationInternal: true,
        });
        const syncUi = syncStatusFromPreview(light && light.preview, light && light.validation);
        applyCanonicalSyncStatus(epoch, syncUi.state || "ok", syncUi.detail);
        hlmTrace("hlm_canonical_sync_terminal", {
          symbol: symU,
          epoch: epoch,
          phase: "real_active_light",
          state: syncUi.state || "ok",
          ms: (typeof performance !== "undefined" ? performance.now() : Date.now()) - t0,
        });
        return {
          acceptBody: light && light.preview ? light : null,
          acceptSource: "canonical_real_active_light",
          render: epoch === _hlmCanonicalSyncEpoch,
          syncUi: syncUi,
          body: light,
          post_accept_refresh_real_light: true,
        };
      }
      const prepPayload = buildLivePreparePayload(symU, { trade_fields_only: true });
      const qtyTrim = String(prepPayload.planned_long_qty || "").trim();
      if (!qtyTrim) {
        const tq = $("hlmTradeQty");
        const qtyReason =
          tq && tq.dataset.hlmQtyClearedByUser === "1"
            ? "invalid_planned_long_qty"
            : isRealTradeQtyUninitialized(tq)
              ? "real_trade_qty_missing"
              : "invalid_planned_long_qty";
        _hlmCanonicalSyncQtyBlocked = true;
        const blockedVal = {
          valid: false,
          structural_valid: false,
          entry_valid: false,
          hedge_valid: false,
          ready_for_start: false,
          entry_reasons: [qtyReason],
          display_reasons: [qtyReason],
        };
        window.__HLM_LIVE_LAST_VALIDATION = blockedVal;
        if (livePreviewPresentationPayloadSafe(symU, { validation: blockedVal })) {
          renderLivePreviewState({ validation: blockedVal });
        }
        applyCanonicalSyncStatus(epoch, "error", "REAL Menge fehlt");
        hlmTrace("hlm_canonical_sync_terminal", {
          symbol: symU,
          epoch: epoch,
          phase: "qty_missing",
          state: "error",
        });
        return { ok: false, error: "real_trade_qty_missing", validation: blockedVal };
      }
      const prep = await sendJson("/api/research/hlm/live/preview/prepare", "POST", prepPayload);
      if (!prep || prep.ok === false) {
        const msg =
          (prep && (prep.message || prep.error || prep.reason)) || "LIVE prepare fehlgeschlagen";
        applyCanonicalSyncStatus(epoch, "error", msg);
        hlmTrace("hlm_canonical_sync_terminal", {
          symbol: symU,
          epoch: epoch,
          phase: "prepare_failed",
          state: "error",
          message: msg,
        });
        return prep;
      }
      const body = await sendJson("/api/research/hlm/live/preview/sync", "POST", { symbol: symU });
      if (!body || body.ok === false) {
        const msg = (body && (body.error || body.message)) || "Validierung fehlgeschlagen";
        applyCanonicalSyncStatus(epoch, "error", msg);
        return { ok: false, body: body, prepBody: prep };
      }
      const syncUi = syncStatusFromPreview(body.preview, body.validation);
      applyCanonicalSyncStatus(epoch, syncUi.state, syncUi.detail);
      const rev = previewRevisionFromResponse(body);
      hlmAssignPerf("canonical_live_sync", { symbol: symU, revision: rev, reason: reason || "" });
      hlmTrace("hlm_canonical_sync_terminal", {
        symbol: symU,
        epoch: epoch,
        phase: "prepare_sync_ok",
        state: syncUi.state,
        revision: rev,
        ms: (typeof performance !== "undefined" ? performance.now() : Date.now()) - t0,
      });
      return {
        acceptBody: body,
        acceptSource: "canonical_prepare_sync",
        render: epoch === _hlmCanonicalSyncEpoch,
        syncUi: syncUi,
        body: body,
        post_accept_refresh_real_light: true,
      };
    } catch (err) {
      const msg = String(err && (err.message || err)).slice(0, 160);
      applyCanonicalSyncStatus(epoch, "error", msg);
      hlmTrace("hlm_canonical_sync_terminal", {
        symbol: symU,
        epoch: epoch,
        phase: "exception",
        state: "error",
        message: msg,
      });
      return null;
    }
  }

  function applyCanonicalWorkerMutationAccept(symU, ctx, workerResult, epoch) {
    if (!ctx || !workerResult) {
      return previewMutationOutcome(null, { phase: "canonical_no_worker_result" });
    }
    if (workerResult.acceptBody) {
      const fin =
        workerResult.render !== false && epoch === _hlmCanonicalSyncEpoch
          ? ctx.renderAccepted(workerResult.acceptBody, {
              revision_source: workerResult.acceptSource || "canonical_live_sync",
            })
          : ctx.finalizeAccept(workerResult.acceptBody, {
              source: workerResult.acceptSource || "canonical_live_sync",
            });
      return previewMutationOutcome(fin, {
        phase: workerResult.acceptSource || "canonical_live_sync",
        body: workerResult.body,
      });
    }
    if (
      workerResult.prepBody &&
      workerResult.prepBody.preview &&
      workerResult.render !== false &&
      epoch === _hlmCanonicalSyncEpoch
    ) {
      const fin = ctx.renderAccepted(
        {
          preview: workerResult.prepBody.preview,
          validation: workerResult.prepBody.validation || {},
          close_rest_offset: workerResult.prepBody.close_rest_offset,
        },
        { revision_source: "canonical_sync_prep_fallback" }
      );
      return previewMutationOutcome(fin, {
        phase: "canonical_sync_prep_fallback",
        body: workerResult.prepBody,
      });
    }
    if (
      workerResult.acceptBody === null &&
      workerResult.body &&
      livePreviewResponseStale(symU, workerResult.body)
    ) {
      const syncUi = syncStatusFromPreview(
        window.__HLM_LIVE_LAST_PREVIEW,
        window.__HLM_LIVE_LAST_VALIDATION
      );
      applyCanonicalSyncStatus(epoch, syncUi.state || "error", syncUi.detail || "Preview veraltet");
      hlmTrace("hlm_canonical_sync_terminal", {
        symbol: symU,
        epoch: epoch,
        phase: "stale_preview_response_ignored",
        state: syncUi.state || "error",
        revision: previewRevisionFromResponse(workerResult.body),
        preview_id: (previewDocFromResponse(workerResult.body) || {}).preview_id || null,
      });
    }
    return previewMutationOutcome(null, { phase: "canonical_no_accept_body", body: workerResult.body });
  }

  function runCanonicalLiveSync(sym, reason) {
    if (!livePreviewEnabled()) return Promise.resolve(null);
    const symU = String(sym || focusSymbol()).toUpperCase();
    _hlmCanonicalSyncEpoch += 1;
    const epoch = _hlmCanonicalSyncEpoch;
    hlmTrace("hlm_canonical_sync_scheduled", { symbol: symU, reason: reason || "", epoch: epoch });
    const cmdSnap = capturePreviewMutationCommandSnapshot(symU);
    return enqueuePreviewMutation(
      symU,
      async function (ctx) {
        let uiTimeoutTimer = null;
        uiTimeoutTimer = setTimeout(function () {
          if (epoch === _hlmCanonicalSyncEpoch) {
            applyCanonicalSyncStatus(epoch, "error", "canonical_live_sync_timeout");
            hlmTrace("hlm_canonical_sync_timeout", { epoch: epoch, ms: _hlmCanonicalSyncTimeoutMs });
          }
        }, _hlmCanonicalSyncTimeoutMs);
        const workerPromise = runCanonicalLiveSyncWorker(symU, reason, epoch, ctx);
        _hlmCanonicalSyncInflight = workerPromise.finally(function () {
          if (_hlmCanonicalSyncInflight === workerPromise) _hlmCanonicalSyncInflight = null;
        });
        let workerResult = null;
        try {
          workerResult = await _hlmCanonicalSyncInflight;
        } finally {
          if (uiTimeoutTimer) clearTimeout(uiTimeoutTimer);
        }
        const outcome = applyCanonicalWorkerMutationAccept(symU, ctx, workerResult, epoch);
        return Object.assign({ workerResult: workerResult }, outcome);
      },
      cmdSnap,
      { allowNoPreviewId: true }
    ).then(function (result) {
      const wr = result && result.workerResult;
      if (wr && wr.post_accept_refresh_real_light) {
        void refreshRealStateLight(symU, { skip_overlay_refresh: false });
      }
      return result && result.workerResult !== undefined ? result : result;
    });
  }

  async function executeAssignRequest(req, opts) {
    opts = opts || {};
    if (!req.drawing_lane) {
      req.drawing_lane = getOperatorUiMode() === "sim" ? "sim" : "live";
    }
    const shortPrimary = getTradeDirection(focusSymbol()) === "SHORT";
    if (req.hedge_action === "initial_long_tp" ||
        req.hedge_action === "initial_short_tp") {
      req.hedge_action = shortPrimary ? "initial_short_tp" : "initial_long_tp";
      req.trigger_direction = shortPrimary ? "down" : "up";
    } else if (req.hedge_action === "hedge_open_50" ||
               req.hedge_action === "re_hedge_50") {
      req.trigger_direction = shortPrimary ? "up" : "down";
    }
    const assignCmdSnapEarly = req.drawing_lane === "live" && livePreviewEnabled()
      ? capturePreviewMutationCommandSnapshot(String(focusSymbol() || "").toUpperCase())
      : null;
    const t0 = typeof performance !== "undefined" ? performance.now() : Date.now();
    hlmAssignPerf("dropdown_selected", {
      t0: t0,
      drawing_id: req.drawing_id,
      hedge_action: req.hedge_action,
      origin: opts.origin || "user",
    });
    const rollback =
      opts.skip_optimistic_visual !== true &&
      typeof window.__researchApplyOptimisticHlmAssign === "function"
        ? window.__researchApplyOptimisticHlmAssign(req)
        : null;
    hlmAssignPerf("visual_applied", {
      ms: (typeof performance !== "undefined" ? performance.now() : Date.now()) - t0,
      pending: opts.origin === "deferred_persist",
    });
    hlmAssignLog("request", req);
    try {
      const body = await sendJson("/api/research/hlm/hedge/assign", "POST", req);
      hlmAssignLog("response", body);
      if (!body || body.success === false) {
        if (rollback) rollback();
        reportHlmFailure("Hedge-Zuweisung", body, body && body.http_status);
        return body;
      }
      hlmAssignPerf("assign_confirmed", {
        ms: (typeof performance !== "undefined" ? performance.now() : Date.now()) - t0,
        request_id: body.hlm_assign_perf && body.hlm_assign_perf.request_id,
        origin: opts.origin || "user",
      });
      if (body && window.__researchApplyWorkspace) window.__researchApplyWorkspace(body);
      if (typeof window.__researchRefreshOverlays === "function") {
        await window.__researchRefreshOverlays();
      }
      if (body && body.hlm) {
        renderPanel(body.hlm);
        hlmAssignLog("persistence", { lines: (body.hlm.lines || []).length });
      }
      const sym = body.hlm && body.hlm.symbol ? body.hlm.symbol : focusSymbol();
      const panel = $("hlmManagerPanel");
      if (panel && !panel.hidden) void refresh(sym);
      if (req.drawing_lane === "live" && livePreviewEnabled()) {
        const symU = String(sym || focusSymbol()).toUpperCase();
        const assignCmdSnap =
          assignCmdSnapEarly && assignCmdSnapEarly.symbol === symU
            ? assignCmdSnapEarly
            : capturePreviewMutationCommandSnapshot(symU);
        await enqueuePreviewMutation(
          symU,
          async function (ctx) {
            const chartBody = await sendJson("/api/research/hlm/live/real/chart/assign", "POST", {
              symbol: symU,
              primary_side: shortPrimary ? "short" : "long",
              drawing_id: req.drawing_id,
              hedge_action: req.hedge_action,
              trigger_direction: req.trigger_direction,
              setup_reset_epoch: window.__HLM_SETUP_RESET_EPOCH || null,
            });
            if (chartBody && (chartBody.ok === false || chartBody.success === false)) {
              reportHlmFailure("LIVE Chart Assign", chartBody, chartBody.http_status);
              return previewMutationOutcome(null, { body: chartBody, backend_ok: false });
            }
            let fin = null;
            if (chartBody && chartBody.preview) {
              fin = ctx.renderAccepted(chartBody, { revision_source: "chart_assign" });
            } else {
              const light = await refreshLivePreviewHttp(symU, { finalize: "light" });
              if (light && light.preview) {
                fin = ctx.renderAccepted(light, { revision_source: "chart_assign_refresh" });
              }
              return previewMutationOutcome(fin, { body: chartBody || light, backend_ok: true });
            }
            return previewMutationOutcome(fin, { body: chartBody, backend_ok: true });
          },
          assignCmdSnap,
          { allowNoPreviewId: true }
        );
        schedulePreviewExchangeSync(symU, "assign");
        if (window.__HLM_REAL_SESSION_ACTIVE) {
          void refreshRealState(symU, { full: true, worker_tick: false });
        }
      }
      return body;
    } catch (err) {
      if (rollback) rollback();
      reportHlmFailure("Hedge-Zuweisung", { message: String(err) });
      return null;
    }
  }

  async function handleAssign(blob) {
    let payload = {};
    try {
      payload = typeof blob === "string" ? JSON.parse(blob) : blob || {};
    } catch (e) {
      return;
    }
    try {
      if (typeof window.__researchPrepareHlmAssign === "function") {
        const prep = await window.__researchPrepareHlmAssign(payload);
        if (prep.mode === "deferred") {
          setStatus(
            prep.message || "Zuweisung wird nach dem Speichern der Linie automatisch ausgeführt …",
            "info"
          );
          return;
        }
        payload = prep.payload;
      } else if (typeof window.__researchAwaitHlmAssignReady === "function") {
        payload = await window.__researchAwaitHlmAssignReady(payload);
      } else if (typeof window.__researchAwaitPendingToolSync === "function") {
        await window.__researchAwaitPendingToolSync();
      }
    } catch (prepErr) {
      if (prepErr && prepErr.code === "assign_deferred_until_persist") {
        setStatus(prepErr.message || "Zuweisung ausstehend …", "info");
        return;
      }
      reportHlmFailure("Hedge-Zuweisung", {
        message:
          prepErr && prepErr.code === "drawing_not_persisted"
            ? "Linie wird noch gespeichert — bitte einen Moment warten und erneut zuweisen."
            : String(prepErr),
      });
      return;
    }
    hlmAssignLog("bridge", payload);
    const lane = getOperatorUiMode() === "sim" ? "sim" : "live";
    const req = {
      drawing_id: payload.drawing_id,
      overlay_id: payload.overlay_id || null,
      hedge_action: payload.hedge_action,
      trigger_direction: payload.trigger_direction || null,
      drawing_lane: lane,
    };
    await executeAssignRequest(req, { origin: "user" });
  }

  async function handleClear(blob) {
    let payload = {};
    try {
      payload = typeof blob === "string" ? JSON.parse(blob) : blob || {};
    } catch (e) {
      return;
    }
    const clearCmdSnapEarly = livePreviewEnabled()
      ? capturePreviewMutationCommandSnapshot(String(focusSymbol() || "").toUpperCase())
      : null;
    const body = await sendJson("/api/research/hlm/hedge/clear", "POST", {
      drawing_id: payload.drawing_id,
    });
    if (!body || body.success === false) {
      reportHlmFailure("Hedge entfernen", body, body && body.http_status);
      return;
    }
    if (body && window.__researchApplyWorkspace) window.__researchApplyWorkspace(body);
    if (body && body.hlm) renderPanel(body.hlm);
    const sym = focusSymbol();
    if (livePreviewEnabled()) {
      const symU = String(sym || focusSymbol()).toUpperCase();
      const clearCmdSnap =
        clearCmdSnapEarly && clearCmdSnapEarly.symbol === symU
          ? clearCmdSnapEarly
          : capturePreviewMutationCommandSnapshot(symU);
      await enqueuePreviewMutation(
        symU,
        async function (ctx) {
          const clearBody = await sendJson("/api/research/hlm/live/real/chart/clear", "POST", {
            symbol: symU,
            drawing_id: payload.drawing_id,
          });
          let fin = null;
          if (clearBody && clearBody.preview) {
            fin = ctx.renderAccepted(clearBody, { revision_source: "chart_clear" });
          } else {
            const light = await refreshLivePreviewHttp(symU, { finalize: "light" });
            if (light && light.preview) {
              fin = ctx.renderAccepted(light, { revision_source: "chart_clear_refresh" });
            }
          }
          return previewMutationOutcome(fin, { body: clearBody, backend_ok: true });
        },
        clearCmdSnap,
        { allowNoPreviewId: true }
      );
      schedulePreviewExchangeSync(symU, "clear");
      if (window.__HLM_REAL_SESSION_ACTIVE) {
        void refreshRealState(symU, { full: true, worker_tick: false });
      }
    }
  }

  function bindDrag() {
    const panel = $("hlmManagerPanel");
    const head = $("hlmPanelDragHandle");
    if (!panel || !head) return;
    let drag = null;
    head.addEventListener("pointerdown", function (ev) {
      if (ev.button !== 0) return;
      if (ev.target && ev.target.closest && ev.target.closest(".hlm-icon-btn, #hlmTabBtnReal, #hlmTabBtnSim")) return;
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
      panel.style.left = Math.max(4, drag.left + (ev.clientX - drag.x0)) + "px";
      panel.style.top = Math.max(4, drag.top + (ev.clientY - drag.y0)) + "px";
      clampPanelToViewport(panel);
    });
    head.addEventListener("pointerup", function (ev) {
      if (!drag || ev.pointerId !== drag.pid) return;
      drag = null;
      clampPanelToViewport(panel);
      persistPanelState(collectPanelState(panel));
    });
  }

  function bindResize() {
    const panel = $("hlmManagerPanel");
    const handle = $("hlmPanelResize");
    const body = $("hlmPanelBody");
    if (!panel || !handle || !body) return;
    let resize = null;
    handle.addEventListener("pointerdown", function (ev) {
      if (ev.button !== 0) return;
      resize = {
        pid: ev.pointerId,
        x0: ev.clientX,
        y0: ev.clientY,
        w: panel.offsetWidth,
        h: body.offsetHeight,
      };
      panel.classList.add("hlm-panel-resizing");
      handle.setPointerCapture(ev.pointerId);
      ev.preventDefault();
      ev.stopPropagation();
    });
    handle.addEventListener("pointermove", function (ev) {
      if (!resize || ev.pointerId !== resize.pid) return;
      ev.preventDefault();
      ev.stopPropagation();
      const dw = ev.clientX - resize.x0;
      const dh = ev.clientY - resize.y0;
      clampPanelWidth(panel, body, resize.w + dw);
      clampBodyScrollHeight(panel, body, resize.h + dh);
    });
    function endResize(ev) {
      if (!resize || (ev && ev.pointerId !== resize.pid)) return;
      resize = null;
      panel.classList.remove("hlm-panel-resizing");
      clampPanelToViewport(panel);
      persistPanelState(collectPanelState(panel));
    }
    handle.addEventListener("pointerup", endResize);
    handle.addEventListener("pointercancel", endResize);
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
        if (show) await refresh(focusSymbol());
      });
    }
    const minBtn = $("hlmPanelMinimize");
    if (minBtn && panel) {
      minBtn.addEventListener("click", async function (ev) {
        ev.stopPropagation();
        panel.classList.toggle("hlm-minimized");
        await persistPanelState(collectPanelState(panel));
      });
    }
    const closeBtn = $("hlmPanelClose");
    if (closeBtn && panel) {
      closeBtn.addEventListener("click", async function (ev) {
        ev.stopPropagation();
        panel.hidden = true;
        await persistPanelState({ visible: false });
      });
    }
    window.addEventListener("resize", function () {
      if (panel && !panel.hidden) clampPanelToViewport(panel);
    });
  }

  function renderSimHistory(lab) {
    const ul = $("hlmSimHistory");
    if (!ul) return;
    ul.innerHTML = "";
    const rows = (lab && lab.history) || [];
    rows.slice(-12).reverse().forEach(function (row) {
      const li = document.createElement("li");
      li.className = "hlm-line-row";
      li.textContent =
        (row.timestamp || "") +
        " · " +
        (row.action || "") +
        " @ " +
        (row.simulated_fill_price || "") +
        " · L:" +
        (row.long_size_after || "0") +
        " S:" +
        (row.short_size_after || "0") +
        " · BE " +
        (row.combined_be_after || "—");
      ul.appendChild(li);
    });
  }

  async function afterOverlayCoordinationRefresh(body, sym) {
    const s = sym || focusSymbol();
    if (body && body.entry_coordination) {
      applyRealSessionClientFlags({ entry_coordination: body.entry_coordination });
    }
    if (body && body.overlay_refresh === true) {
      if (typeof window.__researchBumpHlmOverlayFetch === "function") {
        window.__researchBumpHlmOverlayFetch(s);
      }
      if (typeof window.__researchRefreshOverlays === "function") {
        await window.__researchRefreshOverlays(s);
      }
    }
  }

  async function afterSimLabMutation(body, okMessage) {
    const sym = focusSymbol();
    if (body.success === false || body.ok === false) {
      reportHlmFailure("Simulation", body.raw || body, body.http_status);
      return false;
    }
    if (body.pending_entry) {
      applySimEntryEstimate(body.pending_entry, body.price_normalized);
    }
    if (body.snapshot && window.__researchApplyWorkspace) {
      window.__researchApplyWorkspace(body.snapshot);
    }
    if (body.snapshot && body.snapshot.hlm) {
      renderPanel(body.snapshot.hlm);
      if (body.snapshot.sim_lab) renderSimHistory(body.snapshot.sim_lab);
    } else {
      await refresh(sym);
    }
    if (body.chart_reload_recommended === true || typeof body.removed_sim_hedge_lines === "number") {
      if (window.__researchReloadVisible) await window.__researchReloadVisible();
    }
    await afterOverlayCoordinationRefresh(body, sym);
    if (typeof window.__researchRefreshOverlays === "function" && body.overlay_refresh !== true) {
      await window.__researchRefreshOverlays(sym);
    }
    if (okMessage && window.__researchSetStatus) {
      window.__researchSetStatus(okMessage, "ok");
    }
    return true;
  }

  var _realCancelInFlight = false;

  function updateRealCancelButtonState(ctx) {
    const btn = $("hlmRealCancelEntryBtn");
    if (!btn) return;
    const pending =
      window.__HLM_PENDING_ENTRY_SESSION === true ||
      (ctx && ctx.pending_entry_session_active === true);
    const cancelInflight =
      _realCancelInFlight === true ||
      window.__HLM_ENTRY_CANCEL_INFLIGHT === true ||
      (ctx && ctx.entry_cancel_inflight === true);
    const show = pending && livePreviewEnabled() && realStartAllowed();
    btn.hidden = !show;
    btn.disabled = !show || cancelInflight;
    btn.textContent = cancelInflight ? "Cancel Pending…" : "REAL Entry stornieren";
  }

  async function cancelRealEntry(opts) {
    if (_realCancelInFlight) return { ok: false, blocked: true, reason: "duplicate_cancel" };
    const sym = String((opts && opts.symbol) || focusSymbol()).toUpperCase();
    const orderId = (opts && opts.order_id) || "—";
    const limitPx = (opts && opts.limit_price) || (opts && opts.price) || "—";
    const qty = (opts && opts.leaves_qty) || "—";
    const msg =
      "REAL Limit Order stornieren?\n\n" +
      "Symbol: " +
      sym +
      "\nOrder-ID: " +
      orderId +
      "\nLimitpreis: " +
      limitPx +
      "\nRestmenge: " +
      qty;
    if (!window.confirm(msg)) return { ok: false, cancelled: true };
    _realCancelInFlight = true;
    window.__HLM_ENTRY_CANCEL_INFLIGHT = true;
    updateRealCancelButtonState({ entry_cancel_inflight: true });
    if (window.__researchSetStatus) window.__researchSetStatus("REAL entry cancel…", "info");
    try {
      const body = await sendJson("/api/research/hlm/live/real/line/cancel", "POST", {
        symbol: sym,
        live_line_ref: (opts && opts.live_line_ref) || "live-entry",
        user_confirmed_immediate: true,
      });
      if (body.entry_coordination) {
        applyRealSessionClientFlags(body);
      } else if (body.entry_coordination == null && body.pending_entry_session_active != null) {
        applyRealSessionClientFlags(body);
      }
      if (!body.ok) {
        reportHlmFailure("REAL Cancel", body.raw || body, body.http_status);
        if (window.__researchSetStatus) {
          const stillOpen =
            body.cancel_outcome === "still_open" ||
            body.cancel_outcome === "unknown" ||
            body.reason === "cancel_terminal_unconfirmed" ||
            body.reason === "cancel_outcome_not_terminal";
          window.__researchSetStatus(
            stillOpen
              ? "Cancel nicht bestätigt — Order bleibt sichtbar"
              : "REAL Cancel fehlgeschlagen",
            "error"
          );
        }
        return body;
      }
      const outcome = String(body.cancel_outcome || "");
      const purgeAllowed = body.overlay_purge_allowed === true;
      if (
        purgeAllowed &&
        typeof window.__researchPurgeHlmRealEntryOverlays === "function"
      ) {
        window.__researchPurgeHlmRealEntryOverlays(sym, {
          order_id: (opts && opts.order_id) || body.order_id || null,
          entry_order_link_generation:
            (body.entry_coordination && body.entry_coordination.entry_order_link_generation) ||
            window.__HLM_ENTRY_LINK_GENERATION,
        });
      }
      await afterOverlayCoordinationRefresh(body, sym);
      await refreshRealStateLight(sym);
      await refresh(sym);
      if (window.__researchSetStatus) {
        const key = body.user_message_key || "";
        if (body.show_cancel_success || outcome === "cancelled") {
          window.__researchSetStatus("REAL Limit Order storniert", "ok");
        } else if (outcome === "filled" || key === "cancel_aborted_order_filled") {
          window.__researchSetStatus(
            "Order bereits vollständig ausgeführt — keine Stornierung",
            "info"
          );
        } else if (outcome === "partially_filled") {
          window.__researchSetStatus(
            "Teilausführung — Restorder oder Position bleibt aktiv",
            "info"
          );
        } else if (outcome === "still_open" || outcome === "unknown") {
          window.__researchSetStatus("Cancel unklar — Chart nicht bereinigt", "error");
        } else {
          window.__researchSetStatus("REAL Cancel abgeschlossen", "info");
        }
      }
      return body;
    } finally {
      _realCancelInFlight = false;
      window.__HLM_ENTRY_CANCEL_INFLIGHT = false;
      updateRealCancelButtonState({});
    }
  }

  async function cancelPreparedEntry(opts) {
    const sym = String((opts && opts.symbol) || focusSymbol()).toUpperCase();
    if (
      !window.confirm(
        "Vorbereitete Limit Order löschen?\n\n" + sym + " · nur SIM/Preview (keine Exchange-Writes)"
      )
    ) {
      return { ok: false, cancelled: true };
    }
    const body = await sendJson("/api/research/hlm/sim/entry/cancel", "POST", { symbol: sym });
    await afterSimLabMutation(body, "Prepared entry removed");
    return body;
  }

  function applySimEntryEstimate(row, priceNormalized) {
    if (!row) return;
    const n = $("hlmSimNotional");
    const f = $("hlmSimFeeEst");
    const qtyIn = $("hlmSimQty");
    const pxIn = $("hlmSimPrice");
    if (n) n.textContent = row.estimated_notional ? "~ " + row.estimated_notional : "—";
    if (f) f.textContent = row.estimated_fee ? "~ " + row.estimated_fee + " (est.)" : "—";
    if (qtyIn && row.qty) qtyIn.value = String(row.qty);
    if (pxIn && row.order_price) {
      pxIn.value = String(row.order_price);
    } else if (pxIn && row.limit_price) {
      pxIn.value = String(row.limit_price);
    }
    if (priceNormalized && window.__researchSetStatus) {
      window.__researchSetStatus("Limit price rounded to exchange tick (SIM)", "info");
    }
  }

  let simEstimateTimer = null;
  async function refreshSimEntryEstimate() {
    const sym = focusSymbol();
    const qty = $("hlmSimQty") && $("hlmSimQty").value;
    const px = $("hlmSimPrice") && $("hlmSimPrice").value;
    if (!sym || !qty || !px) return;
    const qs =
      "symbol=" +
      encodeURIComponent(sym) +
      "&qty=" +
      encodeURIComponent(qty) +
      "&price=" +
      encodeURIComponent(px);
    const body = await sendJson("/api/research/hlm/sim/entry/estimate?" + qs, "GET");
    if (body.success === false || body.ok === false) return;
    applySimEntryEstimate(body, body.price_normalized);
  }

  function scheduleSimEntryEstimate() {
    clearTimeout(simEstimateTimer);
    simEstimateTimer = setTimeout(refreshSimEntryEstimate, 280);
  }

  function mirrorTradeEntryFieldsToSimLab() {
    const te = $("hlmTradeEntryType");
    const tq = $("hlmTradeQty");
    const tl = $("hlmTradeLimitPrice");
    const so = $("hlmSimOrderType");
    const sq = $("hlmSimQty");
    const sp = $("hlmSimPrice");
    if (so && te) so.value = te.value || so.value;
    if (sq && tq && String(tq.value || "").trim() !== "") sq.value = tq.value;
    if (sp && tl && String(tl.value || "").trim() !== "") sp.value = tl.value;
  }

  function paintTradePrepareLongFeedback(message, isError) {
    const el = $("hlmTradePrepareLongErr");
    if (!el) return;
    if (!message) {
      el.hidden = true;
      el.textContent = "";
      el.classList.remove("hlm-pnl-neg");
      return;
    }
    el.hidden = false;
    el.textContent = String(message);
    el.classList.toggle("hlm-pnl-neg", !!isError);
  }

  async function simEntryPrepareRequest(sym, orderType, qty, limitPx) {
    const ot = orderType === "Limit" ? "Limit" : "Market";
    const body = {
      symbol: sym,
      order_type: ot,
      qty: qty,
      limit_price: ot === "Limit" ? limitPx : null,
    };
    if (ot === "Limit" && limitPx) {
      body.assumed_fill_price = limitPx;
    }
    return sendJson("/api/research/hlm/sim/entry/prepare", "POST", body);
  }

  async function runSimLabPrepareLong() {
    const sym = focusSymbol();
    const qtyIn = $("hlmSimQty");
    const pxIn = $("hlmSimPrice");
    const qty = qtyIn && qtyIn.value;
    const px = pxIn && pxIn.value;
    const ot = $("hlmSimOrderType") && $("hlmSimOrderType").value;
    if (window.__researchSetStatus) window.__researchSetStatus("Preparing long limit (SIM)…", "info");
    const body = await simEntryPrepareRequest(sym, ot || "Market", qty, px);
    const msg = body.message || (body.pending_entry ? "Prepared successfully (SIM)" : "Prepared (SIM)");
    return afterSimLabMutation(body, body.success === false || body.ok === false ? null : msg);
  }

  async function runOperatorLivePrepareLong(reason) {
    paintTradePrepareLongFeedback("", false);
    const sym = focusSymbol();
    if (!sym) {
      paintTradePrepareLongFeedback("Symbol fehlt.", true);
      return null;
    }
    if (!livePreviewEnabled()) {
      paintTradePrepareLongFeedback("LIVE-Preview nicht aktiv.", true);
      return null;
    }
    const payload = buildLivePreparePayload(sym, { structural: true, trade_fields_only: true });
    const ot = String(payload.entry_type || "Market");
    const qty = String(payload.planned_long_qty || "").trim();
    if (!qty) {
      paintTradePrepareLongFeedback("Menge fehlt.", true);
      return null;
    }
    let limitPx = resolvedTradeLimitPrice();
    if (String(ot).toLowerCase() === "limit") {
      if (!limitPx) {
        paintTradePrepareLongFeedback("Limit-Preis fehlt.", true);
        return null;
      }
      payload.limit_price = limitPx;
    }
    const btn = $("hlmTradePrepareLong");
    if (btn) btn.disabled = true;
    setLiveSyncStatus("busy", "PREPARE LONG …");
    try {
      if (window.__researchSetStatus) window.__researchSetStatus("PREPARE LONG …", "info");
      const symU = String(sym || "").toUpperCase();
      const prepCmdSnap = capturePreviewMutationCommandSnapshot(symU);
      const prepResult = await enqueuePreviewMutation(
        symU,
        async function (ctx) {
          const prep = await sendJson("/api/research/hlm/live/preview/prepare", "POST", payload);
          if (!prep || prep.ok === false) {
            return { prep: prep, ok: false };
          }
          if (prep.preview) {
            ctx.renderAccepted(
              {
                preview: prep.preview,
                validation: prep.validation || { valid: false },
                close_rest_offset: prep.close_rest_offset,
              },
              { revision_source: "operator_prepare_long" }
            );
          }
          return { prep: prep, ok: true };
        },
        prepCmdSnap,
        { allowNoPreviewId: true }
      );
      if (prepResult && prepResult.aborted) {
        paintTradePrepareLongFeedback("LIVE-Preview nicht mehr gültig", true);
        setLiveSyncStatus("error", "Preview identity");
        return null;
      }
      const prep = prepResult && prepResult.prep;
      if (!prep || prep.ok === false) {
        const msg =
          (prep && (prep.message || prep.error || prep.reason)) ||
          (prep && prep.raw && (prep.raw.detail || prep.raw.message)) ||
          "LIVE-Preview Strategy fehlgeschlagen.";
        paintTradePrepareLongFeedback(String(msg), true);
        setLiveSyncStatus("error", String(msg).slice(0, 120));
        if (prep) reportHlmFailure("PREPARE LONG", prep.raw || prep, prep.http_status);
        return null;
      }
      if (prep.preview) {
        const strat = prep.preview.strategy || {};
        if (
          String(ot).toLowerCase() === "limit" &&
          strat.limit_price &&
          $("hlmTradeLimitPrice")
        ) {
          $("hlmTradeLimitPrice").value = String(strat.limit_price);
        }
      }
      await refresh(sym);
      await afterOverlayCoordinationRefresh(prep, sym);
      if (typeof window.__researchRefreshOverlays === "function") {
        await window.__researchRefreshOverlays(sym);
      }
      const isLimit = String(ot).toLowerCase() === "limit";
      paintTradePrepareLongFeedback(
        isLimit
          ? "LONG Limit vorbereitet (LIVE). Hedge-Linien zuweisen, dann Sync."
          : "LONG Market vorbereitet (LIVE). Hedge-Linien zuweisen, dann Sync.",
        false
      );
      setLiveSyncStatus("ok", "LIVE Entry vorbereitet");
      if (window.__researchSetStatus) {
        window.__researchSetStatus("PREPARE LONG OK (LIVE)", "ok");
      }
      if (reason) hlmAssignPerf("trade_prepare_long", { reason: reason });
      return prep;
    } catch (err) {
      const msg = String(err).slice(0, 200);
      paintTradePrepareLongFeedback(msg, true);
      setLiveSyncStatus("error", msg);
      return null;
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function bindSimLab() {
    const prep = $("hlmSimPrepareLong");
    const fill = $("hlmSimFillEntry");
    const cancel = $("hlmSimCancelEntry");
    const reset = $("hlmSimReset");
    const qtyIn = $("hlmSimQty");
    const pxIn = $("hlmSimPrice");
    if (qtyIn) {
      qtyIn.addEventListener("input", scheduleSimEntryEstimate);
      qtyIn.addEventListener("change", scheduleSimEntryEstimate);
    }
    if (pxIn) {
      pxIn.addEventListener("input", scheduleSimEntryEstimate);
      pxIn.addEventListener("change", scheduleSimEntryEstimate);
    }
    if (!prep) return;
    prep.addEventListener("click", function () {
      void runSimLabPrepareLong();
    });
    if (fill) {
      fill.addEventListener("click", async function () {
        if (window.__researchSetStatus) window.__researchSetStatus("Simulating entry fill…", "info");
        const body = await sendJson("/api/research/hlm/sim/entry/fill", "POST", { symbol: focusSymbol() });
        await afterSimLabMutation(body, body.ok !== false ? "Entry filled (SIM)" : null);
      });
    }
    if (cancel) {
      cancel.addEventListener("click", async function () {
        const body = await sendJson("/api/research/hlm/sim/entry/cancel", "POST", { symbol: focusSymbol() });
        await afterSimLabMutation(body, "Pending entry cancelled (SIM)");
      });
    }
    if (reset) {
      reset.addEventListener("click", async function () {
        if (!window.confirm("Simulation vollständig zurücksetzen? Nur SIM-Daten.")) return;
        const body = await sendJson("/api/research/hlm/sim/reset", "POST", {
          symbol: focusSymbol(),
          confirm: true,
        });
        await afterSimLabMutation(body, "Simulation reset (SIM)");
      });
    }
  }

  async function simulateLineFill(drawingId, opts) {
    const sym = focusSymbol();
    const body = await sendJson("/api/research/hlm/sim/line/fill", "POST", {
      symbol: sym,
      drawing_id: drawingId || null,
      overlay_id: opts && opts.overlay_id,
      hedge_action: opts && opts.hedge_action,
      hlm_exit_kind: opts && opts.hlm_exit_kind,
      hlm_pending_entry: !!(opts && opts.hlm_pending_entry),
      fill_price: opts && opts.fill_price,
      fill_qty: opts && opts.fill_qty,
      partial_fill: !!(opts && opts.partial),
    });
    if (body.success === false) {
      reportHlmFailure("Simulate Fill", body.raw || body, body.http_status);
      return body;
    }
    await afterSimLabMutation(body, "Line filled (SIM)");
    return body;
  }

  function livePreviewEnabled() {
    return window.__RESEARCH_HLM_LIVE_PREVIEW_ENABLED === true;
  }

  function mockExecutionEnabled() {
    return window.__RESEARCH_HLM_MOCK_EXECUTION_ENABLED === true;
  }

  function realStartAllowed() {
    return window.__RESEARCH_HLM_REAL_START_ALLOWED === true;
  }

  /** Mirror of START REAL TRADING button enablement (acceptance / tests). */
  let _realStartPreviewSyncInFlight = false;

  function hlmLiveStartButtonEnabled(validation) {
    if (_hlmDragLive.pending) return false;
    if (_realCancelInFlight || window.__HLM_ENTRY_CANCEL_INFLIGHT === true) return false;
    if (window.__HLM_REAL_SESSION_ACTIVE || window.__HLM_PENDING_ENTRY_SESSION) return false;
    if (_realStartPreviewSyncInFlight || isRealStartRequestInFlight(focusSymbol())) return false;
    return realStartAllowed();
  }

  function hlmLiveStartPreviewReady(validation) {
    const val = validation || {};
    const prev = window.__HLM_LIVE_LAST_PREVIEW;
    if (!prev) return false;
    const primarySide = String(
      prev.primary_side || (prev.strategy || {}).primary_side || prev.bias || "long"
    ).trim().toLowerCase();
    if (primarySide !== getTradeDirection(focusSymbol()).toLowerCase()) return false;
    if (entryFieldsDriftFromStrategy(prev.strategy || {})) return false;
    return val.ready_for_start === true;
  }

  async function ensureRealStartPreviewReady(sym) {
    if (hlmLiveStartPreviewReady(window.__HLM_LIVE_LAST_VALIDATION)) {
      return true;
    }

    _realStartPreviewSyncInFlight = true;
    refreshLiveDragStartButton(window.__HLM_LIVE_LAST_VALIDATION);

    try {
      clearTimeout(_hlmCanonicalSyncTimer);
      _hlmCanonicalSyncTimer = null;
      const result = await runCanonicalLiveSync(sym, "real_start_click");
      return !!(
        result &&
        result.mutation_accepted &&
        result.workerResult &&
        result.workerResult.acceptSource === "canonical_prepare_sync" &&
        focusSymbol() === sym &&
        hlmLiveStartPreviewReady(window.__HLM_LIVE_LAST_VALIDATION)
      );
    } finally {
      _realStartPreviewSyncInFlight = false;
      refreshLiveDragStartButton(window.__HLM_LIVE_LAST_VALIDATION);
    }
  }
  window.__HLM_LIVE_START_BUTTON_ENABLED_FN = hlmLiveStartButtonEnabled;

  var _realPollTimer = null;

  function renderRealConfirmedOrders(payload) {
    const ul = $("hlmMockConfirmedOrders");
    if (!ul || !payload) return;
    ul.innerHTML = "";
    const map = (payload.session && payload.session.order_map) || {};
    Object.keys(map).forEach(function (ref) {
      const row = map[ref] || {};
      const li = document.createElement("li");
      li.className = "hlm-line-row";
      li.textContent =
        ref + " · " + (row.order_link_id || "—") + " · #" + String(row.order_id || "").slice(0, 12);
      ul.appendChild(li);
    });
  }

  function renderPendingRealEntry(body) {
    const ul = $("hlmMockConfirmedOrders");
  if (!body || !body.pending_entry_display) return;
    const pe = body.pending_entry_display;
    if (ul) {
      const li = document.createElement("li");
      li.className = "hlm-line-row hlm-pending-entry";
      li.textContent =
        "REAL PENDING ENTRY · Limit " +
        (pe.limit_price || "—") +
        " · Qty " +
        (pe.qty || "—") +
        (pe.order_id ? " · #" + String(pe.order_id).slice(0, 12) : "");
      ul.insertBefore(li, ul.firstChild);
    }
    const st = $("hlmLiveStatusText");
    if (st && pe.active) {
      st.textContent =
        "REAL PENDING ENTRY · Limit " + (pe.limit_price || "—") + " · " + (pe.entry_submit_status || "");
    }
    const snapSt = $("hlmSnapshotStatus");
    if (snapSt && pe.active) snapSt.textContent = "active";
    const posSrc = $("hlmPosSource");
    if (posSrc && pe.active) posSrc.textContent = "EXCHANGE_PENDING_ENTRY";
  }

  var _realStateInFlight = null;
  var _realStateTrailingBySymbol = null;
  var _realStateTrailingOrder = null;
  var _realStateLastTradeGeneration = null;
  var _realPollTick = 0;
  var _realWorkerPollTimer = null;
  var _realPollSymbol = null;
  var _realStartRequestInFlight = null;

  function hlmSymbolKey(sym) {
    return String(sym || focusSymbol() || "").toUpperCase();
  }

  function isRealStartRequestInFlight(sym) {
    if (!_realStartRequestInFlight) return false;
    return _realStartRequestInFlight.symbol === hlmSymbolKey(sym);
  }

  function realStartResponseCorrelationMatches(sym, correlationId) {
    if (!_realStartRequestInFlight || correlationId == null) return false;
    return (
      _realStartRequestInFlight.symbol === hlmSymbolKey(sym) &&
      String(_realStartRequestInFlight.correlation_id) === String(correlationId)
    );
  }

  function armRealStartRequestInFlight(sym, correlationId) {
    _realStartRequestInFlight = {
      symbol: hlmSymbolKey(sym),
      correlation_id: correlationId != null ? String(correlationId) : null,
    };
  }

  function clearRealStartRequestInFlightForSymbol(sym) {
    if (!_realStartRequestInFlight) return;
    if (sym == null) {
      _realStartRequestInFlight = null;
      return;
    }
    if (_realStartRequestInFlight.symbol === hlmSymbolKey(sym)) {
      _realStartRequestInFlight = null;
    }
  }

  function clearRealStartRequestInFlight(sym, correlationId) {
    if (!_realStartRequestInFlight) return;
    if (sym == null) {
      _realStartRequestInFlight = null;
      return;
    }
    if (_realStartRequestInFlight.symbol !== hlmSymbolKey(sym)) return;
    if (correlationId == null) return;
    if (String(_realStartRequestInFlight.correlation_id) !== String(correlationId)) return;
    _realStartRequestInFlight = null;
  }
  var _lastKnownHedgeOrderId = null;
  var _lastRealOrderMapFingerprint = null;
  var _lastRealPanelFingerprint = null;
  var _realOverlayRefreshTimer = null;
  var _realOverlayRefreshPendingKey = null;
  var _realOverlayRefreshDroppedKeys = null;
  var _hlmStatePushLastApplied = null;
  var _hlmDashboardStateEventSource = null;
  var HLM_DASHBOARD_STATE_EVENT_SCHEMA = "hlm_dashboard_state_event_v1";

  function realSessionLifecycleFingerprint(body) {
    if (!body) return "";
    const sess = body.session || {};
    const omap = sess.order_map || {};
    const parts = [];
    Object.keys(omap)
      .sort()
      .forEach(function (ref) {
        const row = omap[ref] || {};
        parts.push(
          ref +
            ":" +
            (row.order_id || "") +
            ":" +
            (row.hedge_action || "") +
            ":" +
            (row.chart_kind || "") +
            ":" +
            (row.confirmed_trigger_price != null
              ? row.confirmed_trigger_price
              : row.trigger_price_exchange || "")
        );
      });
    parts.push("tg:" + String(sess.trade_generation != null ? sess.trade_generation : ""));
    parts.push(
      "rsa:" + String(body.real_session_active === true || (body.entry_coordination || {}).real_session_active === true)
    );
    parts.push(
      "pe:" +
        String(
          body.pending_entry_session_active === true ||
            (body.entry_coordination || {}).pending_entry_session_active === true
        )
    );
    const lc = sess.hedge_lifecycle_p1hfg || body.hedge_lifecycle_p1hfg || {};
    parts.push("hst:" + String(lc.hedge_state || ""));
    parts.push("tpst:" + String(lc.tp_state || ""));
    if (body.entry_coordination_revision) parts.push("ecr:" + String(body.entry_coordination_revision));
    return parts.join("|");
  }

  function noteProductiveOverlayRefreshDropped(sym) {
    const key = String(sym || focusSymbol()).toUpperCase();
    if (!_realOverlayRefreshDroppedKeys) _realOverlayRefreshDroppedKeys = {};
    _realOverlayRefreshDroppedKeys[key] = true;
  }

  function clearProductiveOverlayRefreshDropped(sym) {
    const key = String(sym || focusSymbol()).toUpperCase();
    if (!_realOverlayRefreshDroppedKeys || !_realOverlayRefreshDroppedKeys[key]) return;
    delete _realOverlayRefreshDroppedKeys[key];
    if (!Object.keys(_realOverlayRefreshDroppedKeys).length) {
      _realOverlayRefreshDroppedKeys = null;
    }
  }

  function maybeRetryProductiveOverlayRefreshAfterDrag() {
    if (!_realOverlayRefreshDroppedKeys || isLiveDragUiLockActive()) return;
    const keys = Object.keys(_realOverlayRefreshDroppedKeys);
    if (!keys.length) {
      _realOverlayRefreshDroppedKeys = null;
      return;
    }
    const key = keys[0];
    if (_realOverlayRefreshTimer && _realOverlayRefreshPendingKey === key) {
      return;
    }
    scheduleProductiveOverlayRefresh(key, { caller: "drag_end_retry" });
  }

  function scheduleProductiveOverlayRefresh(sym, meta) {
    meta = meta || {};
    const key = String(sym || focusSymbol()).toUpperCase();
    if (typeof window.__researchRefreshOverlaysForSymbol !== "function") {
      hlmTrace("hlm_overlay_refresh_decision", {
        caller: meta.caller || "scheduleProductiveOverlayRefresh",
        symbol: key,
        refresh_required: true,
        refresh_scheduled: false,
        skip_reason: "no_refresh_fn",
      });
      return;
    }
    if (isLiveDragUiLockActive()) {
      noteProductiveOverlayRefreshDropped(key);
      hlmTrace("hlm_overlay_refresh_decision", {
        caller: meta.caller || "scheduleProductiveOverlayRefresh",
        symbol: key,
        refresh_required: true,
        refresh_scheduled: false,
        skip_reason: "live_drag_ui_lock",
      });
      return;
    }
    if (_realOverlayRefreshTimer) {
      hlmTrace("hlm_overlay_refresh_decision", {
        caller: meta.caller || "scheduleProductiveOverlayRefresh",
        symbol: key,
        refresh_required: true,
        refresh_scheduled: false,
        skip_reason: "coalesced_pending",
      });
    }
    if (_realOverlayRefreshTimer) clearTimeout(_realOverlayRefreshTimer);
    _realOverlayRefreshPendingKey = key;
    _realOverlayRefreshTimer = setTimeout(function () {
      _realOverlayRefreshTimer = null;
      _realOverlayRefreshPendingKey = null;
      if (isLiveDragUiLockActive()) {
        noteProductiveOverlayRefreshDropped(key);
        hlmTrace("hlm_overlay_refresh_failed", { symbol: key, reason: "live_drag_ui_lock_at_dispatch" });
        return;
      }
      hlmTrace("hlm_overlay_refresh_dispatched", {
        symbol: key,
        caller: meta.caller || "scheduleProductiveOverlayRefresh",
        debounce_ms: 140,
      });
      clearProductiveOverlayRefreshDropped(key);
      void window.__researchRefreshOverlaysForSymbol(key, {
        sourceAction: "hlm-overlay-refresh",
        skipCoalesce: false,
        symbolClearGen: null,
      });
    }, 140);
  }

  function maybeRefreshRealManagerPanel(sym, fingerprint, force) {
    if (!window.__HLM_REAL_SESSION_ACTIVE && !window.__HLM_PENDING_ENTRY_SESSION) return;
    if (!force && fingerprint && fingerprint === _lastRealPanelFingerprint) return;
    if (fingerprint) _lastRealPanelFingerprint = fingerprint;
    const key = String(sym || focusSymbol()).toUpperCase();
    void loadStatus(key).then(function (data) {
      if (data) renderPanel(data);
    });
    void refreshLivePreview(key, { finalize: "light" });
  }

  function applyInitialLongTpChartBindingFromRealState(body, sess) {
    const sym = String(body.symbol || sess.symbol || focusSymbol() || "").toUpperCase();
    const sid = String(body.live_setup_id || sess.live_setup_id || "");
    const tg = sess.trade_generation;
    const sessionLive = body.real_session_active === true || sess.real_session_active === true;
    const pending =
      body.pending_entry_session_active === true || sess.pending_entry_session_active === true;

    function clearBinding() {
      window.__HLM_INITIAL_LONG_TP_CHART = {};
      window.__HLM_SUPPRESS_CANONICAL_INITIAL_LONG_TP = false;
    }

    if (!sessionLive && !pending) {
      clearBinding();
      return;
    }

    const incoming = body.initial_long_tp_chart;
    if (!incoming || typeof incoming !== "object") {
      clearBinding();
      return;
    }

    if (incoming.blue_line_exchange_draggable !== true) {
      clearBinding();
      if (incoming.suppress_canonical_long_tp_overlay === true) {
        window.__HLM_INITIAL_LONG_TP_CHART = incoming;
        window.__HLM_SUPPRESS_CANONICAL_INITIAL_LONG_TP = true;
      }
      return;
    }

    const inSym = String(incoming.symbol || "").toUpperCase();
    const inSid = String(incoming.live_setup_id || "");
    const inTg = incoming.trade_generation;
    if (!sym || !inSym || inSym !== sym) {
      clearBinding();
      return;
    }
    if (!sid || !inSid || inSid !== sid) {
      clearBinding();
      return;
    }
    if (inTg == null || tg == null || Number(inTg) !== Number(tg)) {
      clearBinding();
      return;
    }
    if (incoming.initial_tp_ownership_retired === true || incoming.phase === "dynamic") {
      clearBinding();
      return;
    }
    if (incoming.drawing_identity_ambiguous === true) {
      clearBinding();
      return;
    }

    window.__HLM_INITIAL_LONG_TP_CHART = incoming;
    window.__HLM_SUPPRESS_CANONICAL_INITIAL_LONG_TP =
      incoming.suppress_canonical_long_tp_overlay === true;
  }

  function applyPreviewStrategyEditableFromRealState(body, sess) {
    const editable = body.preview_strategy_editable || {};
    const sym = String(body.symbol || sess.symbol || focusSymbol() || "").toUpperCase();
    const sid = String(body.live_setup_id || sess.live_setup_id || "");
    window.__HLM_PREVIEW_STRATEGY_EDITABLE = editable;
    window.__HLM_REHEDGE_PREVIEW_STRATEGY_EDITABLE = editable.re_hedge_50 === true;
    window.__HLM_PARTIAL_TP_PREVIEW_STRATEGY_EDITABLE = editable.hedge_close_25 === true;
    window.__HLM_INITIAL_LONG_TP_PREVIEW_STRATEGY_EDITABLE =
      editable.initial_long_tp === true || editable.initial_short_tp === true;
    window.__HLM_REAL_SESSION_IDENTITY = {
      symbol: sym,
      live_setup_id: sid,
      trade_generation: sess.trade_generation,
    };
    window.__HLM_LAST_REAL_STATE_SESSION = {
      live_setup_id: sid,
      trade_generation: sess.trade_generation,
      symbol: sym,
    };
  }

  function applyRealSessionClientFlags(body) {
    if (!body) return;
    const coord = body.entry_coordination || {};
    const sess = body.session || {};
    const merged = {
      pending_entry_session_active:
        coord.pending_entry_session_active != null
          ? coord.pending_entry_session_active === true
          : body.pending_entry_session_active === true,
      real_session_active:
        coord.real_session_active != null ? !!coord.real_session_active : !!body.real_session_active,
      entry_coordination_active:
        coord.entry_coordination_active != null
          ? coord.entry_coordination_active === true
          : !!(sess.entry_submit_inflight || sess.entry_amend_inflight),
      entry_amend_inflight:
        coord.entry_amend_inflight != null ? coord.entry_amend_inflight === true : !!sess.entry_amend_inflight,
      entry_submit_inflight:
        coord.entry_submit_inflight != null
          ? coord.entry_submit_inflight === true
          : !!sess.entry_submit_inflight,
      entry_order_link_generation:
        coord.entry_order_link_generation != null
          ? coord.entry_order_link_generation
          : sess.entry_order_link_generation,
      entry_coordination_revision: coord.entry_coordination_revision || null,
      entry_cancel_inflight:
        coord.entry_cancel_inflight != null
          ? coord.entry_cancel_inflight === true
          : !!(sess.entry_cancel_inflight || body.entry_cancel_inflight),
    };
    window.__HLM_REAL_SESSION_ACTIVE = merged.real_session_active;
    window.__HLM_PENDING_ENTRY_SESSION = merged.pending_entry_session_active;
    window.__HLM_ENTRY_COORDINATION_ACTIVE = merged.entry_coordination_active;
    if (
      isRealStartRequestInFlight(focusSymbol()) &&
      merged.real_session_active !== true &&
      merged.pending_entry_session_active !== true &&
      merged.entry_coordination_active !== true
    ) {
      window.__HLM_ENTRY_COORDINATION_ACTIVE = true;
    }
    window.__HLM_ENTRY_AMEND_INFLIGHT = merged.entry_amend_inflight;
    window.__HLM_ENTRY_SUBMIT_INFLIGHT = merged.entry_submit_inflight;
    if (merged.entry_order_link_generation != null) {
      window.__HLM_ENTRY_LINK_GENERATION = merged.entry_order_link_generation;
    }
    if (merged.entry_coordination_revision) {
      window.__HLM_ENTRY_COORDINATION_REVISION = merged.entry_coordination_revision;
    }
    if (typeof window.__researchApplyHlmEntryCoordination === "function") {
      window.__researchApplyHlmEntryCoordination(merged);
    }
    window.__HLM_ENTRY_CANCEL_INFLIGHT = merged.entry_cancel_inflight === true;
    const exitLevels = body.exit_levels || {};
    window.__HLM_DYNAMIC_EXITS_ARMED =
      sess.dynamic_exits_armed === true || exitLevels.exit_phase === "dynamic";
    applyInitialLongTpChartBindingFromRealState(body, sess);
    applyPreviewStrategyEditableFromRealState(body, sess);
    window.__HLM_REAL_HEDGE_SIM_DRAWING_ID = null;
    window.__HLM_REAL_HEDGE_ORDER_ID = null;
    window.__HLM_REAL_HEDGE_LIVE_LINE_REF = null;
    window.__HLM_REAL_HEDGE_CONFIRMED_TRIGGER = null;
    window.__HLM_REAL_HEDGE_GENERATION = null;
    window.__HLM_REAL_PARTIAL_TP_ORDER_ID = null;
    window.__HLM_REAL_PARTIAL_TP_LIVE_LINE_REF = null;
    window.__HLM_REAL_PARTIAL_TP_SIM_DRAWING_ID = null;
    window.__HLM_REAL_PARTIAL_TP_CONFIRMED_TRIGGER = null;
    window.__HLM_REAL_REHEDGE_ORDER_ID = null;
    window.__HLM_REAL_REHEDGE_LIVE_LINE_REF = null;
    window.__HLM_REAL_REHEDGE_SIM_DRAWING_ID = null;
    window.__HLM_REAL_REHEDGE_CONFIRMED_TRIGGER = null;
    if (merged.real_session_active === true) {
      Object.keys(sess.order_map || {}).forEach(function (ref) {
        if (ref === "live-entry") return;
        const row = sess.order_map[ref] || {};
        if (row.chart_kind === "hedge_open_real" || row.hedge_action === "hedge_open_50") {
          if (row.drawing_id) window.__HLM_REAL_HEDGE_SIM_DRAWING_ID = String(row.drawing_id);
          window.__HLM_REAL_HEDGE_ORDER_ID = row.order_id ? String(row.order_id) : null;
          window.__HLM_REAL_HEDGE_LIVE_LINE_REF = String(ref);
          window.__HLM_REAL_HEDGE_CONFIRMED_TRIGGER =
            row.confirmed_trigger_price != null
              ? String(row.confirmed_trigger_price)
              : window.__HLM_REAL_HEDGE_CONFIRMED_TRIGGER;
          if (row.generation != null) window.__HLM_REAL_HEDGE_GENERATION = Number(row.generation);
        }
        if (row.chart_kind === "hedge_close_25_real" || row.hedge_action === "hedge_close_25") {
          if (row.drawing_id) window.__HLM_REAL_PARTIAL_TP_SIM_DRAWING_ID = String(row.drawing_id);
          window.__HLM_REAL_PARTIAL_TP_ORDER_ID = row.order_id ? String(row.order_id) : null;
          window.__HLM_REAL_PARTIAL_TP_LIVE_LINE_REF = String(ref);
          window.__HLM_REAL_PARTIAL_TP_CONFIRMED_TRIGGER =
            row.confirmed_trigger_price != null
              ? String(row.confirmed_trigger_price)
              : window.__HLM_REAL_PARTIAL_TP_CONFIRMED_TRIGGER;
        }
        if (row.chart_kind === "re_hedge_real" || row.hedge_action === "re_hedge_50") {
          if (row.drawing_id) window.__HLM_REAL_REHEDGE_SIM_DRAWING_ID = String(row.drawing_id);
          window.__HLM_REAL_REHEDGE_ORDER_ID = row.order_id ? String(row.order_id) : null;
          window.__HLM_REAL_REHEDGE_LIVE_LINE_REF = String(ref);
          window.__HLM_REAL_REHEDGE_CONFIRMED_TRIGGER =
            row.confirmed_trigger_price != null
              ? String(row.confirmed_trigger_price)
              : window.__HLM_REAL_REHEDGE_CONFIRMED_TRIGGER;
        }
      });
    }
    if (typeof window.__researchApplyHlmHedgeBinding === "function") {
      window.__researchApplyHlmHedgeBinding();
    }
    const hedgeOid =
      window.__HLM_REAL_HEDGE_ORDER_ID != null ? String(window.__HLM_REAL_HEDGE_ORDER_ID) : null;
    if (hedgeOid) _lastKnownHedgeOrderId = hedgeOid;
    updateRealCancelButtonState(merged);
    const panel = body.hedge_panel_status || {};
    applyTradingBoxV2FromPayload(body);
    if (!body.trading_box_v2) paintCloseRestTradingBoxCard(panel);
    const hlm = sess.hedge_lifecycle_p1hfg || body.hedge_lifecycle_p1hfg;
    if ($("hlmLiveStatusText") && (panel.primary_label || hlm)) {
      const label = panel.primary_label || "Hedge " + (hlm.hedge_state || "—");
      const sev = panel.severity === "critical" ? " · KRITISCH" : panel.severity === "warning" ? " · Hinweis" : "";
      $("hlmLiveStatusText").textContent = label + sev;
    }
    applyOperatorUiMode({ skip_overlay_refresh: true });
    ensureRealPoll(focusSymbol());
  }

  function realStatePostBody(sym, opts) {
    opts = opts || {};
    const key = String(sym || focusSymbol()).toUpperCase();
    if (opts.full) {
      return {
        symbol: key,
        full_state: true,
        state_mode: "full",
        worker_tick: opts.worker_tick !== false,
      };
    }
    return {
      symbol: key,
      ui_poll: true,
      light_amend_refresh: true,
      state_mode: "light",
      worker_tick: false,
      pending_bind: opts.pending_bind === true,
    };
  }

  function realStateTrailingTradeGeneration() {
    if (_realStateLastTradeGeneration != null) return _realStateLastTradeGeneration;
    if (window.__HLM_TRADE_GENERATION != null) return window.__HLM_TRADE_GENERATION;
    return null;
  }

  function ensureRealStateTrailingStore() {
    if (!_realStateTrailingBySymbol) _realStateTrailingBySymbol = {};
    if (!_realStateTrailingOrder) _realStateTrailingOrder = [];
  }

  function mergeRealStateTrailingOpts(prev, incomingOpts) {
    prev = prev || {};
    return {
      full: !!(prev.full || incomingOpts.full),
      force_panel_refresh: !!(prev.force_panel_refresh || incomingOpts.force_panel_refresh),
      worker_tick: !!(prev.worker_tick || incomingOpts.worker_tick),
      pending_bind: !!(prev.pending_bind || incomingOpts.pending_bind),
      skip_overlay_refresh: !!(prev.skip_overlay_refresh && incomingOpts.skip_overlay_refresh),
      skip_panel_refresh: !!(prev.skip_panel_refresh && incomingOpts.skip_panel_refresh),
    };
  }

  function mergeRealStateTrailingIntent(sym, opts) {
    opts = opts || {};
    const key = String(sym || focusSymbol()).toUpperCase();
    const incomingOpts = {
      full: opts.full === true,
      force_panel_refresh: opts.force_panel_refresh === true,
      worker_tick: opts.worker_tick === true,
      pending_bind: opts.pending_bind === true,
      skip_overlay_refresh: opts.skip_overlay_refresh === true,
      skip_panel_refresh: opts.skip_panel_refresh === true,
    };
    ensureRealStateTrailingStore();
    const existing = _realStateTrailingBySymbol[key];
    if (!existing) {
      _realStateTrailingBySymbol[key] = {
        key: key,
        opts: incomingOpts,
        tg: realStateTrailingTradeGeneration(),
      };
      if (_realStateTrailingOrder.indexOf(key) < 0) _realStateTrailingOrder.push(key);
      return;
    }
    existing.opts = mergeRealStateTrailingOpts(existing.opts, incomingOpts);
    existing.tg = realStateTrailingTradeGeneration();
  }

  function clearRealStateTrailingStoreIfEmpty() {
    if (_realStateTrailingBySymbol && !Object.keys(_realStateTrailingBySymbol).length) {
      _realStateTrailingBySymbol = null;
      _realStateTrailingOrder = null;
    }
    if (_realStateTrailingOrder && !_realStateTrailingOrder.length) {
      if (!_realStateTrailingBySymbol || !Object.keys(_realStateTrailingBySymbol).length) {
        _realStateTrailingBySymbol = null;
        _realStateTrailingOrder = null;
      }
    }
  }

  function dispatchRealStateTrailingFollowUp() {
    if (!_realStateTrailingOrder || !_realStateTrailingOrder.length || !_realStateTrailingBySymbol) {
      _realStateTrailingBySymbol = null;
      _realStateTrailingOrder = null;
      return;
    }
    const key = String(_realStateTrailingOrder.shift() || "").toUpperCase();
    if (!key) {
      clearRealStateTrailingStoreIfEmpty();
      return;
    }
    const trailing = _realStateTrailingBySymbol[key];
    delete _realStateTrailingBySymbol[key];
    clearRealStateTrailingStoreIfEmpty();
    if (!trailing || !trailing.key) {
      dispatchRealStateTrailingFollowUp();
      return;
    }
    void refreshRealState(trailing.key, Object.assign({}, trailing.opts || {}));
  }

  function hlmStatePushStore() {
    if (!_hlmStatePushLastApplied) _hlmStatePushLastApplied = {};
    return _hlmStatePushLastApplied;
  }

  function stateRevisionFromRealBody(body) {
    const sess = body && body.session;
    if (!sess || sess.state_revision == null) return null;
    const n = Number(sess.state_revision);
    return Number.isFinite(n) ? n : null;
  }

  function tradeGenerationFromRealBody(body) {
    const sess = body && body.session;
    if (!sess || sess.trade_generation == null) return null;
    const n = Number(sess.trade_generation);
    return Number.isFinite(n) ? n : null;
  }

  function noteHlmStatePushApplied(sym, meta) {
    const key = String(sym || "").toUpperCase();
    if (!key) return;
    const store = hlmStatePushStore();
    store[key] = Object.assign({}, store[key] || {}, meta || {});
  }

  function shouldApplyIncomingRealState(sym, body, opts) {
    opts = opts || {};
    const key = String(sym || "").toUpperCase();
    const last = hlmStatePushStore()[key];
    if (!last) return true;
    const inTg = tradeGenerationFromRealBody(body);
    const lastTg =
      last.trade_generation != null && Number.isFinite(Number(last.trade_generation))
        ? Number(last.trade_generation)
        : null;
    if (inTg != null && lastTg != null && inTg < lastTg) {
      return false;
    }
    if (opts.source === "sse") {
      if (opts.seq != null && last.seq != null && Number(opts.seq) <= Number(last.seq)) return false;
    }
    if (inTg != null && lastTg != null && inTg > lastTg) {
      return true;
    }
    const rev = stateRevisionFromRealBody(body);
    if (rev != null && last.state_revision != null && rev < Number(last.state_revision)) return false;
    return true;
  }

  async function applyRealStateBody(sym, body, opts) {
    opts = opts || {};
    const key = String(sym || focusSymbol()).toUpperCase();
    if (!body || !body.ok) return body;
    const source = opts.source || "poll";
    const applyPerf0 =
      typeof performance !== "undefined" && performance.now ? performance.now() : null;
    const receiptPerfMs =
      opts.receipt_perf_ms != null
        ? opts.receipt_perf_ms
        : applyPerf0;
    const clientReceivedAtMs =
      opts.client_received_at_ms != null ? opts.client_received_at_ms : Date.now();
    const sessTg = (body.session || {}).trade_generation;
    if (sessTg != null) _realStateLastTradeGeneration = sessTg;
    const fpBefore = _lastRealOrderMapFingerprint;
    applyRealSessionClientFlags(body);
    if (body.real_session_active === true || body.pending_entry_session_active === true) {
      clearRealStartRequestInFlightForSymbol(key);
    }
    const tradingBoxPerf0 =
      typeof performance !== "undefined" && performance.now ? performance.now() : null;
    applyTradingBoxV2FromPayload(body);
    const tradingBoxApplyMs =
      tradingBoxPerf0 != null && typeof performance !== "undefined" && performance.now
        ? Math.round((performance.now() - tradingBoxPerf0) * 1000) / 1000
        : null;
    const fp = realSessionLifecycleFingerprint(body);
    const sessionLive = body.real_session_active === true || body.pending_entry_session_active === true;
    const fpChanged = fp !== fpBefore;
    const stateRevision = stateRevisionFromRealBody(body);
    const pushedAt = opts.pushed_at != null ? opts.pushed_at : null;
    const serverSkewNote =
      pushedAt != null
        ? "client_mono_vs_server_pushed_at_skew_unknown_use_perf_for_intra_browser"
        : null;
    hlmTraceDedup(
      "hlm_real_fp:" + key + ":" + source,
      "hlm_real_state_received",
      {
        symbol: key,
        delivery: source,
        poll_type: body.state_mode === "full" || body.full_state ? "full" : "light",
        order_map_fingerprint_before: fpBefore,
        order_map_fingerprint_after: fp,
        fingerprint_changed: fpChanged,
        requested_skip_overlay_refresh: opts.skip_overlay_refresh === true,
        worker_tick: opts.worker_tick === true,
        response_applied: true,
        trade_generation: (body.session || {}).trade_generation,
        state_revision: stateRevision,
        state_push_reason: opts.state_push_reason || null,
        state_push_seq: opts.seq != null ? opts.seq : null,
        pushed_at: pushedAt,
        client_received_at_ms: clientReceivedAtMs,
        receipt_perf_ms: receiptPerfMs,
        server_skew_note: serverSkewNote,
        trading_box_apply_ms: tradingBoxApplyMs,
      },
      fp
    );
    if (sessionLive) {
      _lastRealOrderMapFingerprint = fp;
    } else if (!body.real_session_active && !body.pending_entry_session_active) {
      _lastRealOrderMapFingerprint = null;
      _lastRealPanelFingerprint = null;
    }
    if (body.state_mode === "full" || body.full_state) {
      renderRealConfirmedOrders(body);
    }
    renderPendingRealEntry(body);
    if (body.position) {
      renderPanel(
        Object.assign(
          {
            symbol: key,
            mode: body.real_session_active ? "REAL_ACTIVE" : body.pending_entry_session_active ? "REAL_PENDING" : "DRAFT",
            real_session_active: body.real_session_active,
            pending_entry_session_active: body.pending_entry_session_active,
          },
          body
        )
      );
    }
    const be = body.combined_be;
    if (be && be.price != null && $("hlmLiveStatusText") && !body.pending_entry_session_active) {
      $("hlmLiveStatusText").textContent =
        "REAL · BE " + be.price + (body.hedge_close_25_fill_confirmed ? " · close25✓" : "");
    }
    const skipOverlay = opts.skip_overlay_refresh === true || source === "sse";
    if (!skipOverlay && typeof window.__researchRefreshOverlays === "function") {
      if (body.pending_entry_session_active) {
        if (typeof window.__researchRefreshOverlaysForSymbol === "function") {
          await window.__researchRefreshOverlaysForSymbol(key, {
            sourceAction: "hlm-overlay-refresh",
            skipCoalesce: false,
            symbolClearGen: null,
          });
        }
      } else if (sessionLive || fpChanged) {
        scheduleProductiveOverlayRefresh(key, { caller: "refreshRealState" });
      } else if (!sessionLive && fpBefore != null) {
        scheduleProductiveOverlayRefresh(key, { caller: "refreshRealState_session_end" });
      }
    } else if (source === "sse") {
      const chartPushMeta = {
        delivery: source,
        state_push_seq: opts.seq != null ? opts.seq : null,
        state_revision: stateRevision,
        pushed_at: pushedAt,
        trade_generation: (body.session || {}).trade_generation,
      };
      if (typeof window.__researchApplyHlmChartsFromPushedState === "function") {
        window.__researchApplyHlmChartsFromPushedState(key, body, chartPushMeta);
      } else if (typeof window.__researchApplyHlmEntryLineFromPushedState === "function") {
        window.__researchApplyHlmEntryLineFromPushedState(key, body);
      }
    }
    if (!opts.skip_panel_refresh && (fpChanged || opts.force_panel_refresh)) {
      maybeRefreshRealManagerPanel(key, fp, !!opts.force_panel_refresh);
    }
    const applyDurationMs =
      applyPerf0 != null && typeof performance !== "undefined" && performance.now
        ? Math.round((performance.now() - applyPerf0) * 1000) / 1000
        : null;
    if (fpChanged) {
      hlmTrace("hlm_real_state_apply_complete", {
        symbol: key,
        delivery: source,
        fingerprint_changed: true,
        apply_duration_ms: applyDurationMs,
        trading_box_apply_ms: tradingBoxApplyMs,
        state_push_seq: opts.seq != null ? opts.seq : null,
        state_revision: stateRevision,
        pushed_at: pushedAt,
        client_received_at_ms: clientReceivedAtMs,
        receipt_perf_ms: receiptPerfMs,
        trade_generation: (body.session || {}).trade_generation,
        server_skew_note: serverSkewNote,
      });
    }
    return body;
  }

  function handleHlmDashboardStateEvent(raw) {
    if (!livePreviewEnabled()) return;
    let ev;
    try {
      ev = JSON.parse(String(raw || ""));
    } catch (e) {
      return;
    }
    if (!ev || ev.schema !== HLM_DASHBOARD_STATE_EVENT_SCHEMA) return;
    const key = String(ev.symbol || "").toUpperCase();
    if (!key) return;
    if (!shouldApplyIncomingRealState(key, ev.state, { source: "sse", seq: ev.seq })) return;
    noteHlmStatePushApplied(key, {
      seq: ev.seq,
      state_revision: ev.state_revision,
      trade_generation: ev.trade_generation,
    });
    const receiptPerfMs =
      typeof performance !== "undefined" && performance.now ? performance.now() : null;
    void applyRealStateBody(key, ev.state, {
      source: "sse",
      skip_overlay_refresh: true,
      skip_panel_refresh: false,
      state_push_reason: ev.reason,
      seq: ev.seq,
      pushed_at: ev.pushed_at != null ? ev.pushed_at : null,
      client_received_at_ms: Date.now(),
      receipt_perf_ms: receiptPerfMs,
    });
  }

  function ensureHlmDashboardStateEventStream() {
    if (!livePreviewEnabled()) return;
    if (typeof EventSource === "undefined") return;
    if (_hlmDashboardStateEventSource) return;
    const url = dashUrl("/api/research/hlm/state-events/stream");
    try {
      _hlmDashboardStateEventSource = new EventSource(url);
    } catch (e) {
      _hlmDashboardStateEventSource = null;
      return;
    }
    _hlmDashboardStateEventSource.addEventListener("hlm_state", function (ev) {
      handleHlmDashboardStateEvent(ev && ev.data);
    });
    _hlmDashboardStateEventSource.onerror = function () {
      /* poll + reconnect resync remain authoritative recovery paths */
    };
  }

  async function refreshRealState(sym, opts) {
    if (!livePreviewEnabled()) return null;
    opts = opts || {};
    const key = String(sym || focusSymbol()).toUpperCase();
    if (_realStateInFlight) {
      mergeRealStateTrailingIntent(key, opts);
      return _realStateInFlight;
    }
    _realStateInFlight = (async function () {
      try {
        const body = await sendJson("/api/research/hlm/live/real/state", "POST", realStatePostBody(key, opts));
        if (body && body.ok) {
          if (shouldApplyIncomingRealState(key, body, { source: "poll" })) {
            await applyRealStateBody(key, body, Object.assign({ source: "poll" }, opts));
            noteHlmStatePushApplied(key, {
              state_revision: stateRevisionFromRealBody(body),
              trade_generation: tradeGenerationFromRealBody(body),
            });
          }
        }
        return body;
      } finally {
        _realStateInFlight = null;
        dispatchRealStateTrailingFollowUp();
      }
    })();
    return _realStateInFlight;
  }

  async function refreshRealStateLight(sym, opts) {
    opts = opts || {};
    const merged = Object.assign({ full: false }, opts);
    if (opts.skip_overlay_refresh === true) merged.skip_overlay_refresh = true;
    return refreshRealState(sym, merged);
  }

  function ensureRealPoll(sym) {
    const s = sym || focusSymbol();
    const pollActive =
      window.__HLM_REAL_SESSION_ACTIVE === true ||
      window.__HLM_PENDING_ENTRY_SESSION === true ||
      window.__HLM_ENTRY_COORDINATION_ACTIVE === true ||
      isRealStartRequestInFlight(s);
    if (!pollActive) {
      if (_realPollTimer) clearInterval(_realPollTimer);
      if (_realWorkerPollTimer) clearInterval(_realWorkerPollTimer);
      _realPollTimer = null;
      _realWorkerPollTimer = null;
      _realPollSymbol = null;
      return;
    }
    if (_realPollTimer && _realPollSymbol === s) {
      if (window.__HLM_REAL_SESSION_ACTIVE === true && !_realWorkerPollTimer) {
        _realWorkerPollTimer = setInterval(function () {
          void refreshRealState(s, {
            full: true,
            worker_tick: false,
            skip_overlay_refresh: false,
            force_panel_refresh: true,
          });
        }, 20000);
      }
      if (window.__HLM_REAL_SESSION_ACTIVE !== true && _realWorkerPollTimer) {
        clearInterval(_realWorkerPollTimer);
        _realWorkerPollTimer = null;
      }
      return;
    }
    if (_realPollTimer) clearInterval(_realPollTimer);
    if (_realWorkerPollTimer) clearInterval(_realWorkerPollTimer);
    _realPollTimer = null;
    _realWorkerPollTimer = null;
    _realPollSymbol = s;
    _realPollTick = 0;
    _realPollTimer = setInterval(function () {
      _realPollTick += 1;
      maybeRetryProductiveOverlayRefreshAfterDrag();
      const pendingBind = window.__HLM_PENDING_ENTRY_SESSION === true && _realPollTick % 15 === 0;
      if (_realPollTick % 40 === 0 && window.__HLM_REAL_SESSION_ACTIVE) {
        void refreshRealState(s, {
          full: true,
          worker_tick: false,
          skip_overlay_refresh: false,
          force_panel_refresh: true,
        });
        return;
      }
      void refreshRealStateLight(s, { pending_bind: pendingBind, skip_overlay_refresh: false });
    }, 1000);
    if (window.__HLM_REAL_SESSION_ACTIVE === true) {
      _realWorkerPollTimer = setInterval(function () {
        void refreshRealState(s, {
          full: true,
          worker_tick: false,
          skip_overlay_refresh: false,
          force_panel_refresh: true,
        });
      }, 20000);
    }
  }

  function renderMockConfirmedOrders(payload) {
    const ul = $("hlmMockConfirmedOrders");
    if (!ul) return;
    ul.innerHTML = "";
    const rows = (payload && payload.mock_orders) || [];
    const stops = (payload && payload.trading_stops) || {};
    rows.forEach(function (row) {
      const li = document.createElement("li");
      li.className = "hlm-line-row";
      li.textContent =
        (row.hedge_action || row.side || "order") +
        " · " +
        (row.status || "?") +
        " · qty " +
        (row.qty || "—") +
        " · px " +
        (row.price || "—") +
        " · #" +
        (row.order_id || "").slice(0, 8);
      ul.appendChild(li);
    });
    Object.keys(stops).forEach(function (leg) {
      const ts = stops[leg] || {};
      const li = document.createElement("li");
      li.className = "hlm-line-row";
      li.textContent =
        "trading_stop " + leg + " · " + (ts.status || "Active") + " · px " + (ts.price || ts.trigger_price || "—");
      ul.appendChild(li);
    });
    if (!rows.length && !Object.keys(stops).length) {
      const li = document.createElement("li");
      li.textContent = "Keine bestätigten Mock-Orders";
      ul.appendChild(li);
    }
  }

  async function refreshMockState(sym) {
    if (!mockExecutionEnabled() || !livePreviewEnabled()) return;
    const body = await sendJson("/api/research/hlm/live/mock/state", "POST", { symbol: sym || focusSymbol() });
    if (body.ok) renderMockConfirmedOrders(body);
    return body;
  }

  function renderLiveOrderPlan(rows, prepared) {
    const ul = $("hlmLiveOrderPlan");
    if (!ul) return;
    ul.innerHTML = "";
    const pmap = {};
    (prepared || []).forEach(function (p) {
      if (p && p.live_line_ref) pmap[p.live_line_ref] = p;
    });
    (rows || []).forEach(function (row) {
      const li = document.createElement("li");
      li.className = "hlm-line-row";
      const prep = pmap[row.live_line_ref] || null;
      const exchangeActive = prep && prep.exchange_submitted === true && prep.prepare_only === false;
      const st = exchangeActive
        ? "EXCHANGE_ACTIVE"
        : prep && prep.body
          ? prep.ok
            ? "PREPARED"
            : "BLOCKED"
          : row.placeable_at_start;
      const suffix = exchangeActive ? "" : prep && prep.prepare_only !== false ? " · prepare_only" : "";
      li.textContent =
        (row.action || "") +
        " @ " +
        (row.trigger_price_exchange || "") +
        " · " +
        st +
        suffix;
      ul.appendChild(li);
    });
  }

  function renderLivePreviewState(payload, opts) {
    opts = opts || {};
    const symU = String((payload && payload.preview && payload.preview.symbol) || focusSymbol() || "").toUpperCase();
    const sec = $("hlmLivePreviewSection");
    if (!sec || !livePreviewEnabled()) {
      if (sec) sec.hidden = true;
      return;
    }
    if (payload && payload.preview) {
      if (opts.skip_revision_accept === true) {
        if (!livePreviewPresentationPayloadSafe(symU, payload)) {
          return;
        }
        const wm = _hlmPreviewRevision[symU];
        const prevRev =
          payload.preview.revision != null ? Number(payload.preview.revision) : null;
        if (wm != null && prevRev != null && prevRev !== wm) {
          if (!opts.silent) {
            hlmTrace("hlm_preview_render_revision_skipped", {
              symbol: symU,
              reason: "presentation_revision_mismatch_watermark",
              watermark: wm,
              preview_revision: prevRev,
              source: opts.revision_source || "unknown",
            });
          }
          return;
        }
      } else {
        const revisionAccepted = applyAcceptedLivePreviewRevision(symU, payload, {
          source: opts.revision_source || "render_live_preview_state",
          silent: opts.silent_revision_accept === true,
        });
        if (!revisionAccepted) {
          return;
        }
      }
    }
    sec.hidden = false;
    if (payload && payload.close_rest_offset) {
      window.__HLM_LAST_CLOSE_REST_OFFSET = payload.close_rest_offset;
    }
    const prev = payload && payload.preview;
    const val = (payload && payload.validation) || {};
    const st = $("hlmLiveStatusText");
    if (st) {
      const ex = (prev && prev.readiness && prev.readiness.data_source) || "—";
      st.textContent = prev
        ? "LIVE V1 · revision " + (prev.revision || "—") + " · " + ex
        : "Kein LIVE-Preview — SIM-Konfiguration übernehmen";
    }
    const pq = $("hlmLivePlannedQty");
    if (pq && prev && prev.strategy) pq.textContent = prev.strategy.planned_long_qty || "—";
    const rd = $("hlmLiveReadiness");
    if (rd && prev && prev.readiness) {
      rd.textContent =
        (prev.readiness.data_source || "—") +
        " · variant " +
        (prev.readiness.variant || "—");
    }
    const ev = $("hlmLiveEntryValid");
    if (ev) ev.textContent = val.entry_valid === true ? "JA" : val.entry_valid === false ? "NEIN" : "—";
    const hv = $("hlmLiveHedgeValid");
    if (hv) {
      if (val.entry_only === true) hv.textContent = "n/v (Entry-only)";
      else hv.textContent = val.hedge_valid === true ? "JA" : val.hedge_valid === false ? "NEIN" : "—";
    }
    const pm = $("hlmLivePrepMode");
    if (pm) {
      const mode = val.preparation_mode || (prev && prev.strategy && prev.strategy.preparation_mode) || "—";
      pm.textContent = mode === "entry_only" ? "Entry-only" : mode === "full_hedge" ? "Full hedge" : mode;
    }
    const vv = $("hlmLiveValid");
    if (vv) vv.textContent = val.valid ? "JA" : "NEIN";
    const vr = $("hlmLiveValidationReasons");
    if (vr) {
      const dr = (val.display_reasons && val.display_reasons.length && val.display_reasons) || [];
      const er = val.entry_reasons || [];
      const hr = val.entry_only ? [] : val.hedge_reasons || [];
      const all = dr.length ? dr : [].concat(er, hr);
      vr.textContent = all.length ? all.join(" · ") : "—";
    }
    const eow = $("hlmLiveEntryOnlyWarn");
    if (eow) eow.hidden = !(val.entry_only === true || (prev && prev.strategy && prev.strategy.preparation_mode === "entry_only"));
    const bl = $("hlmLiveBlockers");
    if (bl) {
      const parts = [];
      if (val.exchange_blockers && val.exchange_blockers.length) {
        parts.push("Exchange: " + val.exchange_blockers.join(", "));
      }
      if (val.exchange_blocker_details && val.exchange_blocker_details.length) {
        parts.push(val.exchange_blocker_details.join(" · "));
      }
      if (val.policy_blockers && val.policy_blockers.length) {
        parts.push("Policy: " + val.policy_blockers.join(", "));
      }
      if (val.real_arm_blockers && val.real_arm_blockers.length) {
        parts.push("REAL: " + val.real_arm_blockers.join(", "));
      }
      if (!parts.length) {
        const blockers = (val.safety_blockers || (prev && prev.safety_blockers)) || [];
        parts.push(blockers.length ? blockers.join(", ") : "—");
      }
      bl.textContent = parts.join(" · ");
    }
    if (prev && prev.order_plan) renderLiveOrderPlan(prev.order_plan, prev.prepared_orders);
    if (prev) {
      window.__HLM_LIVE_PREVIEW_ACTIVE = true;
      window.__HLM_LIVE_LAST_PREVIEW = prev;
      const wm = _hlmPreviewRevision[symU];
      if (wm != null) window.__HLM_LIVE_PREVIEW_REVISION = wm;
    }
    window.__HLM_LIVE_LAST_VALIDATION = val;
    const startBtn = $("hlmLiveStartBtn");
    if (startBtn) {
      const allowed = hlmLiveStartButtonEnabled(val);
      startBtn.disabled = !allowed;
      startBtn.title = allowed
        ? val.entry_only
          ? "START REAL Entry-only — keine Hedge-Absicherung"
          : "START REAL — ausdrückliche Orderausführung"
        : val.ready_for_start === false && val.entry_valid
          ? "Entry OK — Exchange/Policy/REAL-Arm oder Sync prüfen"
          : "REAL gesperrt — HLM_LIVE_USER_REAL_ARMED + HLM_LIVE_REAL_WRITES";
      startBtn.textContent = allowed ? "START REAL TRADING" : "START REAL TRADING 🔒";
    }
    emitStartButtonState(val, "renderLivePreviewState");
    const mockPanel = $("hlmLiveMockPanel");
    if (mockPanel) mockPanel.hidden = !mockExecutionEnabled();
    if (mockExecutionEnabled()) refreshMockState(focusSymbol());
    renderTradingBoxFromPreview(prev, val);
    applyTradingBoxV2FromPayload(payload);
    applyCloseRestOffsetUi(payload);
    if (prev && prev.strategy && !entryFieldsDriftFromStrategy(prev.strategy)) {
      clearEntrySyncPending();
    }
    const syncUi = syncStatusFromPreview(prev, val);
    setLiveSyncStatus(syncUi.state, syncUi.detail);
    refreshLiveDragStartButton(val);
  }

  async function refreshLivePreviewHttp(sym, opts) {
    if (!livePreviewEnabled()) return null;
    opts = opts || {};
    const symU = String(sym || focusSymbol()).toUpperCase();
    const finalize = opts.finalize || "light";
    const url =
      "/api/research/hlm/live/preview?symbol=" +
      encodeURIComponent(symU) +
      "&finalize=" +
      encodeURIComponent(finalize);
    return sendJson(url, "GET");
  }

  async function refreshLivePreview(sym, opts) {
    if (!livePreviewEnabled()) return;
    opts = opts || {};
    const symU = String(sym || focusSymbol()).toUpperCase();
    const finalize = opts.finalize || "light";
    if (opts._previewMutationInternal) {
      return refreshLivePreviewHttp(sym, opts);
    }
    if (finalize === "light") {
      if (_hlmPreviewInflight && _hlmPreviewInflightSym === symU) {
        return _hlmPreviewInflight;
      }
      const req = refreshLivePreviewHttp(symU, opts).then(function (body) {
        if (!body || body.success === false || body.ok === false) {
          if (body && body.http_status === 403) return body;
          return body;
        }
        if (livePreviewResponseStale(symU, body)) {
          return body;
        }
        if (
          !applyAcceptedLivePreviewRevision(symU, body, {
            source: "refresh_live_preview_light",
          })
        ) {
          return body;
        }
        if (livePreviewPresentationPayloadSafe(symU, body)) {
          renderLivePreviewState(body, {
            skip_revision_accept: true,
            revision_source: "refresh_live_preview_light",
          });
        }
        return body;
      });
      _hlmPreviewInflightSym = symU;
      _hlmPreviewInflight = req.finally(function () {
        if (_hlmPreviewInflight === req) {
          _hlmPreviewInflight = null;
        }
      });
      return _hlmPreviewInflight;
    }
    const refreshCmdSnap = capturePreviewMutationCommandSnapshot(symU);
    return enqueuePreviewMutation(
      symU,
      async function (ctx) {
        const body = await refreshLivePreviewHttp(symU, opts);
        if (!body || body.success === false || body.ok === false) {
          return { body: body };
        }
        let fin = null;
        if (body.preview) {
          fin = ctx.renderAccepted(body, {
            revision_source: "refresh_live_preview_" + finalize,
          });
        }
        return previewMutationOutcome(fin, { body: body });
      },
      refreshCmdSnap,
      { allowNoPreviewId: true }
    ).then(function (result) {
      return result && result.body !== undefined ? result.body : result;
    });
  }

  function bindLivePreview() {
    if (!livePreviewEnabled()) return;
    const prep = $("hlmLivePrepareBtn");
    const valBtn = $("hlmLiveValidateBtn");
    const disc = $("hlmLiveDiscardBtn");
    const realCancelBtn = $("hlmRealCancelEntryBtn");
    if (realCancelBtn) {
      realCancelBtn.addEventListener("click", async function () {
        const sym = focusSymbol();
        const st = await refreshRealStateLight(sym);
        const pe = (st && st.pending_entry_display) || {};
        await cancelRealEntry({
          symbol: sym,
          live_line_ref: "live-entry",
          order_id: pe.order_id || "",
          limit_price: pe.limit_price || "",
          leaves_qty: pe.qty || pe.leaves_qty || "",
        });
      });
    }
    const start = $("hlmLiveStartBtn");
  if (start) {
    start.addEventListener("click", async function () {
      if (!hlmLiveStartButtonEnabled(window.__HLM_LIVE_LAST_VALIDATION)) {
        pushStartDiag("start_rejected", { reason: "start_button_disabled_guard" });
        return;
      }
      window.__HLM_START_DIAG = [];
      pushStartDiag("operator_click_received", {
        setup_id: (window.__HLM_LIVE_LAST_PREVIEW || {}).live_setup_id || null,
        preview_revision: window.__HLM_LIVE_PREVIEW_REVISION,
      });
      emitStartButtonState(window.__HLM_LIVE_LAST_VALIDATION, "start_click");
      ensureHlmDashboardStateEventStream();
      const sym = focusSymbol();
      try {
        if (!(await ensureRealStartPreviewReady(sym))) {
          pushStartDiag("start_rejected", { reason: "preview_not_ready_for_start" });
          const val = window.__HLM_LIVE_LAST_VALIDATION || {};
          const reasons = []
            .concat(val.display_reasons || [])
            .concat(val.exchange_blockers || [])
            .concat(val.policy_blockers || []);
          reportHlmFailure("REAL START", {
            message: reasons.join(" · ") || "Aktuelle Einstellungen nicht startbereit"
          });
          return;
        }
      } catch (err) {
        reportHlmFailure("REAL START", {
          message: String(err && err.message ? err.message : err)
        });
        return;
      }

      if (focusSymbol() !== sym ||
          !hlmLiveStartButtonEnabled(window.__HLM_LIVE_LAST_VALIDATION) ||
          !hlmLiveStartPreviewReady(window.__HLM_LIVE_LAST_VALIDATION)) {
        return;
      }

      const payload = { symbol: sym, user_confirmed_real_start: false };
      const prev = window.__HLM_LIVE_LAST_PREVIEW;
      const variant = prev && prev.readiness && prev.readiness.variant;
      const strat = (prev && prev.strategy) || {};
      const entryType = strat.entry_type || "Market";
      const limitPx = strat.limit_price || "—";
      const q0 = strat.planned_long_qty || "—";
      const primarySide = String(
        (prev && prev.primary_side) || strat.primary_side || (prev && prev.bias) || "long"
      ).trim().toLowerCase();
      const primaryLabel = primarySide === "short" ? "Short" : "Long";
      const entryOnly =
        strat.preparation_mode === "entry_only" ||
        (window.__HLM_LIVE_LAST_VALIDATION && window.__HLM_LIVE_LAST_VALIDATION.entry_only === true);
      let confirmMsg =
        "START REAL TRADING — echte Bybit-Orders.\n\n" +
        sym +
        " · Variant " +
        (variant || "A") +
        "\n" +
        entryType +
        " " + primaryLabel + " Qty " +
        q0;
      if (String(entryType).toLowerCase() === "limit") {
        confirmMsg += " @ " + limitPx;
      }
      if (entryOnly) {
        confirmMsg +=
          "\n\nACHTUNG: Keine automatische Hedge-Absicherung konfiguriert.\n" +
          "Es werden nur Entry-Orders vorbereitet — keine Hedge-Linien.";
      }
      confirmMsg += "\n\nFortfahren?";
      pushStartDiag("confirm_dialog_open", { entry_only: entryOnly, variant: variant || "A" });
      if (entryOnly) {
        if (
          !window.confirm(
            "Entry-only REAL START — keine Hedge-Absicherung.\n\nFortfahren?"
          )
        ) {
          pushStartDiag("start_rejected", { reason: "entry_only_confirm_declined" });
          return;
        }
        payload.user_confirmed_entry_only_no_hedge = true;
      }
      if (variant === "B") {
        if (!window.confirm("Bestehende " + primaryLabel + "-Position auf Bybit explizit übernehmen (Variant B)?")) {
          pushStartDiag("start_rejected", { reason: "variant_b_adopt_declined" });
          return;
        }
        payload.adopt_existing_long_confirmed = true;
        payload.user_confirm_adopt = true;
      } else if (!window.confirm(confirmMsg)) {
        pushStartDiag("start_rejected", { reason: "primary_confirm_declined" });
        return;
      }
      pushStartDiag("confirm_accepted", {
        readiness: prev && prev.readiness,
        ready_for_start: window.__HLM_LIVE_LAST_VALIDATION && window.__HLM_LIVE_LAST_VALIDATION.ready_for_start,
        live_setup_id: (prev || {}).live_setup_id || null,
      });
      payload.user_confirmed_real_start = true;
      if (isRealStartRequestInFlight(sym)) {
        pushStartDiag("start_suppressed", {
          reason: "start_request_in_flight",
          symbol: sym,
        });
        return;
      }
      const startCorr =
        "hlm-start:" +
        sym +
        ":" +
        Date.now().toString(36) +
        ":" +
        Math.random().toString(36).slice(2, 8);
      payload.correlation_id = startCorr;
      const startClickMs =
        typeof performance !== "undefined" && performance.now ? performance.now() : null;
      function postStartFrontendAudit(phase, extra) {
        const row = Object.assign(
          {
            symbol: sym,
            event_type: "entry_start_frontend",
            correlation_id: startCorr,
            phase: phase,
            start_click_ms: startClickMs,
          },
          extra || {}
        );
        try {
          sendJson("/api/research/hlm/entry/drag/frontend-audit", "POST", row);
        } catch (_e) {}
      }
      postStartFrontendAudit("start_click_confirmed", {});
      if (window.HlmExecutionTrace) {
        window.HlmExecutionTrace.operatorAction("START_REAL", payload || {});
      }
      window.__HLM_REAL_SESSION_ACTIVE = false;
      window.__HLM_PENDING_ENTRY_SESSION = false;
      window.__HLM_ENTRY_COORDINATION_ACTIVE = true;
      armRealStartRequestInFlight(sym, startCorr);
      ensureRealPoll(sym);
      if (window.__researchBumpHlmOverlayFetch) {
        window.__researchBumpHlmOverlayFetch(sym);
      }
      if (window.__researchSetStatus) window.__researchSetStatus("REAL START…", "info");
      if (window.HlmExecutionTrace && window.HlmExecutionTrace.busyTransition) {
        window.HlmExecutionTrace.busyTransition("set", "live_start", {
          correlation_id: startCorr,
          symbol: sym,
        });
      }
      pushStartDiag("start_request_dispatched", { correlation_id: startCorr, payload_keys: Object.keys(payload) });
      let body;
      try {
        body = await sendJson("/api/research/hlm/live/start", "POST", payload);
      } catch (startErr) {
        pushStartDiag("start_request_failed", {
          correlation_id: startCorr,
          error: String(startErr && startErr.message ? startErr.message : startErr),
        });
        if (window.HlmExecutionTrace && window.HlmExecutionTrace.busyTransition) {
          window.HlmExecutionTrace.busyTransition("clear", "live_start", {
            outcome: "exception",
            correlation_id: startCorr,
          });
        }
        throw startErr;
      }
      const httpResponseMs =
        typeof performance !== "undefined" && performance.now && startClickMs != null
          ? performance.now() - startClickMs
          : null;
      postStartFrontendAudit("http_response", {
        http_response_ms: httpResponseMs,
        entry_submit_status: body.entry_submit_status,
        pending_entry_session_active: body.pending_entry_session_active,
      });
      pushStartDiag("http_response", {
        correlation_id: startCorr,
        http_response_ms: httpResponseMs,
        ok: body.ok,
        exchange_success: body.exchange_success,
        real_session_active: body.real_session_active,
        pending_entry_session_active: body.pending_entry_session_active,
        reason: body.reason || body.message || null,
      });
      if (window.HlmExecutionTrace && window.HlmExecutionTrace.busyTransition) {
        window.HlmExecutionTrace.busyTransition("clear", "live_start", {
          outcome: body.exchange_success || body.ok ? "ok" : "rejected",
          correlation_id: startCorr,
        });
      }
      const writes = body.actual_exchange_writes || 0;
      const pendingEntry = body.pending_entry_session_active === true;
      const exchangeOk =
        body.exchange_success === true ||
        (body.ok === true && (body.real_session_active === true || pendingEntry));
      if (!realStartResponseCorrelationMatches(sym, startCorr)) {
        pushStartDiag("start_response_stale", {
          correlation_id: startCorr,
          symbol: sym,
        });
        return;
      }
      const sessionAlreadyLive =
        window.__HLM_REAL_SESSION_ACTIVE === true || window.__HLM_PENDING_ENTRY_SESSION === true;
      clearRealStartRequestInFlight(sym, startCorr);
      if (exchangeOk && (body.real_session_active || pendingEntry)) {
        const symU = String(sym || "").toUpperCase();
        if (shouldApplyIncomingRealState(symU, body, { source: "start_response" })) {
          applyRealSessionClientFlags(body);
        }
        if (window.__researchBumpHlmOverlayFetch) {
          window.__researchBumpHlmOverlayFetch(sym);
        }
        const est = body.entry_submit_status || "";
        if (window.__researchSetStatus) {
          window.__researchSetStatus(
            pendingEntry
              ? "Limit pending ACK · Entry " + (est || "—") + " · writes " + writes
              : "REAL aktiv · Entry " + (est || "—") + " · writes " + writes,
            est === "DEFINITIVELY_REJECTED" ? "error" : pendingEntry ? "info" : "ok"
          );
        }
        ensureRealPoll(sym);
        await refreshRealState(sym, { full: true, worker_tick: false });
        if (typeof window.__researchRefreshOverlays === "function") {
          await window.__researchRefreshOverlays(sym);
        }
        const overlayVisibleMs =
          typeof performance !== "undefined" && performance.now && startClickMs != null
            ? performance.now() - startClickMs
            : null;
        postStartFrontendAudit("overlay_visible", { overlay_visible_ms: overlayVisibleMs });
        const pe = window.__HLM_PENDING_ENTRY || {};
        const realDraggable =
          pendingEntry &&
          pe &&
          (pe.draggable === true || pe.metadata && pe.metadata.draggable === true);
        if (realDraggable) {
          postStartFrontendAudit("overlay_draggable", {
            overlay_draggable_ms: overlayVisibleMs,
          });
        }
        await refresh(sym);
        await refreshLivePreview(sym, { finalize: "sync" });
        return;
      }
      if (sessionAlreadyLive) {
        pushStartDiag("start_rejected_ignored_confirmed_session", {
          correlation_id: startCorr,
          symbol: sym,
        });
        return;
      }
      window.__HLM_REAL_SESSION_ACTIVE = false;
      window.__HLM_ENTRY_COORDINATION_ACTIVE = false;
      ensureRealPoll(sym);
      const errRoot = body.real_start_error || body;
      const err = body.exchange_error || errRoot.exchange_error || errRoot || {};
      const stage = errRoot.execution_stage || body.execution_stage || "";
      const parts = [
        "REAL START fehlgeschlagen",
        body.reason || errRoot.reason || body.message || "",
        stage ? "stage=" + stage : "",
        body.entry_submit_status || errRoot.entry_submit_status
          ? "entry_status=" + (body.entry_submit_status || errRoot.entry_submit_status)
          : "",
        errRoot.error === "canonical_place_unavailable" || err.error === "canonical_place_unavailable"
          ? "canonical_order_manager"
          : "",
        err.ret_msg || err.message || errRoot.error || "",
        errRoot.manager_class ? "om=" + errRoot.manager_class : "",
        "writes=" + writes,
      ].filter(Boolean);
      pushStartDiag("start_rejected", {
        correlation_id: startCorr,
        reason: parts.join(" · "),
        stage: stage,
        writes: writes,
      });
      if (window.__researchSetStatus) window.__researchSetStatus(parts.join(" · "), "error");
      await refreshLivePreview(sym, { finalize: "full" });
    });
  }
    const safeReset = $("hlmSafeResetSetupBtn");
    if (safeReset) {
      safeReset.addEventListener("click", async function () {
        const sym = focusSymbol();
        const runFlow =
          typeof HlmSafeResetClientV1 !== "undefined" && HlmSafeResetClientV1.runSafeResetClickFlow;
        if (!runFlow) {
          reportHlmFailure("RESET SETUP", { message: "safe reset client unavailable" });
          return;
        }
        const msg =
          "RESET SETUP — bereinigt HLM Prepared-Daten für " +
          sym +
          ".\n\n" +
          "• Hedge-Action-Linien werden archiviert und vom Chart entfernt\n" +
          "• LIVE-Preview wird verworfen\n" +
          "• SIM pending_entry wird zurückgesetzt\n" +
          "• Long-Menge, Entry-Typ und Close-Rest-Offset bleiben in der Trading-Box\n" +
          "• Keine alten Triggerpreise\n\n" +
          "Nur bei bestätigtem Exchange-Flat. Fortfahren?";
        const symUReset = String(sym || "").toUpperCase();
        clearRealStartRequestInFlightForSymbol(symUReset);
        const resetCmdSnap = capturePreviewMutationCommandSnapshot(symUReset);
        const result = await enqueuePreviewMutation(
          symUReset,
          async function () {
            return runFlow(sym, {
          now: function () {
            return typeof performance !== "undefined" ? performance.now() : Date.now();
          },
          trace: function (name, payload) {
            hlmTrace(name, payload || {});
          },
          confirmOperator: function () {
            return window.confirm(msg);
          },
          buildPayload: function (symU) {
            return {
              symbol: symU,
              confirm: true,
              planned_long_qty: $("hlmTradeQty") && $("hlmTradeQty").value,
              entry_type: $("hlmTradeEntryType") && $("hlmTradeEntryType").value,
              close_rest_offset_pct: $("hlmCloseRestOffsetPct") && $("hlmCloseRestOffsetPct").value,
            };
          },
          postReset: function (payload) {
            return sendJson("/api/research/hlm/live/preview/safe-reset-setup", "POST", payload);
          },
          reportFailure: function (body) {
            reportHlmFailure("RESET SETUP", body, body && body.http_status);
          },
          setSetupResetEpoch: function (symU, epoch, liveSetupId) {
            if (symU === String(focusSymbol() || "").toUpperCase()) {
              window.__HLM_SETUP_RESET_EPOCH = epoch;
            }
            window.__HLM_LAST_RESET_AUTHORITY = {
              symbol: symU,
              setup_reset_epoch: epoch,
              live_setup_id: liveSetupId,
            };
          },
          noteResetWatermark: function (symU, body) {
            noteV2ChartResetWatermark(symU, body);
          },
          applyPreservedPreferences: function (prefs) {
            prefs = prefs || {};
            if (prefs.planned_long_qty && $("hlmTradeQty")) $("hlmTradeQty").value = prefs.planned_long_qty;
            if (prefs.entry_type && $("hlmTradeEntryType")) $("hlmTradeEntryType").value = prefs.entry_type;
            if (prefs.close_rest_offset_pct && $("hlmCloseRestOffsetPct")) {
              $("hlmCloseRestOffsetPct").value = prefs.close_rest_offset_pct;
            }
            if ($("hlmTradeLimitPrice")) $("hlmTradeLimitPrice").value = "";
          },
          invalidatePreviewClient: function (symU, opts) {
            invalidateLivePreviewClientState(symU, opts || {});
          },
          expectedLiveSetupId: function (symU) {
            const snap = window.__HLM_LAST_STATUS_SNAPSHOT;
            if (!snap || String(snap.symbol || "").toUpperCase() !== symU) return "";
            return String(snap.live_setup_id || "").trim();
          },
          expectedHedgeSetupId: function (symU) {
            const snap = window.__HLM_LAST_STATUS_SNAPSHOT;
            if (!snap || String(snap.symbol || "").toUpperCase() !== symU) return "";
            return String(snap.hedge_setup_id || "").trim();
          },
          clearTradingBox: function (symU) {
            clearTradingBoxAfterReset(symU);
          },
          purgeDrawingsLocal: function (symU, ids) {
            if (typeof window.__researchPurgeChartDrawingsLocal === "function") {
              return window.__researchPurgeChartDrawingsLocal(symU, ids);
            }
            return null;
          },
          applyWorkspaceSnapshot: async function (snap) {
            if (typeof window.__researchApplyWorkspaceSnapshot === "function") {
              await window.__researchApplyWorkspaceSnapshot(snap);
            } else if (typeof window.__researchApplyWorkspace === "function") {
              window.__researchApplyWorkspace(snap);
            }
          },
          applyWorkspace: function (snap) {
            if (typeof window.__researchApplyWorkspace === "function") {
              window.__researchApplyWorkspace(snap);
            }
          },
          refreshStatus: function (symU) {
            return refresh(symU);
          },
          renderPanel: function (hlm) {
            renderPanel(hlm);
          },
          renderSimHistory: function (lab) {
            renderSimHistory(lab);
          },
          renderLivePreviewState: function () {
            renderLivePreviewState({ validation: window.__HLM_LIVE_LAST_VALIDATION });
          },
          symbolClearGeneration: function (symU) {
            return typeof window.__researchSymbolClearGeneration === "function"
              ? window.__researchSymbolClearGeneration(symU)
              : null;
          },
          refreshOverlaysForSymbol: function (symU) {
            if (typeof window.__researchRefreshOverlaysForSymbol === "function") {
              return window.__researchRefreshOverlaysForSymbol(symU);
            }
            return Promise.resolve();
          },
          reloadVisible: function () {
            if (window.__researchReloadVisible) {
              return window.__researchReloadVisible();
            }
            return Promise.resolve();
          },
          refreshLivePreviewLight: function (symU) {
            return refreshLivePreview(symU, {
              finalize: "light",
              _previewMutationInternal: true,
            });
          },
        });
          },
          resetCmdSnap,
          { allowNoPreviewId: true }
        );
        if (result && result.ok && window.__researchSetStatus) {
          window.__researchSetStatus(
            "RESET SETUP OK — neue Linien zeichnen und zuweisen",
            "ok"
          );
        }
      });
    }
    if (prep) {
      prep.addEventListener("click", function () {
        void runOperatorLivePrepareLong("live_prepare_btn");
      });
    }
    if (valBtn) {
      valBtn.addEventListener("click", async function () {
        const sym = focusSymbol();
        const symU = String(sym || "").toUpperCase();
        const validateCmdSnap = capturePreviewMutationCommandSnapshot(symU);
        await enqueuePreviewMutation(
          symU,
          async function (ctx) {
            const body = await sendJson("/api/research/hlm/live/preview/validate", "POST", { symbol: sym });
            if (body.ok === false) {
              reportHlmFailure("LIVE Validate", body, body.http_status);
              return previewMutationOutcome(null, { body: body, backend_ok: false });
            }
            let fin = null;
            if (body.preview) {
              fin = ctx.renderAccepted(
                {
                  preview: body.preview,
                  validation: body.validation || body,
                  close_rest_offset: body.close_rest_offset,
                },
                { revision_source: "live_validate" }
              );
            } else {
              renderLivePreviewState({
                preview: body.preview,
                validation: body.validation || body,
                close_rest_offset: body.close_rest_offset,
              });
            }
            return previewMutationOutcome(fin, { body: body, backend_ok: true });
          },
          validateCmdSnap,
          { allowNoPreviewId: true }
        );
      });
    }
    if (disc) {
      disc.addEventListener("click", async function () {
        if (!window.confirm("LIVE-Preview verwerfen? SIM bleibt unverändert.")) return;
        const symU = String(focusSymbol() || "").toUpperCase();
        const discardCmdSnap = capturePreviewMutationCommandSnapshot(symU);
        await enqueuePreviewMutation(
          symU,
          async function () {
            const body = await sendJson("/api/research/hlm/live/preview/discard", "POST", {
              symbol: symU,
            });
            const discardedId =
              (body && body.discarded_preview_id) ||
              discardCmdSnap.preview_id ||
              null;
            invalidateLivePreviewClientState(symU, {
              discarded_preview_id: discardedId || undefined,
              clear_discarded_preview_id: !discardedId,
            });
            renderLivePreviewState({ validation: { valid: false } });
            return { body: body };
          },
          discardCmdSnap,
          { allowNoPreviewId: true }
        );
      });
    }
    refreshLivePreview(focusSymbol());
  }

  function bindLiveMock() {
    if (!livePreviewEnabled() || !mockExecutionEnabled()) return;
    const mockStart = $("hlmMockStartBtn");
    const mockState = $("hlmMockStateBtn");
    const mockFill = $("hlmMockFillNextBtn");
    if (mockStart) {
      mockStart.addEventListener("click", async function () {
        const sym = focusSymbol();
        const body = await sendJson("/api/research/hlm/live/mock/start", "POST", { symbol: sym, readiness_variant: "B" });
        if (body.ok) {
          window.__HLM_MOCK_LAST_ORDER_IDS = (body.placed_orders || []).map(function (p) {
            return p.order_id;
          });
          if (window.__researchSetStatus) {
            window.__researchSetStatus("MOCK START · writes " + (body.mock_write_count || 0), "ok");
          }
          await refreshMockState(sym);
        } else {
          reportHlmFailure("MOCK START", body, body.http_status);
        }
      });
    }
    if (mockState) {
      mockState.addEventListener("click", async function () {
        await refreshMockState(focusSymbol());
      });
    }
    if (mockFill) {
      mockFill.addEventListener("click", async function () {
        const sym = focusSymbol();
        await refreshMockState(sym);
        const state = await sendJson("/api/research/hlm/live/mock/state", "POST", { symbol: sym });
        const pending = (state.mock_orders || []).find(function (o) {
          return o.status === "New" || o.status === "Created";
        });
        const oid =
          (pending && pending.order_id) ||
          (window.__HLM_MOCK_LAST_ORDER_IDS && window.__HLM_MOCK_LAST_ORDER_IDS[0]);
        if (!oid) {
          if (window.__researchSetStatus) window.__researchSetStatus("Keine offene Mock-Order zum Fill", "info");
          return;
        }
        const fill = await sendJson("/api/research/hlm/live/mock/fill", "POST", { symbol: sym, order_id: oid });
        if (fill.ok) {
          if (window.__researchSetStatus) window.__researchSetStatus("Mock-Fill bestätigt", "ok");
          await refreshLivePreview(sym);
          await refreshMockState(sym);
        } else {
          reportHlmFailure("MOCK FILL", fill, fill.http_status);
        }
      });
    }
  }

  function bindTradeEntryControls() {
    const tradePrep = $("hlmTradePrepareLong");
    if (tradePrep) {
      tradePrep.addEventListener("click", function () {
        void runOperatorLivePrepareLong("trade_prepare_long_btn");
      });
    }
    const fields = ["hlmTradeEntryType", "hlmTradeQty", "hlmTradeLimitPrice", "hlmCloseRestOffsetPct"];
    fields.forEach(function (id) {
      const el = $(id);
      if (!el) return;
      el.addEventListener("focus", function () {
        el.dataset.userEditing = "1";
      });
      el.addEventListener("blur", function () {
        delete el.dataset.userEditing;
        if (id !== "hlmCloseRestOffsetPct") markEntrySyncPending();
        scheduleCanonicalLiveSync(focusSymbol(), "entry_blur_" + id);
      });
      el.addEventListener("change", function () {
        if (id !== "hlmCloseRestOffsetPct") markEntrySyncPending();
        scheduleCanonicalLiveSync(focusSymbol(), id === "hlmCloseRestOffsetPct" ? "close_rest_offset" : "entry_field");
      });
    });
    const tq = $("hlmTradeQty");
    if (tq) {
      tq.addEventListener("input", function () {
        if (tq.dataset.hlmRealFormHydrated === "1" && String(tq.value || "").trim() === "") {
          tq.dataset.hlmQtyClearedByUser = "1";
        } else if (String(tq.value || "").trim() !== "") {
          delete tq.dataset.hlmQtyClearedByUser;
          _hlmCanonicalSyncQtyBlocked = false;
        }
        markEntrySyncPending();
        refreshLiveDragStartButton(window.__HLM_LIVE_LAST_VALIDATION);
        if (String(tq.value || "").trim() !== "") {
          scheduleCanonicalLiveSync(focusSymbol(), "entry_qty");
        }
      });
      tq.addEventListener("change", function () {
        markEntrySyncPending();
        clearTimeout(_hlmCanonicalSyncTimer);
        void runCanonicalLiveSync(focusSymbol(), "entry_qty_change");
      });
    }
    const offIn = $("hlmCloseRestOffsetPct");
    if (offIn) {
      offIn.addEventListener("input", function () {
        scheduleCloseRestTriggerPreviewRefresh(focusSymbol(), "close_rest_offset_input");
        scheduleCanonicalLiveSync(focusSymbol(), "close_rest_offset_input");
      });
    }
    const btnDirLong = $("hlmTradeDirLong");
    const btnDirShort = $("hlmTradeDirShort");
    if (btnDirLong) {
      btnDirLong.addEventListener("click", function () {
        if (tradeDirectionSelectionLocked()) return;
        setTradeDirection("LONG", focusSymbol());
      });
    }
    if (btnDirShort) {
      btnDirShort.addEventListener("click", function () {
        if (tradeDirectionSelectionLocked()) return;
        setTradeDirection("SHORT", focusSymbol());
      });
    }
    applyTradeDirectionUi();
  }

  function init() {
    bindOperatorTabs();
    bindDrag();
    bindResize();
    bindChrome();
    bindSimLab();
    bindTradeEntryControls();
    window.__HLM_TRADE_ENTRY_BOUND = true;
    bindLivePreview();
    bindLiveMock();
    ensureHlmDashboardStateEventStream();
    recordDashboardAssetIdentity();
    const sym = focusSymbol();
    void ensurePrivateWsBackend(sym);
    startPrivateWsReadinessPoll();
    loadStatus(sym).then(function (data) {
      if (!data) return;
      if (data.panel) applyPanelGeometry(data.panel);
      if (data.panel && data.panel.visible) renderPanel(data);
      if (data.manual_sim_lab) renderSimHistory(data.manual_sim_lab);
    });
    refreshLivePreview(sym, { finalize: "light" });
    void refreshRealStateLight(sym, { skip_overlay_refresh: false });
  }

  window.__hlmRenderFromStatus = renderPanel;
  window.__HLM_PREVIEW_CLIENT_LIFECYCLE = {
    livePreviewResponseStale: livePreviewResponseStale,
    noteAcceptedLivePreviewRevision: noteAcceptedLivePreviewRevision,
    invalidateLivePreviewClientState: invalidateLivePreviewClientState,
    clearTradingBoxAfterReset: clearTradingBoxAfterReset,
    previewRevisionFromResponse: previewRevisionFromResponse,
    capturePreviewMutationCommandSnapshot: capturePreviewMutationCommandSnapshot,
    enqueuePreviewMutation: enqueuePreviewMutation,
    refreshLivePreviewHttp: refreshLivePreviewHttp,
    refreshLivePreview: refreshLivePreview,
    previewMutationOutcome: previewMutationOutcome,
    getRevisionWatermark: function (sym) {
      return _hlmPreviewRevision[String(sym || "").toUpperCase()];
    },
    getPreviewIdentity: function (sym) {
      return _hlmPreviewIdentity[String(sym || "").toUpperCase()];
    },
    getDiscardedPreviewId: function (sym) {
      return _hlmPreviewDiscardedId[String(sym || "").toUpperCase()];
    },
  };

  window.HlmHedgeManager = {
    init: init,
    refresh: refresh,
    renderFromSnap: renderPanel,
    applySimEntryEstimate: applySimEntryEstimate,
    handleAssign: handleAssign,
    executeAssignRequest: executeAssignRequest,
    handleClear: handleClear,
    onFocusSymbolChange: onFocusSymbolChange,
    renderLivePreviewState: renderLivePreviewState,
    refreshRealState: refreshRealState,
    refreshRealStateLight: refreshRealStateLight,
    applyRealStateBody: applyRealStateBody,
    ensureHlmDashboardStateEventStream: ensureHlmDashboardStateEventStream,
    ensureRealPoll: ensureRealPoll,
    cancelRealEntry: cancelRealEntry,
    cancelPreparedEntry: cancelPreparedEntry,
    updateRealCancelButtonState: updateRealCancelButtonState,
    scheduleCanonicalLiveSync: scheduleCanonicalLiveSync,
    runCanonicalLiveSync: runCanonicalLiveSync,
    scheduleCloseRestTriggerPreviewRefresh: scheduleCloseRestTriggerPreviewRefresh,
    refreshCloseRestTriggerPreview: refreshCloseRestTriggerPreview,
    resolveTradingDragRoleFromEvent: resolveTradingDragRoleFromEvent,
    beginLiveDragPriceDisplay: beginLiveDragPriceDisplay,
    updateLiveDragPriceDisplay: updateLiveDragPriceDisplay,
    setLiveDragPending: setLiveDragPending,
    confirmLiveDragPriceDisplay: confirmLiveDragPriceDisplay,
    finishHlmExitDragSyncUi: finishHlmExitDragSyncUi,
    reconcileLiveSyncUiFromPreview: reconcileLiveSyncUiFromPreview,
    rejectLiveDragPriceDisplay: rejectLiveDragPriceDisplay,
    __HLM_TEST_getDragLive: function () {
      return Object.assign({}, _hlmDragLive);
    },
    hlmDragRejectMessage: hlmDragRejectMessage,
    isLiveDragUiLockActive: isLiveDragUiLockActive,
    getLiveNativeAmendOverlayGuard: getLiveNativeAmendOverlayGuard,
    noteLiveNativeAmendOutcome: noteLiveNativeAmendOutcome,
    clearLiveNativeAmendOverlayGuardIfConverged: clearLiveNativeAmendOverlayGuardIfConverged,
    clearLiveNativeAmendOverlayGuard: clearLiveNativeAmendOverlayGuard,
    hlmDragRoleToExitKinds: hlmDragRoleToExitKinds,
    getOperatorUiMode: getOperatorUiMode,
    setOperatorUiMode: setOperatorUiMode,
    applyOperatorUiMode: applyOperatorUiMode,
    canonicalPreviewLineExchangePrice: canonicalPreviewLineExchangePrice,
    formatHlmStatusLinePrices: formatHlmStatusLinePrices,
    priceNumericEqual: priceNumericEqual,
  };

  window.HlmSimLab = { simulateLineFill: simulateLineFill };

  if (!window.__HLM_E2E_SUPPRESS_HLM_INIT) {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", init);
    } else {
      init();
    }
  }
})();