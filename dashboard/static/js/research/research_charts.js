/**
 * Research Charts host — TRP chart.js is the renderer (iframe per pane).
 * This file is the Qt MainWindow equivalent: toolbar, pane pool, REST bridge.
 * JS does not compute stochastic, EMA, liquidity, TF aggregation, or talk to Bybit.
 * Live delivery: 5s incremental poll of closed 1m from existing Research APIs.
 */
(function () {
  "use strict";

  function dashPrefix() {
    return typeof window.DASH_URL_PREFIX === "string" ? window.DASH_URL_PREFIX : "";
  }

  function dashUrl(path) {
    if (typeof path !== "string") return path;
    const p = dashPrefix();
    return path.charAt(0) === "/" && p ? p + path : path;
  }

  const PANE_IDS = ["pane-0", "pane-1", "pane-2", "pane-3"];
  const PANE_COUNT = { 1: 1, "2H": 2, "2V": 2, 4: 4 };
  const DEFAULT_TFS = { "pane-0": "1m", "pane-1": "5m", "pane-2": "15m", "pane-3": "1h" };
  const DEFAULT_PANE_SYMBOLS = {
    "pane-0": "DOGEUSDT",
    "pane-1": "SOLUSDT",
    "pane-2": "BNBUSDT",
    "pane-3": "XRPUSDT",
  };
  const DEFAULT_TFS_MULTI = { "pane-0": "5m", "pane-1": "5m", "pane-2": "5m", "pane-3": "5m" };
  const MC4_5M_PD1_SYMBOLS = { DOGEUSDT: 1, SOLUSDT: 1, BNBUSDT: 1 };
  const POOL_DATA_SYMBOLS = {
    BTCUSDT: 1,
    BNBUSDT: 1,
    DOGEUSDT: 1,
    HYPEUSDT: 1,
    LINKUSDT: 1,
    LITUSDT: 1,
    QNTUSDT: 1,
    SOLUSDT: 1,
    XAUUSDT: 1,
    ZECUSDT: 1,
  };
  const PANE_SYMBOLS_KEY = "research.pane_symbols.v1";
  const PANE_EXACT_ORIGIN_KEY = "research.pane_exact_origin.v1";
  const VIEW_MODE_KEY = "research.view_mode.v1";
  let suppressExactOriginToolbarEvent = false;
  const MULTI_OB_TILE_SPLIT = 0.3;
  const MULTI_BLOCK_POSITION_TOOLS = ["long_position", "short_position"];
  const TIMEFRAMES = ["1m", "5m", "15m", "30m", "1h", "4h"];
  const TF_SEC = { "1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400 };

  function isMultiManualMode() {
    return !!state.multiManual;
  }

  function resolveInitialViewMode() {
    try {
      const params = new URLSearchParams(window.location.search || "");
      const q = params.get("view");
      if (q === "multi" || q === "single") return q;
    } catch (e) { /* ignore */ }
    if (window.__RESEARCH_MULTI_MANUAL__) return "multi";
    try {
      const saved = localStorage.getItem(VIEW_MODE_KEY);
      if (saved === "multi" || saved === "single") return saved;
    } catch (e) { /* ignore */ }
    if (document.body && document.body.classList.contains("research-multi-manual")) return "multi";
    return "single";
  }

  function persistViewMode(mode) {
    try { localStorage.setItem(VIEW_MODE_KEY, mode); } catch (e) { /* ignore */ }
    try {
      const url = new URL(window.location.href);
      url.searchParams.set("view", mode);
      window.history.replaceState({}, "", url.toString());
    } catch (e) { /* ignore */ }
  }

  function multiBlocksPositionTool(tool) {
    return isMultiManualMode() && MULTI_BLOCK_POSITION_TOOLS.indexOf(tool) >= 0;
  }

  function updateViewModeButtons() {
    const group = $("researchViewMode");
    if (!group) return;
    group.querySelectorAll(".trp-view-mode-btn").forEach(function (btn) {
      const active = (btn.dataset.view === "multi") === isMultiManualMode();
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
    updateLayoutButtonsForViewMode();
  }

  /** Single view = one pane only; Multi view uses fixed 2×2 (layout picker hidden). */
  function layoutAllowedForViewMode(layout) {
    if (isMultiManualMode()) return layout === "4" ? "4" : "4";
    return "1";
  }

  function updateLayoutButtonsForViewMode() {
    const multi = isMultiManualMode();
    document.querySelectorAll(".trp-layout-btn").forEach(function (btn) {
      const L = btn.dataset.layout;
      if (multi) return;
      const onlyOne = L === "1";
      btn.hidden = !onlyOne;
      btn.disabled = !onlyOne;
    });
  }

  function updateMultiTradingGuard() {
    const guard = $("researchMultiTradingGuard");
    if (guard) guard.hidden = !isMultiManualMode();
    MULTI_BLOCK_POSITION_TOOLS.forEach(function (tool) {
      const btn = document.querySelector('.trp-tool-btn[data-tool="' + tool + '"]');
      if (btn) {
        btn.disabled = isMultiManualMode();
        btn.title = isMultiManualMode()
          ? "In Multi 2×2 deaktiviert (Symbol-Isolation) — Single-Chart nutzen"
          : "";
      }
    });
    const ps = $("trpPositionSettings");
    if (ps) {
      if (isMultiManualMode()) {
        ps.disabled = true;
        ps.title = "Multi 2×2: Positions-Modal deaktiviert";
      }
    }
    const applyBtn = $("posApply");
    if (applyBtn) applyBtn.disabled = isMultiManualMode();
    updateOpiSingleOnlyUi();
  }

  function updateOpiSingleOnlyUi() {
    const wrap = $("researchOpiWrap");
    const cb = $("researchIndOpi");
    const win = $("researchOpiWindow");
    if (wrap) wrap.hidden = isMultiManualMode();
    if (isMultiManualMode()) {
      if (cb) cb.checked = false;
      visibleIds().forEach(function (pid) { clearPaneOpi(state.panes[pid]); });
      updateMarketActivitySingleOnlyUi();
      return;
    }
    if (cb && state.opi) cb.checked = !!state.opi.enabled;
    if (win && state.opi) win.value = String(opiWindowMinutesOrDefault(state.opi.window_minutes));
    updateMarketActivitySingleOnlyUi();
  }

  function clearMultiManualChrome() {
    document.body.classList.remove("research-multi-manual");
    const toolbar = $("trpToolbar");
    if (toolbar) toolbar.classList.remove("trp-toolbar-multi-manual");
    const symWrap = $("researchSymbol");
    const symLabel = $("researchSymbolLabel");
    if (symLabel) symLabel.style.display = "";
    if (symWrap) symWrap.style.display = "";
    const layouts = $("trpLayouts");
    if (layouts) layouts.style.display = "";
    const titleSub = document.querySelector(".trp-app-sub");
    if (titleSub && !titleSub.dataset.singleSub) {
      titleSub.dataset.singleSub = titleSub.textContent;
    }
    if (titleSub && titleSub.dataset.singleSub) titleSub.textContent = titleSub.dataset.singleSub;
    const titleMain = document.querySelector(".trp-app-title");
    if (titleMain) titleMain.textContent = "Research Charts";
    updateMultiTradingGuard();
    updateViewModeButtons();
  }

  function readPaneSymbolsFromStorage() {
    try {
      const raw = localStorage.getItem(PANE_SYMBOLS_KEY);
      if (!raw) return Object.assign({}, DEFAULT_PANE_SYMBOLS);
      const parsed = JSON.parse(raw);
      const out = Object.assign({}, DEFAULT_PANE_SYMBOLS);
      PANE_IDS.forEach(function (pid) {
        if (parsed && parsed[pid]) out[pid] = String(parsed[pid]).toUpperCase();
      });
      return out;
    } catch (e) {
      return Object.assign({}, DEFAULT_PANE_SYMBOLS);
    }
  }

  function persistPaneSymbols() {
    if (!isMultiManualMode()) return;
    const row = {};
    PANE_IDS.forEach(function (pid) {
      const pane = state.panes[pid];
      if (pane && pane.symbol) row[pid] = pane.symbol;
    });
    try { localStorage.setItem(PANE_SYMBOLS_KEY, JSON.stringify(row)); } catch (e) { /* ignore */ }
  }

  function readPaneExactOriginFlags() {
    try {
      const raw = localStorage.getItem(PANE_EXACT_ORIGIN_KEY);
      if (!raw) return {};
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch (e) {
      return {};
    }
  }

  function persistPaneExactOriginFlag(paneId, on) {
    if (!isMultiManualMode() || !paneId) return;
    const row = readPaneExactOriginFlags();
    if (on) row[paneId] = true;
    else delete row[paneId];
    try { localStorage.setItem(PANE_EXACT_ORIGIN_KEY, JSON.stringify(row)); } catch (e) { /* ignore */ }
  }

  function exactOriginEnabledForPane(pane) {
    if (!pane) return false;
    if (!isMultiManualMode()) {
      return !!(window.PD1ExactOriginResearch && PD1ExactOriginResearch.isEnabled());
    }
    return !!pane.exactOriginEnabled;
  }

  function anyPaneExactOriginEnabled() {
    if (!isMultiManualMode()) return exactOriginDensityEnabled();
    return PANE_IDS.some(function (pid) {
      const p = state.panes[pid];
      return p && exactOriginEnabledForPane(p);
    });
  }

  function focusPaneForExactOrigin() {
    if (!isMultiManualMode()) return state.panes["pane-0"] || null;
    const sel = state.selectedPane;
    if (sel && state.panes[sel]) return state.panes[sel];
    return state.panes["pane-0"] || null;
  }

  function focusPaneForHlm() {
    return focusPaneForExactOrigin();
  }

  function hlmFocusSymbol() {
    const pane = focusPaneForHlm();
    return pane ? paneSymbol(pane) : String(state.symbol || "").toUpperCase();
  }

  const instrumentBySymbol = Object.create(null);

  function cacheInstrumentFromPayload(data) {
    if (!data) return;
    const inst = data.instrument;
    if (!inst || inst.status !== "ok") return;
    const sym = String(inst.symbol || data.symbol || "").toUpperCase();
    if (sym) instrumentBySymbol[sym] = inst;
  }

  function tickDecimalPlaces(tick) {
    const t = Number(tick);
    if (!Number.isFinite(t) || t <= 0) return 6;
    const s = t.toFixed(18).replace(/0+$/, "").replace(/\.$/, "");
    const dot = s.indexOf(".");
    return dot < 0 ? 0 : s.length - dot - 1;
  }

  function roundPriceToTick(price, sym) {
    const meta = instrumentBySymbol[String(sym || "").toUpperCase()];
    if (!meta || meta.tick_size == null) return null;
    const ts = Number(meta.tick_size);
    const px = Number(price);
    if (!Number.isFinite(px) || !Number.isFinite(ts) || ts <= 0) return null;
    const dec = tickDecimalPlaces(ts);
    const stepped = Math.round(Math.round(px / ts) * ts * Math.pow(10, dec)) / Math.pow(10, dec);
    return stepped;
  }

  function formatTradePrice(price, sym) {
    const meta = instrumentBySymbol[String(sym || "").toUpperCase()];
    if (!meta || meta.tick_size == null) return null;
    const n = Number(price);
    if (!Number.isFinite(n)) return null;
    return n.toFixed(tickDecimalPlaces(Number(meta.tick_size)));
  }

  function inferPricePrecisionFromValue(price) {
    const maxAbs = Math.abs(Number(price));
    if (!Number.isFinite(maxAbs)) return 6;
    if (maxAbs > 0 && maxAbs < 0.0001) return 8;
    if (maxAbs < 0.001) return 8;
    if (maxAbs < 0.01) return 7;
    if (maxAbs < 0.1) return 6;
    if (maxAbs < 1) return 5;
    if (maxAbs < 10) return 4;
    if (maxAbs < 100) return 3;
    return 2;
  }

  function formatPriceFixed(price, minPrec) {
    const n = Number(price);
    if (!Number.isFinite(n)) return "";
    const digits = Math.max(minPrec || 0, inferPricePrecisionFromValue(n));
    return n.toFixed(digits);
  }

  function formatDisplayPriceForSymbol(price, sym) {
    const target = String(sym || hlmFocusSymbol() || "").toUpperCase();
    const tradeFmt = formatTradePrice(price, target);
    let best = null;
    PANE_IDS.forEach(function (pid) {
      const pane = state.panes[pid];
      if (!pane || paneSymbol(pane) !== target) return;
      const chart = api(pane);
      if (chart && chart.formatDisplayPrice) best = chart;
    });
    if (!best) {
      const pane = focusPaneForHlm();
      const chart = pane ? api(pane) : null;
      if (chart && chart.formatDisplayPrice) best = chart;
    }
    if (best) {
      const s = best.formatDisplayPrice(price);
      const need = tradeFmt || formatPriceFixed(price);
      if (s && need && s !== need) {
        if (s.length < need.length - 1) return need;
      }
      if (s) return tradeFmt || s;
    }
  return tradeFmt || formatPriceFixed(price);
  }

  function focusPaneForSymbol(sym) {
    const target = String(sym || "").toUpperCase();
    if (!target) return;
    let found = null;
    PANE_IDS.forEach(function (pid) {
      const pane = state.panes[pid];
      if (pane && paneSymbol(pane) === target) found = pane;
    });
    if (found) {
      state.selectedPane = found.id;
      syncFocusSymbolFromPane(found);
      mountDrawToolbar(found.id);
    }
  }

  function setPaneExactOriginPoolStatus(pane, kind, detail) {
    if (!pane || !pane.el || !isMultiManualMode()) return;
    const el = pane.el.querySelector(".trp-pane-pool-status");
    if (!el) return;
    if (!kind || kind === "off" || kind === "idle") {
      el.textContent = "";
      el.className = "trp-pane-pool-status";
      return;
    }
    const labels = {
      loading: "Pools: Loading…",
      ready: "Pools: Ready",
      error: "Pools: Error",
      unsupported: "Pools: Unsupported",
      outside: "Pools bis",
    };
    el.textContent = detail ? (labels[kind] || kind) + " · " + detail : (labels[kind] || kind);
    el.className = "trp-pane-pool-status trp-pane-pool-status-" + kind;
  }

  function applyMultiPanePoolFocusChrome() {
    if (!isMultiManualMode()) return;
    const focus = focusPaneForExactOrigin();
    PANE_IDS.forEach(function (pid) {
      const p = state.panes[pid];
      if (p && p.el) {
        p.el.classList.toggle("trp-pane-pool-focus", !!(focus && p.id === focus.id));
      }
    });
    const label = $("researchExactOriginFocusPaneLabel");
    if (label) {
      label.hidden = false;
      label.textContent = focus ? "Kachel: " + paneSymbol(focus) : "";
    }
  }

  function syncExactOriginToolbarFromFocusPane(opts) {
    if (!isMultiManualMode()) return;
    const pane = focusPaneForExactOrigin();
    const cb = $("researchIndExactOriginDensity");
    const on = pane ? exactOriginEnabledForPane(pane) : false;
    suppressExactOriginToolbarEvent = true;
    if (cb && !(opts && opts.skipCheckbox)) cb.checked = on;
    PANE_IDS.forEach(function (pid) {
      const p = state.panes[pid];
      if (!p || !p.el) return;
      const mini = p.el.querySelector(".trp-pane-pool-active");
      if (mini && !(opts && opts.skipMini)) mini.checked = exactOriginEnabledForPane(p);
    });
    suppressExactOriginToolbarEvent = false;
    applyMultiPanePoolFocusChrome();
    if (window.PD1ExactOriginResearch && PD1ExactOriginResearch.updateUiChrome) {
      PD1ExactOriginResearch.updateUiChrome();
    }
  }

  async function setMultiPaneExactOriginEnabled(pane, on, source) {
    if (!pane || !isMultiManualMode()) return;
    pane.exactOriginEnabled = !!on;
    persistPaneExactOriginFlag(pane.id, !!on);
    syncExactOriginToolbarFromFocusPane({ skipCheckbox: source === "toolbar", skipMini: source === "mini" });
    if (!window.PD1ExactOriginResearch) return;
    if (on) {
      if (PD1ExactOriginResearch.disableHistoricalLmv2) PD1ExactOriginResearch.disableHistoricalLmv2();
      if (PD1ExactOriginResearch.syncPoolDetailUi) PD1ExactOriginResearch.syncPoolDetailUi(pane);
      try {
        if (PD1ExactOriginResearch.refreshPaneAfterReEnable) {
          await PD1ExactOriginResearch.refreshPaneAfterReEnable(pane);
        } else {
          await PD1ExactOriginResearch.refreshPane(pane, { force: true });
        }
      } catch (err) {
        setStatus("Exact Origin (" + paneSymbol(pane) + "): " + (err.message || err), "error");
        setPaneExactOriginPoolStatus(pane, "error");
      }
    } else if (PD1ExactOriginResearch.stripPaneVisual) {
      PD1ExactOriginResearch.stripPaneVisual(pane);
    } else if (PD1ExactOriginResearch.stripPane) {
      PD1ExactOriginResearch.stripPane(pane);
    }
  }

  function paneSymbol(pane) {
    if (!pane) return String(state.symbol || "").toUpperCase();
    if (isMultiManualMode() && pane.symbol) return String(pane.symbol).toUpperCase();
    return String(state.symbol || "").toUpperCase();
  }

  function syncFocusSymbolFromPane(pane) {
    if (!pane) return;
    const sym = paneSymbol(pane);
    const prevSym = String(state.symbol || "").toUpperCase();
    const prevPane = state.selectedPane;
    let symChanged = false;
    let paneChanged = false;
    if (isMultiManualMode()) {
      paneChanged = pane.id !== prevPane;
      state.selectedPane = pane.id;
      if (sym && sym !== state.symbol) {
        symChanged = true;
        state.symbol = sym;
        const sel = $("researchSymbol");
        if (sel && sel.value !== sym) sel.value = sym;
      }
      syncExactOriginToolbarFromFocusPane();
    } else if (sym) {
      symChanged = String(sym).toUpperCase() !== prevSym;
    }
    if (
      (symChanged || paneChanged) &&
      window.HlmHedgeManager &&
      window.HlmHedgeManager.onFocusSymbolChange
    ) {
      window.HlmHedgeManager.onFocusSymbolChange(sym);
    }
  }

  function syncMultiPaneObLayout(pane) {
    if (!isMultiManualMode() || !pane) return;
    const chart = api(pane);
    if (!chart || !chart.setOrderbookLevels) return;
    chart.setOrderbookLevels(null, Object.assign({}, oblSettingsPayload(), {
      enabled: true,
      tileSplit: MULTI_OB_TILE_SPLIT,
    }));
  }

  /** Min/max unix seconds without Function.apply (safe for 100k+ candle arrays). */
  function minMaxUnixSeconds(times) {
    if (!times || !times.length) return null;
    let min = times[0];
    let max = times[0];
    for (let i = 1; i < times.length; i++) {
      const t = times[i];
      if (t < min) min = t;
      if (t > max) max = t;
    }
    return { min: min, max: max };
  }

  const SYMBOL_KEY = "research.symbol";
  const LAYOUT_KEY = "research.layout";
  const HISTORY_KEY = "research.history";
  const SYNC_CHART_KEY = "research.sync_chart_after_bt";
  const HISTORY_SPAN_DAYS = { rolling: 17, "7d": 7, "30d": 30, "90d": 90 };
  const ASSET_V = "hlm-p5b-chart-panel-presubmit-serialized-20261211";
  const BT_D26_DISPLAY_MODE_KEY = "researchBtD26DisplayMode";
  const PANE_LOAD_RECOVERY_MAX = 2;
  try { console.info("[research] asset lld-cull-25"); } catch (e) { /* ignore */ }
  const CHART_TIME_LIVE = "LIVE";
  const CHART_TIME_REPLAY = "HISTORICAL_REPLAY";
  const SCANNER_COMMON_NS = "SCANNER_COMMON";
  const SC_HELPERS =
    typeof ResearchScannerCommonHelpers !== "undefined" ? ResearchScannerCommonHelpers : null;
  const VP_KEY = "research.volume_profile";
  const OPI_KEY = "research.opi.v1";
  const MARKET_ACTIVITY_KEY = "research.marketActivity.v1";
  const OPI_WINDOW_MINUTES = [5, 15, 30, 60];

  function opiWindowMinutesOrDefault(wm) {
    const n = Number(wm) || 15;
    return OPI_WINDOW_MINUTES.indexOf(n) >= 0 ? n : 15;
  }
  const OBP_KEY = "research.orderbook_profile";
  const OBL_KEY = "research.orderbook_levels.v3";
  const PTB_KEY = "research.trade_bubbles";
  const VP_DEBOUNCE_MS = 400;
  const OPI_RANGE_RETRY_MAX = 5;
  const OPI_RANGE_RETRY_MS = 400;
  const OPI_429_MAX_RETRIES = 3;
  const OPI_429_BASE_MS = 1000;
  /** Match backend MAX_VISIBLE_SECONDS and legacy single-fetch clamp. */
  const OPI_CHUNK_SECONDS = 6 * 3600 - 60;
  const OPI_CHUNK_CACHE_MAX = 48;
  const OPI_CHUNK_CACHE_TTL_MS = 12 * 60 * 1000;
  const OPI_DISPLAY_STORE_MAX = 4500;
  const OPI_DISPLAY_STORE_MARGIN_SEC = OPI_CHUNK_SECONDS + 7200;
  const GOTO_NAV_PREFETCH_DEBOUNCE_MS = 400;
  /** Max seconds to extend loaded candle span per prefetch batch (left/right). */
  const GOTO_NAV_EXTEND_BATCH_SEC = 35 * 86400;
  // Match OB1000 levels: continuous WS book via collector keeper + 2s poll.
  const OBP_REFRESH_MS = 2 * 1000;
  const OBL_REFRESH_MS = 5 * 1000;
  const OBL1000_REFRESH_MS = 2 * 1000;
  const OBL_FULL_REFRESH_MS = 2 * 1000;
  const OBL1000_HEARTBEAT_MS = 15 * 1000;
  const OBL1000_LEASE_KEY = "research.ob1000.lease_id";
  const STOCH_STRATEGY_KEY = "stoch.strategy_version";
  const STOCH_SYMBOL_KEY = "stoch.last_symbol";
  const STOCH_JOB_KEY = "stoch.research_job_id";
  const STOCH_SOURCE_KEY = "stoch.signal_source";
  const STOCH_EVAL_KEY = "stoch.research_evaluation_id";
  const POLL_MS = 5000;
  const FORMING_MS = 250;
  const LIVE_DIAG = true;

  const TOOLS = [
    ["select", "Auswählen"],
    ["trend", "Trendlinie"],
    ["hline", "Horizontale Linie"],
    ["vline", "Vertikale Linie"],
    ["rectangle", "Rechteck"],
    ["circle", "Kreis"],
    ["arrow", "Pfeil"],
    ["measure", "Messen"],
    ["long_position", "Long-Position"],
    ["short_position", "Short-Position"],
  ];

  const state = {
    symbols: [],
    multiManual: false,
    layout: "1",
    paneFs: null,
    symbol: "",
    sync: true,
    panes: {},
    pollGen: 0,
    pollTimer: null,
    scannerCommonPollCoalesce: {
      timer: null,
      inflight: false,
      lastRefreshedClosedOpen: null,
      pendingPaneId: null,
      pendingClosedOpen: null,
    },
    scannerCommonCache: {},
    causalLldCache: {},
    liveMicroLldV2Cache: {},
    liveMicroLldV2RefreshToken: 0,
    liveMicroLldV2ChTestCache: {},
    liveMicroLldV2ChTestRefreshToken: 0,
    liveMicroLldV2ChCompareStatus: null,
    historicalLmv2Cache: {},
    historicalLmv2ChunkStore: { chunks: {}, order: [] },
    historicalLmv2RefreshToken: 0,
    historicalLmv2LoadSerial: 0,
    historicalLmv2StaticBody: null,
    historicalLmv2StaticCache: { windows: {}, order: [] },
    historicalLmv2StaticLoadSerial: 0,
    historicalLmv2StaticInflight: false,
    historicalLmv2SelectedRange: null,
    historicalLmv2PdSwitchSerial: 0,
    historicalLmv2LoadStatus: { phase: "IDLE" },
    historicalLmv2ExplicitLoad: false,
    historicalLmv2Preload: {
      status: "idle",
      bundleKey: null,
      range: null,
      windows: [],
      pinKeys: {},
      mergedZones: null,
      loadSerial: 0,
      cancelRequested: false,
      windowsLoaded: 0,
      windowsTotal: 0,
      apiMsTotal: 0,
      verifiedCloseCount: 0,
      segmentCount: 0,
      poolCount: 0,
      invalidateReason: null,
    },
    scannerCommonReplayRefreshTimer: null,
    formingTimer: null,
    obpRefreshTimer: null,
    oblRefreshTimer: null,
    loadGen: 0,
    loadAbort: null,
    initialLoadDone: false,
    requestLog: [],
    paneSendJsonDiagLog: [],
    paneSendJsonDiagSeq: 0,
    liveStatus: null,
    workspace: null,
    hoverUnix: null,
    hoverPane: null,
    selectedUnix: null,
    selectedPane: null,
    drawToolbarPane: null,
    syncGeneration: 0,
    emaDraft: null,
    overlayTest: false,
    posGuard: false,
    phase: "IFRAME_LOADING",
    hostShift: false,
    vp: { enabled: false, rows: "auto", display: "buy_sell", poc: true, value_area: true, width: "normal", volume_mode: "base" },
    obp: { enabled: false, width: "normal", mode: "snapshot_at" },
    obl: { enabled: false, depth: 1000, mode: "aggregated", scale: "sqrt", width_px: 140 },
    obl1000: { leaseId: null, leaseGen: 0, heartbeatTimer: null, leaseSymbol: null, leaseDepth: null, uiState: "DISABLED" },
    history: {
      preset: "30d",
      weeks: 12,
      customStart: "",
      customEnd: "",
      loadedFrom: null,
      loadedTo: null,
      pinned: false,
    },
    liquidityLocationAsOf: null,
    /** Canonical GO TO unix (UTC seconds); drives as-of + chart focus. */
    gotoTsUtc: null,
    /** Last GO-TO navigation target (UTC unix); re-focus after TF change without replay. */
    gotoNavTargetTs: null,
    /** Center of last visible chart window (UTC unix); TF change keeps camera region. */
    gotoNavViewCenterTs: null,
    chartTimeMode: CHART_TIME_LIVE,
    replayTargetTs: null,
    replayWindow: null,
    replayGen: 0,
  };
  const OPI_RUNTIME_TRACE_MAX = 100;
  const opiRuntimeTraceCore = (function () {
    let enabled = false;
    const ring = [];
    function paneState() {
      const pane = state.panes["pane-0"];
      if (!pane) return {};
      return {
        opiInflight: !!pane.opiInflight,
        opiPending: !!pane.opiPending,
        opiGen: pane.opiGen,
        opiCtx: pane.opiChunkCtx || null,
        opiCacheSize: pane.opiChunkCache ? pane.opiChunkCache.size : 0,
      };
    }
    function iframePeek() {
      try {
        const pane = state.panes["pane-0"];
        const win = pane && pane.iframe && pane.iframe.contentWindow;
        if (!win || !win.OpiRuntimeTrace || !win.OpiRuntimeTrace.peek) return null;
        return win.OpiRuntimeTrace.peek();
      } catch (err) {
        return { err: String(err) };
      }
    }
    function push(name, fields) {
      if (!enabled) return;
      const pane = state.panes["pane-0"];
      const live = pane ? api(pane) : null;
      let visibleTime = null;
      try {
        if (live && live.getVisibleTimeRange) visibleTime = live.getVisibleTimeRange();
      } catch (err2) { /* ignore */ }
      ring.push(Object.assign({
        t: new Date().toISOString(),
        layer: "host",
        event: name,
        sym: state.symbol,
        tf: pane && pane.tf,
        wm: state.opi && state.opi.window_minutes,
        visibleTime: visibleTime,
        iframe: iframePeek(),
      }, paneState(), fields || {}));
      while (ring.length > OPI_RUNTIME_TRACE_MAX) ring.shift();
    }
    return {
      push: push,
      enable: function () {
        enabled = true;
        push("trace_enable", {});
      },
      disable: function () {
        push("trace_disable", {});
        enabled = false;
      },
      clear: function () {
        ring.length = 0;
      },
      dump: function () {
        return ring.slice();
      },
      isEnabled: function () {
        return enabled;
      },
    };
  })();

  function opiTracePush(name, fields) {
    opiRuntimeTraceCore.push(name, fields);
  }

  function nextOpiDiagUpdateId(pane) {
    if (!pane) return null;
    pane.opiDiagUpdateId = (pane.opiDiagUpdateId | 0) + 1;
    return pane.opiDiagUpdateId;
  }

  const inflightGets = {};
  const inflightPosts = {};
  const PANE_HTTP_LIMIT = 2;
  /** Cheaper TFs first so 15m pools appear while 1m still computes. */
  const LIVE_MICRO_LLD_V2_TF_PRIORITY = {
    "15m": 0,
    "1h": 1,
    "30m": 2,
    "4h": 3,
    "5m": 4,
    "1m": 5,
  };

  const $ = (id) => document.getElementById(id);

  function logReq(entry) {
    const row = Object.assign({ t: Date.now() }, entry || {});
    state.requestLog.push(row);
    if (state.requestLog.length > 120) state.requestLog.shift();
    return row;
  }

  function mcLoadDiagOn() {
    return !!(window.__MC_LOAD_DIAG__ && window.__MC_LOAD_DIAG__.isActive && window.__MC_LOAD_DIAG__.isActive());
  }

  function mcLoadDiagSettings() {
    const ws = state.workspace || {};
    const obl = state.obl || {};
    const lldOn = $("researchIndLld") && $("researchIndLld").checked;
    return window.__MC_LOAD_DIAG__ && window.__MC_LOAD_DIAG__.snapshotSettings
      ? window.__MC_LOAD_DIAG__.snapshotSettings({
        workspace: ws,
        active_pools: !!(lldOn && historicalLmv2PoolsEnabled()),
        exact_origin: exactOriginDensityEnabled(),
        ob_levels: !!(obl && obl.enabled),
        opi: !!(state.opi && state.opi.enabled),
      })
      : {};
  }

  function mcLoadDiagEmit(name, extra) {
    if (!mcLoadDiagOn() || !window.__MC_LOAD_DIAG__.emit) return;
    window.__MC_LOAD_DIAG__.emit(name, extra || {});
  }

  function mcLoadDiagNoteHttp(method, url, meta) {
    if (!mcLoadDiagOn() || !window.__MC_LOAD_DIAG__.noteRequest) return null;
    const id = "http-" + Date.now().toString(36) + "-" + Math.floor(Math.random() * 1e6);
    window.__MC_LOAD_DIAG__.noteRequest({
      id: id,
      method: method,
      endpoint: url,
      symbol: meta && meta.symbol,
      timeframe: meta && meta.timeframe,
      source_action: meta && meta.sourceAction,
      pane: meta && meta.pane,
    });
    return id;
  }

  function mcLoadDiagPatchHttp(id, patch) {
    if (!id || !mcLoadDiagOn() || !window.__MC_LOAD_DIAG__.patchRequest) return;
    window.__MC_LOAD_DIAG__.patchRequest(id, patch);
  }

  function mcLoadDiagNoteError(err, extra) {
    if (!mcLoadDiagOn() || !window.__MC_LOAD_DIAG__.noteError) return;
    window.__MC_LOAD_DIAG__.noteError(err, extra || {});
  }

  function mcLoadDiagEndpointKey(url) {
    const u = String(url || "").split("?")[0];
    if (u.indexOf("/api/research/pane") >= 0) return "pane";
    if (u.indexOf("/api/research/candles") >= 0) return "candles";
    return u.replace(/^https?:\/\/[^/]+/, "") || "http";
  }

  function mcLoadDiagEmitHttp(phase, method, url, httpId, extra) {
    const endpoint = mcLoadDiagEndpointKey(url);
    const candleLane = endpoint === "pane" || endpoint === "candles";
    const base = Object.assign({
      http_id: httpId,
      method: method,
      url: url,
      endpoint: endpoint,
      via: extra && extra.via,
    }, extra || {});
    if (phase === "start") {
      mcLoadDiagEmit("http_request_started", base);
      if (candleLane) {
        mcLoadDiagEmit("candle_request_started", Object.assign({}, base, {
          timing_key: "candle_" + endpoint + "_request_started",
        }));
      }
      return;
    }
    mcLoadDiagEmit("http_response_received", base);
    if (candleLane) {
      mcLoadDiagEmit("candle_response_received", Object.assign({}, base, {
        timing_key: "candle_" + endpoint + "_response_received",
      }));
    }
    mcLoadDiagEmit("response_parse_completed", Object.assign({ endpoint: endpoint }, base));
  }

  async function mapLimit(items, limit, fn) {
    const list = items || [];
    const out = new Array(list.length);
    let cursor = 0;
    async function worker() {
      while (cursor < list.length) {
        const idx = cursor++;
        out[idx] = await fn(list[idx], idx);
      }
    }
    const n = Math.max(0, Math.min(limit || 1, list.length));
    await Promise.all(Array.from({ length: n }, worker));
    return out;
  }

  function floorUtc(unix, tf) {
    const step = TF_SEC[tf] || 60;
    return Math.floor(Number(unix) / step) * step;
  }

  function fmtUtc(unix) {
    if (unix == null) return "—";
    const d = new Date(Number(unix) * 1000);
    const p = (n) => String(n).padStart(2, "0");
    return `${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())} ${p(d.getUTCHours())}:${p(d.getUTCMinutes())} UTC`;
  }

  function toLocalInputValue(d) {
    const pad = (n) => String(n).padStart(2, "0");
    return d.getUTCFullYear() + "-" + pad(d.getUTCMonth() + 1) + "-" + pad(d.getUTCDate())
      + "T" + pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes());
  }

  function utcInputToUnix(v) {
    // Prefer shared GO-TO parser (always UTC, keeps seconds).
    if (typeof ResearchGotoTime !== "undefined" && ResearchGotoTime.parseGotoUtcToUnix) {
      const parsed = ResearchGotoTime.parseGotoUtcToUnix(v);
      if (parsed != null) return parsed;
    }
    if (!v) return null;
    let s = String(v).trim();
    if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(s)) s += ":00Z";
    else if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$/.test(s)) s += "Z";
    const ms = Date.parse(s);
    return Number.isFinite(ms) ? Math.floor(ms / 1000) : null;
  }

  function unixToIsoZExact(unix) {
    if (typeof ResearchGotoTime !== "undefined" && ResearchGotoTime.unixToIsoZ) {
      return ResearchGotoTime.unixToIsoZ(unix);
    }
    return unixToIsoZ(unix);
  }

  function fmtUtcSeconds(unix) {
    if (typeof ResearchGotoTime !== "undefined" && ResearchGotoTime.fmtUtcSeconds) {
      return ResearchGotoTime.fmtUtcSeconds(unix);
    }
    return fmtUtc(unix);
  }

  function gotoWindowForTs(ts) {
    if (typeof ResearchGotoTime !== "undefined" && ResearchGotoTime.gotoLoadWindow) {
      return ResearchGotoTime.gotoLoadWindow(ts);
    }
    const half = 4 * 3600;
    return {
      goto_ts_utc: Math.floor(Number(ts)),
      from: Math.floor(Number(ts)) - half,
      to: Math.floor(Number(ts)) + half,
      viewPad: half,
      as_of_iso: unixToIsoZExact(ts),
    };
  }

  function readHistoryFromUi() {
    const preset = ($("researchHistoryPreset") || {}).value || "30d";
    state.history.preset = preset;
    if ($("lldHistoryWeeks")) {
      state.history.weeks = Math.max(1, Number(($("lldHistoryWeeks") || {}).value || 12) || 12);
    }
    state.history.customStart = ($("researchHistoryStart") || {}).value || "";
    state.history.customEnd = ($("researchHistoryEnd") || {}).value || "";
    try {
      localStorage.setItem(HISTORY_KEY, JSON.stringify({
        preset: state.history.preset,
        weeks: state.history.weeks,
        customStart: state.history.customStart,
        customEnd: state.history.customEnd,
      }));
    } catch (e) { /* ignore */ }
  }

  function restoreHistoryPrefs() {
    try {
      const raw = localStorage.getItem(HISTORY_KEY);
      if (raw) {
        const o = JSON.parse(raw);
        if (o && o.preset) state.history.preset = o.preset;
        if (o && o.weeks != null) state.history.weeks = Math.max(1, Number(o.weeks) || 12);
        else if (o && o.barLimit != null) state.history.weeks = Math.max(1, Math.round(Number(o.barLimit) / 2016) || 12);
        if (o && o.customStart) state.history.customStart = o.customStart;
        if (o && o.customEnd) state.history.customEnd = o.customEnd;
      }
    } catch (e) { /* ignore */ }
    try {
      const sync = localStorage.getItem(SYNC_CHART_KEY);
      if ($("researchSyncChartAfterBt") && sync != null) {
        $("researchSyncChartAfterBt").checked = sync === "1";
      }
    } catch (e2) { /* ignore */ }
    if ($("researchHistoryPreset")) $("researchHistoryPreset").value = state.history.preset || "30d";
    if ($("researchHistoryStart") && state.history.customStart) {
      $("researchHistoryStart").value = state.history.customStart;
    }
    if ($("researchHistoryEnd") && state.history.customEnd) {
      $("researchHistoryEnd").value = state.history.customEnd;
    }
    syncHistoryCustomUi();
    updateHistoryHint();
  }

  function syncHistoryCustomUi() {
    const custom = ($("researchHistoryPreset") || {}).value === "custom";
    if ($("researchHistoryCustomWrap")) $("researchHistoryCustomWrap").hidden = !custom;
    if (custom && $("researchHistoryStart") && !$("researchHistoryStart").value) {
      const end = new Date();
      const start = new Date(end.getTime() - 30 * 86400000);
      $("researchHistoryStart").value = toLocalInputValue(start);
      $("researchHistoryEnd").value = toLocalInputValue(end);
    }
  }

  function historySpanSeconds() {
    const p = state.history.preset || "30d";
    if (p === "custom") {
      const from = utcInputToUnix(state.history.customStart);
      const to = utcInputToUnix(state.history.customEnd);
      if (from != null && to != null && to > from) return to - from;
    }
    const days = HISTORY_SPAN_DAYS[p];
    return (days || 30) * 86400;
  }

  function mcLoadHistoryWeeks() {
    try { readHistoryFromUi(); } catch (e) { /* ignore */ }
    const uiWeeks = $("lldHistoryWeeks") ? Number(($("lldHistoryWeeks") || {}).value || 0) : 0;
    return Math.max(1, Number(uiWeeks || (state.history && state.history.weeks) || 12) || 12);
  }

  function mcLoadSnapshotHistoryLimit(tf) {
    const weeks = mcLoadHistoryWeeks();
    const fullLimit = historyLoadLimitForTimeframe(tf || "5m");
    const uiEl = $("lldHistoryWeeks");
    return {
      history_weeks: weeks,
      full_history_limit: fullLimit,
      lld_history_weeks_dom: uiEl ? Number(uiEl.value || 0) : null,
      state_history_weeks: state.history && state.history.weeks != null ? state.history.weeks : null,
    };
  }

  function mcLoadDiagPushPhaseDecision(row) {
    if (!window.__MC_LOAD_DIAG__ || !window.__MC_LOAD_DIAG__.getLatest) return;
    const latest = window.__MC_LOAD_DIAG__.getLatest();
    if (!latest) return;
    if (!Array.isArray(latest.phase_decisions)) latest.phase_decisions = [];
    latest.phase_decisions.push(Object.assign({ wall_ms: Date.now() }, row || {}));
  }

  function mcLoadSkipEmaCatchUpAfterPaneBundle(pane, opts) {
    if (opts && opts._historyPhaseB) {
      const stale = paneEmaStaleVsCandles(pane, { afterPaneBundle: true });
      if (stale) {
        return { skip: false, reason: "history_phase_b_stale_bundle" };
      }
      return { skip: true, reason: "history_phase_b_bundle_ema" };
    }
    return { skip: false, reason: null };
  }

  function mcLoadDiagEmaSeriesSnapshot(pane, packed, tag) {
    if (!mcLoadDiagOn()) return;
    const ema = (packed && packed.ema) || (pane && pane.pendingEma) || { series: [] };
    const series = ema.series || [];
    const candles = (packed && packed.candles) || (pane && pane.pendingData && pane.pendingData.candles) || [];
    let lastCt = null;
    if (candles.length) lastCt = Number(candles[candles.length - 1].time);
    const rows = series.map(function (spec) {
      const data = spec && spec.data ? spec.data : [];
      let lastEt = null;
      if (data.length) lastEt = Number(data[data.length - 1].time);
      return {
        id: spec && spec.id,
        visible: spec && spec.visible,
        points: data.length,
        last_time: lastEt,
      };
    });
    let viewFrom = null;
    let viewTo = null;
    const chart = pane && api(pane);
    if (chart && chart.getVisibleTimeRange) {
      try {
        const vr = chart.getVisibleTimeRange();
        if (vr) {
          viewFrom = vr.from;
          viewTo = vr.to;
        }
      } catch (e) { /* ignore */ }
    }
    mcLoadDiagEmit("ema_series_viewport_snapshot", {
      tag: tag || "unknown",
      pane: pane && pane.id,
      timeframe: pane && pane.tf,
      candle_count: candles.length,
      last_candle_time: lastCt,
      ema_series: rows,
      visible_from: viewFrom,
      visible_to: viewTo,
      stale_vs_candles: pane ? paneEmaStaleVsCandles(pane, { afterPaneBundle: true }) : null,
      timing_key: tag === "after_phase_b" ? "ema_viewport_after_phase_b" : null,
    });
  }

  function historyLoadLimitForTimeframe(tf) {
    const weeks = mcLoadHistoryWeeks();
    const step = TF_SEC[tf] || 60;
    return Math.max(100, Math.round((weeks * 7 * 24 * 3600) / step));
  }

  function mcLoadRangeOrigin(opts, range) {
    if (opts && opts.from != null && opts.to != null) return "opts_explicit";
    const preset = (state.history && state.history.preset) || "30d";
    if (preset === "rolling") return "history_preset_rolling";
    if (!range || (range.from == null && range.to == null)) return "unbounded";
    return "history_preset_" + preset;
  }

  const MC_LOAD_P3_ASSET = "mc-load-p4i-v1";
  const MC_LOAD_P3B_CODE = "mc-load-p4i-v1";
  const MC_LOAD_P3_VISIBLE_BARS = 120;
  const MC_LOAD_P3_RANGE_BUFFER_BARS = 64;

  function mcLoadFastFirstEnabled() {
    try {
      if (localStorage.getItem("mc.load.fastFirst") === "0") return false;
    } catch (e) { /* ignore */ }
    return true;
  }

  function mcLoadFullHistoryLimitReached(pane, count) {
    const full = historyLoadLimitForTimeframe(pane && pane.tf ? pane.tf : "5m");
    return Number(count) >= full - 5;
  }

  /** Phase-A window: visible default + EMA warmup + buffer (server trims with warmup in pane_bundle). */
  function mcLoadFastFirstPaneRange(pane) {
    const step = TF_SEC[pane.tf] || 60;
    const now = Math.floor(Date.now() / 1000);
    const warm = maxEmaWarmupBars(state.workspace || {});
    const bars = MC_LOAD_P3_VISIBLE_BARS + warm + MC_LOAD_P3_RANGE_BUFFER_BARS;
    const fullLimit = historyLoadLimitForTimeframe(pane.tf);
    const limit = Math.max(200, Math.min(bars, fullLimit));
    if (limit >= fullLimit - 5) return null;
    return {
      from: now - limit * step,
      to: now,
      limit: limit,
    };
  }

  /** True when this load must honor an explicit history/viewport window (no Phase A). */
  function mcLoadOptsPinsHistoryWindow(opts) {
    if (!opts) return false;
    if (opts._historyPhaseB) return true;
    if (opts.jumpToUnix != null) return true;
    if (opts.indicatorsOnly) return true;
    const src = String(opts.sourceAction || "");
    if (src === "go-to" || src === "tf-change-replay" || src.indexOf("go-to") === 0) return true;
    if (opts.from != null && opts.to != null) return true;
    return false;
  }

  function mcLoadFastFirstFallbackReason(pane, opts) {
    if (!mcLoadFastFirstEnabled()) return "fast_first_disabled";
    if (!pane) return "no_pane";
    if (opts && (opts.skipFastFirst || opts._historyPhaseB)) return "opts_skip";
    if (opts && opts.indicatorsOnly) return "indicators_only";
    if (opts && opts.jumpToUnix != null) return "jump_to_unix";
    if (isHistoricalReplay()) return "historical_replay";
    if (historyBlocksLive()) return "history_blocks_live";
    if (mcLoadOptsPinsHistoryWindow(opts)) return "explicit_history_window";
    const src = opts && opts.sourceAction;
    const allowed = {
      "pane-load": true,
      "symbol-switch": true,
      "tf-change": true,
      "layout-change": true,
      "pane-symbol-switch": true,
      "live-restore": true,
      "multi-boot": true,
      "reload-visible": true,
    };
    if (src && !allowed[src] && !(opts && opts.force)) return "source_action_" + src;
    const spec = mcLoadFastFirstPaneRange(pane);
    if (!spec) return "fast_window_covers_full_history";
    return null;
  }

  function resolveMcLoadPhaseA(pane, opts) {
    if (mcLoadFastFirstFallbackReason(pane, opts)) return null;
    return mcLoadFastFirstPaneRange(pane);
  }

  function buildMcLoadPhaseADecision(pane, opts, range) {
    const tf = pane && pane.tf ? pane.tf : null;
    const fullLimit = tf ? historyLoadLimitForTimeframe(tf) : null;
    const step = TF_SEC[tf] || 60;
    const warm = maxEmaWarmupBars(state.workspace || {});
    const bars = MC_LOAD_P3_VISIBLE_BARS + warm + MC_LOAD_P3_RANGE_BUFFER_BARS;
    const requestedLimit = Math.max(200, fullLimit ? Math.min(bars, fullLimit) : bars);
    const fallbackReason = mcLoadFastFirstFallbackReason(pane, opts || {});
    const spec = fallbackReason ? null : mcLoadFastFirstPaneRange(pane);
    const decision = spec ? "A" : "skip";
    let fastFirstLs = null;
    try { fastFirstLs = localStorage.getItem("mc.load.fastFirst"); } catch (e) { fastFirstLs = "err"; }
    return {
      mc_load_p3b_code: MC_LOAD_P3B_CODE,
      mc_load_p4_code: MC_LOAD_P3B_CODE,
      fast_first_enabled: mcLoadFastFirstEnabled(),
      fast_first_localStorage: fastFirstLs,
      input_from: opts && opts.from != null ? opts.from : null,
      input_to: opts && opts.to != null ? opts.to : null,
      input_limit: opts && opts.limit != null ? opts.limit : null,
      resolved_range_from: range && range.from != null ? range.from : null,
      resolved_range_to: range && range.to != null ? range.to : null,
      history_weeks: mcLoadHistoryWeeks(),
      history_preset: (state.history && state.history.preset) || null,
      full_history_limit: fullLimit,
      range_origin: mcLoadRangeOrigin(opts || {}, range),
      is_explicit_history_pin: mcLoadOptsPinsHistoryWindow(opts || {}),
      gotoNavViewCenterTs: state.gotoNavViewCenterTs,
      gotoNavTargetTs: state.gotoNavTargetTs,
      source_action: opts && opts.sourceAction,
      decision: decision,
      fallback_reason: fallbackReason,
      phase_a_requested_bars: bars,
      phase_a_requested_limit: requestedLimit,
      phase_a_effective_limit: spec && spec.limit != null ? spec.limit : null,
      phase_a_from: spec && spec.from != null ? spec.from : null,
      phase_a_to: spec && spec.to != null ? spec.to : null,
      timeframe: tf,
      symbol: paneSymbol(pane),
      history_blocks_live: historyBlocksLive(),
      historical_replay: isHistoricalReplay(),
    };
  }

  function mcLoadDiagEmitPhaseADecision(pane, opts, range, gen) {
    const row = buildMcLoadPhaseADecision(pane, opts, range);
    row.load_generation = gen;
    mcLoadDiagEmit("mc_load_phase_a_decision", Object.assign({ timing_key: "mc_load_phase_a_decision" }, row));
    mcLoadDiagPushPhaseDecision(Object.assign({ kind: "phase_a_resolve" }, row));
    if (window.__MC_LOAD_DIAG__ && window.__MC_LOAD_DIAG__.getLatest) {
      const latest = window.__MC_LOAD_DIAG__.getLatest();
      if (latest && row.decision === "A" && row.source_action !== "history-phase-b") {
        latest.phase_a_decision = row;
      } else if (latest && (opts && opts._historyPhaseB)) {
        latest.phase_b_decision_resolve = row;
      }
    }
    try {
      window.__MC_LOAD_PHASE_P3B__ = MC_LOAD_P3B_CODE;
    } catch (e) { /* ignore */ }
    return row;
  }

  function mcLoadDiagTrackPhaseRun(pane, opts, phaseA, fallbackReason, gen, reqBody) {
    if (!window.__MC_LOAD_DIAG__ || !window.__MC_LOAD_DIAG__.getLatest) return;
    const latest = window.__MC_LOAD_DIAG__.getLatest();
    if (!latest) return;
    const sym = paneSymbol(pane);
    const limSnap = mcLoadSnapshotHistoryLimit(pane && pane.tf);
    const isB = !!(opts && opts._historyPhaseB);
    const row = {
      kind: isB ? "pane_load_phase_b" : (phaseA ? "pane_load_phase_a" : "pane_load_full"),
      load_generation: gen,
      symbol_at_request: sym,
      timeframe_at_request: pane && pane.tf,
      phase_requested: phaseA ? "A" : (isB ? "B" : "full"),
      request_limit: reqBody && reqBody.limit != null ? reqBody.limit : null,
      history_weeks: limSnap.history_weeks,
      full_history_limit: limSnap.full_history_limit,
      lld_history_weeks_dom: limSnap.lld_history_weeks_dom,
      source_action: opts && opts.sourceAction,
    };
    mcLoadDiagPushPhaseDecision(row);
    if (isB) {
      latest.phase_b_decision = Object.assign({}, latest.phase_b_decision || {}, row);
      latest.request_completion_status = "pending";
      return;
    }
    if (phaseA) {
      latest.load_generation = gen;
      latest.symbol_at_request = sym;
      latest.timeframe_at_request = pane && pane.tf;
      latest.phase_requested = "A";
      latest.effective_fast_first = true;
      latest.fast_first_fallback_reason = null;
      latest.request_completion_status = "pending";
      latest.phase_a_candle_count = null;
      return;
    }
    latest.phase_requested = "full";
    latest.fast_first_fallback_reason = fallbackReason || "unknown";
    latest.effective_fast_first = false;
  }

  function mcLoadDiagCompletePaneRequest(latest, patch) {
    if (!latest) return;
    Object.assign(latest, patch || {});
  }

  function mcLoadPostLoadDeferred(opts, phaseA) {
    if (!phaseA) return false;
    if (!mcLoadFastFirstEnabled()) return false;
    if (!opts || opts.indicatorsOnly || opts._historyPhaseB) return false;
    if (isHistoricalReplay() || historyBlocksLive()) return false;
    return true;
  }

  function applyPaneFormingFromPacked(pane, packed) {
    if (historyBlocksLive() || !pane || !packed) return;
    if (packed.forming) {
      applyFormingToPane(pane, packed.forming);
      return;
    }
    if (packed.live_tip && (packed.candles || []).length) {
      const tip = packed.candles[packed.candles.length - 1];
      applyFormingToPane(pane, {
        time: tip.time,
        open: tip.open,
        high: tip.high,
        low: tip.low,
        close: tip.close,
      });
    }
  }

  function setPaneHistoryBackfillStatus(pane) {
    const st = paneStatusEl(pane);
    if (!st) return;
    const rows = (pane.pendingData && pane.pendingData.candles) || [];
    st.textContent = rows.length ? rows.length + " · ready (+history…)" : "history…";
  }

  /** Same path as toolbar ⟲ — `chartApi.resetView()` → `applyDefaultView()`. */
  function runFinalPaneViewResetLikeToolbar(pane, paneId, gen, opts) {
    if (!pane) return false;
    if (pane._mcLoadFinalViewResetGen === gen) return false;
    if (isHistoricalReplay() || historyBlocksLive()) return false;
    if (opts && opts.jumpToUnix != null) return false;
    const src = String((opts && opts.sourceAction) || "");
    if (src === "go-to" || src.indexOf("go-to") === 0 || src === "tf-change-replay") return false;
    const chart = api(pane);
    if (!chart || !chart.resetView) return false;
    if (chart.isViewManual && chart.isViewManual()) {
      mcLoadDiagEmit("mc_load_final_view_reset_skipped", {
        pane: paneId,
        gen: gen,
        reason: "view_manual",
      });
      return false;
    }
    pane._mcLoadFinalViewResetGen = gen;
    mcLoadDiagEmit("mc_load_final_view_reset", {
      pane: paneId,
      gen: gen,
      source: "toolbar_resetView",
      timing_key: "mc_load_final_view_reset",
    });
    try {
      const result = chart.resetView();
      if (chart.resize) chart.resize();
      return !!result;
    } catch (e) {
      return false;
    }
  }

  function scheduleFinalPaneViewReset(pane, paneId, gen, paneGen, reqReplayGen, opts) {
    if (!pane || !paneId) return;
    const g = gen;
    const pg = paneGen;
    setTimeout(function () {
      requestAnimationFrame(function () {
        requestAnimationFrame(function () {
          if (g !== state.loadGen) return;
          if (pg !== pane.paneGen) return;
          if (exitSupersededPaneLoad(pane, paneId, null, pg, g, reqReplayGen)) return;
          runFinalPaneViewResetLikeToolbar(pane, paneId, g, opts || {});
        });
      });
    }, 50);
  }

  function mcLoadShouldFinalizePaneView(pane, opts, wasPhaseA) {
    if (!pane || !opts) return false;
    if (opts.indicatorsOnly) return false;
    if (wasPhaseA) return false;
    if (opts._historyPhaseB) return true;
    if (pane._mcLoadAwaitingHistoryB) return false;
    if (opts.jumpToUnix != null) return false;
    if (isHistoricalReplay() || historyBlocksLive()) return false;
    return true;
  }

  function schedulePaneHistoryPhaseB(paneId, gen, reqReplayGen) {
    const pane = state.panes[paneId];
    if (!pane || !mcLoadFastFirstEnabled()) return;
    if (pane._historyPhaseBScheduled) return;
    pane._historyPhaseBScheduled = true;
    const schedulePaneGen = pane.paneGen;
    setTimeout(function () {
      pane._historyPhaseBScheduled = false;
      if (gen !== state.loadGen) return;
      if (schedulePaneGen !== pane.paneGen) return;
      if (mcLoadFullHistoryLimitReached(pane, (pane.pendingData && pane.pendingData.candles || []).length)) {
        pane._mcLoadAwaitingHistoryB = false;
        scheduleFinalPaneViewReset(pane, paneId, gen, schedulePaneGen, reqReplayGen, {
          sourceAction: "history-phase-b-skipped-full-limit",
        });
        return;
      }
      void loadPane(paneId, {
        gen: gen,
        replayGen: reqReplayGen,
        sourceAction: "history-phase-b",
        preserveView: true,
        skipFastFirst: true,
        _historyPhaseB: true,
        allowStale: true,
      }).catch(function (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] history phase B", err); } catch (e) { /* ignore */ }
        }
      });
    }, 0);
  }

  async function runPaneDeferredPostLoad(pane, paneId, gen, paneGen, reqReplayGen, opts) {
    try {
      mcLoadDiagEmit("ensure_pane_caught_up_begin", {
        pane: paneId,
        deferred: true,
        timing_key: "ensure_pane_caught_up_begin",
      });
      await ensurePaneCaughtUp(pane, { gen: gen, paneGen: paneGen, indicatorsOnly: false });
      mcLoadDiagEmit("ensure_pane_caught_up_end", {
        pane: paneId,
        deferred: true,
        timing_key: "ensure_pane_caught_up_end",
      });
      if (!exitSupersededPaneLoad(pane, paneId, null, paneGen, gen, reqReplayGen)) {
        if (!pane._mcLoadAwaitingHistoryB && paneEmaStaleVsCandles(pane, { afterPaneBundle: true })) {
          await refreshPaneEmaOverlays(pane, { gen: gen, sourceAction: "ema-post-catch-up" });
        }
      }
    } catch (err) {
      if (!(err && err.name === "AbortError")) {
        try { console.warn("[research] deferred pane post-load", err); } catch (e) { /* ignore */ }
      }
      mcLoadDiagNoteError(err, { phase: "deferred_post_load", pane: paneId });
    }
  }

  function computeHistoryRangeUnix(override) {
    if (override && override.from != null && override.to != null) {
      return { from: Math.floor(Number(override.from)), to: Math.floor(Number(override.to)) };
    }
    const now = Math.floor(Date.now() / 1000);
    const p = state.history.preset || "30d";
    if (p === "rolling") return { from: null, to: null };
    if (p === "7d" || p === "30d" || p === "90d") {
      const days = HISTORY_SPAN_DAYS[p] || 30;
      return { from: now - days * 86400, to: now };
    }
    if (p === "custom") {
      const from = utcInputToUnix(state.history.customStart);
      const to = utcInputToUnix(state.history.customEnd);
      if (from != null && to != null && to > from) return { from: from, to: to };
    }
    return { from: null, to: null };
  }

  function resolvePaneLoadRange(opts) {
    if (opts && opts.from != null && opts.to != null) {
      return { from: Math.floor(Number(opts.from)), to: Math.floor(Number(opts.to)) };
    }
    return computeHistoryRangeUnix();
  }

  /** Phase B in live mode: never use custom History ``to`` pinned in the past (P4E). */
  function mcLoadHistoryPhaseBRange(pane) {
    if (isHistoricalReplay() || historyBlocksLive()) {
      return computeHistoryRangeUnix();
    }
    const limit = historyLoadLimitForTimeframe(pane && pane.tf ? pane.tf : "5m");
    const liveR = liveRestorePaneLoadRange();
    if (liveR.from != null && liveR.to != null) {
      return {
        from: Math.floor(Number(liveR.from)),
        to: Math.floor(Number(liveR.to)),
        limit: limit,
      };
    }
    return { from: null, to: null, limit: limit };
  }

  function capturePaneViewportSnapshot(pane) {
    const chart = api(pane);
    if (!chart) return null;
    const snap = { wall_ms: Date.now() };
    try {
      if (chart.getVisibleTimeRange) snap.visibleTime = chart.getVisibleTimeRange();
    } catch (e) { /* ignore */ }
    try {
      if (chart.debugInfo) {
        const di = chart.debugInfo();
        if (di && di.logical) snap.logical = di.logical;
        if (di && di.barSpacing != null) snap.barSpacing = di.barSpacing;
        if (di && di.rightOffset != null) snap.rightOffset = di.rightOffset;
      }
    } catch (e2) { /* ignore */ }
    return snap;
  }

  function mergeLiveTailCandles(existing, incoming, tf) {
    const step = TF_SEC[tf] || 60;
    if (!Array.isArray(existing) || !existing.length || !Array.isArray(incoming) || !incoming.length) {
      return incoming || [];
    }
    const newLast = Number(incoming[incoming.length - 1].time);
    const oldLast = Number(existing[existing.length - 1].time);
    if (!Number.isFinite(newLast) || !Number.isFinite(oldLast)) return incoming;
    if (newLast >= oldLast - step) return incoming;
    const byTime = {};
    incoming.forEach(function (c) { byTime[c.time] = c; });
    existing.forEach(function (c) {
      const t = Number(c.time);
      if (Number.isFinite(t) && t > newLast) byTime[t] = c;
    });
    return Object.keys(byTime).map(Number).sort(function (a, b) { return a - b; })
      .map(function (t) { return byTime[t]; });
  }

  function clearStaleGotoNavCenterAfterLiveLoad(pane) {
    const last = lastClosedBarTime(pane);
    if (last == null || state.gotoNavViewCenterTs == null) return;
    const center = Number(state.gotoNavViewCenterTs);
    if (!Number.isFinite(center)) return;
    if (center < last - 14 * 86400) state.gotoNavViewCenterTs = null;
  }

  /**
   * Pane candle window for free historical navigation (GO TO nav, TF change after pan): centered on
   * the user's view; left edge may extend to saved History `from`, but **`to` is never** taken from
   * custom History end (avoids Sept cap when CH has October). Upper bound is wall-clock `now`.
   */
  function navPaneLoadRangeForFreeNav(centerTs) {
    if (centerTs == null) return { from: null, to: null };
    readHistoryFromUi();
    const center = Math.floor(Number(centerTs));
    if (!Number.isFinite(center)) return { from: null, to: null };
    const nowSec = Math.floor(Date.now() / 1000);
    let spanSec = historySpanSeconds();
    if (!Number.isFinite(spanSec) || spanSec < 86400) {
      spanSec = 30 * 86400;
    }
    const half = Math.ceil(spanSec / 2);
    let from = center - half;
    let to = Math.min(center + half, nowSec);
    const hist = computeHistoryRangeUnix();
    if (hist && hist.from != null && Number.isFinite(Number(hist.from))) {
      from = Math.min(from, Math.floor(Number(hist.from)));
    }
    if (!Number.isFinite(from) || !Number.isFinite(to) || to <= from) {
      return { from: null, to: null };
    }
    return { from: Math.floor(from), to: Math.floor(to) };
  }

  /**
   * Candle load window for GO-TO as free navigation (not replay): center on target with wide
   * symmetric context. Does not merge with History preset `to` (avoids custom-pinned end caps).
   */
  function gotoNavCandleLoadRange(gotoTs, win) {
    if (gotoTs == null) return { from: null, to: null };
    const ts = Math.floor(Number(gotoTs));
    if (!Number.isFinite(ts)) return { from: null, to: null };
    readHistoryFromUi();
    const contextSec = 45 * 86400;
    const half = win && Number.isFinite(Number(win.viewPad)) ? Math.max(4 * 3600, Math.floor(Number(win.viewPad))) : 4 * 3600;
    const span = Math.max(contextSec, half);
    let from = ts - span;
    let to = ts + span;
    const hist = computeHistoryRangeUnix();
    if (hist && hist.from != null && Number.isFinite(Number(hist.from))) {
      from = Math.min(from, Math.floor(Number(hist.from)));
    }
    const now = Math.floor(Date.now() / 1000);
    to = Math.min(Math.floor(to), now);
    if (!Number.isFinite(from) || !Number.isFinite(to) || to <= from) {
      return { from: null, to: null };
    }
    return { from: Math.floor(from), to: Math.floor(to) };
  }

  /**
   * Explicit pane load window for „Zurück zu Live“ / LLD-as-of clear: History preset for the left
   * edge where applicable, but never cap `to` to an old custom end — use wall-clock `now`.
   */
  function liveRestorePaneLoadRange() {
    readHistoryFromUi();
    const now = Math.floor(Date.now() / 1000);
    const p = state.history.preset || "30d";
    if (p === "rolling") {
      return { from: null, to: null };
    }
    if (p === "7d" || p === "30d" || p === "90d") {
      const days = HISTORY_SPAN_DAYS[p] || 30;
      return { from: now - days * 86400, to: now };
    }
    if (p === "custom") {
      const from = utcInputToUnix(state.history.customStart);
      if (from != null && Number.isFinite(Number(from))) {
        return { from: Math.floor(Number(from)), to: now };
      }
      return { from: null, to: null };
    }
    return { from: null, to: null };
  }

  function updateHistoryHint(range) {
    const hint = $("researchHistoryHint");
    if (!hint) return;
    const r = range || computeHistoryRangeUnix();
    if (r.from == null || r.to == null) {
      hint.textContent = "Rolling · Backend-Limit (~17d @15m)";
      return;
    }
    hint.textContent = "Geladen UTC: " + fmtUtc(r.from) + " → " + fmtUtc(r.to);
  }

  /** Freeze live forming/poll during historical GO-TO replay. */
  function isHistoricalReplay() {
    return state.chartTimeMode === CHART_TIME_REPLAY;
  }

  function gotoCandleLoadRange(gotoTs, win) {
    /** Wide candle span for GO TO: keep History preset when it covers the target,
     * otherwise at least several days left of the focus window so EMA can seed
     * and zoom-out is not an empty void. */
    readHistoryFromUi();
    const hist = computeHistoryRangeUnix();
    const contextLeft = 7 * 86400;
    let from = Math.min(Number(win.from), Math.floor(Number(gotoTs)) - contextLeft);
    let to = Number(win.to);
    if (hist && hist.from != null && hist.to != null) {
      const hf = Number(hist.from);
      const ht = Number(hist.to);
      if (hf <= Number(gotoTs) && Number(gotoTs) <= ht) {
        from = Math.min(hf, from);
        to = Math.max(ht, to);
      }
    }
    if (!Number.isFinite(from) || !Number.isFinite(to) || to <= from) {
      return { from: win.from, to: win.to };
    }
    return { from: Math.floor(from), to: Math.floor(to) };
  }

  function replayViewLockPayload(win) {
    if (!win) return null;
    const from = Math.floor(Number(win.from));
    const to = Math.floor(Number(win.to));
    if (!Number.isFinite(from) || !Number.isFinite(to) || to <= from) return null;
    return {
      from: from,
      to: to,
      center: Math.floor(Number(win.goto_ts_utc != null ? win.goto_ts_utc : win.center)),
      // Soft: block live-follow only. Never re-apply setVisibleRange (that
      // squeezed the whole loaded history into the viewport after GO TO).
      soft: true,
    };
  }

  function lockReplayViewOnAllPanes(win) {
    const lock = replayViewLockPayload(win);
    visibleIds().forEach(function (pid) {
      const chart = api(state.panes[pid]);
      if (!chart) return;
      if (chart.setFollowLive) chart.setFollowLive(false);
      if (lock && chart.setReplayViewLock) chart.setReplayViewLock(lock);
    });
  }

  function unlockReplayViewOnAllPanes() {
    visibleIds().forEach(function (pid) {
      const chart = api(state.panes[pid]);
      if (chart && chart.clearReplayViewLock) chart.clearReplayViewLock();
      if (chart && chart.setFollowLive) chart.setFollowLive(true);
    });
  }

  function enforceReplayViewOnAllPanes() {
    if (!isHistoricalReplay() || !state.replayWindow) return;
    lockReplayViewOnAllPanes(state.replayWindow);
  }

  function abortInflightPaneLoads() {
    if (state.loadAbort) {
      try { state.loadAbort.abort(); } catch (e) { /* ignore */ }
    }
    state.loadGen += 1;
    state.loadAbort = (typeof AbortController !== "undefined") ? new AbortController() : null;
    visibleIds().forEach(function (pid) {
      const pane = state.panes[pid];
      if (pane) abortStalePaneWork(pane);
    });
  }

  /** Cancel deferred EMA/catch-up tied to an older pane generation (TF change, abort). */
  function abortStalePaneWork(pane) {
    if (!pane) return;
    pane.paneGen += 1;
    if (pane._emaOverlayRefreshTimer) {
      clearTimeout(pane._emaOverlayRefreshTimer);
      pane._emaOverlayRefreshTimer = null;
    }
    pane._emaOverlayRefreshInflight = false;
    if (pane._historyPhaseBScheduled) {
      pane._historyPhaseBScheduled = false;
    }
    pane._mcLoadAwaitingHistoryB = false;
    pane._mcLoadPhaseA = false;
    pane._mcLoadFinalViewResetGen = null;
  }

  function paneStatusEl(pane) {
    return pane && pane.el ? pane.el.querySelector(".trp-pane-status") : null;
  }

  function paneStatusFromPendingData(pane) {
    const rows = (pane.pendingData && pane.pendingData.candles) || [];
    if (rows.length) return rows.length + " · ready";
    return "no data";
  }

  function updatePaneLoadStatusFromBundle(pane, packed, skipCandles) {
    const st = paneStatusEl(pane);
    if (!st) return;
    const rows = skipCandles && pane.pendingData
      ? (pane.pendingData.candles || [])
      : (packed.candles || []);
    st.textContent = rows.length + " · " + (packed.cache || "load");
  }

  function paneLoadOwnerIsCurrent(pane, owner) {
    return !!(pane && owner && pane._paneLoadOwner === owner);
  }

  function logPaneLoadFailure(paneId, pane, owner, err, phase) {
    const row = {
      kind: "pane_load",
      phase: phase || "apply",
      pane: paneId,
      symbol: state.symbol,
      timeframe: pane && pane.tf,
      message: err && err.message ? String(err.message) : String(err || "error"),
      stack: err && err.stack ? String(err.stack) : "",
      owner_seq: owner && owner.seq,
      load_gen: owner && owner.loadGen,
      pane_gen: owner && owner.paneGen,
    };
    try { console.warn("[research] pane load failure", row); } catch (e) { /* ignore */ }
    postLiveDiag(row);
    mcLoadDiagNoteError(err, row);
  }

  function setPaneLoadApplyError(pane, paneGen, gen, owner, err) {
    if (!paneLoadOwnerIsCurrent(pane, owner)) return;
    if (gen !== state.loadGen || paneGen !== pane.paneGen) return;
    const el = paneStatusEl(pane);
    if (el) {
      const rows = (pane.pendingData && pane.pendingData.candles) || [];
      if (rows.length) {
        el.textContent = paneStatusFromPendingData(pane);
      } else {
        const msg = err && err.message ? String(err.message) : String(err || "error");
        el.textContent = "error · " + msg.slice(0, 56);
      }
    }
    pane._paneLoadOwner = null;
    if (pane._paneLoadInFlight === owner) pane._paneLoadInFlight = null;
    clearPaneLoadRecoveryTimer(pane);
  }

  function resetPaneLoadRecoveryCount(pane) {
    if (pane) pane._paneLoadRecoveryCount = 0;
  }

  function registerPaneLoadOwner(pane, paneId, paneGen, gen) {
    const owner = {
      paneId: paneId,
      paneGen: paneGen,
      loadGen: gen,
      seq: (pane._paneLoadSeq || 0) + 1,
    };
    pane._paneLoadSeq = owner.seq;
    pane._paneLoadOwner = owner;
    pane._paneLoadInFlight = owner;
    return owner;
  }

  function clearPaneLoadRecoveryTimer(pane) {
    if (pane._paneLoadRecoveryTimer) {
      clearTimeout(pane._paneLoadRecoveryTimer);
      pane._paneLoadRecoveryTimer = null;
    }
  }

  function schedulePaneLoadRecovery(paneId, owner) {
    const pane = state.panes[paneId];
    if (!pane || pane._paneLoadOwner !== owner) return;
    if (pane._paneLoadRecoveryTimer) return;
    pane._paneLoadRecoveryTimer = setTimeout(function () {
      pane._paneLoadRecoveryTimer = null;
      if (pane._paneLoadOwner !== owner) return;
      const st = paneStatusEl(pane);
      if (!st || st.textContent !== "loading…") return;
      if (pane.pendingData && (pane.pendingData.candles || []).length) {
        st.textContent = paneStatusFromPendingData(pane);
        pane._paneLoadOwner = null;
        resetPaneLoadRecoveryCount(pane);
        return;
      }
      const attempts = pane._paneLoadRecoveryCount || 0;
      if (attempts >= PANE_LOAD_RECOVERY_MAX) {
        st.textContent = "error · load recovery limit";
        pane._paneLoadOwner = null;
        return;
      }
      pane._paneLoadRecoveryCount = attempts + 1;
      void loadPane(paneId, {
        force: true,
        sourceAction: "pane-load-recovery",
        gen: state.loadGen,
      }).catch(function (err) {
        const activeOwner = pane._paneLoadOwner;
        if (err && err.name === "AbortError") {
          if (activeOwner) discardPaneLoadResult(pane, paneId, activeOwner);
          return;
        }
        logPaneLoadFailure(paneId, pane, activeOwner || owner, err, "recovery");
        const el = paneStatusEl(pane);
        if (el && activeOwner && pane._paneLoadOwner === activeOwner) {
          el.textContent = "error · load failed";
        }
      });
    }, 0);
  }

  function discardPaneLoadResult(pane, paneId, owner) {
    if (!pane || pane._paneLoadOwner !== owner) return;
    schedulePaneLoadRecovery(paneId, owner);
  }

  function scheduleOrphanPaneLoadRecovery(paneId) {
    const pane = state.panes[paneId];
    if (!pane || pane._paneLoadOwner) return;
    if (pane._paneLoadRecoveryTimer) return;
    pane._paneLoadRecoveryTimer = setTimeout(function () {
      pane._paneLoadRecoveryTimer = null;
      if (pane._paneLoadOwner) return;
      const st = paneStatusEl(pane);
      if (!st || st.textContent !== "loading…") return;
      if (pane.pendingData && (pane.pendingData.candles || []).length) {
        st.textContent = paneStatusFromPendingData(pane);
        resetPaneLoadRecoveryCount(pane);
        return;
      }
      const attempts = pane._paneLoadRecoveryCount || 0;
      if (attempts >= PANE_LOAD_RECOVERY_MAX) {
        st.textContent = "error · load recovery limit";
        return;
      }
      pane._paneLoadRecoveryCount = attempts + 1;
      void loadPane(paneId, {
        force: true,
        sourceAction: "pane-load-orphan-recovery",
        gen: state.loadGen,
      }).catch(function (err) {
        const activeOwner = pane._paneLoadOwner;
        if (err && err.name === "AbortError") {
          if (activeOwner) discardPaneLoadResult(pane, paneId, activeOwner);
          return;
        }
        logPaneLoadFailure(paneId, pane, activeOwner, err, "orphan-recovery");
        const el = paneStatusEl(pane);
        if (el && !activeOwner && st.textContent === "loading…") {
          el.textContent = "error · load failed";
        } else if (el && activeOwner && pane._paneLoadOwner === activeOwner) {
          el.textContent = "error · load failed";
        }
      });
    }, 0);
  }

  function paneLoadGenerationStale(pane, paneGen, gen, reqReplayGen) {
    if (gen !== state.loadGen || paneGen !== pane.paneGen) return true;
    if (reqReplayGen != null && isHistoricalReplay() && reqReplayGen !== state.replayGen) return true;
    return false;
  }

  function setPaneLoadHttpError(pane, paneGen, gen, owner, err) {
    if (pane._paneLoadOwner !== owner) return;
    if (gen !== state.loadGen || paneGen !== pane.paneGen) return;
    const el = paneStatusEl(pane);
    if (el) {
      const msg = err && err.message ? String(err.message) : String(err || "error");
      el.textContent = "error · " + msg.slice(0, 56);
    }
    pane._paneLoadOwner = null;
    if (pane._paneLoadInFlight === owner) pane._paneLoadInFlight = null;
    mcLoadDiagNoteError(err, { phase: "pane_http", pane: pane && pane.id });
    mcLoadDiagEmit("load_incomplete", { phase: "pane_http", pane: pane && pane.id });
  }

  function releasePaneLoadOwner(pane, owner) {
    if (!paneLoadOwnerIsCurrent(pane, owner)) return;
    if (pane._paneLoadInFlight === owner) pane._paneLoadInFlight = null;
    pane._paneLoadOwner = null;
    clearPaneLoadRecoveryTimer(pane);
    resetPaneLoadRecoveryCount(pane);
    const st = paneStatusEl(pane);
    if (st && st.textContent === "loading…") {
      const rows = (pane.pendingData && pane.pendingData.candles) || [];
      if (rows.length) st.textContent = paneStatusFromPendingData(pane);
    }
    mcLoadDiagEmit("loading_indicator_hidden", {
      pane: pane && pane.id,
      status: st && st.textContent,
    });
    if (window.__MC_LOAD_DIAG__ && window.__MC_LOAD_DIAG__.getLatest) {
      const latest = window.__MC_LOAD_DIAG__.getLatest();
      if (latest && latest.frontend_timings_ms && latest.frontend_timings_ms.loading_indicator_hidden != null) {
        latest.loading_hidden_ms = latest.frontend_timings_ms.loading_indicator_hidden;
      }
    }
  }

  function exitSupersededPaneLoad(pane, paneId, owner, paneGen, gen, reqReplayGen) {
    if (paneLoadGenerationStale(pane, paneGen, gen, reqReplayGen)) {
      discardPaneLoadResult(pane, paneId, owner);
      return true;
    }
    if (!paneLoadOwnerIsCurrent(pane, owner)) {
      if (!pane._paneLoadOwner) {
        scheduleOrphanPaneLoadRecovery(paneId);
      }
      return true;
    }
    return false;
  }

  function enterHistoricalReplay(goto_ts_utc, win) {
    state.gotoNavTargetTs = null;
    state.gotoNavViewCenterTs = null;
    state.chartTimeMode = CHART_TIME_REPLAY;
    state.replayTargetTs = Math.floor(Number(goto_ts_utc));
    state.replayWindow = Object.assign({}, win, { goto_ts_utc: state.replayTargetTs });
    state.replayGen = (state.replayGen || 0) + 1;
    state.gotoTsUtc = state.replayTargetTs;
    state.liveMicroLldV2Cache = {};
    state.liveMicroLldV2ChTestCache = {};
    state.historicalLmv2Cache = {};
    state.historicalLmv2ChunkStore = { chunks: {}, order: [] };
    abortInflightPaneLoads();
    stopPoll();
    lockReplayViewOnAllPanes(state.replayWindow);
  }

  function exitHistoricalReplay() {
    state.gotoNavTargetTs = null;
    state.gotoNavViewCenterTs = null;
    state.chartTimeMode = CHART_TIME_LIVE;
    state.replayTargetTs = null;
    state.replayWindow = null;
    state.replayGen = (state.replayGen || 0) + 1;
    state.gotoTsUtc = null;
    state.liveMicroLldV2Cache = {};
    state.liveMicroLldV2ChTestCache = {};
    state.historicalLmv2Cache = {};
    state.historicalLmv2ChunkStore = { chunks: {}, order: [] };
    state.liquidityLocationAsOf = null;
    unlockReplayViewOnAllPanes();
    abortInflightPaneLoads();
  }

  /** Freeze live forming/poll only for true historical pins (past custom/backtest end). */
  function historyBlocksLive() {
    if (isHistoricalReplay()) return true;
    if (!state.history || !state.history.pinned) return false;
    const preset = state.history.preset || "30d";
    // Rolling / N-day presets are live windows ending at "now".
    if (preset === "rolling" || preset === "7d" || preset === "30d" || preset === "90d") {
      return false;
    }
    const to = state.history.loadedTo;
    if (to == null) return false;
    const now = Math.floor(Date.now() / 1000);
    return (now - Number(to)) > 300;
  }

  async function reloadVisibleHistory(opts) {
    readHistoryFromUi();
    const o = opts || {};
    const range = resolvePaneLoadRange(o);
    const pinHistory = o.pinHistory !== false;
    if (range.from != null) {
      state.history.loadedFrom = range.from;
      state.history.loadedTo = range.to;
      if (pinHistory) state.history.pinned = true;
    } else {
      state.history.loadedFrom = null;
      state.history.loadedTo = null;
      state.history.pinned = false;
    }
    updateHistoryHint(range);
    await mapLimit(visibleIds(), PANE_HTTP_LIMIT, function (pid) {
      return loadPane(pid, Object.assign({
        force: !o.jumpToUnix && !isHistoricalReplay(),
        sourceAction: o.sourceAction || "history-reload",
        from: range.from,
        to: range.to,
        jumpToUnix: o.jumpToUnix,
        jumpPadSec: o.jumpPadSec,
        replayGen: o.replayGen != null ? o.replayGen : (isHistoricalReplay() ? state.replayGen : null),
      }, o));
    });
    if (o.jumpToUnix != null) {
      if (!isHistoricalReplay() || o.replayGen == null || o.replayGen === state.replayGen) {
        // Focus first; do not re-lock to full candle span (that squeezes the chart).
        await jumpChartsToUnix(o.jumpToUnix, o.jumpPadSec);
        if (isHistoricalReplay()) {
          lockReplayViewOnAllPanes(state.replayWindow || {
            from: o.jumpToUnix - (o.jumpPadSec || 4 * 3600),
            to: o.jumpToUnix + (o.jumpPadSec || 4 * 3600),
            goto_ts_utc: o.jumpToUnix,
          });
        } else {
          unlockReplayViewOnAllPanes();
        }
      }
    }
  }

  async function jumpChartsToUnix(ts, padSec) {
    const center = Math.floor(Number(ts));
    if (!Number.isFinite(center)) return false;
    const pad = padSec != null ? padSec : Math.max(900 * 40, Math.floor(historySpanSeconds() / 4));
    let ok = false;
    await Promise.all(visibleIds().map(async function (pid) {
      const pane = state.panes[pid];
      if (!pane) return;
      const chart = api(pane) || await whenReady(pane, 8000);
      if (!chart) return;
      try {
        if (chart.setFollowLive) chart.setFollowLive(false);
      } catch (e) { /* optional */ }
      // Prefer logical focus — reliable with multi-day candle loads.
      if (chart.focusOnTime && chart.focusOnTime(center, pad)) ok = true;
      else if (chart.setVisibleTimeRange) {
        try {
          if (chart.setVisibleTimeRange(center - pad, center + pad)) ok = true;
        } catch (e) { /* ignore */ }
      }
    }));
    return ok;
  }

  function paneCandleBounds(pane) {
    const candles = (pane && pane.pendingData && pane.pendingData.candles) || [];
    if (!candles.length) return null;
    const times = candles.map(function (c) { return Number(c.time); }).filter(Number.isFinite);
    if (!times.length) return null;
    const mm = minMaxUnixSeconds(times);
    if (!mm) return null;
    const from = mm.min;
    const lastStart = mm.max;
    let barSec = 60;
    if (times.length >= 2) {
      const sorted = times.slice().sort(function (a, b) { return a - b; });
      const d = sorted[sorted.length - 1] - sorted[sorted.length - 2];
      if (Number.isFinite(d) && d > 0) barSec = d;
    }
    // Candle times are bar opens; allow containment through the last bar's close.
    return { from: from, to: lastStart, toExclusive: lastStart + barSec, barSec: barSec };
  }

  function visiblePanesCoverRange(from, to) {
    if (from == null || to == null) return false;
    const ids = visibleIds();
    if (!ids.length) return false;
    return ids.every(function (pid) {
      const b = paneCandleBounds(state.panes[pid]);
      if (!b) return false;
      return b.from <= from && b.toExclusive > to;
    });
  }

  function visiblePanesContainTime(ts) {
    const t = Math.floor(Number(ts));
    if (!Number.isFinite(t)) return false;
    const ids = visibleIds();
    if (!ids.length) return false;
    return ids.every(function (pid) {
      const b = paneCandleBounds(state.panes[pid]);
      if (!b) return false;
      return b.from <= t && t < b.toExclusive;
    });
  }

  function mergedPaneBounds() {
    let from = null;
    let to = null;
    visibleIds().forEach(function (pid) {
      const b = paneCandleBounds(state.panes[pid]);
      if (!b) return;
      from = from == null ? b.from : Math.min(from, b.from);
      to = to == null ? b.to : Math.max(to, b.to);
    });
    return from == null ? null : { from: from, to: to };
  }

  function shouldSeedLiveViewportAfterLoad(opts) {
    if (isHistoricalReplay() || historyBlocksLive()) return false;
    if (opts && (opts.preserveView || opts.jumpToUnix != null || opts.indicatorsOnly)) return false;
    const src = String((opts && opts.sourceAction) || "");
    return (
      src === "symbol-switch" ||
      src === "tf-change" ||
      src === "layout-change" ||
      !!(opts && opts.focusLiveViewport)
    );
  }

  /** After gap-backfill on live boot, re-center on the series tip (first setData alone may predate catch-up). */
  function seedLiveViewportForPane(pane, opts) {
    if (!shouldSeedLiveViewportAfterLoad(opts)) return false;
    const chart = api(pane);
    if (!chart || !chart.resetView) return false;
    try {
      const result = chart.resetView();
      bootTrace("seed_live_viewport_ok", {
        pane: pane.id,
        source: (opts && opts.sourceAction) || "",
        bars: result && result.barCount != null ? result.barCount : null,
      });
      return true;
    } catch (e) {
      bootTrace("seed_live_viewport_err", {
        pane: pane.id,
        message: e && e.message ? String(e.message).slice(0, 120) : "error",
      });
      return false;
    }
  }

  /** Focus each visible pane on its last loaded bar (tip), after a live restore. */
  async function focusChartsOnLatestLoadedCandle() {
    const ids = visibleIds();
    await Promise.all(ids.map(async function (pid) {
      const pane = state.panes[pid];
      if (!pane) return;
      const b = paneCandleBounds(pane);
      if (!b) return;
      const center = b.to;
      if (!Number.isFinite(center)) return;
      const step = TF_SEC[pane.tf] || 60;
      const pad = Math.max(8 * step, 4 * 3600);
      const chart = api(pane) || await whenReady(pane, 8000);
      if (!chart) return;
      try {
        if (chart.setFollowLive) chart.setFollowLive(false);
      } catch (e) { /* ignore */ }
      if (chart.focusOnTime && chart.focusOnTime(center, pad)) return;
      if (chart.setVisibleTimeRange) {
        try {
          if (chart.setVisibleTimeRange(center - pad, center + pad)) return;
        } catch (e) { /* ignore */ }
      }
      if (chart.resetView) chart.resetView();
    }));
  }

  function unixToIsoZ(unix) {
    const n = Number(unix);
    if (!Number.isFinite(n)) return null;
    return new Date(n * 1000).toISOString().replace(/\.\d{3}Z$/, "Z");
  }

  function updateReplayExitUi() {
    const clearBtn = $("researchLldAsOfClear");
    if (!clearBtn) return;
    const inReplay = isHistoricalReplay();
    const iso = state.liquidityLocationAsOf;
    clearBtn.hidden = !(inReplay || iso);
    clearBtn.textContent = inReplay ? "Zurück zu Live" : "Live pools";
    clearBtn.title = inReplay
      ? "Replay beenden und Chart wieder live laden"
      : "Live pools (clear as-of)";
  }

  function updateLldAsOfHint(serverIso) {
    const hint = $("researchLldAsOfHint");
    const iso = serverIso || state.liquidityLocationAsOf;
    if (hint) {
      if (iso) {
        hint.textContent = "Research / OA Pools as-of: " + iso;
        hint.hidden = false;
      } else {
        hint.textContent = "";
        hint.hidden = true;
      }
    }
    updateReplayExitUi();
  }

  function updateGotoSyncHint(win) {
    const el = $("researchGotoSyncHint");
    if (!el) return;
    if (!win || win.goto_ts_utc == null) {
      el.textContent = "";
      el.hidden = true;
      updateReplayExitUi();
      return;
    }
    el.textContent =
      "Ziel-Candle: " + fmtUtcSeconds(win.goto_ts_utc) +
      " · Fenster: " + fmtUtcSeconds(win.from) + " → " + fmtUtcSeconds(win.to) +
      (state.liquidityLocationAsOf ? " · LLD as-of: " + state.liquidityLocationAsOf : "");
    el.hidden = false;
    updateReplayExitUi();
  }

  async function restoreLiveCharts(statusMsg) {
    exitHistoricalReplay();
    state.gotoNavTargetTs = null;
    state.gotoNavViewCenterTs = null;
    updateLldAsOfHint(null);
    updateGotoSyncHint(null);
    state.history.pinned = false;
    const liveRange = liveRestorePaneLoadRange();
    await reloadVisibleHistory({
      sourceAction: "lld-asof-clear",
      from: liveRange.from,
      to: liveRange.to,
      pinHistory: false,
    });
    await focusChartsOnLatestLoadedCandle();
    startPoll();
    if (scannerPoolsCommonEnabled()) {
      try {
        await refreshScannerCommonPools(null, { force: true });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] scanner-common live restore", err); } catch (e) { /* ignore */ }
        }
      }
    }
    if (causalLldLandscapeEnabled()) {
      try {
        await refreshCausalLldLandscape(null, { force: true });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] causal-lld live restore", err); } catch (e) { /* ignore */ }
        }
      }
    }
    if (liveMicroLldV2Enabled()) {
      try {
        await refreshLiveMicroLldV2(null, { force: true });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] live-micro-lld-v2 live restore", err); } catch (e) { /* ignore */ }
        }
      }
    }
    if (liveMicroLldV2ChTestEnabled()) {
      try {
        await refreshLiveMicroLldV2ChTest(null, { force: true });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] live-micro-lld-v2-ch-test live restore", err); } catch (e) { /* ignore */ }
        }
      }
    }
    if (historicalLmv2PoolsEnabled()) {
      try {
        await refreshHistoricalLmv2(null, { force: true });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] historical-lmv2 live restore", err); } catch (e) { /* ignore */ }
        }
      }
    }
    if (exactOriginDensityEnabled() && window.PD1ExactOriginResearch) {
      try {
        await PD1ExactOriginResearch.refreshAll({ force: true });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] exact-origin live restore", err); } catch (e) { /* ignore */ }
        }
      }
    }
    if (statusMsg) setStatus(statusMsg);
  }

  async function clearLiquidityLocationAsOf() {
    await restoreLiveCharts("Liquidity Location: Live-Pools · GO TO cleared");
  }

  async function goToDateTime() {
    if (!state.symbol) return;
    const raw = (($("researchGoTo") || {}).value || "").trim();
    const goto_ts_utc = utcInputToUnix(raw);
    if (goto_ts_utc == null) {
      setStatus("Go To: UTC-Zeit eingeben (z.B. 2026-08-26 11:34:51)", "error");
      return;
    }
    const win = gotoWindowForTs(goto_ts_utc);
    if (!win) {
      setStatus("Go To: ungültiges Zeitfenster", "error");
      return;
    }
    const asOfIso = unixToIsoZExact(goto_ts_utc);
    if (!asOfIso || !asOfIso.endsWith("Z")) {
      setStatus("Go To: ISO as-of fehlgeschlagen", "error");
      return;
    }
    const lldOn = $("researchIndLld") && $("researchIndLld").checked;
    const replayMode = $("researchGoToReplayMode") && $("researchGoToReplayMode").checked;
    let loadRange;
    let reqReplayGen = state.replayGen;
    if (replayMode) {
      enterHistoricalReplay(goto_ts_utc, win);
      reqReplayGen = state.replayGen;
      updateReplayExitUi();
      if (lldOn) {
        state.liquidityLocationAsOf = asOfIso;
        updateLldAsOfHint(asOfIso);
      } else {
        state.liquidityLocationAsOf = null;
        updateLldAsOfHint(null);
      }
      state.history.pinned = true;
      loadRange = gotoCandleLoadRange(goto_ts_utc, win);
      setStatus(
        "REPLAY: " + fmtUtcSeconds(goto_ts_utc) +
        (lldOn ? " · LLD as-of laden …" : " · Chart laden …")
      );
    } else {
      if (isHistoricalReplay()) {
        exitHistoricalReplay();
      }
      unlockReplayViewOnAllPanes();
      state.gotoTsUtc = Math.floor(Number(goto_ts_utc));
      state.gotoNavTargetTs = Math.floor(Number(goto_ts_utc));
      state.gotoNavViewCenterTs = Math.floor(Number(goto_ts_utc));
      state.liquidityLocationAsOf = null;
      updateLldAsOfHint(null);
      updateReplayExitUi();
      loadRange = gotoNavCandleLoadRange(goto_ts_utc, win);
      setStatus("GO TO (Navigation): " + fmtUtcSeconds(goto_ts_utc) + " · Chart laden …");
    }
    try {
      await reloadVisibleHistory({
        from: loadRange.from,
        to: loadRange.to,
        jumpToUnix: goto_ts_utc,
        jumpPadSec: win.viewPad,
        sourceAction: replayMode ? "go-to-replay" : "go-to-nav",
        replayGen: replayMode ? reqReplayGen : null,
        pinHistory: !!replayMode,
      });
    } catch (err) {
      await restoreLiveCharts(
        "Go To fehlgeschlagen: " + (err && err.message ? err.message : err)
      );
      return;
    }
    if (replayMode) {
      if (!isHistoricalReplay() || reqReplayGen !== state.replayGen) return;
    }
    if (!visiblePanesContainTime(goto_ts_utc)) {
      const bounds = mergedPaneBounds();
      const detail = bounds
        ? (" · Kerzen UTC " + fmtUtc(bounds.from) + " → " + fmtUtc(bounds.to))
        : "";
      await restoreLiveCharts(
        "Go To: " + fmtUtcSeconds(goto_ts_utc) + " außerhalb geladener Kerzen" + detail
      );
      return;
    }
    if (replayMode) {
      lockReplayViewOnAllPanes(state.replayWindow);
    } else {
      unlockReplayViewOnAllPanes();
    }
    let jumped = await jumpChartsToUnix(goto_ts_utc, win.viewPad);
    if (!jumped) {
      await new Promise(function (r) { setTimeout(r, 50); });
      jumped = await jumpChartsToUnix(goto_ts_utc, win.viewPad);
    }
    if (!jumped) {
      await restoreLiveCharts(
        "Go To: Zoom auf " + fmtUtcSeconds(goto_ts_utc) + " fehlgeschlagen"
      );
      return;
    }
    await new Promise(function (r) {
      if (typeof requestAnimationFrame === "function") requestAnimationFrame(function () { r(); });
      else setTimeout(r, 16);
    });
    await jumpChartsToUnix(goto_ts_utc, win.viewPad);
    const focusPane = visibleIds()[0];
    if (focusPane) handleClick(focusPane, goto_ts_utc);
    updateGotoSyncHint(replayMode ? state.replayWindow : win);
    updateHistoryHint({ from: loadRange.from, to: loadRange.to });
    updateReplayExitUi();
    if (!replayMode) {
      startPoll();
    }
    if (scannerPoolsCommonEnabled()) {
      try {
        await refreshScannerCommonPools(null, { force: true });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] scanner-common go-to", err); } catch (e) { /* ignore */ }
        }
      }
    }
    if (causalLldLandscapeEnabled()) {
      try {
        await refreshCausalLldLandscape(null, { force: true });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] causal-lld go-to", err); } catch (e) { /* ignore */ }
        }
      }
    }
    if (liveMicroLldV2Enabled()) {
      try {
        await refreshLiveMicroLldV2(null, { force: true });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] live-micro-lld-v2 go-to", err); } catch (e) { /* ignore */ }
        }
      }
    }
    if (liveMicroLldV2ChTestEnabled()) {
      try {
        await refreshLiveMicroLldV2ChTest(null, { force: true });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] live-micro-lld-v2-ch-test go-to", err); } catch (e) { /* ignore */ }
        }
      }
    }
    if (historicalLmv2PoolsEnabled()) {
      try {
        await refreshHistoricalLmv2(null, { force: true });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] historical-lmv2 go-to", err); } catch (e) { /* ignore */ }
        }
      }
    }
    if (exactOriginDensityEnabled() && window.PD1ExactOriginResearch) {
      visibleIds().forEach(function (pid) {
        const p = state.panes[pid];
        if (p) p._suppressExactOriginViewport = true;
      });
      try {
        await PD1ExactOriginResearch.refreshAll({
          force: true,
          fromUnix: goto_ts_utc - win.viewPad,
          toUnix: goto_ts_utc + win.viewPad,
        });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] exact-origin go-to", err); } catch (e) { /* ignore */ }
        }
      } finally {
        visibleIds().forEach(function (pid) {
          const p = state.panes[pid];
          if (p) p._suppressExactOriginViewport = false;
        });
      }
    }
    if (isBtD26DynamicSelectorStrategy(btStrategy())) {
      const cat = (state.workspace && state.workspace.bt_d26_dynamic_selector) || {};
      if (cat.visible) {
        const lo = goto_ts_utc - win.viewPad;
        const hi = goto_ts_utc + win.viewPad;
        await Promise.all(
          visibleIds().map(function (pid) {
            const pane = state.panes[pid];
            if (!pane || pane.tf !== "5m") return Promise.resolve();
            return syncBtD26ViewportRange(pane, lo, hi);
          })
        );
      } else {
        visibleIds().forEach(function (pid) {
          const pane = state.panes[pid];
          if (pane) scheduleBtD26DynamicSelector(pane);
        });
      }
    }
    if (isBtD46ChronologicalBacktesterStrategy(btStrategy())) {
      const cat = (state.workspace && state.workspace.bt_d46_chronological) || {};
      if (cat.visible) {
        const lo = goto_ts_utc - win.viewPad;
        const hi = goto_ts_utc + win.viewPad;
        await Promise.all(
          visibleIds().map(function (pid) {
            const pane = state.panes[pid];
            if (!pane || pane.tf !== "5m") return Promise.resolve();
            return syncBtD46ViewportRange(pane, lo, hi);
          })
        );
      } else {
        visibleIds().forEach(function (pid) {
          const pane = state.panes[pid];
          if (pane) scheduleBtD46Chronological(pane);
        });
      }
    }
    if (replayMode) {
      setStatus(
        "REPLAY: " + fmtUtcSeconds(goto_ts_utc) +
        (lldOn ? " · LLD as-of " + asOfIso : "") +
        " · Fokus ±4h · History geladen · [Zurück zu Live]"
      );
    } else {
      setStatus(
        "GO TO (Navigation): " + fmtUtcSeconds(goto_ts_utc) +
        " · Kontext geladen · Pan rechts lädt weiter bis Datenende · Replay/As-of optional"
      );
    }
  }

  async function syncChartAfterBacktest(startIso, endIso, focusIso) {
    if (!$("researchSyncChartAfterBt") || !$("researchSyncChartAfterBt").checked) return;
    await zoomChartToIsoRange(startIso, endIso, focusIso);
  }

  async function zoomChartToIsoRange(startIso, endIso, focusIso) {
    const start = startIso ? Math.floor(Date.parse(startIso) / 1000) : null;
    const end = endIso ? Math.floor(Date.parse(endIso) / 1000) : null;
    if (start == null || end == null || !Number.isFinite(start) || !Number.isFinite(end)) return false;
    const lo = Math.min(start, end);
    const hi = Math.max(start, end);
    const pad = Math.max(3600, Math.floor((hi - lo) * 0.15) || 3600);
    const focus = focusIso ? Math.floor(Date.parse(focusIso) / 1000) : Math.floor((lo + hi) / 2);
    // Camera pad around focus only — never use the full signal span as the
    // candle-load window (that was wiping 90d History down to ~signal days).
    const jumpPad = Math.max(4 * 3600, Math.min(pad, 12 * 3600));
    setStatus("Chart sync Signal-Fenster …");
    readHistoryFromUi();
    const needReload = !visiblePanesContainTime(focus);
    if (needReload) {
      // Reload ONLY the configured History preset / weeks tip — never the
      // narrow backtest signal [from,to].
      await reloadVisibleHistory({
        jumpToUnix: focus,
        jumpPadSec: jumpPad,
        sourceAction: "bt-camera-zoom",
      });
    } else {
      await jumpChartsToUnix(focus, jumpPad);
    }
    let ok = !!(await jumpChartsToUnix(focus, jumpPad));
    if (!ok) {
      await Promise.all(visibleIds().map(async function (pid) {
        const pane = state.panes[pid];
        if (!pane) return;
        const chart = api(pane) || await whenReady(pane, 4000);
        if (!chart || !chart.focusOnTime) return;
        try {
          if (chart.setFollowLive) chart.setFollowLive(false);
        } catch (e) { /* optional */ }
        try {
          if (chart.focusOnTime(focus, jumpPad)) ok = true;
        } catch (e) { /* ignore */ }
      }));
    }
    await refreshOverlaysVisible();
    return ok;
  }

  function bindHistoryUi() {
    if ($("researchHistoryPreset")) {
      $("researchHistoryPreset").addEventListener("change", function () {
        syncHistoryCustomUi();
        readHistoryFromUi();
        updateHistoryHint();
        // Selecting 7d/30d/90d without Laden left the tip window on screen —
        // auto-apply so Geladen matches the dropdown.
        if ($("researchHistoryApply")) $("researchHistoryApply").click();
      });
    }
    if ($("researchHistoryApply")) {
      $("researchHistoryApply").addEventListener("click", async function () {
        readHistoryFromUi();
        const preset = state.history.preset || "30d";
        // History reload always leaves GO-TO replay so live poll can resume.
        if (isHistoricalReplay()) {
          exitHistoricalReplay();
          updateLldAsOfHint(null);
          updateGotoSyncHint(null);
        }
        state.history.pinned = preset !== "rolling";
        setStatus("History laden …");
        try {
          await reloadVisibleHistory({ sourceAction: "history-apply" });
          startPoll();
          updateReplayExitUi();
          setStatus("History geladen · " + (($("researchHistoryHint") || {}).textContent || ""));
        } catch (err) {
          setStatus("History laden fehlgeschlagen: " + (err.message || err), "error");
        }
      });
    }
    if ($("researchGoToBtn")) {
      $("researchGoToBtn").addEventListener("click", function () {
        goToDateTime().catch(function (err) {
          setStatus("Go To fehlgeschlagen: " + (err.message || err), "error");
        });
      });
    }
    if ($("researchGoTo")) {
      var goToInput = $("researchGoTo");
      // Keep a fixed UTC template in the field so users only edit numbers.
      if (!(goToInput.value || "").trim()) {
        goToInput.value = "2026-08-26 11:34:51 UTC";
      }
      goToInput.addEventListener("focus", function () {
        // Select all once on focus so overtyping is easy; keep caret free after that.
        try {
          goToInput.select();
        } catch (e) { /* ignore */ }
      });
      goToInput.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter") {
          ev.preventDefault();
          goToDateTime().catch(function (err) {
            setStatus("Go To fehlgeschlagen: " + (err.message || err), "error");
          });
        }
      });
    }
    if ($("researchLldAsOfClear")) {
      $("researchLldAsOfClear").addEventListener("click", function () {
        clearLiquidityLocationAsOf().catch(function (err) {
          setStatus("Live pools fehlgeschlagen: " + (err.message || err), "error");
        });
      });
    }
    if ($("researchSyncChartAfterBt")) {
      $("researchSyncChartAfterBt").addEventListener("change", function () {
        try {
          localStorage.setItem(SYNC_CHART_KEY, $("researchSyncChartAfterBt").checked ? "1" : "0");
        } catch (e) { /* ignore */ }
      });
    }
  }

  function setStatus(text, kind) {
    const el = $("researchStatus");
    if (!el) return;
    el.className = "research-status" + (kind ? " " + kind : "");
    el.textContent = text || "";
  }

  function chipClass(label) {
    const v = String(label || "").toUpperCase();
    if (v === "LIVE" || v === "RUNNING") return "research-chip research-chip-live";
    if (["RECOVERING", "STARTING", "CONNECTING", "SUBSCRIBING", "RECONNECTING", "STALE", "UNAVAILABLE"].includes(v)) {
      return "research-chip research-chip-warn";
    }
    if (["ERROR", "DEGRADED", "LIVE NOT AVAILABLE", "LIVE_NOT_AVAILABLE"].includes(v)) {
      return "research-chip research-chip-err";
    }
    if (["STOPPED", "STOPPING", "HISTORICAL", "HISTORICAL ONLY"].includes(v)) {
      return "research-chip research-chip-hist";
    }
    return "research-chip";
  }

  function setChip(id, label) {
    const el = $(id);
    if (!el) return;
    const text = label == null || label === "" ? "–" : String(label);
    el.className = chipClass(text);
    el.textContent = text;
  }

  function visibleIds() {
    if (state.paneFs && PANE_IDS.indexOf(state.paneFs) >= 0) return [state.paneFs];
    return PANE_IDS.slice(0, PANE_COUNT[state.layout] || 1);
  }

  function api(pane) {
    const win = pane && pane.iframe && pane.iframe.contentWindow;
    return win && win.chartApi ? win.chartApi : null;
  }

  function syncHostShift(on) {
    state.hostShift = !!on;
    PANE_IDS.forEach(function (pid) {
      const pane = state.panes[pid];
      const win = pane && pane.iframe && pane.iframe.contentWindow;
      if (!win) return;
      win.__hostShift = state.hostShift;
      const chart = api(pane);
      if (chart && chart.setHostShift) chart.setHostShift(state.hostShift);
    });
  }

  function httpError(res, body, url) {
    const detail = body && (body.message || body.error || body.detail);
    const text = typeof detail === "string" && detail ? detail : (res.statusText || "request failed");
    const err = new Error(res.status + " " + text + " (" + url + ")");
    err.body = body && typeof body === "object" ? body : {};
    err.status = res.status;
    return err;
  }

  async function getJson(url, meta) {
    url = dashUrl(url);
    const silent = !!(meta && meta.silent);
    const info = silent ? null : logReq(Object.assign({
      method: "GET",
      url: url,
      symbol: state.symbol,
      timeframe: meta && meta.timeframe,
      sourceAction: (meta && meta.sourceAction) || "get",
      pane: meta && meta.pane,
      generation: state.loadGen,
    }, meta || {}));
    if (!(meta && meta.skipCoalesce) && inflightGets[url]) {
      if (info) info.coalesced = true;
      return inflightGets[url];
    }
    const pending = (async function () {
      const httpId = mcLoadDiagNoteHttp("GET", url, meta);
      const tFetch0 = typeof performance !== "undefined" ? performance.now() : Date.now();
      mcLoadDiagEmitHttp("start", "GET", url, httpId, {
        via: "getJson",
        sourceAction: meta && meta.sourceAction,
      });
      const res = await fetch(url, {
        credentials: "same-origin",
        signal: meta && meta.signal,
      });
      const textT0 = typeof performance !== "undefined" ? performance.now() : Date.now();
      const body = await res.json().catch(function () { return {}; });
      const textT1 = typeof performance !== "undefined" ? performance.now() : Date.now();
      mcLoadDiagEmitHttp("done", "GET", url, httpId, {
        via: "getJson",
        httpStatus: res.status,
        sourceAction: meta && meta.sourceAction,
      });
      if (httpId) {
        mcLoadDiagPatchHttp(httpId, {
          http_status: res.status,
          duration_ms: Math.round(textT1 - tFetch0),
          fetch_ms: Math.round(textT0 - tFetch0),
          parse_ms: Math.round(textT1 - textT0),
          coalesced: !!(info && info.coalesced),
          candle_count: body && Array.isArray(body.candles) ? body.candles.length : null,
          endpoint: mcLoadDiagEndpointKey(url),
        });
      }
      if (!res.ok) {
        const e = httpError(res, body, url);
        e.status = res.status;
        if (body && body.error) e.apiError = body.error;
        const ra = res.headers && res.headers.get ? res.headers.get("Retry-After") : null;
        const raSec = ra != null ? parseInt(ra, 10) : NaN;
        if (Number.isFinite(raSec) && raSec >= 0) e.retryAfterSec = raSec;
        throw e;
      }
      return body;
    })();
    // Abortable GETs must not share inflight promises (abort of A would fail B).
    if (meta && meta.signal) {
      return pending;
    }
    if (!(meta && meta.skipCoalesce)) {
      inflightGets[url] = pending;
    }
    try {
      return await pending;
    } finally {
      if (inflightGets[url] === pending) delete inflightGets[url];
    }
  }

  function paneSendJsonDiagEnabled() {
    try {
      if (window.__researchPaneSendJsonDiag) return true;
      return localStorage.getItem("research.paneSendJsonDiag") === "1";
    } catch (e) {
      return false;
    }
  }

  function isPanePostSendJson(url, method) {
    return method === "POST" && String(url || "").indexOf("/api/research/pane") >= 0;
  }

  function paneSendJsonDiagContext(meta, payload) {
    const paneId = meta && meta.pane;
    const pane = paneId && state.panes ? state.panes[paneId] : null;
    const owner = pane && pane._paneLoadOwner;
    const signal = meta && meta.signal;
    return {
      paneId: paneId || null,
      loadGen: owner && owner.loadGen != null ? owner.loadGen : state.loadGen,
      paneGen: owner && owner.paneGen != null ? owner.paneGen : (pane && pane.paneGen),
      ownerSeq: owner && owner.seq != null ? owner.seq : null,
      sourceAction: meta && meta.sourceAction,
      timeframe: meta && meta.timeframe,
      symbol: (payload && payload.symbol) || state.symbol,
      signal: signal,
      _t0: Date.now(),
    };
  }

  function paneSendJsonDiagEmit(reqId, phase, ctx, extra) {
    if (!paneSendJsonDiagEnabled()) return;
    const t0 = ctx && ctx._t0;
    const aborted = !!(ctx && ctx.signal && ctx.signal.aborted);
    const row = Object.assign({
      phase: phase,
      reqId: reqId,
      t: Date.now(),
      elapsedMs: t0 != null ? Date.now() - t0 : 0,
      paneId: ctx && ctx.paneId,
      loadGen: ctx && ctx.loadGen,
      paneGen: ctx && ctx.paneGen,
      ownerSeq: ctx && ctx.ownerSeq,
      aborted: aborted,
    }, extra || {});
    state.paneSendJsonDiagLog.push(row);
    if (state.paneSendJsonDiagLog.length > 240) state.paneSendJsonDiagLog.shift();
    try { console.debug("[pane-sendjson-diag]", row); } catch (e) { /* ignore */ }
  }

  function nextPaneSendJsonReqId() {
    state.paneSendJsonDiagSeq = (state.paneSendJsonDiagSeq || 0) + 1;
    return "psd-" + state.paneSendJsonDiagSeq;
  }

  async function parsePanePostResponseForDiag(res, reqId, ctx) {
    paneSendJsonDiagEmit(reqId, "RESPONSE_BODY_READ_START", ctx, { httpStatus: res.status });
    let text = "";
    try {
      text = await res.text();
    } catch (readErr) {
      const aborted = readErr && readErr.name === "AbortError";
      paneSendJsonDiagEmit(reqId, aborted ? "SENDJSON_ABORT" : "SENDJSON_ERROR", ctx, {
        httpStatus: res.status,
        errorName: readErr && readErr.name,
        message: readErr && readErr.message ? String(readErr.message).slice(0, 200) : "",
      });
      throw readErr;
    }
    paneSendJsonDiagEmit(reqId, "RESPONSE_BODY_READ_DONE", ctx, {
      httpStatus: res.status,
      bodyBytes: text.length,
    });
    let body;
    let jsonParseError = false;
    try {
      body = text ? JSON.parse(text) : {};
    } catch (parseErr) {
      jsonParseError = true;
      body = {};
    }
    paneSendJsonDiagEmit(reqId, "JSON_PARSE_DONE", ctx, {
      httpStatus: res.status,
      jsonParseError: jsonParseError,
      candleCount: body && Array.isArray(body.candles) ? body.candles.length : null,
    });
    return body;
  }

  async function sendJson(url, method, payload, meta) {
    url = dashUrl(url);
    const key = method + " " + url + "\n" + JSON.stringify(payload || {});
    const info = logReq(Object.assign({
      method: method,
      url: url,
      symbol: (payload && payload.symbol) || state.symbol,
      timeframe: payload && payload.timeframe,
      sourceAction: (meta && meta.sourceAction) || method.toLowerCase(),
      pane: meta && meta.pane,
      generation: state.loadGen,
    }, meta || {}));
    const paneDiag = isPanePostSendJson(url, method) && paneSendJsonDiagEnabled();
    if (inflightPosts[key]) {
      info.coalesced = true;
      if (paneDiag) {
        const reqId = nextPaneSendJsonReqId();
        const ctx = paneSendJsonDiagContext(meta, payload);
        paneSendJsonDiagEmit(reqId, "SEND_COALESCED", ctx, { coalesced: true });
      }
      return inflightPosts[key];
    }
    const pending = (async function () {
      const diagOn = paneDiag;
      const reqId = diagOn ? nextPaneSendJsonReqId() : null;
      const ctx = diagOn ? paneSendJsonDiagContext(meta, payload) : null;
      if (diagOn) paneSendJsonDiagEmit(reqId, "SEND_START", ctx, {});
      const httpId = mcLoadDiagNoteHttp(method, url, Object.assign({}, meta, {
        symbol: (payload && payload.symbol) || state.symbol,
        timeframe: payload && payload.timeframe,
      }));
      const tFetch0 = typeof performance !== "undefined" ? performance.now() : Date.now();
      mcLoadDiagEmitHttp("start", method, url, httpId, {
        via: "sendJson",
        sourceAction: meta && meta.sourceAction,
      });
      let res;
      const headers = { "Content-Type": "application/json" };
      if (mcLoadDiagOn()) headers["X-MC-Load-Diag"] = "1";
      try {
        res = await fetch(url, {
          method: method,
          credentials: "same-origin",
          headers: headers,
          body: JSON.stringify(payload || {}),
          signal: meta && meta.signal,
        });
      } catch (fetchErr) {
        if (diagOn) {
          const aborted = fetchErr && fetchErr.name === "AbortError";
          paneSendJsonDiagEmit(reqId, aborted ? "SENDJSON_ABORT" : "SENDJSON_ERROR", ctx, {
            errorName: fetchErr && fetchErr.name,
            message: fetchErr && fetchErr.message ? String(fetchErr.message).slice(0, 200) : "",
          });
        }
        throw fetchErr;
      }
      if (diagOn) {
        paneSendJsonDiagEmit(reqId, "FETCH_RESOLVED", ctx, { httpStatus: res.status });
      }
      let body;
      if (diagOn) {
        body = await parsePanePostResponseForDiag(res, reqId, ctx);
      } else {
        body = await res.json().catch(function () { return {}; });
      }
      if (!res.ok) {
        if (diagOn) {
          paneSendJsonDiagEmit(reqId, "SENDJSON_ERROR", ctx, {
            httpStatus: res.status,
            httpError: true,
          });
        }
        throw httpError(res, body, url);
      }
      if (diagOn) {
        paneSendJsonDiagEmit(reqId, "SENDJSON_RETURN", ctx, {
          httpStatus: res.status,
          candleCount: body && Array.isArray(body.candles) ? body.candles.length : null,
        });
      }
      const tEnd = typeof performance !== "undefined" ? performance.now() : Date.now();
      mcLoadDiagEmitHttp("done", method, url, httpId, {
        via: "sendJson",
        httpStatus: res.status,
        sourceAction: meta && meta.sourceAction,
      });
      if (httpId) {
        const httpPatch = {
          http_status: res.status,
          duration_ms: Math.round(tEnd - tFetch0),
          candle_count: body && Array.isArray(body.candles) ? body.candles.length : null,
          cache: body && body.cache,
          backend_timings_ms: body && body._diag ? body._diag : null,
          endpoint: mcLoadDiagEndpointKey(url),
          source_action: meta && meta.sourceAction,
          load_phase: meta && meta.mcLoadPhase,
          request_limit: meta && meta.mcLoadReqLimit != null ? meta.mcLoadReqLimit : null,
          history_weeks: meta && meta.mcLoadHistoryWeeks != null ? meta.mcLoadHistoryWeeks : null,
          request_completion_status: res.ok ? "completed" : "http_error",
        };
        mcLoadDiagPatchHttp(httpId, httpPatch);
        if (mcLoadDiagOn() && window.__MC_LOAD_DIAG__.getLatest && isPanePostSendJson(url, method)) {
          const latest = window.__MC_LOAD_DIAG__.getLatest();
          if (latest && meta && meta.mcLoadPhase === "A") {
            latest.phase_a_http_id = httpId;
            latest.phase_a_candle_count = body && Array.isArray(body.candles) ? body.candles.length : null;
            if (latest.phase_a_decision) {
              mcLoadDiagPatchHttp(httpId, { phase_a_decision: Object.assign({}, latest.phase_a_decision) });
            }
          } else if (latest && meta && meta.mcLoadPhase === "B") {
            latest.phase_b_http_id = httpId;
            latest.phase_b_candle_count = body && Array.isArray(body.candles) ? body.candles.length : null;
            if (latest.phase_b_decision) {
              mcLoadDiagPatchHttp(httpId, { phase_b_decision: Object.assign({}, latest.phase_b_decision) });
            }
          }
        }
      }
      if (mcLoadDiagOn() && window.__MC_LOAD_DIAG__.getLatest && body && body._diag) {
        const latest = window.__MC_LOAD_DIAG__.getLatest();
        if (latest) latest.backend_timings_ms = body._diag;
      }
      return body;
    })();
    inflightPosts[key] = pending;
    try {
      return await pending;
    } finally {
      if (inflightPosts[key] === pending) delete inflightPosts[key];
    }
  }

  function makeReadyGate() {
    let resolveReady;
    const promise = new Promise(function (resolve) { resolveReady = resolve; });
    return { promise: promise, resolve: resolveReady };
  }

  async function whenReady(pane, timeoutMs) {
    const existing = api(pane);
    if (existing) {
      pane.ready = true;
      pane.phase = "CHART_API_READY";
      return existing;
    }
    if (!pane || !pane.readyPromise) return null;
    await Promise.race([
      pane.readyPromise,
      new Promise(function (resolve) { setTimeout(resolve, timeoutMs || 8000); }),
    ]);
    return api(pane);
  }

  function applyHlmEntryCoordinationToWindow(coord) {
    if (!coord || typeof coord !== "object") return;
    window.__HLM_PENDING_ENTRY_SESSION = coord.pending_entry_session_active === true;
    window.__HLM_REAL_SESSION_ACTIVE = coord.real_session_active === true;
    window.__HLM_ENTRY_COORDINATION_ACTIVE = coord.entry_coordination_active === true;
    window.__HLM_ENTRY_AMEND_INFLIGHT = coord.entry_amend_inflight === true;
    window.__HLM_ENTRY_SUBMIT_INFLIGHT = coord.entry_submit_inflight === true;
    window.__HLM_ENTRY_CANCEL_INFLIGHT = coord.entry_cancel_inflight === true;
    if (coord.entry_order_link_generation != null) {
      window.__HLM_ENTRY_LINK_GENERATION = coord.entry_order_link_generation;
    }
    if (coord.entry_coordination_revision != null) {
      window.__HLM_ENTRY_COORDINATION_REVISION = coord.entry_coordination_revision;
    }
  }

  function buildHlmEntryCoordinationFromWindow() {
    return {
      entry_order_link_generation: window.__HLM_ENTRY_LINK_GENERATION,
      entry_coordination_revision: window.__HLM_ENTRY_COORDINATION_REVISION,
      pending_entry_session_active: window.__HLM_PENDING_ENTRY_SESSION === true,
      real_session_active: window.__HLM_REAL_SESSION_ACTIVE === true,
      entry_coordination_active: window.__HLM_ENTRY_COORDINATION_ACTIVE === true,
      entry_amend_inflight: window.__HLM_ENTRY_AMEND_INFLIGHT === true,
      entry_submit_inflight: window.__HLM_ENTRY_SUBMIT_INFLIGHT === true,
      entry_cancel_inflight: window.__HLM_ENTRY_CANCEL_INFLIGHT === true,
    };
  }

  function syncHlmEntryCoordinationToPanes(coord) {
    const c = coord || buildHlmEntryCoordinationFromWindow();
    visibleIds().forEach(function (pid) {
      const pane = state.panes[pid];
      const win = pane && pane.iframe && pane.iframe.contentWindow;
      if (!win) return;
      win.__HLM_PENDING_ENTRY_SESSION = c.pending_entry_session_active === true;
      win.__HLM_REAL_SESSION_ACTIVE = c.real_session_active === true;
      win.__HLM_ENTRY_COORDINATION_ACTIVE = c.entry_coordination_active === true;
      win.__HLM_ENTRY_AMEND_INFLIGHT = c.entry_amend_inflight === true;
      win.__HLM_ENTRY_SUBMIT_INFLIGHT = c.entry_submit_inflight === true;
      win.__HLM_ENTRY_CANCEL_INFLIGHT = c.entry_cancel_inflight === true;
      if (c.entry_order_link_generation != null) {
        win.__HLM_ENTRY_LINK_GENERATION = c.entry_order_link_generation;
      }
      if (c.entry_coordination_revision != null) {
        win.__HLM_ENTRY_COORDINATION_REVISION = c.entry_coordination_revision;
      }
    });
  }

  function researchApplyHlmEntryCoordination(coord) {
    applyHlmEntryCoordinationToWindow(coord);
    syncHlmEntryCoordinationToPanes(coord);
    syncHlmHedgeBindingToPanes();
  }

  window.__researchApplyHlmEntryCoordination = researchApplyHlmEntryCoordination;

  function attachBridge(pane) {
    const win = pane.iframe && pane.iframe.contentWindow;
    if (!win) return;
    const bridgeGeneration = (pane._hlmBridgeGeneration = (pane._hlmBridgeGeneration | 0) + 1);
    function dispatchHlmPaneDrawingEvent(blob) {
      const run = handleDrawingEvent(pane.id, blob);
      if (run && typeof run.catch === "function") {
        run.catch(function (err) {
          try {
            console.error("[research] handleDrawingEvent failed", pane.id, err);
          } catch (logErr) {
            /* ignore */
          }
        });
      }
    }
    win.__HLM_PANE_BRIDGE_GENERATION = bridgeGeneration;
    win.__HLM_PANE_BRIDGE_PANE_ID = pane.id;
    win.__HLM_PANE_DRAWING_DISPATCH = dispatchHlmPaneDrawingEvent;
    win.__HLM_SIM_ENABLED =
      typeof window.__RESEARCH_HLM_SIM_ENABLED === "boolean"
        ? window.__RESEARCH_HLM_SIM_ENABLED
        : true;
    win.__researchRoundPriceToTick = roundPriceToTick;
    win.__researchFormatTradePrice = formatTradePrice;
    win.__researchHlmFocusSymbol = function () {
      return paneSymbol(pane);
    };
    researchApplyHlmEntryCoordination(buildHlmEntryCoordinationFromWindow());
    syncHlmHedgeBindingToPanes();
    win.bridge = {
      on_chart_ready: function () {
        pane.ready = true;
        pane.phase = "CHART_API_READY";
        if (pane._resolveReady) pane._resolveReady();
        const chart = api(pane);
        if (!chart) return;
        if (pane.pendingData) {
          chart.setData(pane.pendingData);
          pane.phase = "DATA_READY";
        }
        if (pane.pendingEma) chart.setEmaOverlays(pane.pendingEma);
        if (pane.pendingLower) chart.setLowerPane(pane.pendingLower);
        if (pane.pendingOi && chart.setOiPane) chart.setOiPane(pane.pendingOi);
        if (pane.pendingLldEma) chart.setLldEma(pane.pendingLldEma);
        if (pane.pendingOverlays) syncOverlays(pane, pane.pendingOverlays);
        repaintExactOriginDensityFromCache(pane);
        chart.setInteractionMode(toolMode());
        pane.phase = "INTERACTION_READY";
        chart.resize();
        if (chart.setHostShift) chart.setHostShift(!!state.hostShift);
        syncMultiPaneObLayout(pane);
        if (
          pane.id === "pane-0" &&
          state.opi &&
          state.opi.enabled &&
          !isMultiManualMode()
        ) {
          scheduleOpi(pane);
        }
        if (
          pane.id === "pane-0" &&
          state.marketActivity &&
          state.marketActivity.enabled &&
          !isMultiManualMode()
        ) {
          scheduleMarketActivity(pane);
        }
      },
      on_crosshair_move: function (unix) { handleHover(pane.id, unix); },
      on_chart_click: function (unix) { handleClick(pane.id, unix); },
      on_crosshair_leave: function () { handleHoverLeft(pane.id); },
      on_viewport_mutation: function (row) {
        if (!mcLoadDiagOn() || !window.__MC_LOAD_DIAG__ || !window.__MC_LOAD_DIAG__.emit) return;
        mcLoadDiagEmit("viewport_mutation", Object.assign({
          pane: pane.id,
          timing_key: "viewport_mutation",
        }, row || {}));
      },
      on_visible_range: function (from, to) {
        if (pane._suppressOverlayViewportFeedback) return;
        handleVisibleRangeForGotoNav(pane.id, from, to);
        scheduleVolumeProfile(pane, from, to);
        scheduleOpi(pane, from, to);
        scheduleMarketActivity(pane);
        scheduleOrderbookProfile(pane, from, to);
        scheduleOrderbookLevels(pane, { reason: "viewport" });
        scheduleTradeBubbles(pane, from, to);
        scheduleBtD23SetupScanner(pane, from, to);
        scheduleBtD26DynamicSelector(pane, from, to);
        scheduleBtD46Chronological(pane, from, to);
        scheduleLiveMicroLldV2ViewportSync(pane);
        if (exactOriginEnabledForPane(pane) && window.PD1ExactOriginResearch) {
          PD1ExactOriginResearch.scheduleViewport(pane, from, to);
        }
      },
      on_drawing_event: function (blob) {
        if (typeof win.__HLM_PANE_DRAWING_DISPATCH === "function") {
          return win.__HLM_PANE_DRAWING_DISPATCH(blob);
        }
      },
      on_tool_idle: function () { deactivateToolsLocal(); },
      on_chart_key: function (key) { handleChartKey(key); },
      on_price_alert_create: function (priceStr) {
        const p = pane;
        if (!p) return;
        if (isMultiManualMode() && !p.symbol) {
          setStatus("Kein Symbol auf dieser Kachel.", "error");
          return;
        }
        const sym = paneSymbol(p);
        if (!sym) {
          setStatus("Symbol fehlt für Preisalarm.", "error");
          return;
        }
        if (window.MCPriceAlert && MCPriceAlert.createAlert) {
          MCPriceAlert.createAlert(sym, Number(priceStr));
        }
      },
      on_price_alert_delete: function (blob) {
        let data = {};
        try { data = typeof blob === "string" ? JSON.parse(blob) : blob || {}; } catch (e) { return; }
        const sym = paneSymbol(pane);
        if (window.MCPriceAlert && MCPriceAlert.deleteAlert) {
          MCPriceAlert.deleteAlert(data.alert_key, sym, data.target_price, data.trigger);
        }
      },
      on_hlm_hedge_assign: function (blob) {
        if (window.HlmHedgeManager && window.HlmHedgeManager.handleAssign) {
          window.HlmHedgeManager.handleAssign(blob);
        }
      },
      on_hlm_hedge_clear: function (blob) {
        if (window.HlmHedgeManager && window.HlmHedgeManager.handleClear) {
          window.HlmHedgeManager.handleClear(blob);
        }
      },
      on_hlm_real_entry_cancel: function (blob) {
        if (window.HlmHedgeManager && window.HlmHedgeManager.cancelRealEntry) {
          var data = typeof blob === "string" ? JSON.parse(blob) : blob || {};
          window.HlmHedgeManager.cancelRealEntry(data);
        }
      },
      on_hlm_prepared_entry_cancel: function (blob) {
        if (window.HlmHedgeManager && window.HlmHedgeManager.cancelPreparedEntry) {
          var data2 = typeof blob === "string" ? JSON.parse(blob) : blob || {};
          window.HlmHedgeManager.cancelPreparedEntry(data2);
        }
      },
      on_hlm_sim_fill: function (blob) {
        let data = {};
        try {
          data = typeof blob === "string" ? JSON.parse(blob) : blob || {};
        } catch (e) {
          return;
        }
        if (window.__HLM_OPERATOR_UI_MODE === "sim") {
          /* allowed */
        } else {
          setStatus("SIM-Fill nur im SIMULATOR-Tab verfügbar.", "error");
          return;
        }
        const meta = data.metadata || data.meta || {};
        const pending =
          meta.hlm_pending_entry ||
          data.hlm_pending_entry ||
          data.hlm_exit_kind === "long_limit_prepared";
        if (!window.HlmSimLab || !window.HlmSimLab.simulateLineFill) return;
        if (pending) {
          window.HlmSimLab.simulateLineFill(null, {
            hlm_pending_entry: true,
            fill_price: data.fill_price,
            overlay_id: data.overlay_id,
            hlm_exit_kind: data.hlm_exit_kind,
          });
          return;
        }
        const id = data.drawing_id || data.drawingId || null;
        window.HlmSimLab.simulateLineFill(id, {
          fill_price: data.fill_price,
          fill_qty: data.fill_qty,
          partial: data.partial_fill,
          overlay_id: data.overlay_id,
          hedge_action: data.hedge_action,
          hlm_exit_kind: data.hlm_exit_kind,
        });
      },
      on_drawing_delete: function (blob) {
        if (window.__researchDeleteDrawingAt) {
          window.__researchDeleteDrawingAt(blob, pane.id);
        }
      },
    };
    if (win.document && win.document.body) {
      win.document.body.classList.add("research-legend-compact");
    }
  }

  function toolMode() {
    const tool = (state.workspace && state.workspace.tool) || "select";
    return tool === "select" ? "select" : tool;
  }

  function syncInteractionModeVisibleReady() {
    const mode = toolMode();
    visibleIds().forEach(function (pid) {
      const pane = state.panes[pid];
      if (!pane) return;
      pane.pendingMode = mode;
      const chart = api(pane);
      if (chart) chart.setInteractionMode(mode);
    });
  }

  function activateDrawingToolLocal(tool) {
    if (!state.workspace) state.workspace = {};
    state.workspace.tool = tool;
    state.workspace.pending = false;
    state.workspace.preview_anchor = null;
    document.querySelectorAll(".trp-tool-btn[data-tool]").forEach(function (btn) {
      btn.classList.toggle("active", btn.dataset.tool === tool);
    });
    syncInteractionModeVisibleReady();
    refreshStatusLine();
  }

  async function awaitPendingToolSync() {
    if (!state._pendingToolSync) return;
    try {
      await state._pendingToolSync;
    } catch (e) {
      /* rollback handled in setTool */
    }
  }

  function rememberToolSyncResult(gen, tool, snap) {
    if (!gen) return;
    if (!state._toolSyncByGen) state._toolSyncByGen = {};
    const wanted = String(tool || "");
    const ok = !!(snap && snap.success !== false && String(snap.tool || "") === wanted);
    state._toolSyncByGen[gen] = { ok: ok, tool: wanted };
  }

  function toolSyncOkForGen(gen, tool) {
    if (!gen) return false;
    const rec = state._toolSyncByGen && state._toolSyncByGen[gen];
    return !!(rec && rec.ok && rec.tool === String(tool || ""));
  }

  function deactivateToolsLocal() {
    if (!state.workspace) state.workspace = {};
    state.workspace.tool = "select";
    state.workspace.pending = false;
    state.workspace.preview_anchor = null;
    document.querySelectorAll(".trp-tool-btn[data-tool]").forEach(function (btn) {
      btn.classList.toggle("active", btn.dataset.tool === "select");
    });
    PANE_IDS.forEach(function (pid) {
      const pane = state.panes[pid];
      if (!pane) return;
      pane.pendingMode = "select";
      const chart = api(pane);
      if (chart) {
        chart.setInteractionMode("select");
        if (chart.clearPreview) chart.clearPreview();
      }
    });
    refreshStatusLine();
  }

  function overlayFingerprintForSync(p) {
    if (!p) return "";
    // Avoid JSON.stringify of multi-MB EZM metadata on every sync.
    if (p.type === "zone") {
      return [
        p.type || "",
        p.start_timestamp != null ? p.start_timestamp : "",
        p.end_timestamp != null ? p.end_timestamp : "",
        p.top_price != null ? p.top_price : "",
        p.bottom_price != null ? p.bottom_price : "",
        p.opacity != null ? p.opacity : "",
        p.border_color || "",
        (p.style && p.style.color) || "",
        p.visible === false ? "0" : "1",
      ].join("|");
    }
    if (p.type === "line") {
      const meta = p.metadata || {};
      const ext = p.extend_right || meta.extend_right ? "1" : "0";
      return [
        p.type || "",
        p.kind || "",
        p.start_timestamp != null ? p.start_timestamp : "",
        p.start_price != null ? p.start_price : "",
        p.end_timestamp != null ? p.end_timestamp : "",
        p.end_price != null ? p.end_price : "",
        p.timestamp != null ? p.timestamp : "",
        p.price != null ? p.price : "",
        meta.selected ? "1" : "0",
        ext,
        p.style && p.style.width != null ? p.style.width : "",
        (p.style && p.style.color) || "",
        meta.hedge_action || "",
        meta.trigger_direction || "",
        p.hlm_tag_text || p.label_text || "",
        p.axis_price_label || "",
        p.visible === false ? "0" : "1",
      ].join("|");
    }
    return [
      p.type || "",
      p.shape || "",
      p.timestamp || "",
      p.price || "",
      p.text || "",
      (p.style && p.style.color) || "",
      p.visible === false ? "0" : "1",
    ].join("|");
  }

  function isPlainHlinePoint(data) {
    if (!data || data.type !== "point") return false;
    if (data.price == null || Number.isNaN(Number(data.price))) return false;
    const tool = state.workspace && state.workspace.tool;
    return tool === "hline";
  }

  function drawingStyleForOptimistic(snapStyle) {
    const ws = state.workspace || {};
    const st = snapStyle || ws.style || {};
    let color = st.color || "#d4dce8";
    if (typeof color === "string" && !color.startsWith("#") && $("trpDrawColor")) {
      color = $("trpDrawColor").value || color;
    }
    let width = st.width != null ? Number(st.width) : 1.5;
    if (st.width == null && $("trpDrawWidth")) {
      width = Number($("trpDrawWidth").value) || width;
    }
    return {
      color: color,
      line_style: "solid",
      width: width,
      opacity: 1,
    };
  }

  function buildOptimisticHlineOverlay(drawingId, symbol, price, style) {
    const px = Number(price);
    return {
      id: drawingId + ":line",
      type: "line",
      symbol: symbol,
      timeframe_scope: "all",
      visible: true,
      z_order: 40,
      metadata: {
        source: "drawing",
        drawing_id: drawingId,
        drawing_type: "hline",
        selected: true,
        locked: false,
        optimistic: true,
      },
      style: {
        color: style.color,
        line_style: style.line_style || "solid",
        width: style.width,
        opacity: style.opacity != null ? style.opacity : 1,
      },
      kind: "horizontal",
      price: px,
      timestamp: null,
      start_timestamp: null,
      start_price: null,
      end_timestamp: null,
      end_price: null,
      label_text: String(px),
      namespace: "USER_DRAWING",
    };
  }

  function panesForSymbol(symbol) {
    const sym = String(symbol || "").toUpperCase();
    return visibleIds()
      .map(function (pid) { return state.panes[pid]; })
      .filter(function (p) { return p && String(paneSymbol(p) || "").toUpperCase() === sym; });
  }

  function hlmRealSessionActive() {
    return window.__HLM_REAL_SESSION_ACTIVE === true;
  }

  function isManagedHlmUserDrawingOverlay(o) {
    if (!o) return false;
    const ns = String(o.namespace || "");
    if (ns !== "USER_DRAWING" && ns !== "POSITION") return false;
    const meta = o.metadata || {};
    return !!(meta.hedge_action || meta.hlm_system);
  }

  function overlayRemovedByBackendSymbolClear(o) {
    if (!o) return false;
    const ns = String(o.namespace || "");
    if (ns !== "USER_DRAWING" && ns !== "POSITION") return false;
    if (hlmRealSessionActive() && isManagedHlmUserDrawingOverlay(o)) return false;
    return true;
  }

  function stripDrawingsForSymbolClear(overlays) {
    return (overlays || []).filter(function (o) { return !overlayRemovedByBackendSymbolClear(o); });
  }

  function symbolClearGeneration(sym) {
    const s = String(sym || "").toUpperCase();
    if (!state._drawClearGen) state._drawClearGen = {};
    return state._drawClearGen[s] || 0;
  }

  function bumpSymbolClearGeneration(sym) {
    const s = String(sym || "").toUpperCase();
    if (!state._drawClearGen) state._drawClearGen = {};
    state._drawClearGen[s] = (state._drawClearGen[s] || 0) + 1;
    return state._drawClearGen[s];
  }

  function paneHasOverlayId(pane, drawingId) {
    const did = String(drawingId || "");
    return (pane.pendingOverlays || []).some(function (o) {
      if (!o) return false;
      const oid = String(o.id || "");
      return oid === did || oid === did + ":line";
    });
  }

  function purgeResearchChartDrawingsLocal(sym, drawingIds) {
    const symU = String(sym || "").toUpperCase();
    const ids = Array.isArray(drawingIds) ? drawingIds : [];
    const empty = {
      ok: true,
      api_available: false,
      removed_ids: [],
      failed_ids: [],
      pane_count: 0,
    };
    if (!symU || !ids.length) return empty;
    const wanted = ids
      .filter(function (id) {
        return id != null && String(id).trim() !== "";
      })
      .map(function (id) {
        return String(id);
      });
    if (!wanted.length) return empty;
    const panes = panesForSymbol(symU);
    const chartsWithApi = [];
    for (let i = 0; i < panes.length; i++) {
      const chart = api(panes[i]);
      if (chart && typeof chart.removeOverlay === "function") {
        chartsWithApi.push({ pane: panes[i], chart: chart });
      }
    }
    if (!chartsWithApi.length) {
      return {
        ok: false,
        api_available: false,
        removed_ids: [],
        failed_ids: wanted.slice(),
        pane_count: panes.length,
      };
    }
    const removed = [];
    const failed = [];
    wanted.forEach(function (did) {
      let stillPresent = false;
      chartsWithApi.forEach(function (row) {
        const had = paneHasOverlayId(row.pane, did);
        try {
          row.chart.removeOverlay(did);
        } catch (e1) {
          /* ignore */
        }
        try {
          row.chart.removeOverlay(did + ":line");
        } catch (e2) {
          /* ignore */
        }
        if (had && paneHasOverlayId(row.pane, did)) {
          stillPresent = true;
        }
      });
      if (stillPresent) failed.push(did);
      else removed.push(did);
    });
    bumpSymbolClearGeneration(symU);
    bustInflightOverlayGetsForSymbol(symU);
    return {
      ok: failed.length === 0,
      api_available: true,
      removed_ids: removed,
      failed_ids: failed,
      pane_count: panes.length,
      clear_generation: symbolClearGeneration(symU),
    };
  }

  function bustInflightOverlayGetsForSymbol(symbol) {
    const sym = String(symbol || "").toUpperCase();
    const enc = "symbol=" + encodeURIComponent(sym);
    Object.keys(inflightGets).forEach(function (url) {
      if (url.indexOf("/api/research/overlays") < 0) return;
      if (url.indexOf(enc) >= 0 || url.toUpperCase().indexOf(sym) >= 0) delete inflightGets[url];
    });
  }

  function applyOptimisticSymbolClear(clearSym) {
    const sym = String(clearSym || "").toUpperCase();
    const rollback = [];
    panesForSymbol(sym).forEach(function (pane) {
      const prev = (pane.pendingOverlays || []).slice();
      rollback.push({ paneId: pane.id, pendingOverlays: prev });
      syncOverlays(pane, stripDrawingsForSymbolClear(prev));
    });
    return { symbol: sym, panes: rollback };
  }

  function rollbackOptimisticSymbolClear(snapshot) {
    if (!snapshot || !snapshot.panes) return;
    snapshot.panes.forEach(function (rec) {
      const pane = state.panes[rec.paneId];
      if (!pane) return;
      syncOverlays(pane, rec.pendingOverlays);
    });
  }

  async function refreshOverlaysForSymbol(symbol, opts) {
    opts = opts || {};
    const sym = String(symbol || "").toUpperCase();
    const sourceAction =
      opts.sourceAction != null ? opts.sourceAction : "overlays-after-symbol-clear";
    const skipCoalesce = opts.skipCoalesce !== undefined ? opts.skipCoalesce : true;
    var symbolClearGen;
    if (opts.symbolClearGen !== undefined) {
      symbolClearGen = opts.symbolClearGen;
    } else if (skipCoalesce) {
      symbolClearGen = symbolClearGeneration(sym);
    } else {
      symbolClearGen = null;
    }
    const ids = panesForSymbol(sym).map(function (p) { return p.id; });
    if (!ids.length) return;
    await mapLimit(ids, PANE_HTTP_LIMIT, function (pid) {
      return loadOverlays(pid, {
        sourceAction: sourceAction,
        symbolClearGen: symbolClearGen,
        skipCoalesce: skipCoalesce,
      });
    });
  }

  function mergeUserDrawingOverlay(pane, overlay) {
    const list = (pane.pendingOverlays || []).slice();
    const idx = list.findIndex(function (o) { return o && o.id === overlay.id; });
    if (idx >= 0) list[idx] = overlay;
    else list.push(overlay);
    return list;
  }

  function isInFlightOptimisticHlineOverlay(o) {
    if (!o || o.namespace !== "USER_DRAWING") return false;
    const meta = o.metadata || {};
    if (meta.drawing_type !== "hline") return false;
    if (meta.optimistic) return true;
    const oid = String(o.id || "");
    const did = String(meta.drawing_id || "");
    if (oid.indexOf("d-opt-") === 0 && did && did.indexOf("d-opt-") !== 0) {
      return true;
    }
    return oid.indexOf("d-opt-") === 0 && did.indexOf("d-opt-") === 0;
  }

  function serverOverlayHasDrawingId(list, drawingId) {
    if (!drawingId) return false;
    return (list || []).some(function (o) {
      if (!o) return false;
      const did = o.metadata && o.metadata.drawing_id;
      return did === drawingId || o.id === drawingId + ":line";
    });
  }

  function mergeOverlaysKeepingInFlightHlines(serverMerged, previousPending) {
    const base = (serverMerged || []).slice();
    const prev = previousPending || [];
    prev.forEach(function (o) {
      if (!isInFlightOptimisticHlineOverlay(o)) return;
      const did = o.metadata && o.metadata.drawing_id;
      if (did && serverOverlayHasDrawingId(base, did)) return;
      if (o.id && base.some(function (b) { return b && b.id === o.id; })) return;
      base.push(o);
    });
    return base;
  }

  function hlmOverlayExitKind(o) {
    return o && o.metadata ? String(o.metadata.hlm_exit_kind || "") : "";
  }

  var HLM_OPERATOR_SIM_DISPLAY_EXIT_KINDS = {
    combined_be: true,
    projected_combined_be: true,
    actual_long_avg: true,
    actual_short_avg: true,
    short_sl: true,
    effective_long_be: true,
  };

  function getOperatorUiModeForChart() {
    return window.__HLM_OPERATOR_UI_MODE === "sim" ? "sim" : "real";
  }

  function classifyHlmOverlayLane(o) {
    const meta = (o && o.metadata) || {};
    const exitKind = hlmOverlayExitKind(o);
    const action = String(meta.hedge_action || "");
    if (!exitKind && !action) return null;
    const owner = String(meta.owner || "");
    if (owner === "HLM_SIM") return "sim";
    if (owner === "HLM_LIVE_PREVIEW" || owner === "HLM_LIVE_REAL" || owner === "HLM_REAL") return "live";
    if (String(meta.ownership || "") === "HLM_LIVE_PREVIEW") return "live";
    const lineSetup = String(meta.hedge_setup_id || "");
    if (lineSetup.endsWith("-live")) return "live";
    if (exitKind === "long_limit_prepared" || exitKind === "long_limit_real") return "live";
    if (exitKind.indexOf("_real") >= 0) return "live";
    if (exitKind && HLM_OPERATOR_SIM_DISPLAY_EXIT_KINDS[exitKind]) return "sim";
    if (lineSetup) return "sim";
    return "ambiguous";
  }

  function overlayVisibleForOperatorUiMode(o) {
    const lane = classifyHlmOverlayLane(o);
    if (!lane) return true;
    const mode = getOperatorUiModeForChart();
    if (lane === "ambiguous") return mode === "sim";
    if (lane === "live") return mode === "real";
    return lane === mode;
  }

  function filterOverlaysForOperatorUiMode(list) {
    return (list || []).filter(function (o) {
      if (!overlayVisibleForOperatorUiMode(o)) return false;
      if (window.__HLM_SUPPRESS_CANONICAL_INITIAL_LONG_TP === true) {
        const meta = (o && o.metadata) || {};
        const kind = String(meta.hlm_exit_kind || "");
        const binding = window.__HLM_INITIAL_LONG_TP_CHART || {};
        const initialTpLeg = binding.initial_tp_exit_leg_key || "long_tp";
        if (kind === initialTpLeg) return false;
      }
      return true;
    });
  }

  function hlmChartInteractionAllowedForOperatorMode(data) {
    const meta = (data && data.metadata) || {};
    const oid = String((data && data.overlay_id) || "");
    let exitKind = String(meta.hlm_exit_kind || "");
    if (!exitKind && oid.indexOf("hlm-exit:") === 0) {
      if (oid.indexOf("long_limit_real") >= 0) exitKind = "long_limit_real";
      else if (oid.indexOf("long_limit_prepared") >= 0) exitKind = "long_limit_prepared";
      else if (oid.indexOf("hedge_open_real") >= 0) exitKind = "hedge_open_real";
      else if (oid.indexOf("hedge_close_25_real") >= 0) exitKind = "hedge_close_25_real";
      else if (oid.indexOf("hedge_close_rest_real") >= 0) exitKind = "hedge_close_rest_real";
      else if (oid.indexOf("re_hedge_real") >= 0) exitKind = "re_hedge_real";
      else if (oid.indexOf(":long_tp") >= 0) exitKind = "long_tp";
      else if (oid.indexOf(":short_sl") >= 0) exitKind = "short_sl";
      else if (oid.indexOf(":short_tp") >= 0) exitKind = "short_tp";
      else if (oid.indexOf(":long_sl") >= 0) exitKind = "long_sl";
    }
    const pseudo = {
      metadata: Object.assign({}, meta, exitKind ? { hlm_exit_kind: exitKind } : {}),
      id: oid,
    };
    const lane = classifyHlmOverlayLane(pseudo);
    if (!lane) return true;
    const mode = getOperatorUiModeForChart();
    if (lane === "ambiguous") return mode === "sim";
    if (lane === "live") return mode === "real";
    return lane === mode;
  }

  function hlmOverlayFetchGeneration(sym) {
    const s = String(sym || "").toUpperCase();
    if (!state._hlmOverlayFetchGen) state._hlmOverlayFetchGen = {};
    return state._hlmOverlayFetchGen[s] || 0;
  }

  function bumpHlmOverlayFetchGeneration(sym) {
    const s = String(sym || "").toUpperCase();
    if (!state._hlmOverlayFetchGen) state._hlmOverlayFetchGen = {};
    state._hlmOverlayFetchGen[s] = (state._hlmOverlayFetchGen[s] || 0) + 1;
    bumpSymbolClearGeneration(s);
    bustInflightOverlayGetsForSymbol(s);
    return state._hlmOverlayFetchGen[s];
  }

  async function sendHlmEntryDragFrontendAudit(row) {
    try {
      await sendJson("/api/research/hlm/entry/drag/frontend-audit", "POST", row || {});
    } catch (e) {
      /* diagnostic only */
    }
  }

  function mergeHlmHedgeOverlayExclusivity(serverMerged, sym) {
    const base = (serverMerged || []).slice();
    const setup =
      (window.__HLM_HEDGE_SETUP_ID && String(window.__HLM_HEDGE_SETUP_ID)) ||
      (window.__researchHlmFocusSetupId && String(window.__researchHlmFocusSetupId())) ||
      "";
    const realSuffix = setup ? "hlm-exit:" + setup.replace(/-live$/, "") + ":hedge_open_real" : "";
    const hasRealHedge = base.some(function (o) {
      return hlmOverlayExitKind(o) === "hedge_open_real";
    });
    if (!hasRealHedge && window.__HLM_REAL_HEDGE_SIM_DRAWING_ID) {
      /* server may omit duplicate before real row is appended in stale bundle — still strip assign hline */
    }
    const boundDid = window.__HLM_REAL_HEDGE_SIM_DRAWING_ID
      ? String(window.__HLM_REAL_HEDGE_SIM_DRAWING_ID)
      : null;
    if (!hasRealHedge && !boundDid) {
      return base;
    }
    return base.filter(function (o) {
      if (!o) return false;
      const kind = hlmOverlayExitKind(o);
      if (kind === "hedge_open_real") {
        if (realSuffix && String(o.id || "") !== realSuffix && setup) {
          return false;
        }
        return true;
      }
      const meta = o.metadata || {};
      if (meta.hlm_exit_kind) return true;
      const action = String(meta.hedge_action || "");
      if (action !== "hedge_open_50") return true;
      const did = String(meta.drawing_id || "");
      const oid = String(o.id || "");
      if (boundDid && (did === boundDid || oid === boundDid + ":line" || oid === boundDid)) {
        return false;
      }
      if (hasRealHedge && !boundDid) {
        return false;
      }
      return true;
    });
  }

  function hlmPriceNumericEqual(a, b) {
    if (window.HlmHedgeManager && window.HlmHedgeManager.priceNumericEqual) {
      return window.HlmHedgeManager.priceNumericEqual(a, b);
    }
    if (a == null || b == null) return false;
    return Number(a) === Number(b);
  }

  function hlmOverlayMatchesNativeAmendGuard(o, guard) {
    if (!o || !guard) return false;
    const meta = o.metadata || {};
    const oid = String(o.id || "");
    if (
      String(meta.hlm_exit_kind || "") === "hedge_close_25_real" ||
      String(guard.exitKind || "") === "hedge_close_25_real"
    ) {
      if (guard.orderId) {
        const mapped = String(meta.order_id || meta.exchange_order_id || "");
        return mapped === String(guard.orderId);
      }
      return !!guard.overlayId && oid === String(guard.overlayId);
    }
    if (guard.overlayId && (oid === guard.overlayId || oid.indexOf(guard.overlayId) >= 0)) {
      return true;
    }
    if (guard.orderId) {
      const mapped = String(meta.order_id || meta.exchange_order_id || "");
      if (mapped && mapped === String(guard.orderId)) return true;
    }
    const exitKind = String(meta.hlm_exit_kind || "");
    if (guard.exitKind && exitKind && exitKind === guard.exitKind) return true;
    if (window.HlmHedgeManager && window.HlmHedgeManager.hlmDragRoleToExitKinds) {
      const kinds = window.HlmHedgeManager.hlmDragRoleToExitKinds(guard.role) || [];
      if (exitKind && kinds.indexOf(exitKind) >= 0) return true;
      const action = String(meta.hedge_action || "");
      if (action && kinds.indexOf(action) >= 0) return true;
    }
    return false;
  }

  function hlmPatchOverlayNativeAmendPrice(o, price, guard, extraMeta) {
    const n = Number(price);
    if (!Number.isFinite(n) || !o) return o;
    const meta = Object.assign({}, o.metadata || {}, extraMeta || {});
    const pxStr = String(price);
    const out = Object.assign({}, o, {
      price: n,
      axis_price_label: pxStr,
      metadata: meta,
    });
    if (guard && guard.amendSeq != null) {
      out.metadata.hlm_native_amend_seq = guard.amendSeq;
    }
    return out;
  }

  function hlmNativeAmendAuthorityPrice(guard) {
    if (!guard) return null;
    if (guard.outcome === "pending" || guard.outcome === "uncertain") {
      return guard.requestedPrice;
    }
    if (guard.outcome === "confirmed") {
      return guard.confirmedPrice != null ? guard.confirmedPrice : guard.requestedPrice;
    }
    if (guard.outcome === "rejected") {
      return guard.confirmedBaseline != null ? guard.confirmedBaseline : guard.confirmedPrice;
    }
    return null;
  }

  function mergeHlmNativeAmendOverlayAuthority(serverMerged, sym, previousPending) {
    function metaConfirmedPrice(ov) {
      const m = (ov && ov.metadata) || {};
      return m.hlm_exchange_confirmed_price || m.confirmed_price || null;
    }
    const base = (serverMerged || []).slice();
    const guard =
      window.HlmHedgeManager && window.HlmHedgeManager.getLiveNativeAmendOverlayGuard
        ? window.HlmHedgeManager.getLiveNativeAmendOverlayGuard(sym)
        : null;
    let out = base.map(function (o) {
      if (!guard || !hlmOverlayMatchesNativeAmendGuard(o, guard)) return o;
      const meta = o.metadata || {};
      const execSt = String(meta.execution_status || "").toUpperCase();
      if (execSt === "FILLED" || execSt === "CANCELLED" || execSt === "CANCELED") {
        if (window.HlmHedgeManager && window.HlmHedgeManager.clearLiveNativeAmendOverlayGuard) {
          window.HlmHedgeManager.clearLiveNativeAmendOverlayGuard();
        }
        return o;
      }
      const authority = hlmNativeAmendAuthorityPrice(guard);
      if (authority == null) return o;
      const serverPx = o.price != null ? o.price : o.axis_price_label;
      if (hlmPriceNumericEqual(serverPx, authority)) {
        if (window.HlmHedgeManager && window.HlmHedgeManager.clearLiveNativeAmendOverlayGuardIfConverged) {
          window.HlmHedgeManager.clearLiveNativeAmendOverlayGuardIfConverged(serverPx, sym);
        }
        return o;
      }
      const pending = guard.outcome === "pending" || guard.outcome === "uncertain";
      return hlmPatchOverlayNativeAmendPrice(o, authority, guard, {
        hlm_native_amend_outcome: guard.outcome,
        hlm_native_amend_pending: pending,
        hlm_operator_requested_price: guard.requestedPrice,
        hlm_exchange_confirmed_price:
          guard.outcome === "confirmed" ? guard.confirmedPrice : metaConfirmedPrice(o),
        confirmed_price:
          guard.outcome === "confirmed" ? guard.confirmedPrice : metaConfirmedPrice(o),
      });
    });
    (previousPending || []).forEach(function (prev) {
      if (!prev || !guard) return;
      if (!hlmOverlayMatchesNativeAmendGuard(prev, guard)) return;
      const prevSeq = Number((prev.metadata || {}).hlm_native_amend_seq || 0);
      if (prevSeq > Number(guard.amendSeq || 0)) {
        return;
      }
      const idx = out.findIndex(function (row) {
        return row && String(row.id || "") === String(prev.id || "");
      });
      const authority = hlmNativeAmendAuthorityPrice(guard);
      if (authority == null) return;
      const patched = hlmPatchOverlayNativeAmendPrice(prev, authority, guard, {
        hlm_native_amend_outcome: guard.outcome,
        hlm_native_amend_pending: guard.outcome === "pending" || guard.outcome === "uncertain",
      });
      if (idx >= 0) {
        const serverPx = out[idx].price != null ? out[idx].price : out[idx].axis_price_label;
        if (
          Number((prev.metadata || {}).hlm_native_amend_seq || 0) >= Number(guard.amendSeq || 0) &&
          !hlmPriceNumericEqual(serverPx, authority)
        ) {
          out[idx] = patched;
        }
      } else if (guard.outcome === "pending" || guard.outcome === "uncertain") {
        out.push(patched);
      }
    });
    return out;
  }

  function hlmNotifyNativeAmendOutcome(amend, opts) {
    if (!window.HlmHedgeManager || !window.HlmHedgeManager.noteLiveNativeAmendOutcome) return;
    opts = opts || {};
    const amendObj = amend || {};
    window.HlmHedgeManager.noteLiveNativeAmendOutcome({
      symbol: opts.symbol,
      role: opts.role,
      ok: amendObj.ok === true,
      confirmed_price:
        amendObj.new_trigger ||
        amendObj.confirmed_trigger_price ||
        amendObj.confirmed_price ||
        amendObj.price_normalized,
      revert_price: amendObj.revert_price,
      needs_reconcile: amendObj.needs_reconcile === true,
      uncertain: amendObj.needs_reconcile === true && amendObj.ok !== true,
      order_id: amendObj.order_id,
      commandRef: opts.commandRef,
    });
  }

  function hlmFinishNativeAmendDragUi(wsBody, errMsg, opts) {
    opts = opts || {};
    if (opts.keep_pending === true) {
      hlmFinishExitDragSyncUi(
        wsBody,
        errMsg || "Exchange-Zustand unklar — Reconcile erforderlich",
        opts.commandRef
      );
      return;
    }
    hlmFinishExitDragSyncUi(wsBody, errMsg, opts.commandRef);
  }

  function hlmHandleRealNativeAmendExitDrag(wsBody, data, pane, amendKey, role, commandRef) {
    const amend = wsBody && wsBody[amendKey];
    if (!amend) return false;
    const sym = data.symbol || (pane && paneSymbol(pane));
    /* P283_BEGIN */
    try {
      if (role === "hedge_close_25") {
        p283PartialTpTrace("frontend_drag_response", [data], {
          symbol: sym,
          pane_id: pane && pane.id,
          requested_price: data.price,
          response_order_id: amend.order_id,
          confirmed_price: amend.new_trigger ||
            amend.confirmed_trigger_price || amend.confirmed_price,
          revert_price: amend.revert_price,
          response_ok: amend.ok,
          needs_reconcile: amend.needs_reconcile,
          rollback: wsBody.chart_rollback,
          force: true
        });
      }
    } catch (_) { /* passive */ }
    /* P283_END */
    hlmNotifyNativeAmendOutcome(amend, {
      symbol: sym,
      role: role,
      commandRef: role === "hedge_close_25" ? commandRef : undefined,
    });
    const uncertain = amend.needs_reconcile === true && amend.ok !== true;
    const labels = {
      real_partial_tp_amend: "REAL PARTIAL TP",
      real_hedge_stop_amend: "REAL HEDGE STOP",
      real_rehedge_amend: "REAL Re-Hedge",
      real_close_rest_amend: "REAL Close Rest",
    };
    const label = labels[amendKey] || "REAL amend";
    setStatus(
      amend.ok
        ? label + " amend (writes: " + (amend.actual_exchange_writes || 0) + ")"
        : label + " Amend: " + (amend.reason || amend.error || "fehlgeschlagen"),
      amend.ok ? "ok" : uncertain ? "info" : "error"
    );
    if (!amend.ok && (wsBody.chart_rollback || amend.revert_price) && !uncertain) {
      void refreshOverlaysVisible(sym);
    }
    applyWorkspace(wsBody);
    hlmFinishNativeAmendDragUi(wsBody, amend.ok ? null : amend.reason || amend.error, {
      keep_pending: uncertain,
      commandRef: commandRef,
    });
    void refreshOverlaysVisible(sym).then(function () {
      if (amend.ok) {
        if (window.HlmHedgeManager && window.HlmHedgeManager.refreshRealStateLight) {
          void window.HlmHedgeManager.refreshRealStateLight(sym);
        }
      } else if (!uncertain && window.HlmHedgeManager && window.HlmHedgeManager.refreshRealState) {
        void window.HlmHedgeManager.refreshRealState(sym);
      }
    });
    return true;
  }

  function hlmHandleRealExitLegDrag(wsBody, data, pane, commandRef) {
    const red = wsBody && wsBody.real_exit_drag;
    if (!red) return false;
    const sym = data.symbol || (pane && paneSymbol(pane));
    const leg = String(red.leg || (data.metadata && data.metadata.hlm_exit_kind) || "");
    const role =
      leg === "short_sl"
        ? "short_sl"
        : leg === "long_tp"
          ? "long_tp"
          : leg === "short_tp"
            ? "short_tp"
            : leg === "long_sl"
              ? "long_sl"
              : null;
    if (role) {
      hlmNotifyNativeAmendOutcome(red, { symbol: sym, role: role });
    }
    const uncertain = red.needs_reconcile === true && red.ok !== true;
    const label =
      leg === "long_tp"
        ? "REAL LONG TP"
        : leg === "short_sl"
          ? "REAL SHORT SL"
          : leg === "short_tp"
            ? "REAL SHORT TP"
            : leg === "long_sl"
              ? "REAL LONG SL"
              : "REAL Exit";
    setStatus(
      red.ok
        ? label + " aktualisiert (writes: " + (red.actual_exchange_writes || 0) + ")"
        : label + ": " + (red.reason || red.error || "fehlgeschlagen"),
      red.ok ? "ok" : uncertain ? "info" : "error"
    );
    if (!red.ok && (wsBody.chart_rollback || red.revert_price) && !uncertain) {
      void refreshOverlaysVisible(sym);
    }
    applyWorkspace(wsBody);
    hlmFinishNativeAmendDragUi(wsBody, red.ok ? null : red.reason || red.error, {
      keep_pending: uncertain,
      commandRef: commandRef,
    });
    void refreshOverlaysVisible(sym).then(function () {
      if (red.ok) {
        if (window.HlmHedgeManager && window.HlmHedgeManager.refreshRealStateLight) {
          void window.HlmHedgeManager.refreshRealStateLight(sym);
        }
      } else if (!uncertain && window.HlmHedgeManager && window.HlmHedgeManager.refreshRealState) {
        void window.HlmHedgeManager.refreshRealState(sym);
      }
    });
    return true;
  }

  function mergeHlmPartialTpOverlayExclusivity(serverMerged, sym) {
    const base = (serverMerged || []).slice();
    const canonical = base.filter(function (o) {
      return o && hlmOverlayExitKind(o) === "hedge_close_25_real";
    });
    const boundDrawings = new Set();
    canonical.forEach(function (o) {
      const did = String((o.metadata || {}).drawing_id || "");
      if (did) boundDrawings.add(did);
    });
    const seen = new Set();
    return base.filter(function (o) {
      if (!o) return false;
      const meta = o.metadata || {};
      const kind = hlmOverlayExitKind(o);
      if (kind === "hedge_close_25_real") {
        const id = String(o.id || "");
        if (seen.has(id)) return false;
        seen.add(id);
        return true;
      }
      if (meta.hlm_exit_kind) return true;
      if (String(meta.hedge_action || "") !== "hedge_close_25") {
        return true;
      }
      const did = String(meta.drawing_id || "");
      const id = String(o.id || "");
      return !Array.from(boundDrawings).some(function (bound) {
        return did === bound || id === bound || id === bound + ":line";
      });
    });
  }

  function buildHlmHedgeBindingFromWindow() {
    return {
      order_id: window.__HLM_REAL_HEDGE_ORDER_ID || null,
      live_line_ref: window.__HLM_REAL_HEDGE_LIVE_LINE_REF || null,
      drawing_id: window.__HLM_REAL_HEDGE_SIM_DRAWING_ID || null,
      confirmed_trigger: window.__HLM_REAL_HEDGE_CONFIRMED_TRIGGER || null,
      generation: window.__HLM_REAL_HEDGE_GENERATION,
      setup_id:
        (window.__HLM_HEDGE_SETUP_ID && String(window.__HLM_HEDGE_SETUP_ID)) ||
        (window.__researchHlmFocusSetupId && String(window.__researchHlmFocusSetupId())) ||
        null,
    };
  }

  function hasRealHedgeOrderBound() {
    /* Prepared preview drags must use the same path as hedge_close_25 — not stale order_map when flat. */
    if (window.__HLM_REAL_SESSION_ACTIVE !== true) {
      return false;
    }
    const b = buildHlmHedgeBindingFromWindow();
    return !!(b.order_id && b.live_line_ref);
  }

  function hasRealPartialTpOrderBound() {
    if (window.__HLM_REAL_SESSION_ACTIVE !== true) {
      return false;
    }
    return !!(
      window.__HLM_REAL_PARTIAL_TP_ORDER_ID && window.__HLM_REAL_PARTIAL_TP_LIVE_LINE_REF
    );
  }

  function resolveHedgeActionForPreviewDrag(data) {
    const m = (data && data.metadata) || {};
    if (m.hedge_action) return String(m.hedge_action);
    return "";
  }

  function realSessionIdentityMatchesDrag(sym) {
    const idn = window.__HLM_REAL_SESSION_IDENTITY || {};
    const symU = String(sym || "").toUpperCase();
    if (!symU || !idn.symbol || String(idn.symbol).toUpperCase() !== symU) return false;
    if (idn.live_setup_id == null || String(idn.live_setup_id).trim() === "") return false;
    if (idn.trade_generation == null) return false;
    const sess = window.__HLM_LAST_REAL_STATE_SESSION || {};
    if (sess.live_setup_id && String(sess.live_setup_id) !== String(idn.live_setup_id)) return false;
    if (sess.trade_generation != null && Number(sess.trade_generation) !== Number(idn.trade_generation)) {
      return false;
    }
    const editable = window.__HLM_PREVIEW_STRATEGY_EDITABLE || {};
    if (editable.trade_generation != null && Number(editable.trade_generation) !== Number(idn.trade_generation)) {
      return false;
    }
    if (editable.live_setup_id && String(editable.live_setup_id) !== String(idn.live_setup_id)) return false;
    return true;
  }

  /* HLM_TP_DIAG_BEGIN HOST_HELPER */
  function hlmTpDiagHostDecision(
    data, sym, livePreviewDrag, initialTpExchangeAmendDrag
  ) {
    try {
      const trace = window.HlmExecutionTrace;

      if (!trace || !trace.isActive || !trace.isActive()) return;

      const meta = (data && data.metadata) || {};
      const action = String(meta.hedge_action || "");
      const binding = window.__HLM_INITIAL_LONG_TP_CHART || {};
      const identity = window.__HLM_REAL_SESSION_IDENTITY || {};
      const editable = window.__HLM_PREVIEW_STRATEGY_EDITABLE || {};

      const did = String(
        meta.drawing_id || meta.sim_drawing_id || ""
      );

      const authDid = String(
        binding.authoritative_sim_drawing_id || ""
      );

      const initialAction =
        action === "initial_long_tp" ||
        action === "initial_short_tp";

      if (!data || data.type !== "drag") return;

      if (!initialAction && !(did && did === authDid)) return;

      trace.emit(
        "chart",
        "hlm_initial_tp_host_authorization",
        {
          symbol: String(sym || "").toUpperCase(),
          overlay_id: data.overlay_id || null,
          drawing_id: did,
          hedge_action: action,
          requested_price: data.price,
          live_preview_drag: !!livePreviewDrag,

          real_session_active:
            window.__HLM_REAL_SESSION_ACTIVE === true,

          dynamic_exits_armed:
            window.__HLM_DYNAMIC_EXITS_ARMED === true,

          real_session_identity_matches:
            realSessionIdentityMatchesDrag(sym),

          shared_initial_tp_editable:
            window.__HLM_INITIAL_LONG_TP_PREVIEW_STRATEGY_EDITABLE
              === true,

          editable_initial_long_tp:
            editable.initial_long_tp === true,

          editable_initial_short_tp:
            editable.initial_short_tp === true,

          binding_blue_line_draggable:
            binding.blue_line_exchange_draggable === true,

          binding_action:
            binding.initial_tp_hedge_action || null,

          binding_action_matches:
            String(binding.initial_tp_hedge_action || "") === action,

          binding_drawing_id: authDid,

          binding_drawing_matches:
            !!authDid && did === authDid,

          binding_confirmation_status:
            binding.confirmation_status || null,

          binding_exchange_confirmed:
            binding.exchange_confirmed === true,

          binding_phase:
            binding.phase || null,

          binding_generation:
            binding.trade_generation,

          session_generation:
            identity.trade_generation,

          live_setup_id:
            identity.live_setup_id || null,

          initial_tp_exchange_amend_drag:
            !!initialTpExchangeAmendDrag
        }
      );
    } catch (_) {
      /* Passive diagnostics only. */
    }
  }
  /* HLM_TP_DIAG_END HOST_HELPER */
  function previewStrategyPreSubmitEditable(hedgeAction, sym, dragMeta) {
    if (window.__HLM_REAL_SESSION_ACTIVE !== true) return false;
    if (!realSessionIdentityMatchesDrag(sym)) return false;
    const did = String((dragMeta && (dragMeta.drawing_id || dragMeta.sim_drawing_id)) || "");
    const prev = window.__HLM_LIVE_LAST_PREVIEW;
    if (hedgeAction === "initial_long_tp" || hedgeAction === "initial_short_tp") {
      if (window.__HLM_INITIAL_LONG_TP_PREVIEW_STRATEGY_EDITABLE !== true) return false;
      const binding = window.__HLM_INITIAL_LONG_TP_CHART || {};
      const authDid = String(binding.authoritative_sim_drawing_id || "");
      if (binding.blue_line_exchange_draggable !== true ||
          !authDid || String(binding.initial_tp_hedge_action || "") !== hedgeAction) return false;
      return did === authDid;
    }
    const line = (prev && prev.action_lines || []).find(function (l) {
      return l && String(l.hedge_action || "") === hedgeAction;
    });
    if (!line || !did || String(line.sim_drawing_id || "") !== did) return false;
    if (hedgeAction === "re_hedge_50") return window.__HLM_REHEDGE_PREVIEW_STRATEGY_EDITABLE === true;
    if (hedgeAction === "hedge_close_25") return window.__HLM_PARTIAL_TP_PREVIEW_STRATEGY_EDITABLE === true;
    return false;
  }

  function realPartialTpExitOverlayId(setupId) {
    const sid = String(setupId || "").replace(/-live$/, "");
    return sid ? "hlm-exit:" + sid + ":hedge_close_25_real" : "";
  }

  function realHedgeExitOverlayId(setupId) {
    const sid = String(setupId || "").replace(/-live$/, "");
    return sid ? "hlm-exit:" + sid + ":hedge_open_real" : "";
  }

  function syncHlmHedgeBindingToPanes() {
    const b = buildHlmHedgeBindingFromWindow();
    visibleIds().forEach(function (pid) {
      const win = state.panes[pid] && state.panes[pid].iframe && state.panes[pid].iframe.contentWindow;
      if (!win) return;
      win.__HLM_REAL_HEDGE_ORDER_ID = b.order_id;
      win.__HLM_REAL_HEDGE_LIVE_LINE_REF = b.live_line_ref;
      win.__HLM_REAL_HEDGE_SIM_DRAWING_ID = b.drawing_id;
      win.__HLM_REAL_HEDGE_CONFIRMED_TRIGGER = b.confirmed_trigger;
      win.__HLM_REAL_HEDGE_GENERATION = b.generation;
      win.__HLM_REAL_PARTIAL_TP_ORDER_ID = window.__HLM_REAL_PARTIAL_TP_ORDER_ID || null;
      win.__HLM_REAL_PARTIAL_TP_LIVE_LINE_REF = window.__HLM_REAL_PARTIAL_TP_LIVE_LINE_REF || null;
      win.__HLM_REAL_PARTIAL_TP_SIM_DRAWING_ID = window.__HLM_REAL_PARTIAL_TP_SIM_DRAWING_ID || null;
      win.__HLM_REAL_PARTIAL_TP_CONFIRMED_TRIGGER = window.__HLM_REAL_PARTIAL_TP_CONFIRMED_TRIGGER || null;
      win.__HLM_REAL_REHEDGE_ORDER_ID = window.__HLM_REAL_REHEDGE_ORDER_ID || null;
      win.__HLM_REAL_REHEDGE_LIVE_LINE_REF = window.__HLM_REAL_REHEDGE_LIVE_LINE_REF || null;
      win.__HLM_REAL_REHEDGE_SIM_DRAWING_ID = window.__HLM_REAL_REHEDGE_SIM_DRAWING_ID || null;
      win.__HLM_REAL_REHEDGE_CONFIRMED_TRIGGER = window.__HLM_REAL_REHEDGE_CONFIRMED_TRIGGER || null;
      win.__HLM_INITIAL_LONG_TP_CHART = window.__HLM_INITIAL_LONG_TP_CHART || {};
      win.__HLM_REHEDGE_PREVIEW_STRATEGY_EDITABLE =
        window.__HLM_REHEDGE_PREVIEW_STRATEGY_EDITABLE === true;
      win.__HLM_PARTIAL_TP_PREVIEW_STRATEGY_EDITABLE =
        window.__HLM_PARTIAL_TP_PREVIEW_STRATEGY_EDITABLE === true;
      win.__HLM_INITIAL_LONG_TP_PREVIEW_STRATEGY_EDITABLE =
        window.__HLM_INITIAL_LONG_TP_PREVIEW_STRATEGY_EDITABLE === true;
      win.__HLM_REAL_SESSION_IDENTITY = window.__HLM_REAL_SESSION_IDENTITY || null;
      win.__HLM_REAL_SESSION_ACTIVE = window.__HLM_REAL_SESSION_ACTIVE === true;
    });
  }

  function researchApplyHlmHedgeBinding() {
    syncHlmHedgeBindingToPanes();
  }

  function researchReattachPaneBridges() {
    visibleIds().forEach(function (pid) {
      const pane = state.panes[pid];
      if (pane) attachBridge(pane);
    });
  }

  window.__researchApplyHlmHedgeBinding = researchApplyHlmHedgeBinding;
  window.__researchReattachPaneBridges = researchReattachPaneBridges;

  function researchPreparedEntryLimitPrice(sym) {
    const panes = panesForSymbol(sym);
    for (let i = 0; i < panes.length; i++) {
      const chart = api(panes[i]);
      if (!chart || !chart.listOverlays) continue;
      const list = chart.listOverlays() || [];
      for (let j = 0; j < list.length; j++) {
        const o = list[j];
        if (hlmOverlayExitKind(o) !== "long_limit_prepared") continue;
        const px =
          o.price != null
            ? o.price
            : o.metadata && o.metadata.price != null
              ? o.metadata.price
              : o.metadata && o.metadata.confirmed_limit_price != null
                ? o.metadata.confirmed_limit_price
                : null;
        if (px != null && Number(px) > 0) {
          return formatDisplayPriceForSymbol(Number(px), sym || paneSymbol(panes[i]));
        }
      }
    }
    return "";
  }

  window.__researchPreparedEntryLimitPrice = researchPreparedEntryLimitPrice;

  function paneHasRealHedgeOpenOverlay(pane) {
    /* Block SIM hedge-open preview drag only when REAL order is bound — not stale hedge_open_real overlay cache. */
    return hasRealHedgeOrderBound();
  }

  function coerceRealHedgeDragToExitOverlay(data) {
    if (data.type !== "drag" || !hasRealHedgeOrderBound()) {
      return { ok: true };
    }
    const meta = data.metadata || {};
    const oid = String(data.overlay_id || "");
    const isRealExit =
      oid.indexOf("hlm-exit:") === 0 &&
      (meta.hlm_exit_kind === "hedge_open_real" || oid.indexOf(":hedge_open_real") >= 0);
    if (isRealExit) return { ok: true };
    const b = buildHlmHedgeBindingFromWindow();
    const action = String(meta.hedge_action || "");
    const isBoundSim =
      action === "hedge_open_50" ||
      (b.drawing_id &&
        (oid === b.drawing_id ||
          oid === b.drawing_id + ":line" ||
          oid.indexOf(b.drawing_id) >= 0));
    if (!isBoundSim) return { ok: true };
    if (
      b.drawing_id &&
      oid &&
      oid !== b.drawing_id &&
      oid !== b.drawing_id + ":line" &&
      oid.indexOf(b.drawing_id) < 0
    ) {
      return { ok: false, error: "hedge_drag_binding_mismatch", bound_drawing_id: b.drawing_id };
    }
    const exitId = realHedgeExitOverlayId(b.setup_id);
    if (!exitId) {
      return { ok: false, error: "hedge_drag_missing_setup" };
    }
    data.overlay_id = exitId;
    data.metadata = Object.assign({}, meta, {
      hlm_exit_kind: "hedge_open_real",
      live_line_ref: b.live_line_ref,
      order_id: b.order_id,
      drag_handler: "hedge_open_real",
    });
    return { ok: true, coerced: true };
  }

  function coerceCanonicalRealExitDrag(data) {
    if (data.type !== "drag") {
      return { ok: true };
    }
    const meta = data.metadata || {};
    const oid = String(data.overlay_id || "");
    const action = String(meta.hedge_action || "");
    const setupId =
      (window.__HLM_HEDGE_SETUP_ID && String(window.__HLM_HEDGE_SETUP_ID)) ||
      (window.__researchHlmFocusSetupId && String(window.__researchHlmFocusSetupId())) ||
      "";
    if (hasRealPartialTpOrderBound() && action === "hedge_close_25") {
      const isRealTp =
        oid.indexOf("hlm-exit:") === 0 &&
        (meta.hlm_exit_kind === "hedge_close_25_real" ||
          oid.endsWith(":hedge_close_25_real"));
      if (isRealTp) return { ok: true };
      return {
        ok: false,
        error: "partial_tp_use_canonical_real_line",
      };
    }
    if (
      window.__HLM_REAL_SESSION_ACTIVE === true &&
      window.__HLM_REAL_REHEDGE_ORDER_ID &&
      window.__HLM_REAL_REHEDGE_LIVE_LINE_REF &&
      action === "re_hedge_50"
    ) {
      const isRealRh =
        oid.indexOf("hlm-exit:") === 0 &&
        (meta.hlm_exit_kind === "re_hedge_real" || oid.indexOf(":re_hedge_real") >= 0);
      if (isRealRh) return { ok: true };
      const sid = String(setupId || "").replace(/-live$/, "");
      const exitId = sid ? "hlm-exit:" + sid + ":re_hedge_real" : "";
      if (!exitId) {
        return { ok: false, error: "rehedge_drag_missing_setup" };
      }
      data.overlay_id = exitId;
      data.metadata = Object.assign({}, meta, {
        hlm_exit_kind: "re_hedge_real",
        hedge_action: "re_hedge_50",
        live_line_ref: window.__HLM_REAL_REHEDGE_LIVE_LINE_REF,
        order_id: window.__HLM_REAL_REHEDGE_ORDER_ID,
        drag_handler: "re_hedge_real",
      });
      return { ok: true, coerced: true, routing: "re_hedge_real" };
    }
    return coerceRealHedgeDragToExitOverlay(data);
  }

  function hlmLivePreviewPreDragConfirmPrice(hedgeAction, dragMeta) {
    const action = String(hedgeAction || "");
    if (!action) return null;
    const prev = window.__HLM_LIVE_LAST_PREVIEW;
    const lines = (prev && prev.action_lines) || [];
    let line = null;
    for (let i = 0; i < lines.length; i++) {
      const row = lines[i];
      if (row && String(row.hedge_action || "") === action) {
        line = row;
        break;
      }
    }
    if (!line && dragMeta && dragMeta.drawing_id) {
      for (let j = 0; j < lines.length; j++) {
        const row2 = lines[j];
        if (row2 && String(row2.sim_drawing_id || "") === String(dragMeta.drawing_id)) {
          line = row2;
          break;
        }
      }
    }
    if (line) {
      const px = line.trigger_price_exchange || line.trigger_price_raw;
      if (px != null && String(px) !== "") return String(px);
    }
    if (action === "hedge_open_50" && window.__HLM_LIVE_PREVIEW_HEDGE_CONFIRMED_TRIGGER) {
      return String(window.__HLM_LIVE_PREVIEW_HEDGE_CONFIRMED_TRIGGER);
    }
    if (action === "hedge_close_25") {
      const tpEl =
        typeof document !== "undefined" && document.getElementById
          ? document.getElementById("hlmHedgeTpPx")
          : null;
      if (tpEl && tpEl.textContent && String(tpEl.textContent).trim() !== "—") {
        return String(tpEl.textContent).trim();
      }
    }
    return null;
  }

  function hlmLivePreviewDragRejectIsStaleRevision(errBody, errMsg) {
    if (errBody && errBody.error === "trigger_already_crossed") return false;
    if (errBody && String(errBody.error || "") === "trigger_already_crossed") return false;
    const m = String((errBody && errBody.message) || errMsg || "");
    return m.indexOf("stale preview revision") >= 0;
  }

  function hlmTraceChartsPreviewRevisionWrite(sym, fields, assignFn) {
    const tr = window.HlmExecutionTrace;
    var snap = null;
    if (tr && tr.isActive && tr.isActive() && tr.emit) {
      const symU = String(sym || "").toUpperCase();
      const lc = window.__HLM_PREVIEW_CLIENT_LIFECYCLE;
      const prevDoc = window.__HLM_LIVE_LAST_PREVIEW || null;
      snap = {
        symbol: symU,
        source_file: "research_charts.js",
        previous_global_revision: window.__HLM_LIVE_PREVIEW_REVISION,
        previous_watermark:
          lc && lc.getRevisionWatermark ? lc.getRevisionWatermark(symU) : "unavailable",
        preview_id: (fields && fields.preview_id) || (prevDoc && prevDoc.preview_id) || null,
        live_setup_id: (fields && fields.live_setup_id) || (prevDoc && prevDoc.live_setup_id) || null,
        trace_id: tr.ensureTraceId ? tr.ensureTraceId() : null,
        mono_ms: typeof performance !== "undefined" && performance.now ? performance.now() : null,
      };
    }
    assignFn();
    if (snap && tr && tr.emit) {
      const symU = snap.symbol;
      const lc = window.__HLM_PREVIEW_CLIENT_LIFECYCLE;
      tr.emit(
        "chart",
        "hlm_preview_revision_write",
        Object.assign(snap, fields || {}, {
          resulting_global_revision: window.__HLM_LIVE_PREVIEW_REVISION,
          resulting_watermark:
            lc && lc.getRevisionWatermark ? lc.getRevisionWatermark(symU) : "unavailable",
        })
      );
    }
  }

  function hlmEmitPreviewDragHttpObserved(sym, apiPayload, opts) {
    opts = opts || {};
    const tr = window.HlmExecutionTrace;
    if (!tr || !tr.isActive || !tr.isActive() || !tr.emit) return;
    const symU = String(sym || (apiPayload && apiPayload.symbol) || "").toUpperCase();
    const prevDoc = window.__HLM_LIVE_LAST_PREVIEW || {};
    const body = opts.body || null;
    const err = opts.err || null;
    const ebody = (err && err.body) || body || {};
    const preview = body && body.preview;
    const ackLine =
      preview && preview.action_lines && apiPayload && apiPayload.hedge_action
        ? preview.action_lines.find(function (ln) {
            return ln && ln.hedge_action === apiPayload.hedge_action;
          })
        : null;
  let httpStatus = "unavailable";
  if (err && err.status != null) httpStatus = err.status;
  tr.emit("chart", "hlm_preview_drag_http_response", {
    symbol: symU,
    live_setup_id:
        (preview && preview.live_setup_id) ||
        ebody.live_setup_id ||
        prevDoc.live_setup_id ||
        null,
    drawing_id: (apiPayload && apiPayload.sim_drawing_id) || null,
    overlay_id: (apiPayload && apiPayload.overlay_id) || null,
    requested_trigger_price: apiPayload && apiPayload.trigger_price,
    requested_revision: apiPayload && apiPayload.revision,
    http_status: httpStatus,
    response_ok: !!(body && body.ok),
    response_rejected: err ? true : !(body && body.ok),
    returned_preview_revision:
      preview && preview.revision != null
        ? preview.revision
        : ebody.preview_revision != null
          ? ebody.preview_revision
          : ebody.preview && ebody.preview.revision != null
            ? ebody.preview.revision
            : null,
    returned_authoritative_line_price:
      (ackLine && ackLine.trigger_price_exchange) ||
      (body && body.chart_line_unified && body.chart_line_unified.trigger_price_exchange) ||
      (ebody.revert_price != null ? ebody.revert_price : null),
    trace_id: tr.ensureTraceId ? tr.ensureTraceId() : null,
    observation_phase: "caller_post_await_observed",
    caller_post_await_mono_ms:
      typeof performance !== "undefined" && performance.now ? performance.now() : null,
    caller_await_elapsed_ms: opts.caller_await_elapsed_ms != null ? opts.caller_await_elapsed_ms : null,
    rejection_error:
      err && (ebody.error || ebody.message || err.message)
        ? ebody.error || ebody.message || err.message
        : body && !body.ok
          ? body.error || body.message || null
          : null,
  });
  }

  function hlmEmitPreviewDragPayloadConstruction(sym, apiPayload) {
    const tr = window.HlmExecutionTrace;
    if (!tr || !tr.isActive || !tr.isActive() || !tr.emit || !apiPayload) return;
    const symU = String(sym || apiPayload.symbol || "").toUpperCase();
    const prevDoc = window.__HLM_LIVE_LAST_PREVIEW || {};
    const lc = window.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    const watermark =
      lc && lc.getRevisionWatermark ? lc.getRevisionWatermark(symU) : "unavailable";
    tr.emit("chart", "hlm_preview_drag_payload", {
      symbol: symU,
      drawing_id: apiPayload.sim_drawing_id || apiPayload.live_line_ref || null,
      overlay_id: apiPayload.overlay_id || null,
      action_line_role: apiPayload.hedge_action || null,
      trigger_price: apiPayload.trigger_price,
      payload_revision: apiPayload.revision,
      global_revision: window.__HLM_LIVE_PREVIEW_REVISION,
      internal_watermark: watermark != null ? watermark : "unavailable",
      preview_id: prevDoc.preview_id || null,
      live_setup_id: prevDoc.live_setup_id || null,
      trace_id: tr.ensureTraceId ? tr.ensureTraceId() : null,
      observation_phase: "payload_construction",
      payload_construction_mono_ms:
        typeof performance !== "undefined" && performance.now ? performance.now() : null,
    });
  }

  async function hlmLivePreviewDragRecoverStaleRevision(sym, errBody, dragMeta, ctx) {
    const serverPx = errBody && errBody.revert_price;
    const rollbackDid =
      (errBody && errBody.sim_drawing_id) ||
      (dragMeta && (dragMeta.drawing_id || dragMeta.sim_drawing_id)) ||
      undefined;
    if (serverPx != null && serverPx !== "" && rollbackDid) {
      await rollbackHedgePreviewDragChart(sym, serverPx, rollbackDid);
    }
    const symU = String(sym || "").toUpperCase();
    const lc = window.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    if (!ctx || typeof ctx.renderAccepted !== "function" || !lc || !lc.refreshLivePreviewHttp) {
      if (lc && lc.invalidateLivePreviewClientState) {
        lc.invalidateLivePreviewClientState(symU, { clear_discarded_preview_id: true });
      }
      return { recovered: false, reason: "no_mutation_context" };
    }
    let snap = null;
    let fin = null;
    try {
      snap = await lc.refreshLivePreviewHttp(symU, { finalize: "light" });
      if (snap && snap.preview) {
        fin = ctx.renderAccepted(
          {
            preview: snap.preview,
            validation: snap.validation || window.__HLM_LIVE_LAST_VALIDATION || { valid: false },
            close_rest_offset: snap.close_rest_offset,
          },
          { revision_source: "stale_recovery" }
        );
      }
    } catch (e) {
      snap = null;
    }
    const recovered = !!(fin && fin.accepted);
    if (!recovered && lc.invalidateLivePreviewClientState) {
      lc.invalidateLivePreviewClientState(symU, { clear_discarded_preview_id: true });
    }
    return { recovered: recovered, acceptance: fin, snap: snap };
  }

  function hlmLivePreviewDragMutationResult(fields) {
    return Object.assign(
      {
        kind: "live_preview_drag_mutation",
        backend_ok: false,
        operator_command_committed: false,
        mutation_accepted: false,
        authority_recovered: false,
        recovery_failed: false,
      },
      fields || {}
    );
  }

  function hlmPreviewDragStaleRebaseEligible(symU, reqPayload, rec) {
    if (!rec || !rec.recovered) return false;
    const fin = rec.acceptance;
    if (!fin || !fin.accepted) return false;
    if (!realSessionIdentityMatchesDrag(symU)) return false;
    const action = String(reqPayload.hedge_action || "");
    return previewStrategyPreSubmitEditable(action, symU, {
      drawing_id: reqPayload.sim_drawing_id,
      sim_drawing_id: reqPayload.sim_drawing_id,
    });
  }

  async function hlmPreviewDragAttemptStaleRebase(symU, reqPayload, rec, ctx, rebasedFlag, initialDragBody) {
    if (rebasedFlag.done || !hlmPreviewDragStaleRebaseEligible(symU, reqPayload, rec)) {
      return null;
    }
    rebasedFlag.done = true;
    const resendPayload = Object.assign({}, reqPayload, { revision: ctx.readRevision() });
    try {
      const dragBody = await sendJson(
        "/api/research/hlm/live/preview/drag",
        "POST",
        resendPayload
      );
      if (dragBody && dragBody.ok && dragBody.preview) {
        const fin = ctx.renderAccepted(
          {
            preview: dragBody.preview,
            validation: dragBody.validation || { valid: false },
            close_rest_offset: dragBody.close_rest_offset,
          },
          { revision_source: "stale_recovery_rebase" }
        );
        const committed = !!(fin && fin.accepted);
        return hlmLivePreviewDragMutationResult({
          backend_ok: true,
          operator_command_committed: committed,
          mutation_accepted: committed,
          dragBody: dragBody,
          acceptance: fin,
          stale_rebase_applied: true,
        });
      }
      if (
        dragBody &&
        hlmLivePreviewDragRejectIsStaleRevision(dragBody, dragBody.message)
      ) {
        return null;
      }
      return hlmLivePreviewDragMutationResult({
        backend_ok: !!(dragBody && dragBody.ok),
        dragBody: dragBody || initialDragBody,
      });
    } catch (dragErr2) {
      const body2 = dragErr2 && dragErr2.body ? dragErr2.body : {};
      if (hlmLivePreviewDragRejectIsStaleRevision(body2, dragErr2 && dragErr2.message)) {
        return null;
      }
      throw dragErr2;
    }
  }

  function dispatchHlmLivePreviewDrag(sym, payload) {
    const lc = window.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    const symU = String(sym || (payload && payload.symbol) || "").toUpperCase();
    if (!lc || !lc.enqueuePreviewMutation) {
      const reqPayload = Object.assign({}, payload, {
        revision: lc && lc.getRevisionWatermark ? lc.getRevisionWatermark(symU) : payload.revision,
      });
      return sendJson("/api/research/hlm/live/preview/drag", "POST", reqPayload);
    }
    const cmdSnap = lc.capturePreviewMutationCommandSnapshot(symU);
    return lc.enqueuePreviewMutation(
      symU,
      async function (ctx) {
        const rebasedFlag = { done: false };
        const reqPayload = Object.assign({}, payload, {
          revision: ctx.readRevision(),
        });
        const tr = window.HlmExecutionTrace;
        if (tr && tr.isActive && tr.isActive() && tr.emit) {
          const watermark =
            lc.getRevisionWatermark ? lc.getRevisionWatermark(symU) : "unavailable";
          const lastPreview = window.__HLM_LIVE_LAST_PREVIEW || {};
          tr.emit("chart", "hlm_preview_drag_payload", {
            symbol: symU,
            drawing_id: reqPayload.sim_drawing_id || reqPayload.live_line_ref || null,
            overlay_id: reqPayload.overlay_id || null,
            action_line_role: reqPayload.hedge_action || null,
            trigger_price: reqPayload.trigger_price,
            payload_revision: reqPayload.revision,
            global_revision: window.__HLM_LIVE_PREVIEW_REVISION,
            internal_watermark: watermark != null ? watermark : "unavailable",
            preview_id: lastPreview.preview_id || null,
            live_setup_id: lastPreview.live_setup_id || null,
            trace_id: tr.ensureTraceId ? tr.ensureTraceId() : null,
            observation_phase: "actual_request_dispatch",
            actual_request_dispatch_mono_ms:
              typeof performance !== "undefined" && performance.now ? performance.now() : null,
          });
        }
        try {
          const dragBody = await sendJson(
            "/api/research/hlm/live/preview/drag",
            "POST",
            reqPayload
          );
          if (dragBody && dragBody.ok && dragBody.preview) {
            const fin = ctx.renderAccepted(
              {
                preview: dragBody.preview,
                validation: dragBody.validation || { valid: false },
                close_rest_offset: dragBody.close_rest_offset,
              },
              { revision_source: "live_preview_drag" }
            );
            const committed = !!(fin && fin.accepted);
            return hlmLivePreviewDragMutationResult({
              backend_ok: true,
              operator_command_committed: committed,
              mutation_accepted: committed,
              dragBody: dragBody,
              acceptance: fin,
            });
          }
          if (
            dragBody &&
            dragBody.chart_rollback &&
            hlmLivePreviewDragRejectIsStaleRevision(dragBody, dragBody.message)
          ) {
            const rec = await hlmLivePreviewDragRecoverStaleRevision(
              sym,
              dragBody,
              {
                drawing_id: reqPayload.sim_drawing_id,
                sim_drawing_id: reqPayload.sim_drawing_id,
              },
              ctx
            );
            const rebased = await hlmPreviewDragAttemptStaleRebase(
              symU,
              reqPayload,
              rec,
              ctx,
              rebasedFlag,
              dragBody
            );
            if (rebased) return rebased;
            return hlmLivePreviewDragMutationResult({
              backend_ok: false,
              operator_command_committed: false,
              mutation_accepted: false,
              authority_recovered: !!rec.recovered,
              recovery_failed: !rec.recovered,
              dragBody: dragBody,
              recovery: rec,
            });
          }
          return hlmLivePreviewDragMutationResult({
            backend_ok: !!(dragBody && dragBody.ok),
            dragBody: dragBody,
          });
        } catch (dragErr) {
          const body = dragErr && dragErr.body ? dragErr.body : {};
          if (hlmLivePreviewDragRejectIsStaleRevision(body, dragErr && dragErr.message)) {
            const rec = await hlmLivePreviewDragRecoverStaleRevision(
              sym,
              body,
              {
                drawing_id: reqPayload.sim_drawing_id,
                sim_drawing_id: reqPayload.sim_drawing_id,
              },
              ctx
            );
            const rebased = await hlmPreviewDragAttemptStaleRebase(
              symU,
              reqPayload,
              rec,
              ctx,
              rebasedFlag,
              body
            );
            if (rebased) return rebased;
            return hlmLivePreviewDragMutationResult({
              backend_ok: false,
              operator_command_committed: false,
              mutation_accepted: false,
              authority_recovered: !!rec.recovered,
              recovery_failed: !rec.recovered,
              dragBody: body,
              recovery: rec,
              err: dragErr,
            });
          }
          throw dragErr;
        }
      },
      cmdSnap,
      { requirePreviewId: true }
    ).then(function (result) {
      if (result && result.aborted) {
        const err = new Error("preview mutation identity aborted");
        err.code = "preview_mutation_aborted";
        err.body = result;
        throw err;
      }
      if (result && result.kind === "live_preview_drag_mutation") {
        return result;
      }
      return result;
    });
  }

  if (typeof window !== "undefined" && window.__HLM_PREVIEW_MUTATION_LIFECYCLE_TEST) {
    window.__HLM_TEST_dispatchHlmLivePreviewDrag = dispatchHlmLivePreviewDrag;
    window.__HLM_TEST_hlmPreviewDragStaleRebaseEligible = hlmPreviewDragStaleRebaseEligible;
    window.__HLM_TEST_hlmPreviewDragAttemptStaleRebase = hlmPreviewDragAttemptStaleRebase;
    window.__HLM_TEST_handleDrawingEvent = handleDrawingEvent;
    window.__HLM_TEST_mergeHlmNativeAmendOverlayAuthority = mergeHlmNativeAmendOverlayAuthority;
    window.__HLM_TEST_ensurePane = function (paneId, sym) {
      const symU = String(sym || state.symbol || "").toUpperCase();
      state.symbol = symU;
      state.selectedPane = paneId;
      if (!state.panes[paneId]) {
        state.panes[paneId] = {
          id: paneId,
          tf: "5m",
          symbol: symU,
          overlayPayloads: {},
          pendingOverlays: [],
        };
      }
      return state.panes[paneId];
    };
  }

  async function rollbackHedgePreviewDragChart(sym, revertPrice, drawingId) {
    if (revertPrice == null || revertPrice === "") return;
    const panes = panesForSymbol(sym);
    for (let i = 0; i < panes.length; i++) {
      const chart = api(panes[i]);
      if (!chart || !chart.patchOverlayPrice) continue;
      const did = drawingId || window.__HLM_REAL_HEDGE_SIM_DRAWING_ID;
      if (did) {
        try {
          chart.patchOverlayPrice(did + ":line", Number(revertPrice));
        } catch (e1) {
          /* ignore */
        }
        try {
          chart.patchOverlayPrice(did, Number(revertPrice));
        } catch (e2) {
          /* ignore */
        }
      }
      if (!did) {
        const setup = buildHlmHedgeBindingFromWindow().setup_id;
        const exitId = realHedgeExitOverlayId(setup);
        if (exitId) {
          try {
            chart.patchOverlayPrice(exitId, Number(revertPrice));
          } catch (e3) {
            /* ignore */
          }
        }
      }
    }
  }

  function mergeHlmEntryOverlayExclusivity(serverMerged, previousPending, sym) {
    const base = (serverMerged || []).slice();
    const rev = window.__HLM_ENTRY_COORDINATION_REVISION;
    if (rev && window.__HLM_LAST_OVERLAY_COORDINATION_REVISION && rev !== window.__HLM_LAST_OVERLAY_COORDINATION_REVISION) {
      window.__HLM_LAST_OVERLAY_COORDINATION_REVISION = rev;
    }
    const pending =
      window.__HLM_PENDING_ENTRY_SESSION === true ||
      window.__HLM_REAL_SESSION_ACTIVE === true ||
      window.__HLM_ENTRY_COORDINATION_ACTIVE === true;
    const hasReal = base.some(function (o) {
      return hlmOverlayExitKind(o) === "long_limit_real";
    });
    const wantGen = window.__HLM_ENTRY_LINK_GENERATION;
    const out = base.filter(function (o) {
      const kind = hlmOverlayExitKind(o);
      if (kind === "long_limit_prepared" && (pending || hasReal)) {
        return false;
      }
      if (kind === "long_limit_real" && wantGen != null) {
        const og = o.metadata && o.metadata.entry_order_link_generation;
        if (og != null && Number(og) !== Number(wantGen)) {
          return false;
        }
      }
      return true;
    });
    return mergeOverlaysKeepingInFlightHlines(out, previousPending || []);
  }

  window.__researchBumpHlmOverlayFetch = bumpHlmOverlayFetchGeneration;

  function hlmOrderRowTerminalForPush(row) {
    if (!row || typeof row !== "object") return false;
    const st = String(row.execution_status || row.exchange_status || row.order_status || "").toUpperCase();
    if (st === "FILLED" || st === "CANCELLED" || st === "CANCELED" || st === "REJECTED") return true;
    return row.filled === true || row.cancelled === true;
  }

  function hlmExitLegConfirmedPrice(legRow) {
    if (!legRow || typeof legRow !== "object") return null;
    return (
      legRow.exchange_confirmed_price ||
      legRow.confirmed_price ||
      legRow.native_confirmed_price ||
      legRow.trigger_price_exchange ||
      null
    );
  }

  function hlmFindOrderMapRowForOverlay(omap, o) {
    if (!o) return null;
    const meta = o.metadata || {};
    const kind = hlmOverlayExitKind(o);
    const oid = String(meta.order_id || meta.exchange_order_id || "");
    const refs = Object.keys(omap || {});
    if (kind === "hedge_close_25_real") {
      const ref = String(meta.live_line_ref || "");
      if (oid) {
        const key = refs.find(function (key) {
          const row = omap[key];
          return row &&
            String(row.order_id || "") === oid;
        });
        return key === undefined ? null : omap[key];
      }
      return ref && omap[ref] ? omap[ref] : null;
    }
    let matched = null;
    refs.forEach(function (ref) {
      const row = omap[ref];
      if (!row || typeof row !== "object") return;
      const ck = String(row.chart_kind || "");
      if (ck && ck === kind) matched = row;
      else if (oid && String(row.order_id || "") === oid) matched = row;
    });
    return matched;
  }

  function applyHlmEntryLineFromPushedState(symbol, body) {
    const sym = String(symbol || "").toUpperCase();
    if (!sym || !body) return;
    const proj = body.canonical_projection || {};
    const primary = proj.primary_entry || {};
    const sess = body.session || {};
    const pxRaw =
      primary.avg_entry_price ||
      sess.confirmed_entry_fill_price ||
      sess.entry_fill_price_exchange ||
      body.confirmed_entry_fill_price;
    if (pxRaw == null || String(pxRaw).trim() === "") return;
    const price = Number(pxRaw);
    if (!Number.isFinite(price)) return;
    const liveSetup =
      body.live_setup_id ||
      (window.__HLM_HEDGE_SETUP_ID && String(window.__HLM_HEDGE_SETUP_ID)) ||
      "";
    const setupBase = liveSetup ? String(liveSetup).replace(/-live$/, "") : "";
    const coin = sym.endsWith("USDT") ? sym.slice(0, -4) : sym;
    const positionIdx = primary.position_idx != null ? Number(primary.position_idx) : 1;
    const entryKind =
      positionIdx === 2 ? "short_entry_real" : "long_market_fill_real";
    panesForSymbol(sym).forEach(function (pane) {
      const prev = pane.pendingOverlays || [];
      let changed = false;
      const next = prev.map(function (o) {
        if (!o) return o;
        const kind = hlmOverlayExitKind(o);
        if (
          kind !== "long_limit_real" &&
          kind !== "long_limit_prepared" &&
          kind !== "long_market_fill_real" &&
          kind !== "short_entry_real"
        ) {
          return o;
        }
        if (kind === "long_market_fill_real" || kind === "short_entry_real") {
          if (!hlmPriceNumericEqual(o.price, price)) {
            changed = true;
            const clone = Object.assign({}, o, {
              price: price,
              axis_price_label: String(pxRaw),
            });
            if (clone.metadata) {
              clone.metadata = Object.assign({}, clone.metadata, {
                hlm_state_push_applied: true,
              });
            }
            return clone;
          }
          return o;
        }
        changed = true;
        const clone = Object.assign({}, o, { price: price });
        if (clone.metadata) {
          clone.metadata = Object.assign({}, clone.metadata, {
            confirmed_fill_price: String(pxRaw),
            hlm_state_push_applied: true,
          });
        }
        return clone;
      });
      const hasEntryKind = next.some(function (o) {
        return o && hlmOverlayExitKind(o) === entryKind;
      });
      if (
        !hasEntryKind &&
        body.real_session_active === true &&
        String(primary.resolution || "") === "confirmed" &&
        Number.isFinite(price) &&
        price > 0 &&
        primary.quantity != null &&
        String(primary.quantity).trim() !== "" &&
        setupBase
      ) {
        const qty = String(primary.quantity);
        const entryId = "hlm-exit:" + setupBase + ":" + entryKind;
        const isShort = entryKind === "short_entry_real";
        const label = isShort
          ? "SHORT ENTRY | " + qty + " " + coin
          : "LONG ENTRY | " + qty + " " + coin;
        const meta = {
          hlm_system: true,
          hlm_exit_kind: entryKind,
          hedge_setup_id: setupBase,
          owner: "HLM_LIVE_REAL",
          locked: true,
          draggable: false,
          position_qty: qty,
          representation: "position_reference",
          hlm_state_push_applied: true,
        };
        if (!isShort) {
          meta.hedge_action = "main_long_open";
          meta.live_line_ref = "live-entry";
          meta.limit_price = String(pxRaw);
          meta.execution_status = "FILLED";
          meta.pending_entry = false;
          meta.not_live_filled = false;
        } else {
          meta.entry_avg = String(pxRaw);
          if (sess.trade_generation != null) meta.trade_generation = sess.trade_generation;
        }
        next.push({
          id: entryId,
          type: "line",
          kind: "horizontal",
          symbol: sym,
          price: price,
          label_text: label,
          axis_price_label: String(pxRaw),
          style: {
            color: isShort ? "#c62828" : "#2e7d32",
            width: 2,
            line_style: "solid",
            opacity: 1,
          },
          visible: true,
          metadata: meta,
        });
        changed = true;
      }
      if (changed) syncOverlays(pane, next);
    });
  }

  function applyHlmChartsFromPushedState(symbol, body, pushMeta) {
    pushMeta = pushMeta || null;
    const mergePerf0 =
      typeof performance !== "undefined" && performance.now ? performance.now() : null;
    applyHlmEntryLineFromPushedState(symbol, body);
    const sym = String(symbol || "").toUpperCase();
    if (!sym || !body) return;
    if (!body.real_session_active && !body.pending_entry_session_active) {
      panesForSymbol(sym).forEach(function (pane) {
        const prev = pane.pendingOverlays || [];
        const next = prev.filter(function (o) {
          if (!o) return false;
          const kind = hlmOverlayExitKind(o);
          if (kind === "long_tp" || kind === "short_sl") return false;
          return kind.indexOf("_real") < 0;
        });
        if (next.length !== prev.length) syncOverlays(pane, next, pushMeta);
      });
      if (mergePerf0 != null && pushMeta) {
        hlmChartPriceDiagEmit("hlm_overlay_push_merge_timing", Object.assign({}, pushMeta, {
          symbol: sym,
          overlay_push_merge_duration_ms:
            Math.round((performance.now() - mergePerf0) * 1000) / 1000,
          session_cleared: true,
        }));
      }
      return;
    }
    const sess = body.session || {};
    const omap = sess.order_map || {};
    const legs = sess.exit_legs || {};
    const liveSetup =
      body.live_setup_id ||
      (window.__HLM_HEDGE_SETUP_ID && String(window.__HLM_HEDGE_SETUP_ID)) ||
      "";
    const setupBase = liveSetup ? String(liveSetup).replace(/-live$/, "") : "";
    panesForSymbol(sym).forEach(function (pane) {
      let next = (pane.pendingOverlays || []).slice();
      let changed = false;
      next = next
        .map(function (o) {
          if (!o) return o;
          const meta = o.metadata || {};
          const kind = hlmOverlayExitKind(o);
          const matched = hlmFindOrderMapRowForOverlay(omap, o);
          if (matched && hlmOrderRowTerminalForPush(matched)) {
            changed = true;
            return null;
          }
          if (matched) {
            const pxRaw = matched.confirmed_trigger_price || matched.trigger_price_exchange;
            if (pxRaw != null && String(pxRaw).trim() !== "") {
              const n = Number(pxRaw);
              if (Number.isFinite(n) && !hlmPriceNumericEqual(o.price, n)) {
                changed = true;
                return hlmPatchOverlayNativeAmendPrice(
                  o,
                  n,
                  { exitKind: kind, orderId: String(meta.order_id || "") },
                  { hlm_state_push_applied: true }
                );
              }
            }
          }
          if (kind === "long_tp" || kind === "short_sl") {
            const legPx = hlmExitLegConfirmedPrice(legs[kind]);
            if (legPx != null) {
              const n = Number(legPx);
              if (Number.isFinite(n) && !hlmPriceNumericEqual(o.price, n)) {
                changed = true;
                return hlmPatchOverlayNativeAmendPrice(o, n, { exitKind: kind }, { hlm_state_push_applied: true });
              }
            }
          }
          return o;
        })
        .filter(function (o) {
          return o != null;
        });
      Object.keys(omap).forEach(function (ref) {
        const row = omap[ref];
        if (!row || hlmOrderRowTerminalForPush(row)) return;
        const ck = String(row.chart_kind || "");
        if (!ck || ck.indexOf("_real") < 0) return;
        const exists = next.some(function (o) {
          if (hlmOverlayExitKind(o) !== ck) return false;
          if (ck !== "hedge_close_25_real") return true;
          const meta = o.metadata || {};
          const oid = String(meta.order_id || meta.exchange_order_id || "");
          return oid
            ? oid === String(row.order_id || "")
            : String(meta.live_line_ref || "") === String(ref);
        });
        if (exists) return;
        const pxRaw = row.confirmed_trigger_price || row.trigger_price_exchange;
        if (pxRaw == null || String(pxRaw).trim() === "") return;
        const n = Number(pxRaw);
        if (!Number.isFinite(n)) return;
        const overlayId = setupBase
          ? "hlm-exit:" + setupBase + ":" +
            (ck === "hedge_close_25_real" ? ref + ":" : "") + ck
          : "hlm-push:" + ref;
        const ha = String(row.hedge_action || "");
        next.push({
          id: overlayId,
          type: "line",
          kind: "horizontal",
          symbol: sym,
          price: n,
          axis_price_label: String(pxRaw),
          style: {
            color: HLM_OPT_COLORS[ha] || "#e53935",
            width: 2,
            line_style: "solid",
            opacity: 1,
          },
          visible: true,
          metadata: {
            hlm_exit_kind: ck,
            hlm_system: true,
            owner: "HLM_LIVE_REAL",
            order_id: row.order_id || "",
            hedge_action: ha,
            live_line_ref: ref,
            exchange_order_id: row.order_id || "",
            hlm_state_push_applied: true,
          },
        });
        changed = true;
      });
      if (changed) {
        next = mergeHlmHedgeOverlayExclusivity(next, sym);
        next = mergeHlmPartialTpOverlayExclusivity(next, sym);
        syncOverlays(pane, next, pushMeta);
      }
    });
    if (mergePerf0 != null && pushMeta) {
      hlmChartPriceDiagEmit("hlm_overlay_push_merge_timing", Object.assign({}, pushMeta, {
        symbol: sym,
        overlay_push_merge_duration_ms:
          Math.round((performance.now() - mergePerf0) * 1000) / 1000,
        session_cleared: false,
      }));
    }
  }

  window.__researchApplyHlmChartsFromPushedState = applyHlmChartsFromPushedState;
  window.__researchApplyHlmEntryLineFromPushedState = applyHlmChartsFromPushedState;

  function purgeHlmRealEntryOverlays(symbol, opts) {
    opts = opts || {};
    const sym = String(symbol || "").toUpperCase();
    const wantOid = opts.order_id ? String(opts.order_id) : "";
    const wantGen = opts.entry_order_link_generation;
    bumpHlmOverlayFetchGeneration(sym);
    panesForSymbol(sym).forEach(function (pane) {
      const chart = api(pane);
      if (chart && chart.purgeHlmExitKind) {
        try {
          chart.purgeHlmExitKind("long_limit_real", wantGen != null ? wantGen : null);
        } catch (e) {
          /* parent still syncs payloads below */
        }
      }
      const prev = pane.pendingOverlays || [];
      const next = prev.filter(function (o) {
        if (!o) return false;
        const kind = hlmOverlayExitKind(o);
        if (kind === "long_limit_prepared" && wantGen != null) {
          const pg = o.metadata && o.metadata.entry_order_link_generation;
          if (pg != null && Number(pg) === Number(wantGen)) return false;
        }
        if (kind !== "long_limit_real") return true;
        const meta = o.metadata || {};
        const og = meta.entry_order_link_generation;
        if (wantGen != null && og != null && Number(og) !== Number(wantGen)) return true;
        if (wantOid && String(meta.order_id || meta.exchange_order_id || "") !== wantOid) return true;
        if (!wantOid && wantGen == null) return false;
        return false;
      });
      syncOverlays(pane, next);
    });
    if (typeof window.__researchApplyHlmEntryCoordination === "function") {
      window.__researchApplyHlmEntryCoordination({
        pending_entry_session_active: false,
        real_session_active: false,
        entry_coordination_active: false,
        entry_order_link_generation: wantGen,
      });
    }
  }

  window.__researchPurgeHlmRealEntryOverlays = purgeHlmRealEntryOverlays;

  function applyOptimisticHlinePlacement(symbol, price) {
    state._hlineOptSeq = (state._hlineOptSeq || 0) + 1;
    const drawingId = "d-opt-" + Date.now() + "-" + state._hlineOptSeq;
    const style = drawingStyleForOptimistic();
    const overlay = buildOptimisticHlineOverlay(drawingId, symbol, price, style);
    const t0 = typeof performance !== "undefined" ? performance.now() : Date.now();
    const panes = panesForSymbol(symbol);
    panes.forEach(function (pane) {
      syncOverlays(pane, mergeUserDrawingOverlay(pane, overlay));
    });
    return { drawingId: drawingId, symbol: symbol, price: price, panes: panes, t0: t0 };
  }

  function reconcileOptimisticHline(optimistic, selectedId, snapStyle) {
    if (!optimistic || !selectedId) return;
    const style = drawingStyleForOptimistic(snapStyle);
    const optOverlayId = optimistic.drawingId + ":line";
    optimistic.panes.forEach(function (pane) {
      let list = (pane.pendingOverlays || []).map(function (o) {
        if (!o) return o;
        if (o.id === optOverlayId) {
          const meta = Object.assign({}, o.metadata, {
            drawing_id: selectedId,
            selected: true,
            optimistic: false,
          });
          return Object.assign({}, o, {
            metadata: meta,
            style: {
              color: style.color,
              line_style: style.line_style || "solid",
              width: style.width,
              opacity: style.opacity != null ? style.opacity : 1,
            },
          });
        }
        if (o.metadata && o.metadata.drawing_type === "hline" && o.metadata.drawing_id !== selectedId) {
          const meta = Object.assign({}, o.metadata, { selected: false });
          return Object.assign({}, o, { metadata: meta });
        }
        return o;
      });
      syncOverlays(pane, list);
    });
  }

  function rollbackOptimisticHline(optimistic) {
    if (!optimistic) return;
    const oid = optimistic.drawingId + ":line";
    optimistic.panes.forEach(function (pane) {
      const list = (pane.pendingOverlays || []).filter(function (o) {
        if (!o) return false;
        if (o.id === oid) return false;
        const did = o.metadata && o.metadata.drawing_id;
        return did !== optimistic.drawingId;
      });
      syncOverlays(pane, list);
    });
  }

  function isOptimisticHlmDrawingId(drawingId) {
    return String(drawingId || "").indexOf("d-opt-") === 0;
  }

  function ensureHlinePersistRegistry() {
    if (!state._hlinePersistByClientId) state._hlinePersistByClientId = Object.create(null);
    if (!state._hlmAssignDeferredByClientId) state._hlmAssignDeferredByClientId = Object.create(null);
  }

  function beginHlinePersistForClient(clientDrawingId) {
    ensureHlinePersistRegistry();
    var existing = state._hlinePersistByClientId[clientDrawingId];
    if (existing && existing.promise) return existing;
    var resolvers = {};
    var promise = new Promise(function (resolve, reject) {
      resolvers.resolve = resolve;
      resolvers.reject = reject;
    });
    var entry = {
      promise: promise,
      resolve: resolvers.resolve,
      reject: resolvers.reject,
      serverId: null,
    };
    state._hlinePersistByClientId[clientDrawingId] = entry;
    state._pendingHlinePersist = promise;
    state._pendingHlinePersistClientId = clientDrawingId;
    return entry;
  }

  function completeHlinePersistForClient(clientDrawingId, serverId) {
    ensureHlinePersistRegistry();
    var entry = state._hlinePersistByClientId[clientDrawingId];
    if (entry) {
      entry.serverId = String(serverId);
      if (entry.resolve) entry.resolve(String(serverId));
      delete state._hlinePersistByClientId[clientDrawingId];
    }
    if (state._pendingHlinePersistClientId === clientDrawingId) {
      state._pendingHlinePersist = null;
      state._pendingHlinePersistClientId = null;
    }
    void flushDeferredHlmAssignForClient(clientDrawingId, String(serverId));
  }

  function failHlinePersistForClient(clientDrawingId, err) {
    ensureHlinePersistRegistry();
    var entry = state._hlinePersistByClientId[clientDrawingId];
    if (entry && entry.reject) entry.reject(err || new Error("hline_persist_failed"));
    delete state._hlinePersistByClientId[clientDrawingId];
    var deferred = state._hlmAssignDeferredByClientId[clientDrawingId];
    if (deferred && !deferred.dispatched) {
      delete state._hlmAssignDeferredByClientId[clientDrawingId];
      setStatus("Horizontale Linie: Speichern fehlgeschlagen — Zuweisung abgebrochen", "error");
    }
    if (state._pendingHlinePersistClientId === clientDrawingId) {
      state._pendingHlinePersist = null;
      state._pendingHlinePersistClientId = null;
    }
  }

  async function resolveServerDrawingIdForClient(clientDrawingId, overlayId, sym) {
    ensureHlinePersistRegistry();
    var entry = state._hlinePersistByClientId[clientDrawingId];
    if (entry && entry.serverId) return String(entry.serverId);
    if (entry && entry.promise) {
      try {
        var id = await entry.promise;
        if (id && !isOptimisticHlmDrawingId(String(id))) return String(id);
      } catch (persistErr) {
        /* fall through */
      }
    }
    var resolved = drawingIdFromHlmOverlay(overlayId, sym);
    if (resolved && !isOptimisticHlmDrawingId(resolved)) return resolved;
    return "";
  }

  function queueDeferredHlmAssign(clientDrawingId, req) {
    ensureHlinePersistRegistry();
    if (state._hlmAssignDeferredByClientId[clientDrawingId]) return;
    state._hlmAssignDeferredByClientId[clientDrawingId] = {
      req: req,
      enqueued_at: Date.now(),
      dispatched: false,
    };
  }

  async function flushDeferredHlmAssignForClient(clientDrawingId, serverId) {
    ensureHlinePersistRegistry();
    var deferred = state._hlmAssignDeferredByClientId[clientDrawingId];
    if (!deferred || deferred.dispatched) return;
    deferred.dispatched = true;
    delete state._hlmAssignDeferredByClientId[clientDrawingId];
    var req = Object.assign({}, deferred.req, { drawing_id: serverId });
    if (
      window.HlmHedgeManager &&
      typeof window.HlmHedgeManager.executeAssignRequest === "function"
    ) {
      await window.HlmHedgeManager.executeAssignRequest(req, { origin: "deferred_persist" });
    }
  }

  async function prepareHlmAssign(payload) {
    await awaitPendingToolSync();
    const sym = focusSymbolForResearch();
    let drawingId = String((payload && payload.drawing_id) || "");
    const overlayId = String((payload && payload.overlay_id) || "");
    if (!drawingId && overlayId) {
      drawingId = drawingIdFromHlmOverlay(overlayId, sym) || drawingId;
    }
    if (isOptimisticHlmDrawingId(drawingId)) {
      ensureHlinePersistRegistry();
      var persistInflight = state._hlinePersistByClientId[drawingId];
      if (persistInflight && persistInflight.promise && !persistInflight.serverId) {
        var prepReq = {
          drawing_id: drawingId,
          overlay_id: overlayId || null,
          hedge_action: payload.hedge_action,
          trigger_direction: payload.trigger_direction || null,
        };
        queueDeferredHlmAssign(drawingId, prepReq);
        return {
          mode: "deferred",
          client_drawing_id: drawingId,
          message: "Zuweisung wird nach dem Speichern der Linie automatisch ausgeführt …",
        };
      }
      const serverId = await resolveServerDrawingIdForClient(drawingId, overlayId, sym);
      if (serverId) {
        drawingId = serverId;
      } else if (overlayId) {
        const panes = panesForSymbol(sym);
        const pane = panes.length ? panes[0] : null;
        if (pane) {
          const hitBody = {
            type: "hit",
            overlay_id: overlayId,
            pane_id: pane.id || "pane-0",
            symbol: paneSymbol(pane) || sym,
            timeframe: pane.tf || "5m",
          };
          const snap = await sendJson("/api/research/drawings/event", "POST", hitBody);
          if (snap && snap.success !== false && snap.selected_id) {
            drawingId = String(snap.selected_id);
          }
        }
      }
    }
    if (isOptimisticHlmDrawingId(drawingId)) {
      const err = new Error("drawing_not_persisted");
      err.code = "drawing_not_persisted";
      throw err;
    }
    payload.drawing_id = drawingId;
    if (overlayId) payload.overlay_id = overlayId;
    return { mode: "ready", payload: payload };
  }

  function drawingIdFromHlmOverlay(overlayId, symbol) {
    if (!overlayId) return "";
    const oid = String(overlayId);
    let found = "";
    panesForSymbol(symbol || focusSymbolForResearch()).forEach(function (pane) {
      (pane.pendingOverlays || []).forEach(function (o) {
        if (!o || String(o.id || "") !== oid) return;
        const did = o.metadata && o.metadata.drawing_id;
        if (did) found = String(did);
      });
    });
    return found;
  }

  async function awaitHlmAssignReady(payload) {
    const prep = await prepareHlmAssign(payload);
    if (prep.mode === "deferred") {
      const err = new Error("assign_deferred_until_persist");
      err.code = "assign_deferred_until_persist";
      err.deferred = true;
      err.client_drawing_id = prep.client_drawing_id;
      err.message = prep.message;
      throw err;
    }
    return prep.payload;
  }

  var HLM_OPT_ACTION_LABELS = {
    hedge_open_50: "HEDGE OPEN 50%",
    hedge_close_25: "HEDGE CLOSE 25%",
    hedge_close_rest: "HEDGE CLOSE REST",
    re_hedge_50: "RE-HEDGE 50%",
    initial_long_tp: "Initial Take Profit",
    combined_tp: "COMBINED TP",
    emergency_exit: "EMERGENCY EXIT",
  };

  var HLM_OPT_COLORS = {
    hedge_open_50: "#e53935",
    hedge_close_25: "#ff9800",
    hedge_close_rest: "#43a047",
    re_hedge_50: "#9c27b0",
    initial_long_tp: "#1565c0",
    combined_tp: "#9c27b0",
    emergency_exit: "#8b0000",
  };

  function applyOptimisticHlmAssign(req) {
    const drawingId = req && req.drawing_id;
    const action = req && req.hedge_action;
    if (!drawingId || !action) return null;
    const sym = focusSymbolForResearch();
    const dir = (req.trigger_direction || "down").toLowerCase() === "up" ? "up" : "down";
    const arrow = dir === "up" ? "↑" : "↓";
    const label = (HLM_OPT_ACTION_LABELS[action] || action) + " " + arrow;
    const color = HLM_OPT_COLORS[action] || "#e53935";
    const snapshots = [];
    panesForSymbol(sym).forEach(function (pane) {
      const prev = (pane.pendingOverlays || []).map(function (o) {
        return o ? JSON.parse(JSON.stringify(o)) : o;
      });
      snapshots.push({ pane: pane, prev: prev });
      const next = (pane.pendingOverlays || []).map(function (o) {
        if (!o || o.type !== "line") return o;
        const meta = o.metadata || {};
        if (String(meta.drawing_id || "") !== String(drawingId)) return o;
        const nmeta = Object.assign({}, meta, {
          hedge_action: action,
          trigger_direction: dir,
          hlm_pending_assign: true,
          hlm_system: true,
        });
        return Object.assign({}, o, {
          metadata: nmeta,
          style: Object.assign({}, o.style || {}, { color: color, width: Math.max(2, Number((o.style || {}).width) || 1) }),
          hlm_tag_text: label,
          axis_price_label: label,
        });
      });
      syncOverlays(pane, next);
    });
    return function rollbackOptimisticHlmAssign() {
      snapshots.forEach(function (row) {
        syncOverlays(row.pane, row.prev);
      });
    };
  }

  function focusSymbolForResearch() {
    if (typeof window.__researchHlmFocusSymbol === "function") {
      return String(window.__researchHlmFocusSymbol() || "").toUpperCase();
    }
    const el = document.getElementById("researchSymbol");
    return el && el.value ? String(el.value).toUpperCase() : "";
  }

  function syncOverlays(pane, payloads, pushMeta) {
    pushMeta = pushMeta || null;
    const syncPerf0 =
      typeof performance !== "undefined" && performance.now ? performance.now() : null;
    const chart = api(pane);
    const list = payloads || [];
    pane.pendingOverlays = list;
    const symDiag = paneSymbol(pane);
    const paneIdDiag = pane && pane.id ? pane.id : null;
    const diagRowsIn = hlmHlinePriceTraceRows(list);
    const diagMeta = pushMeta
      ? Object.assign(
          {
            state_push_seq: pushMeta.state_push_seq,
            state_revision: pushMeta.state_revision,
            pushed_at: pushMeta.pushed_at,
            delivery: pushMeta.delivery,
            trade_generation: pushMeta.trade_generation,
          },
          pushMeta
        )
      : null;
    if (diagRowsIn.length) {
      hlmChartPriceDiagEmit(
        "hlm_overlay_sync_input",
        Object.assign(
          {
            symbol: symDiag,
            pane_id: paneIdDiag,
            hlm_hline_prices: diagRowsIn,
            prev_overlay_payload_prices: hlmHlinePriceTraceRows(
              Object.keys(pane.overlayPayloads || {}).map(function (k) {
                return pane.overlayPayloads[k];
              })
            ),
          },
          diagMeta || {}
        )
      );
    }
    /* P283_BEGIN */
    try {
      p283PartialTpTrace("frontend_sync_input", list, {
        symbol: symDiag,
        pane_id: paneIdDiag,
        state_push_seq: pushMeta && pushMeta.state_push_seq,
        state_revision: pushMeta && pushMeta.state_revision,
        delivery: pushMeta && pushMeta.delivery
      }, Object.values(pane.overlayPayloads || {}));
    } catch (_) { /* passive */ }
    /* P283_END */
    if (!chart) {
      return;
    }
    const laneList = filterOverlaysForOperatorUiMode(list);
    const chartList =
      SC_HELPERS && SC_HELPERS.filterOverlaysForChartRender
        ? SC_HELPERS.filterOverlaysForChartRender(laneList, pane, chart)
        : laneList;
    /* P283_BEGIN */
    p283PartialTpTrace(
      "frontend_render_selection", chartList,
      {symbol: symDiag, pane_id: paneIdDiag},
      list
    );
    /* P283_END */
    const wanted = {};
    chartList.forEach(function (p) {
      if (p && p.id) wanted[p.id] = p;
    });
    const prev = pane.overlayPayloads || {};
    let removeCount = 0;
    Object.keys(prev).forEach(function (id) {
      if (!wanted[id]) {
        removeCount += 1;
        if (diagRowsIn.length && diagMeta) {
          hlmChartPriceDiagEmit(
            "hlm_overlay_sync_operation",
            Object.assign({}, diagMeta, {
              symbol: symDiag,
              pane_id: paneIdDiag,
              overlay_id: id,
              operation: "overlay_update_requested",
              update_kind: "remove",
              order_kind: (prev[id] && (prev[id].metadata || {}).hlm_exit_kind) || null,
            })
          );
        }
        /* P283_BEGIN */
        p283PartialTpTrace("frontend_remove_requested", [prev[id]], {
          symbol: symDiag, pane_id: paneIdDiag
        });
        /* P283_END */
        chart.removeOverlay(id);
      }
    });
    Object.keys(wanted).forEach(function (id) {
      const wantedRows = hlmHlinePriceTraceRows([wanted[id]], 1);
      const prevOv = prev[id];
      const prevPrice = prevOv
        ? prevOv.price != null
          ? prevOv.price
          : prevOv.end_price
        : null;
      const incomingPrice =
        wanted[id].price != null ? wanted[id].price : wanted[id].end_price;
      if (!prev[id]) {
        if (wantedRows.length) {
          hlmChartPriceDiagEmit(
            "hlm_overlay_sync_operation",
            Object.assign({}, diagMeta || {}, {
              symbol: symDiag,
              pane_id: paneIdDiag,
              overlay_id: id,
              operation: "overlay_update_requested",
              update_kind: "add",
              order_kind: wantedRows[0] && wantedRows[0].hlm_exit_kind,
              incoming_price: incomingPrice,
              prev_price: null,
              render_boundary: "chart_addOverlay_call_not_browser_paint",
            })
          );
        }
        /* P283_BEGIN */
        p283PartialTpTrace("frontend_add_requested", [wanted[id]], {
          symbol: symDiag, pane_id: paneIdDiag
        });
        /* P283_END */
        chart.addOverlay(wanted[id]);
      } else if (overlayFingerprintForSync(prev[id]) !== overlayFingerprintForSync(wanted[id])) {
        if (wantedRows.length) {
          hlmChartPriceDiagEmit(
            "hlm_overlay_sync_operation",
            Object.assign({}, diagMeta || {}, {
              symbol: symDiag,
              pane_id: paneIdDiag,
              overlay_id: id,
              operation: "overlay_update_requested",
              update_kind: "update",
              order_kind: wantedRows[0] && wantedRows[0].hlm_exit_kind,
              incoming_price: incomingPrice,
              prev_price: prevPrice,
              fingerprint_changed: true,
              render_boundary: "chart_updateOverlay_call_not_browser_paint",
            })
          );
        }
        /* P283_BEGIN */
        p283PartialTpTrace("frontend_update_requested", [wanted[id]], {
          symbol: symDiag, pane_id: paneIdDiag
        });
        /* P283_END */
        chart.updateOverlay(wanted[id]);
      } else if (wantedRows.length) {
        hlmChartPriceDiagEmit(
          "hlm_overlay_sync_operation",
          Object.assign({}, diagMeta || {}, {
            symbol: symDiag,
            pane_id: paneIdDiag,
            overlay_id: id,
            operation: "overlay_update_skipped_unchanged_fingerprint",
            order_kind: wantedRows[0] && wantedRows[0].hlm_exit_kind,
            incoming_price: incomingPrice,
            prev_price: prevPrice,
            fingerprint_changed: false,
          })
        );
      }
    });
    pane.overlayPayloads = wanted;
    if (diagRowsIn.length && syncPerf0 != null) {
      hlmChartPriceDiagEmit(
        "hlm_overlay_sync_timing",
        Object.assign({}, diagMeta || {}, {
          symbol: symDiag,
          pane_id: paneIdDiag,
          sync_overlays_duration_ms: Math.round((performance.now() - syncPerf0) * 1000) / 1000,
          overlay_add_update_remove_ops: Object.keys(wanted).length + removeCount,
          render_boundary: "chart_library_calls_complete_not_browser_paint",
        })
      );
    }
    if (chart.layoutOverlays) {
      const v2OnChart = SC_HELPERS && SC_HELPERS.countLiveMicroLldV2Overlays
        ? SC_HELPERS.countLiveMicroLldV2Overlays(chartList)
        : 0;
      const eodOnChart =
        SC_HELPERS && SC_HELPERS.isExactOriginDensityOverlay
          ? chartList.some(function (p) {
            return SC_HELPERS.isExactOriginDensityOverlay(p);
          })
          : false;
      const eodCanvasOn =
        exactOriginDensityCanvasEnabled() &&
        exactOriginEnabledForPane(pane) &&
        pane.exactOriginSegmentCache &&
        pane.exactOriginSegmentCache.segments &&
        pane.exactOriginSegmentCache.segments.length;
      if (v2OnChart > 0 || eodOnChart || eodCanvasOn || Object.keys(wanted).length > 120) {
        pane._suppressOverlayViewportFeedback = true;
        try {
          chart.layoutOverlays();
        } finally {
          pane._suppressOverlayViewportFeedback = false;
        }
      }
    }
  }

  function scheduleLiveMicroLldV2ViewportSync(pane) {
    if (!pane || !SC_HELPERS) return;
    const v2On = liveMicroLldV2Enabled() && paneSupportsLiveMicroLldV2(pane);
    const chOn = liveMicroLldV2ChTestEnabled() && paneSupportsLiveMicroLldV2ChTest(pane);
    const histOn =
      historicalLmv2PoolsEnabled() &&
      !exactOriginDensityEnabled() &&
      paneSupportsHistoricalLmv2(pane);
    const eodOn =
      exactOriginEnabledForPane(pane) &&
      window.PD1ExactOriginResearch &&
      PD1ExactOriginResearch.paneSupports(pane);
    if (!v2On && !chOn && !histOn && !eodOn) return;
    if (histOn) scheduleHistoricalLmv2ViewportLoad(pane);
    if (!v2On && !chOn) return;
    if (!SC_HELPERS.liveMicroLldV2NeedsViewportChartSync(pane.pendingOverlays || [])) return;
    if (pane.liveMicroLldV2ViewportTimer) clearTimeout(pane.liveMicroLldV2ViewportTimer);
    pane.liveMicroLldV2ViewportTimer = setTimeout(function () {
      pane.liveMicroLldV2ViewportTimer = null;
      syncOverlays(pane, pane.pendingOverlays || []);
    }, 200);
  }

  function scheduleHistoricalLmv2ViewportLoad(pane) {
    if (!pane || exactOriginDensityEnabled() || !historicalLmv2PoolsEnabled() || !paneSupportsHistoricalLmv2(pane)) return;
    const pl = state.historicalLmv2Preload || {};
    if (historicalLmv2PreloadedStaticEnabled() && pl.status === "LOADING") return;
    if (historicalLmv2PreloadReady()) {
      if (pane.historicalLmv2ViewportTimer) clearTimeout(pane.historicalLmv2ViewportTimer);
      pane.historicalLmv2ViewportTimer = setTimeout(function () {
        pane.historicalLmv2ViewportTimer = null;
        renderHistoricalLmv2Preloaded(pane, { viewport: true }).catch(function (err) {
          if (!(err && err.name === "AbortError")) {
            try { console.warn("[research] historical-lmv2 preload viewport", err); } catch (e) { /* ignore */ }
          }
        });
      }, VP_DEBOUNCE_MS);
      return;
    }
    if (historicalLmv2UseStaticLazyPath()) {
      if (!pane || !historicalLmv2PoolsEnabled() || !paneSupportsHistoricalLmv2(pane)) return;
      if (state.historicalLmv2StaticInflight) return;
      if (pane.historicalLmv2ViewportTimer) clearTimeout(pane.historicalLmv2ViewportTimer);
      pane.historicalLmv2ViewportTimer = setTimeout(function () {
        pane.historicalLmv2ViewportTimer = null;
        if (state.historicalLmv2StaticInflight) return;
        refreshHistoricalLmv2StaticTimeline(pane, { viewport: true, gen: state.loadGen }).catch(function (err) {
          if (!(err && err.name === "AbortError")) {
            try { console.warn("[research] historical-lmv2 static viewport", err); } catch (e) { /* ignore */ }
          }
        });
      }, VP_DEBOUNCE_MS);
      return;
    }
    if (!pane || !historicalLmv2PoolsEnabled() || !paneSupportsHistoricalLmv2(pane)) return;
    if (pane.historicalLmv2ViewportTimer) clearTimeout(pane.historicalLmv2ViewportTimer);
    pane.historicalLmv2ViewportTimer = setTimeout(function () {
      pane.historicalLmv2ViewportTimer = null;
      refreshHistoricalLmv2(pane, { viewport: true, gen: state.loadGen }).catch(function (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] historical-lmv2 viewport", err); } catch (e) { /* ignore */ }
        }
      });
    }, VP_DEBOUNCE_MS);
  }

  function scannerPoolsCommonEnabled() {
    const cb = $("researchIndScannerPoolsCommon");
    return !!(cb && cb.checked);
  }

  function causalLldLandscapeEnabled() {
    const cb = $("researchIndCausalLldLandscape");
    return !!(cb && cb.checked);
  }

  function liveMicroLldV2Enabled() {
    const cb = $("researchIndLiveMicroLldV2");
    return !!(cb && cb.checked);
  }

  function liveMicroLldV2ChTestEnabled() {
    const cb = $("researchIndLiveMicroLldV2ChTest");
    return !!(cb && cb.checked);
  }

  function liveMicroLldV2ChCompareEnabled() {
    const cb = $("researchLiveMicroV2ChCompare");
    return !!(cb && cb.checked);
  }

  function historicalLmv2PoolsEnabled() {
    const cb = $("researchIndHistoricalLmv2Pools");
    return !!(cb && cb.checked);
  }

  function exactOriginDensityEnabled() {
    if (!window.PD1ExactOriginResearch) return false;
    if (isMultiManualMode()) return anyPaneExactOriginEnabled();
    return !!PD1ExactOriginResearch.isEnabled();
  }

  const EXACT_ORIGIN_CANVAS_FLAG_KEY = "phase6xt_eod_density_canvas_v1";

  function exactOriginDensityCanvasEnabled() {
    try {
      return localStorage.getItem(EXACT_ORIGIN_CANVAS_FLAG_KEY) !== "0";
    } catch (e) {
      return true;
    }
  }

  /** Re-push cached exact-origin canvas segments after iframe/chart or overlay sync. */
  function repaintExactOriginDensityFromCache(pane) {
    if (
      !exactOriginEnabledForPane(pane) ||
      !window.PD1ExactOriginResearch ||
      !PD1ExactOriginResearch.paneSupports(pane) ||
      !PD1ExactOriginResearch.repaintPaneFromCache
    ) {
      return false;
    }
    return PD1ExactOriginResearch.repaintPaneFromCache(pane);
  }

  function repaintExactOriginDensityAllVisiblePanes() {
    if (!window.PD1ExactOriginResearch) return;
    visibleIds().forEach(function (pid) {
      const pane = state.panes[pid];
      if (pane && exactOriginEnabledForPane(pane)) repaintExactOriginDensityFromCache(pane);
    });
  }

  function historicalLmv2ActiveEnabled() {
    const cb = $("researchIndHistoricalLmv2Active");
    return cb ? !!cb.checked : true;
  }

  function historicalLmv2RemainingEnabled() {
    const cb = $("researchIndHistoricalLmv2Remaining");
    return !!(cb && cb.checked);
  }

  function historicalLmv2StaticTimelineEnabled() {
    const cb = $("researchIndHistoricalLmv2StaticTimeline");
    return !!(cb && cb.checked && historicalLmv2PoolsEnabled());
  }

  function historicalLmv2PreloadedStaticEnabled() {
    const cb = $("researchIndHistoricalLmv2PreloadedStatic");
    return !!(cb && cb.checked && historicalLmv2StaticTimelineEnabled());
  }

  function historicalLmv2PreloadReady() {
    const pl = state.historicalLmv2Preload || {};
    const histPdNow = historicalLmv2HistoricalPoolDetail();
    return !!(
      historicalLmv2PreloadedStaticEnabled() &&
      pl.status === "READY" &&
      pl.mergedZones &&
      pl.range &&
      pl.poolDetail === histPdNow &&
      (pl.pdSwitchSerial == null || pl.pdSwitchSerial === (state.historicalLmv2PdSwitchSerial || 0))
    );
  }

  /** Static lazy (5O) when static timeline is on and preload (5P) is not READY. */
  function historicalLmv2UseStaticLazyPath() {
    if (!historicalLmv2StaticTimelineEnabled()) return false;
    if (!historicalLmv2PreloadedStaticEnabled()) return true;
    return !historicalLmv2PreloadReady();
  }

  function historicalLmv2HistoricalPoolDetail() {
    const el = document.querySelector('input[name="researchHistoricalLmv2PoolDetail"]:checked');
    const n = el ? parseInt(el.value, 10) : 10;
    return n === 1 || n === 5 || n === 10 ? n : 10;
  }

  function historicalLmv2StaticResponseOk(body, expectedPd, pdSerialAtStart) {
    if (pdSerialAtStart !== (state.historicalLmv2PdSwitchSerial || 0)) return false;
    if (!body || body.success === false) return false;
    const pdRaw =
      body.pool_detail != null
        ? body.pool_detail
        : body.historical_pd_contract && body.historical_pd_contract.pool_detail;
    const pd = parseInt(pdRaw, 10);
    return pd === expectedPd;
  }

  function invalidateHistoricalLmv2CachesForPdSwitch() {
    state.historicalLmv2RefreshToken = (state.historicalLmv2RefreshToken || 0) + 1;
    state.historicalLmv2StaticLoadSerial = (state.historicalLmv2StaticLoadSerial || 0) + 1;
    state.historicalLmv2PdSwitchSerial = (state.historicalLmv2PdSwitchSerial || 0) + 1;
    state.historicalLmv2Cache = {};
    state.historicalLmv2ChunkStore = { chunks: {}, order: [] };
    state.historicalLmv2StaticBody = null;
    state.historicalLmv2StaticCache = { windows: {}, order: [] };
    resetHistoricalLmv2Preload(true);
  }

  function staticTimelineCacheEvictHook(dropKey) {
    const pl = state.historicalLmv2Preload;
    if (!pl || pl.status !== "READY" || !pl.pinKeys || !pl.pinKeys[dropKey]) return;
    pl.status = "INCOMPLETE";
    pl.mergedZones = null;
    pl.invalidateReason = "cache_evict";
    updateHistoricalLmv2PreloadHint();
  }

  function touchStaticTimelineCacheEntry(cache, cacheKey, entry, pinKeys) {
    const opts = { onEvict: staticTimelineCacheEvictHook };
    if (pinKeys) opts.pinKeys = pinKeys;
    SC_HELPERS.touchStaticTimelineCache(cache, cacheKey, entry, opts);
  }

  function resetHistoricalLmv2Preload(hard) {
    const prev = state.historicalLmv2Preload || {};
    state.historicalLmv2Preload = {
      status: hard ? "idle" : prev.status === "LOADING" ? "CANCELLED" : "idle",
      bundleKey: null,
      range: null,
      windows: [],
      pinKeys: {},
      mergedZones: null,
      loadSerial: (prev.loadSerial || 0) + 1,
      cancelRequested: false,
      windowsLoaded: 0,
      windowsTotal: 0,
      apiMsTotal: 0,
      verifiedCloseCount: 0,
      segmentCount: 0,
      poolCount: 0,
      invalidateReason: null,
    };
    if (hard) state.historicalLmv2Preload.status = "idle";
    updateHistoricalLmv2PreloadHint();
  }

  function updateHistoricalLmv2PreloadHint() {
    const el = $("researchHistoricalLmv2PreloadHint");
    if (!el) return;
    const pl = state.historicalLmv2Preload || {};
    if (!historicalLmv2PreloadedStaticEnabled()) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    el.hidden = false;
    const rng = pl.range;
    const pct = pl.windowsTotal > 0
      ? Math.round((100 * (pl.windowsLoaded || 0)) / pl.windowsTotal)
      : 0;
    const rangeTxt = rng
      ? unixToIsoZExact(rng.from_close_unix) + "…" + unixToIsoZExact(rng.to_close_unix)
      : "(no range)";
    const preloadPhase = pl.status || "idle";
    el.textContent =
      "Preload 5P · " + preloadPhase +
      " · PD" + (pl.poolDetail != null ? pl.poolDetail : historicalLmv2HistoricalPoolDetail()) +
      " · " + rangeTxt +
      " · WIN " + (pl.windowsLoaded != null ? pl.windowsLoaded : 0) + "/" + (pl.windowsTotal || "?") +
      " · " + pct + "%" +
      " · closes=" + (pl.verifiedCloseCount || 0) +
      " · seg=" + (pl.segmentCount || 0) +
      " · api_ms=" + Math.round(pl.apiMsTotal || 0) +
      " · " + (pl.status || "idle") +
      (pl.invalidateReason ? " · " + pl.invalidateReason : "");
  }

  function buildHistoricalLmv2PreloadHintBody(pl, visibleFrom, visibleTo) {
    const rng = pl.range || {};
    return {
      historical_lmv2_mode: "preloaded_static",
      selected_from_close: unixToIsoZExact(rng.from_close_unix),
      selected_to_close: unixToIsoZExact(rng.to_close_unix),
      visible_from_close: unixToIsoZExact(visibleFrom),
      visible_to_close: unixToIsoZExact(visibleTo),
      static_windows_planned: pl.windowsTotal,
      static_windows_loaded: pl.windowsLoaded,
      static_windows_missing: Math.max(0, (pl.windowsTotal || 0) - (pl.windowsLoaded || 0)),
      loaded_close_count: pl.verifiedCloseCount,
      required_close_count: pl.range
        ? SC_HELPERS.staticTimelineCloseCount(rng.from_close_unix, rng.to_close_unix)
        : 0,
      missing_close_count: pl.status === "READY" ? 0 : null,
      pool_count: pl.poolCount,
      segment_count: pl.segmentCount,
      static_display_status: pl.status,
      historical_lmv2_coverage_complete: pl.status === "READY",
      preload_api_ms_total: pl.apiMsTotal,
    };
  }

  async function renderHistoricalLmv2Preloaded(pane, opts) {
    updateHistoricalLmv2UiChrome();
    const pl = state.historicalLmv2Preload || {};
    if (!historicalLmv2PoolsEnabled() || !historicalLmv2PreloadedStaticEnabled()) return;
    const histPdNow = historicalLmv2HistoricalPoolDetail();
    if (
      pl.status !== "READY" ||
      !pl.mergedZones ||
      !pl.range ||
      pl.poolDetail !== histPdNow ||
      (pl.pdSwitchSerial != null && pl.pdSwitchSerial !== (state.historicalLmv2PdSwitchSerial || 0))
    ) {
      updateHistoricalLmv2PreloadHint();
      return;
    }
    const targets = [];
    if (pane && paneSupportsHistoricalLmv2(pane)) targets.push(pane);
    else if (!pane) {
      visibleIds().forEach(function (pid) {
        const p = state.panes[pid];
        if (p && paneSupportsHistoricalLmv2(p)) targets.push(p);
      });
    }
    if (!targets.length || !SC_HELPERS) return;
    const chart = api(targets[0]);
    const tfSec = TF_SEC[targets[0].tf] || 900;
    const desired = SC_HELPERS.resolveStaticTimelineDesiredWindow(
      targets[0],
      tfSec,
      chart,
      { selected_range: pl.range }
    );
    const visFrom = desired.visible_from_close_unix;
    const visTo = desired.visible_to_close_unix;
    const clipFrom = Math.max(visFrom, pl.range.from_close_unix);
    const clipTo = Math.min(visTo, pl.range.to_close_unix);
    const hintBody = buildHistoricalLmv2PreloadHintBody(pl, clipFrom, clipTo);
    state.historicalLmv2StaticBody = hintBody;
    targets.forEach(function (target) {
      syncOverlays(
        target,
        SC_HELPERS.applyHistoricalLmv2ToOverlays(
          target.pendingOverlays || [],
          pl.mergedZones,
          clipFrom,
          clipTo
        )
      );
    });
    updateHistoricalLmv2Hint(hintBody);
    updateHistoricalLmv2PreloadHint();
    return hintBody;
  }

  async function runHistoricalLmv2Preload() {
    if (!historicalLmv2PoolsEnabled() || !historicalLmv2PreloadedStaticEnabled()) return;
    const parsed = SC_HELPERS.parseStaticTimelineSelectedRangeFromInputs();
    if (!parsed) {
      setStatus("Preload: invalid From/To UTC", "error");
      return;
    }
    const valid = SC_HELPERS.validateStaticTimelinePreloadRange(
      parsed.from_close_unix,
      parsed.to_close_unix
    );
    if (!valid.ok) {
      setStatus("Preload: " + (valid.reason || "invalid range"), "error");
      return;
    }
    state.historicalLmv2SelectedRange = {
      from_close_unix: valid.from_close_unix,
      to_close_unix: valid.to_close_unix,
    };
    const symAtStart = state.symbol;
    const targets = [];
    visibleIds().forEach(function (pid) {
      const p = state.panes[pid];
      if (p && paneSupportsHistoricalLmv2(p)) targets.push(p);
    });
    if (!targets.length) {
      setStatus("Preload: DOGEUSDT 15m PD10 pane required", "error");
      return;
    }
    const tf = targets[0].tf;
    const windows = SC_HELPERS.planStaticTimelinePreloadWindows(
      valid.from_close_unix,
      valid.to_close_unix
    );
    const histPd = historicalLmv2HistoricalPoolDetail();
    const pinKeys = SC_HELPERS.staticTimelinePinKeysFromWindows(symAtStart, tf, windows, histPd);
    const bundleKey = SC_HELPERS.staticTimelinePreloadBundleKey(
      symAtStart,
      tf,
      valid.from_close_unix,
      valid.to_close_unix,
      histPd
    );
    const loadSerial = (state.historicalLmv2Preload.loadSerial || 0) + 1;
    state.historicalLmv2Preload = {
      status: "LOADING",
      bundleKey: bundleKey,
      range: {
        from_close_unix: valid.from_close_unix,
        to_close_unix: valid.to_close_unix,
      },
      windows: windows,
      pinKeys: pinKeys,
      mergedZones: null,
      loadSerial: loadSerial,
      cancelRequested: false,
      windowsLoaded: 0,
      windowsTotal: windows.length,
      apiMsTotal: 0,
      verifiedCloseCount: 0,
      segmentCount: 0,
      poolCount: 0,
      invalidateReason: null,
      poolDetail: histPd,
      pdSwitchSerial: state.historicalLmv2PdSwitchSerial || 0,
    };
    updateHistoricalLmv2PreloadHint();
    const cache = state.historicalLmv2StaticCache || { windows: {}, order: [] };
    state.historicalLmv2StaticCache = cache;
    state.historicalLmv2StaticInflight = true;
    let windowsLoaded = 0;
    const maxRetries = 3;
    for (let wi = 0; wi < windows.length; wi += 1) {
      const pl = state.historicalLmv2Preload;
      if (pl.cancelRequested || pl.loadSerial !== loadSerial) {
        pl.status = "CANCELLED";
        state.historicalLmv2StaticInflight = false;
        updateHistoricalLmv2PreloadHint();
        return;
      }
      if (state.symbol !== symAtStart) {
        pl.status = "CANCELLED";
        state.historicalLmv2StaticInflight = false;
        updateHistoricalLmv2PreloadHint();
        return;
      }
      const w = windows[wi];
      const fromIso = unixToIsoZExact(w.from_close_unix);
      const toIso = unixToIsoZExact(w.to_close_unix);
      const cacheKey = SC_HELPERS.staticTimelineCacheKey(symAtStart, tf, fromIso, toIso, histPd);
      const existing = cache.windows[cacheKey];
      if (existing && existing.status === "ok" && existing.body) {
        windowsLoaded += 1;
        pl.windowsLoaded = windowsLoaded;
        updateHistoricalLmv2PreloadHint();
        continue;
      }
      let body = null;
      let attempt = 0;
      const pdSerialAtStart = state.historicalLmv2PdSwitchSerial || 0;
      while (attempt < maxRetries) {
        if (pl.cancelRequested) break;
        if (pdSerialAtStart !== (state.historicalLmv2PdSwitchSerial || 0)) break;
        const tApi = performance.now();
        try {
          body = await sendJson("/api/research/historical-lld-v2-static-timeline", "POST", {
            symbol: symAtStart,
            timeframe: "15m",
            pool_detail: histPd,
            from_close: fromIso,
            to_close: toIso,
            include_active: true,
          }, { sourceAction: "historical-lmv2-static-preload" });
          pl.apiMsTotal += performance.now() - tApi;
          if (body && body.success !== false) break;
        } catch (err) {
          pl.apiMsTotal += performance.now() - tApi;
          if (err && err.name === "AbortError") {
            pl.status = "CANCELLED";
            state.historicalLmv2StaticInflight = false;
            updateHistoricalLmv2PreloadHint();
            return;
          }
        }
        attempt += 1;
        if (attempt < maxRetries) {
          await new Promise(function (r) { setTimeout(r, 400 * attempt); });
        }
      }
      if (!historicalLmv2StaticResponseOk(body, histPd, pdSerialAtStart)) {
        if (pdSerialAtStart !== (state.historicalLmv2PdSwitchSerial || 0)) {
          pl.status = "CANCELLED";
          state.historicalLmv2StaticInflight = false;
          updateHistoricalLmv2PreloadHint();
          return;
        }
        pl.status = "ERROR";
        touchStaticTimelineCacheEntry(cache, cacheKey, {
          status: "error",
          at: Date.now(),
          message: (body && body.message) || "PD mismatch or request failed",
        }, pinKeys);
        state.historicalLmv2StaticInflight = false;
        updateHistoricalLmv2PreloadHint();
        setStatus("Preload failed window " + (wi + 1) + "/" + windows.length, "error");
        return;
      }
      touchStaticTimelineCacheEntry(cache, cacheKey, { status: "ok", body: body, at: Date.now() }, pinKeys);
      windowsLoaded += 1;
      pl.windowsLoaded = windowsLoaded;
      updateHistoricalLmv2PreloadHint();
    }
    state.historicalLmv2StaticInflight = false;
    const assess = SC_HELPERS.assessStaticTimelinePreloadBundle(
      cache,
      symAtStart,
      tf,
      valid.from_close_unix,
      valid.to_close_unix,
      windows,
      histPd
    );
    const plFinal = state.historicalLmv2Preload;
    if (plFinal.cancelRequested || plFinal.loadSerial !== loadSerial) {
      plFinal.status = "CANCELLED";
      updateHistoricalLmv2PreloadHint();
      return;
    }
    plFinal.verifiedCloseCount = assess.coverage.closes.covered_count;
    plFinal.segmentCount = assess.segment_count;
    plFinal.poolCount = Object.keys(assess.pool_count || {}).length;
    if (!assess.ready) {
      plFinal.status = "INCOMPLETE";
      plFinal.mergedZones = null;
      updateHistoricalLmv2PreloadHint();
      setStatus("Preload incomplete — missing windows or closes", "error");
      return;
    }
    plFinal.mergedZones = assess.merged_zones;
    plFinal.status = "READY";
    plFinal.pinKeys = pinKeys;
    updateHistoricalLmv2PreloadHint();
    const rng = plFinal.range || {};
    updateHistoricalLmv2LoadStatus({
      phase: "IDLE",
      preload_ready_from: unixToIsoZExact(rng.from_close_unix),
      preload_ready_to: unixToIsoZExact(rng.to_close_unix),
      message: "Preload READY — pan/zoom uses bundle",
    });
    await renderHistoricalLmv2Preloaded(null, { force: true });
    setStatus("Preload READY — " + plFinal.windowsTotal + " windows, " + plFinal.segmentCount + " segments", "ok");
  }

  function cancelHistoricalLmv2Preload() {
    const pl = state.historicalLmv2Preload;
    if (!pl || pl.status !== "LOADING") return;
    pl.cancelRequested = true;
    state.historicalLmv2StaticLoadSerial = (state.historicalLmv2StaticLoadSerial || 0) + 1;
    updateHistoricalLmv2PreloadHint();
  }

  function paneSupportsHistoricalLmv2(pane) {
    if (!pane || !state.symbol) return false;
    if (String(state.symbol).toUpperCase() !== "DOGEUSDT") return false;
    if (pane.tf !== "15m") return false;
    if (liveMicroLldV2PoolDetail() !== 10) return false;
    return true;
  }

  function updateHistoricalLmv2UiChrome() {
    const on = historicalLmv2PoolsEnabled();
    const aw = $("researchHistoricalLmv2ActiveWrap");
    const rw = $("researchHistoricalLmv2RemainingWrap");
    const sw = $("researchHistoricalLmv2StaticWrap");
    const srw = $("researchHistoricalLmv2StaticRangeWrap");
    const prw = $("researchHistoricalLmv2PreloadWrap");
    const pmw = $("researchHistoricalLmv2PreloadModeWrap");
    const pdw = $("researchHistoricalLmv2PdWrap");
    const banner = $("researchHistoricalLmv2Banner");
    if (aw) aw.hidden = !on;
    if (rw) rw.hidden = !on;
    if (sw) sw.hidden = !on;
    if (pdw) pdw.hidden = !on || !historicalLmv2StaticTimelineEnabled();
    if (srw) srw.hidden = !on || !historicalLmv2StaticTimelineEnabled();
    if (pmw) pmw.hidden = !on || !historicalLmv2StaticTimelineEnabled();
    if (prw) prw.hidden = !on || !historicalLmv2StaticTimelineEnabled();
    if (banner) banner.hidden = !on;
    if (on && $("researchLiveMicroV2PoolDetail")) {
      $("researchLiveMicroV2PoolDetail").value = "10";
    }
  }

  function liveMicroLldV2ChTestRunId() {
    return (SC_HELPERS && SC_HELPERS.LIVE_MICRO_LLD_V2_CH_TEST_RUN_ID) ||
      "de5f74f6-236f-4dc1-81df-94e15dec1b83";
  }

  function paneSupportsLiveMicroLldV2ChTest(pane) {
    if (!pane || pane.tf !== "5m") return false;
    if (!state.symbol || String(state.symbol).toUpperCase() !== "TUTUSDT") return false;
    const pd = liveMicroLldV2PoolDetail();
    return pd >= 1 && pd <= 10;
  }

  function liveMicroLldV2PoolDetail() {
    const sel = $("researchLiveMicroV2PoolDetail");
    const n = sel ? parseInt(sel.value, 10) : 5;
    return Number.isFinite(n) && n >= 1 && n <= 10 ? n : 5;
  }

  function liveMicroLldV2FilterPayload() {
    const types = [];
    const strengths = [];
    document.querySelectorAll(".research-lmv2-type:checked").forEach(function (el) {
      if (el.value) types.push(el.value);
    });
    document.querySelectorAll(".research-lmv2-strength:checked").forEach(function (el) {
      if (el.value) strengths.push(el.value);
    });
    const out = {};
    if (types.length && types.length < 3) out.pool_types = types;
    if (strengths.length && strengths.length < 5) out.strength_classes = strengths;
    if (liveMicroLldV2RemainingEnabled()) out.include_remaining = true;
    return out;
  }

  function liveMicroLldV2RemainingEnabled() {
    const cb = $("researchIndLiveMicroLldV2Remaining");
    return !!(cb && cb.checked);
  }

  function restoreLiveMicroLldV2Toggles() {
    try {
      const v2 = localStorage.getItem("research.liveMicroLldV2");
      const rem = localStorage.getItem("research.liveMicroLldV2Remaining");
      const v2El = $("researchIndLiveMicroLldV2");
      const remEl = $("researchIndLiveMicroLldV2Remaining");
      if (v2El && v2 === "1") v2El.checked = true;
      if (v2El && v2 === "0") v2El.checked = false;
      if (remEl && rem === "1") remEl.checked = true;
      if (remEl && rem === "0") remEl.checked = false;
    } catch (e) { /* ignore */ }
  }

  function rememberLiveMicroLldV2Toggles() {
    try {
      localStorage.setItem("research.liveMicroLldV2", liveMicroLldV2Enabled() ? "1" : "0");
      localStorage.setItem("research.liveMicroLldV2Remaining", liveMicroLldV2RemainingEnabled() ? "1" : "0");
    } catch (e) { /* ignore */ }
  }

  /** Phase 5Z: legacy Live-Micro dock hidden — keep IDs, force overlays off. */
  function applyResearchUiLegacyCleanup() {
    const wrap = $("researchLegacyLiveMicroWrap");
    if (!wrap) return;
    const v2El = $("researchIndLiveMicroLldV2");
    const remEl = $("researchIndLiveMicroLldV2Remaining");
    if (v2El) v2El.checked = false;
    if (remEl) remEl.checked = false;
    try {
      localStorage.setItem("research.liveMicroLldV2", "0");
      localStorage.setItem("research.liveMicroLldV2Remaining", "0");
    } catch (e) { /* ignore */ }
    if (!SC_HELPERS) return;
    visibleIds().forEach(function (pid) {
      const p = state.panes[pid];
      if (!p) return;
      syncOverlays(
        p,
        SC_HELPERS.stripLiveMicroLldV2Overlays(p.pendingOverlays || [])
      );
    });
  }

  function updateHistoricalLmv2LoadStatus(patch) {
    state.historicalLmv2LoadStatus = Object.assign(
      {},
      state.historicalLmv2LoadStatus || {},
      patch || {}
    );
    const el = $("researchHistoricalLmv2LoadStatus");
    if (!el) return;
    const s = state.historicalLmv2LoadStatus;
    const phase = s.phase || "IDLE";
    if (phase === "IDLE") {
      el.hidden = true;
      el.textContent = "";
      el.className = "research-historical-load-status";
      return;
    }
    el.hidden = false;
    let cls = "research-historical-load-status";
    if (phase === "ERROR") cls += " is-error";
    else if (phase === "NO_VISIBLE_ZONES") cls += " is-warn";
    else if (phase === "DATA_COMPLETE") cls += " is-ok";
    else if (phase === "STARTING" || phase === "LOADING") cls += " is-loading";
    el.className = cls;
    const parts = [
      "Static · " + phase,
      s.pd != null ? "PD" + s.pd : null,
      s.selected_from && s.selected_to ? "SEL " + s.selected_from + "…" + s.selected_to : null,
      s.visible_from && s.visible_to ? "VIS " + s.visible_from + "…" + s.visible_to : null,
      s.loaded_from && s.loaded_to ? "LOAD " + s.loaded_from + "…" + s.loaded_to : null,
      s.preload_ready_from && s.preload_ready_to
        ? "PRELOAD " + s.preload_ready_from + "…" + s.preload_ready_to
        : null,
      s.windows_loaded != null && s.windows_total != null
        ? "WIN " + s.windows_loaded + "/" + s.windows_total
        : null,
      s.segments_loaded != null ? "seg=" + s.segments_loaded : null,
      s.zones_painted != null ? "painted=" + s.zones_painted : null,
      s.message || null,
    ].filter(Boolean);
    el.textContent = parts.join(" · ");
  }

  function interleaveRemainingZones(zones) {
    const base = [];
    const remaining = {};
    (zones || []).forEach(function (zone) {
      if (zone && zone.metadata && zone.metadata.layer === "remaining") {
        remaining[zone.pool_id] = zone;
      } else if (zone) {
        base.push(zone);
      }
    });
    const out = [];
    base.forEach(function (zone) {
      out.push(zone);
      if (remaining[zone.pool_id]) out.push(remaining[zone.pool_id]);
    });
    return out;
  }

  function clientRemainingZones(zones, pane, tfSec) {
    const candles = (pane && pane.pendingData && pane.pendingData.candles) || [];
    const sec = tfSec || 900;
    const extra = [];
    const consumedIds = {};
    (zones || []).forEach(function (zone) {
      if (!zone || (zone.metadata && zone.metadata.layer === "remaining")) return;
      const bottom = Number(zone.bottom_price);
      const top = Number(zone.top_price);
      const start = Number(zone.start_timestamp);
      const end = Number(zone.end_timestamp);
      if (!Number.isFinite(bottom) || !Number.isFinite(top) || top <= bottom) return;
      if (!Number.isFinite(start) || !Number.isFinite(end)) return;
      let penHigh = null;
      let penLow = null;
      for (let i = 0; i < candles.length; i++) {
        const open = Number(candles[i].time);
        if (!Number.isFinite(open)) continue;
        const close = open + sec;
        if (close <= start || close > end) continue;
        const hi = Number(candles[i].high);
        const lo = Number(candles[i].low);
        if (Number.isFinite(hi) && (penHigh == null || hi > penHigh)) penHigh = hi;
        if (Number.isFinite(lo) && (penLow == null || lo < penLow)) penLow = lo;
      }
      const side = String(zone.side || "").toLowerCase();
      let remBottom = bottom;
      let remTop = top;
      let consumed = false;
      if (side === "upper") {
        if (penHigh != null && penHigh >= top) consumed = true;
        else if (penHigh != null && penHigh > bottom) remBottom = penHigh;
      } else if (side === "lower") {
        if (penLow != null && penLow <= bottom) consumed = true;
        else if (penLow != null && penLow < top) remTop = penLow;
      } else {
        return;
      }
      if (consumed || remTop - remBottom <= 1e-12) {
        consumedIds[zone.pool_id] = true;
        return;
      }
      extra.push(Object.assign({}, zone, {
        id: "live-micro-v2-rem:" + zone.pool_id,
        bottom_price: remBottom,
        top_price: remTop,
        lower_price: remBottom,
        upper_price: remTop,
        metadata: Object.assign({}, zone.metadata || {}, { layer: "remaining" }),
      }));
    });
    return { extra: extra, consumed: consumedIds };
  }

  function liveMicroLldV2FilterCacheKey() {
    const f = liveMicroLldV2FilterPayload();
    return JSON.stringify(f);
  }

  function paneSupportsLiveMicroLldV2(pane) {
    if (!pane || !pane.tf) return false;
    if (SC_HELPERS && SC_HELPERS.LIVE_MICRO_LLD_V2_TFS) {
      return !!SC_HELPERS.LIVE_MICRO_LLD_V2_TFS[pane.tf];
    }
    return pane.tf === "1m" || pane.tf === "5m" || pane.tf === "15m" || pane.tf === "30m" || pane.tf === "1h" || pane.tf === "4h";
  }

  function paneForScannerCommon() {
    if (SC_HELPERS) {
      return SC_HELPERS.selectPaneForScannerCommon(
        PANE_IDS,
        state.panes,
        visibleIds(),
        lastClosedBarTime
      );
    }
    let found = null;
    PANE_IDS.forEach(function (pid) {
      const p = state.panes[pid];
      if (p && p.tf === "15m" && p.pendingData && lastClosedBarTime(p) != null) found = p;
    });
    return found;
  }

  function stripScannerCommonOverlays(list) {
    if (SC_HELPERS) return SC_HELPERS.stripScannerCommonOverlays(list);
    return (list || []).filter(function (p) {
      return p && p.namespace !== SCANNER_COMMON_NS;
    });
  }

  function mergeScannerCommonOverlays(base, scannerOverlays) {
    if (SC_HELPERS) return SC_HELPERS.mergeScannerCommonOverlays(base, scannerOverlays);
    return stripScannerCommonOverlays(base).concat(scannerOverlays || []);
  }

  function setScannerCommonWaiting(message) {
    const el = $("researchScannerCommonHint");
    if (!el) return;
    if (!scannerPoolsCommonEnabled()) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    el.hidden = false;
    el.textContent = message || "Scanner Pools (COMMON): waiting…";
    try {
      console.debug("[research] scanner-common:", message || "waiting");
    } catch (e) { /* ignore */ }
  }

  function scannerCommonDecisionContext(pane) {
    const target = pane || paneForScannerCommon();
    const pid = target && target.id;
    return {
      pane: target,
      tfSec: TF_SEC["15m"] || 900,
      isHistoricalReplay: isHistoricalReplay(),
      replayTargetTs: state.replayTargetTs,
      selectedUnix: pid && state.selectedPane === pid ? state.selectedUnix : null,
      historyBlocksLive: historyBlocksLive(),
      nowUnix: Math.floor(Date.now() / 1000),
    };
  }

  function liveMicroLldV2DecisionContext(pane) {
    const target = pane;
    const pid = target && target.id;
    const tf = target && target.tf;
    return {
      pane: target,
      tfSec: TF_SEC[tf] || 900,
      isHistoricalReplay: isHistoricalReplay(),
      replayTargetTs: state.replayTargetTs,
      selectedUnix: pid && state.selectedPane === pid ? state.selectedUnix : null,
      historyBlocksLive: historyBlocksLive(),
      nowUnix: Math.floor(Date.now() / 1000),
    };
  }

  function scannerCommonIsHistoricalMode(pane) {
    if (SC_HELPERS) {
      return SC_HELPERS.scannerCommonHistoricalMode(scannerCommonDecisionContext(pane));
    }
    return isHistoricalReplay() || historyBlocksLive();
  }

  function resolveScannerCommonDecisionIso(pane) {
    const target = pane || paneForScannerCommon();
    if (!target) return null;
    let closeUnix = null;
    if (SC_HELPERS) {
      closeUnix = SC_HELPERS.resolveScannerCommonDecisionCloseUnix(
        scannerCommonDecisionContext(target)
      );
    } else {
      const tfSec = TF_SEC["15m"] || 900;
      const closedOpen = lastClosedBarTime(target);
      if (closedOpen == null) return null;
      closeUnix = closedOpen + tfSec;
    }
    if (closeUnix == null) return null;
    return unixToIsoZExact(closeUnix);
  }

  function scannerCommonDisplayMode() {
    const sel = $("researchScannerCommonMode");
    if (sel && sel.value === "timeline") return "timeline";
    return "snapshot";
  }

  function updateScannerCommonHint(payload) {
    const el = $("researchScannerCommonHint");
    if (!el) return;
    if (!payload || !scannerPoolsCommonEnabled()) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    el.hidden = false;
    const hash = payload.rows_hash ? String(payload.rows_hash).slice(0, 12) : "";
    const modeLabel = scannerCommonIsHistoricalMode() ? "HIST" : "LIVE";
    if (scannerCommonDisplayMode() === "timeline" || payload.layer === "scanner_pools_common_timeline_v1") {
      const segHash = payload.segments_hash ? String(payload.segments_hash).slice(0, 12) : "";
      el.textContent =
        "Scanner Pools (COMMON) · Timeline · " + modeLabel +
        " · pools=" + (payload.pool_count != null ? payload.pool_count : "?") +
        " · seg=" + (payload.segment_count != null ? payload.segment_count : "?") +
        " · " + (payload.from_close || "") + " → " + (payload.to_close || "") +
        (segHash ? " · " + segHash : "");
      return;
    }
    el.textContent =
      "Scanner Pools (COMMON) · Snapshot · " + modeLabel +
      " · n=" + (payload.pool_count != null ? payload.pool_count : "?") +
      " · decision=" + (payload.decision_close || "") +
      (hash ? " · " + hash : "");
  }

  async function refreshScannerCommonTimeline(pane, opts) {
    const target = pane || paneForScannerCommon();
    const gen = opts && opts.gen != null ? opts.gen : state.loadGen;
    if (!scannerPoolsCommonEnabled()) {
      if (target) {
        syncOverlays(target, stripScannerCommonOverlays(target.pendingOverlays || []));
      }
      updateScannerCommonHint(null);
      return;
    }
    if (!target || target.tf !== "15m" || !state.symbol) {
      setScannerCommonWaiting("Scanner Pools (COMMON): waiting for loaded 15m pane");
      return;
    }
    const ctx = scannerCommonDecisionContext(target);
    ctx.loadedFromUnix = state.history.loadedFrom;
    let win = null;
    if (SC_HELPERS) {
      win = SC_HELPERS.resolveScannerCommonTimelineWindow(ctx);
    }
    if (!win) {
      setScannerCommonWaiting("Scanner Pools (COMMON): timeline window not ready");
      return;
    }
    const fromIso = unixToIsoZExact(win.from_close_unix);
    const toIso = unixToIsoZExact(win.to_close_unix);
    const histMode = scannerCommonIsHistoricalMode(target);
    let body = null;
    const cacheVer = (state.workspace && state.workspace.scanner_common_config_version) || "-";
    let cacheKey = null;
    if (SC_HELPERS && !(opts && opts.force)) {
      cacheKey = SC_HELPERS.scannerCommonTimelineCacheKey(
        state.symbol,
        "15m",
        fromIso,
        toIso,
        cacheVer
      );
      if (state.scannerCommonCache && state.scannerCommonCache[cacheKey]) {
        body = state.scannerCommonCache[cacheKey];
      }
    }
    try {
      if (!body) {
        body = await sendJson("/api/research/scanner-pools-common-timeline", "POST", {
          symbol: state.symbol,
          timeframe: "15m",
          from_close: fromIso,
          to_close: toIso,
        }, {
          sourceAction: histMode ? "scanner-common-timeline-hist" : "scanner-common-timeline",
          pane: target.paneId || target.id,
          timeframe: "15m",
          signal: (opts && opts.signal) || undefined,
        });
        if (SC_HELPERS && cacheKey && body) {
          const ver = body.config_version != null ? body.config_version : cacheVer;
          cacheKey = SC_HELPERS.scannerCommonTimelineCacheKey(
            state.symbol,
            "15m",
            fromIso,
            toIso,
            ver
          );
          state.scannerCommonCache[cacheKey] = body;
        }
      }
    } catch (err) {
      if (err && err.name === "AbortError") return;
      throw err;
    }
    if (gen !== state.loadGen) return;
    syncOverlays(
      target,
      SC_HELPERS
        ? SC_HELPERS.applyScannerCommonTimelineToOverlays(
          target.pendingOverlays || [],
          body.zones || [],
          win.from_close_unix,
          win.to_close_unix
        )
        : mergeScannerCommonOverlays(
          stripScannerCommonOverlays(target.pendingOverlays || []),
          body.zones || []
        )
    );
    updateScannerCommonHint(body);
    if (SC_HELPERS && target && !histMode) {
      const closedOpen = SC_HELPERS.lastClosedBarOpenOnPane(
        target,
        ctx.tfSec,
        SC_HELPERS.resolveScannerCommonAsOfUnix(ctx)
      );
      state.scannerCommonPollCoalesce = SC_HELPERS.markScannerCommonPollRefreshed(
        state.scannerCommonPollCoalesce,
        closedOpen
      );
    }
  }

  function updateCausalLldHint(payload) {
    const el = $("researchCausalLldHint");
    if (!el) return;
    if (!payload || !causalLldLandscapeEnabled()) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    el.hidden = false;
    const modeLabel = scannerCommonIsHistoricalMode() ? "HIST" : "LIVE";
    const hash = payload.segments_hash ? String(payload.segments_hash).slice(0, 12) : "";
    el.textContent =
      "Causal LLD · " + modeLabel +
      " · pools=" + (payload.pool_count != null ? payload.pool_count : "?") +
      " · seg=" + (payload.segment_count != null ? payload.segment_count : "?") +
      " · " + (payload.from_close || "") + " → " + (payload.to_close || "") +
      (hash ? " · " + hash : "");
  }

  async function refreshCausalLldLandscape(pane, opts) {
    const target = pane || paneForScannerCommon();
    const gen = opts && opts.gen != null ? opts.gen : state.loadGen;
    if (!causalLldLandscapeEnabled()) {
      if (target && SC_HELPERS) {
        syncOverlays(
          target,
          SC_HELPERS.stripCausalLldLandscapeOverlays(target.pendingOverlays || [])
        );
      }
      updateCausalLldHint(null);
      return;
    }
    if (!target || target.tf !== "15m" || !state.symbol) {
      return;
    }
    const ctx = scannerCommonDecisionContext(target);
    ctx.loadedFromUnix = state.history.loadedFrom;
    const win = SC_HELPERS ? SC_HELPERS.resolveScannerCommonTimelineWindow(ctx) : null;
    if (!win) return;
    const fromIso = unixToIsoZExact(win.from_close_unix);
    const toIso = unixToIsoZExact(win.to_close_unix);
    const histMode = scannerCommonIsHistoricalMode(target);
    let body = null;
    const cacheVer = (state.workspace && state.workspace.scanner_common_config_version) || "-";
    let cacheKey = null;
    if (SC_HELPERS && !(opts && opts.force)) {
      cacheKey = SC_HELPERS.causalLldLandscapeCacheKey(
        state.symbol,
        "15m",
        fromIso,
        toIso,
        cacheVer
      );
      if (state.causalLldCache && state.causalLldCache[cacheKey]) {
        body = state.causalLldCache[cacheKey];
      }
    }
    try {
      if (!body) {
        body = await sendJson("/api/research/causal-lld-timeline", "POST", {
          symbol: state.symbol,
          timeframe: "15m",
          from_close: fromIso,
          to_close: toIso,
        }, {
          sourceAction: histMode ? "causal-lld-timeline-hist" : "causal-lld-timeline",
          pane: target.paneId || target.id,
          timeframe: "15m",
          signal: (opts && opts.signal) || undefined,
        });
        if (SC_HELPERS && cacheKey && body) {
          const ver = body.config_version != null ? body.config_version : cacheVer;
          cacheKey = SC_HELPERS.causalLldLandscapeCacheKey(
            state.symbol,
            "15m",
            fromIso,
            toIso,
            ver
          );
          state.causalLldCache[cacheKey] = body;
        }
      }
    } catch (err) {
      if (err && err.name === "AbortError") return;
      throw err;
    }
    if (gen !== state.loadGen) return;
    if (SC_HELPERS) {
      syncOverlays(
        target,
        SC_HELPERS.applyCausalLldLandscapeToOverlays(
          target.pendingOverlays || [],
          body.zones || [],
          win.from_close_unix,
          win.to_close_unix
        )
      );
    }
    updateCausalLldHint(body);
  }

  function setLiveMicroLldV2HintLoading(targets) {
    const el = $("researchLiveMicroLldV2Hint");
    if (!el || !liveMicroLldV2Enabled()) return;
    el.hidden = false;
    const tfs = (targets || []).map(function (p) { return p.tf; }).filter(Boolean);
    el.textContent = "Live Micro LLD V2 · Lade Pools…" + (tfs.length ? " (" + tfs.join(", ") + ")" : "");
  }

  function updateLiveMicroLldV2Hint(payload) {
    const el = $("researchLiveMicroLldV2Hint");
    if (!el) return;
    if (!payload || !liveMicroLldV2Enabled()) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    el.hidden = false;
    const tfLabel = payload.timeframe || "?";
    el.textContent =
      "Live Micro LLD V2 · " + tfLabel +
      " · PD=" + (payload.pool_detail != null ? payload.pool_detail : "?") +
      " · pools=" + (payload.pool_count != null ? payload.pool_count : "?") +
      " · seg=" + (payload.segment_count != null ? payload.segment_count : "?") +
      (payload.remaining_count ? " · remaining=" + payload.remaining_count : "") +
      " (pro sichtbarem Pane/TF)";
  }

  function liveMicroLldV2ShouldAbort(opts, symAtStart, refreshToken) {
    if (state.symbol !== symAtStart) return true;
    if (refreshToken != null && refreshToken !== state.liveMicroLldV2RefreshToken) return true;
    if (opts && opts.gen != null && opts.gen !== state.loadGen) return true;
    return false;
  }

  function sortLiveMicroLldV2Targets(targets) {
    return targets.slice().sort(function (a, b) {
      const pa = LIVE_MICRO_LLD_V2_TF_PRIORITY[a.tf];
      const pb = LIVE_MICRO_LLD_V2_TF_PRIORITY[b.tf];
      const ra = pa != null ? pa : 99;
      const rb = pb != null ? pb : 99;
      if (ra !== rb) return ra - rb;
      return String(a.id || "").localeCompare(String(b.id || ""));
    });
  }

  async function refreshLiveMicroLldV2OnePane(target, opts, ctx) {
    const symAtStart = ctx.symAtStart;
    const refreshToken = ctx.refreshToken;
    const poolDetail = ctx.poolDetail;
    const filterExtra = ctx.filterExtra;
    const filterKey = ctx.filterKey;
    const tfSec = TF_SEC[target.tf] || 900;
    const microCtx = liveMicroLldV2DecisionContext(target);
    const compareOn =
      liveMicroLldV2ChCompareEnabled() &&
      symAtStart === "TUTUSDT" &&
      target.tf === "5m" &&
      poolDetail === 10;
    let win = null;
    if (SC_HELPERS) {
      if (compareOn && SC_HELPERS.resolveLiveMicroLldV2ChTestComparisonWindow) {
        win = SC_HELPERS.resolveLiveMicroLldV2ChTestComparisonWindow(microCtx);
      } else {
        win = SC_HELPERS.resolveLiveMicroLldV2RequestWindow(target, tfSec, ctx.weeks, microCtx);
      }
    }
    if (!win) return null;
    const fromIso = unixToIsoZExact(win.from_close_unix);
    const toIso = unixToIsoZExact(win.to_close_unix);
    let body = null;
    let cacheKey = null;
    if (SC_HELPERS && !(opts && opts.force)) {
      cacheKey = SC_HELPERS.liveMicroLldV2CacheKey(
        symAtStart,
        target.tf,
        fromIso,
        toIso,
        poolDetail,
        filterKey
      );
      if (state.liveMicroLldV2Cache && state.liveMicroLldV2Cache[cacheKey]) {
        body = state.liveMicroLldV2Cache[cacheKey];
      }
    }
    if (!body) {
      body = await sendJson("/api/research/live-micro-lld-v2", "POST", Object.assign({
        symbol: symAtStart,
        timeframe: target.tf,
        from_close: fromIso,
        to_close: toIso,
        pool_detail: poolDetail,
      }, filterExtra), {
        sourceAction: "live-micro-lld-v2",
        pane: target.paneId || target.id,
        timeframe: target.tf,
        signal: (opts && opts.signal) || undefined,
      });
      if (SC_HELPERS && cacheKey && body) {
        state.liveMicroLldV2Cache[cacheKey] = body;
      }
    }
    if (liveMicroLldV2ShouldAbort(opts, symAtStart, refreshToken)) return null;
    if (!liveMicroLldV2Enabled()) return null;
    let zones = body.zones || [];
    let remainingCount = body.remaining_count;
    if (liveMicroLldV2RemainingEnabled()) {
      try {
        let extra = [];
        const consumed = {};
        if (remainingCount == null) {
          const built = clientRemainingZones(zones, target, tfSec);
          extra = built.extra || [];
          Object.keys(built.consumed || {}).forEach(function (id) { consumed[id] = true; });
          remainingCount = extra.length;
        } else {
          (zones || []).forEach(function (zone) {
            if (zone && zone.metadata && zone.metadata.layer === "remaining") extra.push(zone);
          });
        }
        const base = (zones || []).filter(function (zone) {
          return zone && !(zone.metadata && zone.metadata.layer === "remaining");
        }).map(function (zone) {
          return Object.assign({}, zone, {
            metadata: Object.assign({}, zone.metadata || {}, {
              remaining_mode: true,
              consumed: !!consumed[zone.pool_id],
            }),
          });
        });
        if (remainingCount != null && extra.length) {
          const alive = {};
          extra.forEach(function (zone) { alive[zone.pool_id] = true; });
          base.forEach(function (zone) {
            if (!alive[zone.pool_id]) zone.metadata.consumed = true;
          });
        }
        zones = interleaveRemainingZones(base.concat(extra));
      } catch (err) {
        zones = body.zones || [];
        try { console.warn("[research] remaining pools", err); } catch (e) { /* ignore */ }
      }
    }
    if (SC_HELPERS) {
      syncOverlays(
        target,
        SC_HELPERS.applyLiveMicroLldV2ToOverlays(
          target.pendingOverlays || [],
          zones,
          win.from_close_unix,
          win.to_close_unix
        )
      );
    }
    return Object.assign({}, body, { remaining_count: remainingCount || 0 });
  }

  async function refreshLiveMicroLldV2(pane, opts) {
    if (!liveMicroLldV2Enabled()) {
      const stripTargets = pane
        ? [pane]
        : visibleIds().map(function (pid) { return state.panes[pid]; });
      stripTargets.forEach(function (target) {
        if (!target) return;
        syncOverlays(
          target,
          SC_HELPERS
            ? SC_HELPERS.stripLiveMicroLldV2Overlays(target.pendingOverlays || [])
            : (target.pendingOverlays || [])
        );
      });
      updateLiveMicroLldV2Hint(null);
      return;
    }
    const targets = [];
    if (pane && paneSupportsLiveMicroLldV2(pane)) {
      targets.push(pane);
    } else if (!pane) {
      visibleIds().forEach(function (pid) {
        const p = state.panes[pid];
        if (p && paneSupportsLiveMicroLldV2(p)) targets.push(p);
      });
    }
    if (!targets.length || !state.symbol) return;
    const symAtStart = state.symbol;
    const refreshToken = (state.liveMicroLldV2RefreshToken || 0) + 1;
    state.liveMicroLldV2RefreshToken = refreshToken;
    const sorted = sortLiveMicroLldV2Targets(targets);
    setLiveMicroLldV2HintLoading(sorted);
    const ctx = {
      symAtStart: symAtStart,
      refreshToken: refreshToken,
      weeks: Math.max(1, Math.min(52, Number(state.history && state.history.weeks) || 12)),
      poolDetail: liveMicroLldV2PoolDetail(),
      filterExtra: liveMicroLldV2FilterPayload(),
      filterKey: liveMicroLldV2FilterCacheKey(),
    };
    let lastBody = null;
    try {
      if (sorted.length === 1) {
        lastBody = await refreshLiveMicroLldV2OnePane(sorted[0], opts, ctx);
      } else {
        const bodies = await mapLimit(sorted, PANE_HTTP_LIMIT, function (target) {
          return refreshLiveMicroLldV2OnePane(target, opts, ctx).catch(function (err) {
            if (err && err.name === "AbortError") return null;
            throw err;
          });
        });
        bodies.forEach(function (b) {
          if (b) lastBody = b;
        });
      }
    } catch (err) {
      if (err && err.name === "AbortError") return;
      const el = $("researchLiveMicroLldV2Hint");
      if (el && liveMicroLldV2Enabled()) {
        el.hidden = false;
        el.textContent = "Live Micro LLD V2 · Fehler: " + (err.message || err);
      }
      throw err;
    }
    if (liveMicroLldV2ShouldAbort(opts, symAtStart, refreshToken)) return;
    updateLiveMicroLldV2Hint(lastBody);
  }

  function liveMicroLldV2ChTestShouldAbort(opts, symAtStart, refreshToken) {
    if (state.symbol !== symAtStart) return true;
    if (refreshToken != null && refreshToken !== state.liveMicroLldV2ChTestRefreshToken) return true;
    if (opts && opts.gen != null && opts.gen !== state.loadGen) return true;
    return false;
  }

  async function postLiveMicroLldV2ChTest(payload, meta) {
    const url = "/api/research/live-micro-lld-v2-ch-test";
    const res = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
      signal: meta && meta.signal,
    });
    const body = await res.json().catch(function () { return {}; });
    if (res.status === 422 && body && body.error === "OUT_OF_COVERAGE") {
      return { _outOfCoverage: true, coverage: body.coverage, message: body.message };
    }
    if (res.status === 404 && body && body.error === "CONFIG_NOT_AVAILABLE") {
      return { _configNotAvailable: true, message: body.message, details: body.details };
    }
    if (res.status === 409 && body && body.error === "AMBIGUOUS_RUN") {
      return { _ambiguousRun: true, message: body.message, details: body.details };
    }
    if (!res.ok) throw httpError(res, body, url);
    return body;
  }

  function updateLiveMicroLldV2ChTestHint(payload, extra) {
    const el = $("researchLiveMicroLldV2ChTestHint");
    if (!el) return;
    if (extra && extra._outOfCoverage) {
      el.hidden = false;
      el.textContent = "V2 CH Test Pools · OUT_OF_COVERAGE · " + (extra.message || "");
      return;
    }
    if (!payload || !liveMicroLldV2ChTestEnabled()) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    el.hidden = false;
    const cmp = state.liveMicroLldV2ChCompareStatus;
    el.textContent =
      "V2 CH Test Pools · 5m PD" + (payload.pool_detail != null ? payload.pool_detail : liveMicroLldV2PoolDetail()) +
      " · run=" + String(payload.run_id || "").slice(0, 8) +
      "… · pools=" + (payload.pool_count != null ? payload.pool_count : "?") +
      " · seg=" + (payload.segment_count != null ? payload.segment_count : "?") +
      (liveMicroLldV2ChCompareEnabled()
        ? " · COMPARE " + (cmp && cmp.status ? cmp.status : "")
        : "");
  }

  async function refreshLiveMicroLldV2ChTestOnePane(target, opts, ctx) {
    const symAtStart = ctx.symAtStart;
    const refreshToken = ctx.refreshToken;
    const filterExtra = ctx.filterExtra;
    const filterKey = ctx.filterKey;
    const tfSec = TF_SEC[target.tf] || 300;
    const microCtx = liveMicroLldV2DecisionContext(target);
    const compareOn = liveMicroLldV2ChCompareEnabled();
    let win = SC_HELPERS
      ? SC_HELPERS.resolveLiveMicroLldV2ChTestRequestWindow(
        target,
        tfSec,
        ctx.weeks,
        microCtx,
        compareOn
      )
      : null;
    if (!win) {
      updateLiveMicroLldV2ChTestHint(null, { _outOfCoverage: true, message: "window not in CH coverage" });
      syncOverlays(
        target,
        SC_HELPERS
          ? SC_HELPERS.stripLiveMicroLldV2ChTestOverlays(target.pendingOverlays || [])
          : (target.pendingOverlays || [])
      );
      return null;
    }
    const fromIso = unixToIsoZExact(win.from_close_unix);
    const toIso = unixToIsoZExact(win.to_close_unix);
    let body = null;
    let cacheKey = null;
    const poolDetail = liveMicroLldV2PoolDetail();
    if (SC_HELPERS && !(opts && opts.force)) {
      cacheKey = SC_HELPERS.liveMicroLldV2ChTestCacheKey(
        symAtStart,
        target.tf,
        fromIso,
        toIso,
        poolDetail,
        filterKey
      );
      if (state.liveMicroLldV2ChTestCache && state.liveMicroLldV2ChTestCache[cacheKey]) {
        body = state.liveMicroLldV2ChTestCache[cacheKey];
      }
    }
    if (compareOn) {
      try {
        const guard = await sendJson("/api/research/live-micro-lld-v2-compare-guard", "POST", {
          symbol: symAtStart,
          timeframe: target.tf,
          from_close: fromIso,
          to_close: toIso,
          pool_detail: poolDetail,
        }, { sourceAction: "live-micro-lld-v2-compare-guard" });
        state.liveMicroLldV2ChCompareStatus = guard;
        if (guard && guard.status && guard.status !== "PASS") {
          updateLiveMicroLldV2ChTestHint(null, {
            _outOfCoverage: true,
            message: guard.status + ": " + (guard.reason || ""),
          });
        }
      } catch (err) {
        state.liveMicroLldV2ChCompareStatus = { status: "NOT_VERIFIED", reason: String(err) };
      }
    } else {
      state.liveMicroLldV2ChCompareStatus = null;
    }

    if (!body) {
      const req = Object.assign({
        symbol: symAtStart,
        timeframe: target.tf,
        from_close: fromIso,
        to_close: toIso,
        pool_detail: poolDetail,
      }, filterExtra);
      body = await postLiveMicroLldV2ChTest(
        req,
        {
          sourceAction: "live-micro-lld-v2-ch-test",
          pane: target.paneId || target.id,
          timeframe: target.tf,
          signal: (opts && opts.signal) || undefined,
        }
      );
      if (body && (body._outOfCoverage || body._configNotAvailable || body._ambiguousRun)) {
        updateLiveMicroLldV2ChTestHint(null, body._outOfCoverage ? body : {
          _outOfCoverage: true,
          message: body.message || "CH test unavailable",
        });
        syncOverlays(
          target,
          SC_HELPERS
            ? SC_HELPERS.stripLiveMicroLldV2ChTestOverlays(target.pendingOverlays || [])
            : (target.pendingOverlays || [])
        );
        return null;
      }
      if (SC_HELPERS && cacheKey && body) {
        state.liveMicroLldV2ChTestCache[cacheKey] = body;
      }
    }
    if (liveMicroLldV2ChTestShouldAbort(opts, symAtStart, refreshToken)) return null;
    if (!liveMicroLldV2ChTestEnabled()) return null;
    if (SC_HELPERS) {
      syncOverlays(
        target,
        SC_HELPERS.applyLiveMicroLldV2ChTestToOverlays(
          target.pendingOverlays || [],
          body.zones || [],
          win.from_close_unix,
          win.to_close_unix
        )
      );
    }
    return body;
  }

  async function refreshLiveMicroLldV2ChTest(pane, opts) {
    if (!liveMicroLldV2ChTestEnabled()) {
      const stripTargets = pane
        ? [pane]
        : visibleIds().map(function (pid) { return state.panes[pid]; });
      stripTargets.forEach(function (target) {
        if (!target) return;
        syncOverlays(
          target,
          SC_HELPERS
            ? SC_HELPERS.stripLiveMicroLldV2ChTestOverlays(target.pendingOverlays || [])
            : (target.pendingOverlays || [])
        );
      });
      updateLiveMicroLldV2ChTestHint(null);
      return;
    }
    const targets = [];
    if (pane && paneSupportsLiveMicroLldV2ChTest(pane)) {
      targets.push(pane);
    } else if (!pane) {
      visibleIds().forEach(function (pid) {
        const p = state.panes[pid];
        if (p && paneSupportsLiveMicroLldV2ChTest(p)) targets.push(p);
      });
    }
    if (!targets.length || !state.symbol) {
      updateLiveMicroLldV2ChTestHint(null, {
        _outOfCoverage: true,
        message: "requires TUTUSDT 5m pane and PD10",
      });
      return;
    }
    const symAtStart = state.symbol;
    const refreshToken = (state.liveMicroLldV2ChTestRefreshToken || 0) + 1;
    state.liveMicroLldV2ChTestRefreshToken = refreshToken;
    const ctx = {
      symAtStart: symAtStart,
      refreshToken: refreshToken,
      weeks: Math.max(1, Math.min(52, Number(state.history && state.history.weeks) || 12)),
      filterExtra: liveMicroLldV2FilterPayload(),
      filterKey: liveMicroLldV2FilterCacheKey(),
    };
    let lastBody = null;
    try {
      for (let i = 0; i < targets.length; i += 1) {
        const b = await refreshLiveMicroLldV2ChTestOnePane(targets[i], opts, ctx);
        if (b) lastBody = b;
      }
    } catch (err) {
      if (err && err.name === "AbortError") return;
      const el = $("researchLiveMicroLldV2ChTestHint");
      if (el && liveMicroLldV2ChTestEnabled()) {
        el.hidden = false;
        el.textContent = "V2 CH Test Pools · Fehler: " + (err.message || err);
      }
      throw err;
    }
    if (liveMicroLldV2ChTestShouldAbort(opts, symAtStart, refreshToken)) return;
    updateLiveMicroLldV2ChTestHint(lastBody);
  }

  function historicalLmv2ShouldAbort(opts, symAtStart, refreshToken) {
    if (state.symbol !== symAtStart) return true;
    if (refreshToken != null && refreshToken !== state.historicalLmv2RefreshToken) return true;
    if (opts && opts.gen != null && opts.gen !== state.loadGen) return true;
    return false;
  }

  function historicalLmv2DebugEnabled() {
    try {
      if (typeof window !== "undefined") {
        if (window.__RESEARCH_HISTORICAL_LMV2_DEBUG__) return true;
        const q = window.location && window.location.search ? window.location.search : "";
        if (/[?&]historical_lmv2_debug=1(?:&|$)/.test(q)) return true;
      }
    } catch (e) { /* ignore */ }
    return false;
  }

  function recordHistoricalLmv2DebugSnapshot(target, snap) {
    if (!historicalLmv2DebugEnabled()) return;
    const payload = snap || {};
    if (target) target.historicalLmv2Debug = payload;
    state.historicalLmv2Debug = payload;
  }

  function updateHistoricalLmv2Hint(payload, extra) {
    const el = $("researchHistoricalLmv2Hint");
    if (!el) return;
    if (extra && extra._outOfCoverage) {
      el.hidden = false;
      el.textContent = "Historical LLD V2 · " + (extra.message || "OUT_OF_PILOT_SCOPE");
      return;
    }
    if (!payload || !historicalLmv2PoolsEnabled()) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    el.hidden = false;
    let line =
      (payload.historical_lmv2_mode === "preloaded_static"
        ? "Historical LLD V2 · PRELOADED · SEL " +
          (payload.selected_from_close || "?") + "…" + (payload.selected_to_close || "?") +
          " · VIS " + (payload.visible_from_close || "?") + "…" + (payload.visible_to_close || "?") +
          " · WIN " + (payload.static_windows_loaded != null ? payload.static_windows_loaded : "?") +
          "/" + (payload.static_windows_planned != null ? payload.static_windows_planned : "?") +
          " · closes " + (payload.loaded_close_count != null ? payload.loaded_close_count : "?") +
          "/" + (payload.required_close_count != null ? payload.required_close_count : "?") +
          " · seg=" + (payload.segment_count != null ? payload.segment_count : "?") +
          " · " + (payload.static_display_status || "?") +
          (payload.preload_api_ms_total != null
            ? " · api_ms=" + Math.round(payload.preload_api_ms_total)
            : "") +
          " · "
        : payload.historical_lmv2_mode === "static_timeline"
        ? "Historical LLD V2 · STATIC · SEL " +
          (payload.selected_from_close || "?") + "…" + (payload.selected_to_close || "?") +
          " · VIS " + (payload.visible_from_close || "?") + "…" + (payload.visible_to_close || "?") +
          " · WIN " + (payload.static_windows_loaded != null ? payload.static_windows_loaded : "?") +
          "/" + (payload.static_windows_planned != null ? payload.static_windows_planned : "?") +
          " · closes " + (payload.loaded_close_count != null ? payload.loaded_close_count : "?") +
          (payload.missing_close_count != null ? "/" + payload.required_close_count : "") +
          " · seg=" + (payload.segment_count != null ? payload.segment_count : "?") +
          " · " + (payload.static_display_status || "?") + " · "
        : "Historical LLD V2 · PD" + (payload.pool_detail != null ? payload.pool_detail : historicalLmv2HistoricalPoolDetail()) + " · ") +
      "closes=" + (payload.pilot_close_count != null ? payload.pilot_close_count : "?") +
      (payload.historical_lmv2_chunks_planned != null
        ? " · chunks=" + payload.historical_lmv2_chunks_loaded + "/" + payload.historical_lmv2_chunks_planned
        : "") +
      " · pools=" + (payload.pool_count != null ? payload.pool_count : "?") +
      " · seg=" + (payload.segment_count != null ? payload.segment_count : "?") +
      (payload.zones_painted_count != null
        ? " · painted=" + payload.zones_painted_count
        : "") +
      (payload.render_note ? " · " + payload.render_note : "") +
      (payload.remaining_segment_count_full != null
        ? " · rem_full=" + payload.remaining_segment_count_full
        : "") +
      (payload.remaining_truncated ? " · DISPLAY remaining capped" : "") +
      (payload.historical_lmv2_coverage_complete === false
        ? " · display=INCOMPLETE missing_win=" + (payload.static_windows_missing != null
          ? payload.static_windows_missing
          : "?")
        : payload.historical_lmv2_coverage_complete === true
          ? " · data_coverage=complete"
          : "");
    if (historicalLmv2DebugEnabled() && payload.historical_lmv2_debug) {
      const d = payload.historical_lmv2_debug;
      line +=
        " · dbg replay=" + (d.replay_as_of_iso || "?") +
        " · vp=" + (d.viewport_from_iso || "?") + "…" + (d.viewport_to_iso || "?") +
        " · raw=" + (d.raw_zone_count != null ? d.raw_zone_count : "?") +
        " · merged=" + (d.merged_zone_count != null ? d.merged_zone_count : "?") +
        " · drawn=" + (d.drawn_zone_count != null ? d.drawn_zone_count : "?") +
        (d.overlay_clear_reason ? " · clear=" + d.overlay_clear_reason : "");
    }
    el.textContent = line;
  }

  async function refreshHistoricalLmv2OnePane(target, opts, ctx) {
    const symAtStart = ctx.symAtStart;
    const refreshToken = ctx.refreshToken;
    const loadSerial = (target.historicalLmv2LoadSerial || 0) + 1;
    target.historicalLmv2LoadSerial = loadSerial;
    const tfSec = TF_SEC[target.tf] || 900;
    const microCtx = liveMicroLldV2DecisionContext(target);
    const chart = api(target);
    const viewport = SC_HELPERS
      ? SC_HELPERS.resolveHistoricalLmv2ViewportCloseWindow(target, tfSec, microCtx, chart)
      : null;
    const debugSnap = {
      load_serial: loadSerial,
      refresh_token: refreshToken,
      viewport: viewport,
      overlay_clear_reason: null,
    };
    if (!viewport) {
      updateHistoricalLmv2Hint(null, {
        _outOfCoverage: true,
        message: "viewport not ready (overlays retained)",
      });
      debugSnap.overlay_clear_reason = "none_viewport_null";
      recordHistoricalLmv2DebugSnapshot(target, debugSnap);
      return null;
    }
    if (viewport.viewport_after_replay_cutoff) {
      const asOfIsoHint = unixToIsoZExact(viewport.as_of_close_unix);
      updateHistoricalLmv2Hint(null, {
        _outOfCoverage: true,
        message:
          "Replay as-of " + asOfIsoHint +
          " — sichtbarer Bereich liegt danach (keine Zukunfts-Pools; GO TO anpassen oder Zurück zu Live)",
      });
      debugSnap.replay_as_of_iso = asOfIsoHint;
      debugSnap.overlay_clear_reason = "replay_cutoff";
      recordHistoricalLmv2DebugSnapshot(target, debugSnap);
      syncOverlays(
        target,
        SC_HELPERS
          ? SC_HELPERS.stripHistoricalLmv2Overlays(target.pendingOverlays || [])
          : (target.pendingOverlays || [])
      );
      return null;
    }
    const asOfUnix = viewport.as_of_close_unix;
    const asOfIso = unixToIsoZExact(asOfUnix);
    const chunks = SC_HELPERS
      ? SC_HELPERS.planHistoricalLmv2Chunks(
        viewport.view_from_close_unix,
        viewport.view_to_close_unix,
        asOfUnix,
        tfSec,
        SC_HELPERS.HISTORICAL_LMV2_CHUNK_PREFETCH
      )
      : [];
    if (!chunks.length) {
      updateHistoricalLmv2Hint(null, { _outOfCoverage: true, message: "no historical chunks in view" });
      return null;
    }
    const displayFromForCov = viewport.display_from_close_unix != null
      ? viewport.display_from_close_unix
      : viewport.view_from_close_unix;
    const displayToForCov = Math.min(
      viewport.display_to_close_unix != null ? viewport.display_to_close_unix : viewport.view_to_close_unix,
      asOfUnix
    );
    const closeCoverage = SC_HELPERS && SC_HELPERS.historicalLmv2CloseCoverage
      ? SC_HELPERS.historicalLmv2CloseCoverage(chunks, displayFromForCov, displayToForCov, tfSec)
      : null;
    debugSnap.coverage = closeCoverage;
    const layersKey = (historicalLmv2ActiveEnabled() ? "A" : "") + (historicalLmv2RemainingEnabled() ? "R" : "");
    const allowRemaining = historicalLmv2RemainingEnabled() && chunks.length === 1;
    const chunkStore = state.historicalLmv2ChunkStore || { chunks: {}, order: [] };
    state.historicalLmv2ChunkStore = chunkStore;
    const retryErrorChunks = !!(opts && (opts.viewport || opts.force));
    const zoneParts = [];
    let lastBody = null;
    let loadedChunks = 0;
    let failedChunks = 0;
    let totalCloseCount = 0;
    let cacheHits = 0;
    let cacheMisses = 0;
    for (let ci = 0; ci < chunks.length; ci += 1) {
      if (historicalLmv2ShouldAbort(opts, symAtStart, refreshToken)) return null;
      if (loadSerial !== target.historicalLmv2LoadSerial) return null;
      const ch = chunks[ci];
      const fromIso = unixToIsoZExact(ch.from_close_unix);
      const toIso = unixToIsoZExact(ch.to_close_unix);
      const histPd = historicalLmv2HistoricalPoolDetail();
      const cacheKey = SC_HELPERS
        ? SC_HELPERS.historicalLmv2ChunkCacheKey(
          symAtStart,
          target.tf,
          fromIso,
          toIso,
          asOfIso,
          layersKey,
          histPd
        )
        : null;
      let entry = cacheKey ? chunkStore.chunks[cacheKey] : null;
      if (entry && entry.status === "ok" && entry.body && !(opts && opts.force)) {
        zoneParts.push(entry.body.zones || []);
        lastBody = entry.body;
        loadedChunks += 1;
        cacheHits += 1;
        totalCloseCount += Number(entry.body.pilot_close_count) || 0;
        continue;
      }
      if (entry && entry.status === "error" && !retryErrorChunks) {
        failedChunks += 1;
        continue;
      }
      cacheMisses += 1;
      let body = null;
      try {
        body = await sendJson("/api/research/historical-lld-v2-pools", "POST", {
          symbol: symAtStart,
          timeframe: target.tf,
          pool_detail: histPd,
          from_close: fromIso,
          to_close: toIso,
          as_of_close: asOfIso,
          include_active: historicalLmv2ActiveEnabled(),
          include_remaining: allowRemaining,
          remaining_limit: 6500,
        }, {
          sourceAction: "historical-lld-v2-pools",
          pane: target.paneId || target.id,
          timeframe: target.tf,
          signal: (opts && opts.signal) || undefined,
        });
      } catch (err) {
        if (err && err.name === "AbortError") throw err;
        if (SC_HELPERS && cacheKey) {
          SC_HELPERS.touchHistoricalLmv2ChunkCache(chunkStore, cacheKey, {
            status: "error",
            error: String(err && err.message ? err.message : err),
            at: Date.now(),
          });
        }
        failedChunks += 1;
        continue;
      }
      const pdSerialChunk = state.historicalLmv2PdSwitchSerial || 0;
      if (!historicalLmv2StaticResponseOk(body, histPd, pdSerialChunk)) {
        if (SC_HELPERS && cacheKey) {
          SC_HELPERS.touchHistoricalLmv2ChunkCache(chunkStore, cacheKey, {
            status: "error",
            error: (body && body.message) || "PD mismatch or request failed",
            at: Date.now(),
          });
        }
        failedChunks += 1;
        continue;
      }
      if (SC_HELPERS && cacheKey) {
        SC_HELPERS.touchHistoricalLmv2ChunkCache(chunkStore, cacheKey, {
          status: "ok",
          body: body,
          at: Date.now(),
        });
      }
      zoneParts.push(body.zones || []);
      lastBody = body;
      loadedChunks += 1;
      totalCloseCount += Number(body.pilot_close_count) || 0;
    }
    if (historicalLmv2ShouldAbort(opts, symAtStart, refreshToken)) return null;
    if (loadSerial !== target.historicalLmv2LoadSerial) return null;
    if (!historicalLmv2PoolsEnabled()) return null;
    const rawZoneCount = zoneParts.reduce(function (acc, part) {
      return acc + ((part && part.length) || 0);
    }, 0);
    if (!zoneParts.length) {
      const hasPrior =
        SC_HELPERS && SC_HELPERS.countHistoricalLmv2Overlays
          ? SC_HELPERS.countHistoricalLmv2Overlays(target.pendingOverlays || []) > 0
          : false;
      const retain = failedChunks > 0 && hasPrior;
      updateHistoricalLmv2Hint(null, {
        _outOfCoverage: true,
        message: retain
          ? "chunk load failed (keeping prior overlay)"
          : failedChunks
            ? "chunk load failed"
            : "no zones loaded",
      });
      debugSnap.overlay_clear_reason = retain ? "none_all_chunks_failed" : "none_empty_zone_parts";
      debugSnap.chunks_planned = chunks.length;
      debugSnap.chunks_loaded = loadedChunks;
      debugSnap.chunks_failed = failedChunks;
      debugSnap.raw_zone_count = rawZoneCount;
      recordHistoricalLmv2DebugSnapshot(target, debugSnap);
      return null;
    }
    const mergedZones = SC_HELPERS ? SC_HELPERS.mergeHistoricalLmv2Zones(zoneParts) : zoneParts[0];
    const clipFrom = Math.min(
      viewport.view_from_close_unix,
      viewport.display_from_close_unix != null
        ? viewport.display_from_close_unix
        : viewport.view_from_close_unix
    );
    const clipTo = Math.max(
      viewport.view_to_close_unix,
      viewport.display_to_close_unix != null
        ? Math.min(viewport.display_to_close_unix, asOfUnix)
        : viewport.view_to_close_unix
    );
    const clipToBounded = Math.min(clipTo, asOfUnix);
    let drawnCount = 0;
    if (SC_HELPERS) {
      const clipped = SC_HELPERS.clipZonesForWindow(mergedZones, clipFrom, clipToBounded);
      drawnCount = (clipped || []).length;
      if (mergedZones.length === 0) {
        debugSnap.overlay_clear_reason = "empty_membership";
        syncOverlays(
          target,
          SC_HELPERS.applyHistoricalLmv2ToOverlays(
            target.pendingOverlays || [],
            mergedZones,
            clipFrom,
            clipToBounded
          )
        );
      } else {
        debugSnap.overlay_clear_reason = "replace_success";
        syncOverlays(
          target,
          SC_HELPERS.applyHistoricalLmv2ToOverlays(
            target.pendingOverlays || [],
            mergedZones,
            clipFrom,
            clipToBounded
          )
        );
        target.historicalLmv2LastGood = {
          mergedZones: mergedZones,
          clipFrom: clipFrom,
          clipTo: clipToBounded,
          asOfUnix: asOfUnix,
          at: Date.now(),
        };
      }
    }
    debugSnap.replay_as_of_iso = asOfIso;
    debugSnap.viewport_from_iso = unixToIsoZExact(clipFrom);
    debugSnap.viewport_to_iso = unixToIsoZExact(clipToBounded);
    debugSnap.chunks_planned = chunks.length;
    debugSnap.chunks_loaded = loadedChunks;
    debugSnap.chunks_failed = failedChunks;
    debugSnap.cache_hits = cacheHits;
    debugSnap.cache_misses = cacheMisses;
    debugSnap.raw_zone_count = rawZoneCount;
    debugSnap.merged_zone_count = (mergedZones || []).length;
    debugSnap.drawn_zone_count = drawnCount;
    recordHistoricalLmv2DebugSnapshot(target, debugSnap);
    if (lastBody) {
      const activeIds = {};
      (mergedZones || []).forEach(function (z) {
        if (z && z.pool_id) activeIds[z.pool_id] = true;
      });
      lastBody = Object.assign({}, lastBody, {
        pilot_close_count: totalCloseCount,
        pool_count: Object.keys(activeIds).length,
        segment_count: (mergedZones || []).length,
        historical_lmv2_chunks_loaded: loadedChunks,
        historical_lmv2_chunks_planned: chunks.length,
        historical_lmv2_chunks_failed: failedChunks,
        historical_lmv2_coverage_complete: closeCoverage ? closeCoverage.complete : undefined,
        historical_lmv2_coverage_missing: closeCoverage ? closeCoverage.missing_count : undefined,
        historical_lmv2_debug: historicalLmv2DebugEnabled() ? debugSnap : undefined,
      });
    }
    return lastBody;
  }

  function applyHistoricalLmv2StaticTimelineRender(targets, plan, cache, symAtStart, opts) {
    if (!SC_HELPERS || !targets.length) return null;
    const tf = targets[0].tf;
    const windows = plan.windows || [];
    const histPd = historicalLmv2HistoricalPoolDetail();
    const zoneParts = SC_HELPERS.gatherStaticTimelineZoneParts(
      cache,
      symAtStart,
      tf,
      windows,
      histPd
    );
    const mergedZones = SC_HELPERS.mergeHistoricalLmv2Zones(zoneParts);
    const cov = SC_HELPERS.staticTimelineWindowCoverage(
      windows,
      cache,
      symAtStart,
      tf,
      plan.visible_from_close_unix,
      plan.visible_to_close_unix,
      histPd
    );
    const clipFrom = plan.visible_from_close_unix;
    const clipTo = plan.visible_to_close_unix;
    const activeIds = {};
    (mergedZones || []).forEach(function (z) {
      if (z && z.pool_id) activeIds[z.pool_id] = true;
    });
    const selected = state.historicalLmv2SelectedRange;
    let displayStatus = "LOADING";
    if (cov.complete) displayStatus = "COMPLETE";
    else if (cov.windows.windows_missing > 0 && cov.windows.windows_loaded > 0) displayStatus = "INCOMPLETE";
    else if (cov.windows.windows_loaded === 0) displayStatus = opts && opts.loading ? "LOADING" : "INCOMPLETE";
    const hintBody = {
      historical_lmv2_mode: "static_timeline",
      selected_from_close: selected ? unixToIsoZExact(selected.from_close_unix) : null,
      selected_to_close: selected ? unixToIsoZExact(selected.to_close_unix) : null,
      visible_from_close: unixToIsoZExact(clipFrom),
      visible_to_close: unixToIsoZExact(clipTo),
      static_windows_planned: cov.windows.windows_planned,
      static_windows_loaded: cov.windows.windows_loaded,
      static_windows_missing: cov.windows.windows_missing,
      loaded_close_count: cov.closes.covered_count,
      required_close_count: cov.closes.required_count,
      missing_close_count: cov.closes.missing_count,
      pool_count: Object.keys(activeIds).length,
      segment_count: (mergedZones || []).length,
      static_display_status: displayStatus,
      historical_lmv2_coverage_complete: cov.complete,
      pool_detail: histPd,
    };
    let paintedTotal = 0;
    state.historicalLmv2StaticBody = hintBody;
    targets.forEach(function (target) {
      if (!target) return;
      const nextOverlays = SC_HELPERS.applyHistoricalLmv2ToOverlays(
        target.pendingOverlays || [],
        mergedZones,
        clipFrom,
        clipTo
      );
      if (SC_HELPERS && SC_HELPERS.countHistoricalLmv2Overlays) {
        paintedTotal += SC_HELPERS.countHistoricalLmv2Overlays(nextOverlays);
      }
      syncOverlays(target, nextOverlays);
    });
    hintBody.zones_painted_count = paintedTotal;
    hintBody.historical_lmv2_overlay_source = historicalLmv2PreloadReady()
      ? "preloaded_static"
      : "static_timeline_lazy";
    if (paintedTotal === 0 && mergedZones && mergedZones.length > 0) {
      hintBody.render_note = "KEINE POOLZONEN IM SICHTBAREN BEREICH";
    } else if (paintedTotal === 0 && displayStatus === "COMPLETE") {
      hintBody.render_note = "KEINE POOLZONEN IM SICHTBAREN BEREICH";
    } else {
      hintBody.render_note = null;
    }
    state.historicalLmv2StaticBody = hintBody;
    updateHistoricalLmv2Hint(hintBody);
    if (state.historicalLmv2ExplicitLoad || state.historicalLmv2LoadStatus.phase === "LOADING") {
      const loadPhase =
        displayStatus === "LOADING"
          ? "LOADING"
          : paintedTotal === 0 && (mergedZones || []).length > 0
            ? "NO_VISIBLE_ZONES"
            : cov.complete
              ? "DATA_COMPLETE"
              : "INCOMPLETE";
      updateHistoricalLmv2LoadStatus({
        phase: loadPhase,
        pd: histPd,
        selected_from: hintBody.selected_from_close,
        selected_to: hintBody.selected_to_close,
        visible_from: hintBody.visible_from_close,
        visible_to: hintBody.visible_to_close,
        windows_loaded: cov.windows.windows_loaded,
        windows_total: cov.windows.windows_planned,
        segments_loaded: hintBody.segment_count,
        zones_painted: paintedTotal,
        message: hintBody.render_note || null,
      });
      if (loadPhase === "DATA_COMPLETE" || loadPhase === "NO_VISIBLE_ZONES" || loadPhase === "INCOMPLETE") {
        state.historicalLmv2ExplicitLoad = false;
      }
    }
    return hintBody;
  }

  async function refreshHistoricalLmv2StaticTimeline(pane, opts) {
    updateHistoricalLmv2UiChrome();
    if (!historicalLmv2PoolsEnabled() || !historicalLmv2StaticTimelineEnabled()) {
      return refreshHistoricalLmv2Core(pane, opts);
    }
    if (!historicalLmv2ActiveEnabled()) {
      return refreshHistoricalLmv2Core(pane, opts);
    }
    const targets = [];
    if (pane && paneSupportsHistoricalLmv2(pane)) {
      targets.push(pane);
    } else if (!pane) {
      visibleIds().forEach(function (pid) {
        const p = state.panes[pid];
        if (p && paneSupportsHistoricalLmv2(p)) targets.push(p);
      });
    }
    if (!targets.length || !state.symbol || !SC_HELPERS) {
      updateHistoricalLmv2Hint(null, { _outOfCoverage: true, message: "static timeline requires DOGEUSDT 15m PD10" });
      return;
    }
    if (opts && opts.commitSelectedRange) {
      const parsed = SC_HELPERS.parseStaticTimelineSelectedRangeFromInputs();
      if (!parsed) {
        updateHistoricalLmv2Hint(null, { _outOfCoverage: true, message: "invalid From/To UTC for selected range" });
        return;
      }
      state.historicalLmv2SelectedRange = parsed;
    }
    const symAtStart = state.symbol;
    const tfSec = TF_SEC[targets[0].tf] || 900;
    const loadSerial = (state.historicalLmv2StaticLoadSerial || 0) + 1;
    state.historicalLmv2StaticLoadSerial = loadSerial;
    const chart = api(targets[0]);
    const selected = state.historicalLmv2SelectedRange;
    const desired = SC_HELPERS.resolveStaticTimelineDesiredWindow(
      targets[0],
      tfSec,
      chart,
      { selected_range: selected }
    );
    const plan = SC_HELPERS.planStaticTimelineLoadForVisible(
      desired.visible_from_close_unix,
      desired.visible_to_close_unix,
      selected,
      SC_HELPERS.STATIC_TIMELINE_PREFETCH_WINDOWS
    );
    if (!plan.windows.length) {
      updateHistoricalLmv2Hint(null, { _outOfCoverage: true, message: "no static windows for visible range" });
      return;
    }
    const cache = state.historicalLmv2StaticCache || { windows: {}, order: [] };
    state.historicalLmv2StaticCache = cache;
    state.historicalLmv2StaticInflight = true;
    if (state.historicalLmv2ExplicitLoad) {
      updateHistoricalLmv2LoadStatus({
        phase: "LOADING",
        pd: historicalLmv2HistoricalPoolDetail(),
        selected_from: selected ? unixToIsoZExact(selected.from_close_unix) : null,
        selected_to: selected ? unixToIsoZExact(selected.to_close_unix) : null,
        visible_from: unixToIsoZExact(plan.visible_from_close_unix),
        visible_to: unixToIsoZExact(plan.visible_to_close_unix),
        loaded_from: unixToIsoZExact(plan.load_from_close_unix),
        loaded_to: unixToIsoZExact(plan.load_to_close_unix),
        windows_loaded: 0,
        windows_total: plan.windows.length,
      });
    }
    applyHistoricalLmv2StaticTimelineRender(targets, plan, cache, symAtStart, { loading: true });
    let hadError = false;
    for (let wi = 0; wi < plan.windows.length; wi += 1) {
      if (state.symbol !== symAtStart) {
        state.historicalLmv2StaticInflight = false;
        return;
      }
      if (loadSerial !== state.historicalLmv2StaticLoadSerial) {
        state.historicalLmv2StaticInflight = false;
        return;
      }
      const w = plan.windows[wi];
      const fromIso = unixToIsoZExact(w.from_close_unix);
      const toIso = unixToIsoZExact(w.to_close_unix);
      const histPd = historicalLmv2HistoricalPoolDetail();
      const cacheKey = SC_HELPERS.staticTimelineCacheKey(
        symAtStart,
        targets[0].tf,
        fromIso,
        toIso,
        histPd
      );
      const entry = cache.windows[cacheKey];
      if (entry && entry.status === "ok" && entry.body && !(opts && opts.force)) {
        applyHistoricalLmv2StaticTimelineRender(targets, plan, cache, symAtStart, {
          loading: wi < plan.windows.length - 1,
        });
        continue;
      }
      let body = null;
      const pdSerialAtStart = state.historicalLmv2PdSwitchSerial || 0;
      try {
        body = await sendJson("/api/research/historical-lld-v2-static-timeline", "POST", {
          symbol: symAtStart,
          timeframe: "15m",
          pool_detail: histPd,
          from_close: fromIso,
          to_close: toIso,
          include_active: true,
        }, {
          sourceAction: "historical-lmv2-static-timeline",
          signal: (opts && opts.signal) || undefined,
        });
      } catch (err) {
        state.historicalLmv2StaticInflight = false;
        if (err && err.name === "AbortError") return;
        hadError = true;
        if (state.historicalLmv2StaticBody) {
          state.historicalLmv2StaticBody.static_display_status = "ERROR";
          updateHistoricalLmv2Hint(state.historicalLmv2StaticBody);
        }
        throw err;
      }
      if (pdSerialAtStart !== (state.historicalLmv2PdSwitchSerial || 0)) {
        state.historicalLmv2StaticInflight = false;
        return;
      }
      if (!historicalLmv2StaticResponseOk(body, histPd, pdSerialAtStart)) {
        touchStaticTimelineCacheEntry(cache, cacheKey, {
          status: "error",
          at: Date.now(),
          message: (body && body.message) || "PD mismatch or request failed",
        });
        hadError = true;
        applyHistoricalLmv2StaticTimelineRender(targets, plan, cache, symAtStart, { loading: false });
        if (state.historicalLmv2StaticBody) {
          state.historicalLmv2StaticBody.static_display_status = "ERROR";
          updateHistoricalLmv2Hint(state.historicalLmv2StaticBody);
        }
        continue;
      }
      touchStaticTimelineCacheEntry(cache, cacheKey, { status: "ok", body: body, at: Date.now() });
      if (state.historicalLmv2ExplicitLoad) {
        updateHistoricalLmv2LoadStatus({
          phase: "LOADING",
          windows_loaded: wi + 1,
          windows_total: plan.windows.length,
        });
      }
      applyHistoricalLmv2StaticTimelineRender(targets, plan, cache, symAtStart, {
        loading: wi < plan.windows.length - 1 && !hadError,
      });
    }
    state.historicalLmv2StaticInflight = false;
    if (state.historicalLmv2ExplicitLoad && hadError) {
      updateHistoricalLmv2LoadStatus({
        phase: "ERROR",
        message: "Static window request failed — see hint",
      });
      state.historicalLmv2ExplicitLoad = false;
    }
    if (state.symbol !== symAtStart) return;
    if (loadSerial !== state.historicalLmv2StaticLoadSerial) return;
    applyHistoricalLmv2StaticTimelineRender(targets, plan, cache, symAtStart, { loading: false });
  }

  async function refreshHistoricalLmv2Viewport(pane, opts) {
    return refreshHistoricalLmv2Core(pane, opts);
  }

  async function refreshHistoricalLmv2(pane, opts) {
    updateHistoricalLmv2UiChrome();
    if (historicalLmv2PreloadReady()) {
      return renderHistoricalLmv2Preloaded(pane, opts);
    }
    if (historicalLmv2UseStaticLazyPath()) {
      return refreshHistoricalLmv2StaticTimeline(pane, opts);
    }
    if (historicalLmv2PreloadedStaticEnabled()) {
      updateHistoricalLmv2PreloadHint();
      updateHistoricalLmv2Hint(null, {
        _outOfCoverage: true,
        message:
          "Preload idle — run “Preload historical pools” or turn off Preloaded static for lazy static",
      });
      return;
    }
    return refreshHistoricalLmv2Core(pane, opts);
  }

  async function refreshHistoricalLmv2Core(pane, opts) {
    if (!historicalLmv2PoolsEnabled()) {
      const stripTargets = pane
        ? [pane]
        : visibleIds().map(function (pid) { return state.panes[pid]; });
      stripTargets.forEach(function (target) {
        if (!target) return;
        syncOverlays(
          target,
          SC_HELPERS
            ? SC_HELPERS.stripHistoricalLmv2Overlays(target.pendingOverlays || [])
            : (target.pendingOverlays || [])
        );
      });
      updateHistoricalLmv2Hint(null);
      return;
    }
    const targets = [];
    if (pane && paneSupportsHistoricalLmv2(pane)) {
      targets.push(pane);
    } else if (!pane) {
      visibleIds().forEach(function (pid) {
        const p = state.panes[pid];
        if (p && paneSupportsHistoricalLmv2(p)) targets.push(p);
      });
    }
    if (!targets.length || !state.symbol) {
      updateHistoricalLmv2Hint(null, {
        _outOfCoverage: true,
        message: "requires DOGEUSDT 15m PD10 in pilot window",
      });
      return;
    }
    const symAtStart = state.symbol;
    const refreshToken = (state.historicalLmv2RefreshToken || 0) + 1;
    state.historicalLmv2RefreshToken = refreshToken;
    const ctx = { symAtStart: symAtStart, refreshToken: refreshToken };
    let lastBody = null;
    try {
      for (let i = 0; i < targets.length; i += 1) {
        const b = await refreshHistoricalLmv2OnePane(targets[i], opts, ctx);
        if (b) lastBody = b;
      }
    } catch (err) {
      if (err && err.name === "AbortError") return;
      const el = $("researchHistoricalLmv2Hint");
      if (el && historicalLmv2PoolsEnabled()) {
        el.hidden = false;
        el.textContent =
          "Historical LLD V2 · Fehler: " + (err.message || err) + " (overlays retained)";
      }
      throw err;
    }
    if (historicalLmv2ShouldAbort(opts, symAtStart, refreshToken)) return;
    updateHistoricalLmv2Hint(lastBody);
  }

  function renderEndUnixForScannerPane(pane) {
    const candles = (pane.pendingData && pane.pendingData.candles) || [];
    if (!candles.length) return null;
    const tfSec = TF_SEC[pane.tf] || 900;
    const last = candles[candles.length - 1];
    const open = Number(last.time);
    if (!Number.isFinite(open)) return null;
    return open + tfSec;
  }

  async function refreshScannerCommonPools(pane, opts) {
    if (scannerCommonDisplayMode() === "timeline") {
      return refreshScannerCommonTimeline(pane, opts);
    }
    const target = pane || paneForScannerCommon();
    const gen = opts && opts.gen != null ? opts.gen : state.loadGen;
    if (!scannerPoolsCommonEnabled()) {
      if (target) {
        syncOverlays(target, stripScannerCommonOverlays(target.pendingOverlays || []));
      }
      updateScannerCommonHint(null);
      return;
    }
    if (!target || target.tf !== "15m" || !state.symbol) {
      setScannerCommonWaiting("Scanner Pools (COMMON): waiting for loaded 15m pane");
      return;
    }
    const decisionIso = resolveScannerCommonDecisionIso(target);
    if (!decisionIso) {
      setScannerCommonWaiting(
        "Scanner Pools (COMMON): waiting for closed 15m bar" +
          (target.id ? " (" + target.id + ")" : "")
      );
      return;
    }
    const histMode = scannerCommonIsHistoricalMode(target);
    const decisionCloseUnix = Math.floor(Date.parse(decisionIso) / 1000);
    const renderEnd = histMode
      ? decisionCloseUnix
      : renderEndUnixForScannerPane(target);
    let body = null;
    const cacheVer = (state.workspace && state.workspace.scanner_common_config_version) || "-";
    let cacheKey = null;
    if (SC_HELPERS && !(opts && opts.force)) {
      cacheKey = SC_HELPERS.scannerCommonCacheKey(
        state.symbol,
        "15m",
        decisionIso,
        cacheVer
      );
      if (state.scannerCommonCache && state.scannerCommonCache[cacheKey]) {
        body = state.scannerCommonCache[cacheKey];
      }
    }
    try {
      if (!body) {
        body = await sendJson("/api/research/scanner-pools-common", "POST", {
          symbol: state.symbol,
          timeframe: "15m",
          decision_close: decisionIso,
          render_end: renderEnd,
        }, {
          sourceAction: histMode ? "scanner-common-pools-hist" : "scanner-common-pools",
          pane: target.paneId || target.id,
          timeframe: "15m",
          signal: (opts && opts.signal) || undefined,
        });
        if (SC_HELPERS && cacheKey && body) {
          const ver = body.config_version != null ? body.config_version : cacheVer;
          cacheKey = SC_HELPERS.scannerCommonCacheKey(
            state.symbol,
            "15m",
            decisionIso,
            ver
          );
          state.scannerCommonCache[cacheKey] = body;
        }
      }
    } catch (err) {
      if (err && err.name === "AbortError") return;
      throw err;
    }
    if (gen !== state.loadGen) return;
    syncOverlays(
      target,
      mergeScannerCommonOverlays(target.pendingOverlays || [], body.overlays || [])
    );
    updateScannerCommonHint(body);
    if (SC_HELPERS && target && !histMode) {
      const ctx = scannerCommonDecisionContext(target);
      const closedOpen = SC_HELPERS.lastClosedBarOpenOnPane(
        target,
        ctx.tfSec,
        SC_HELPERS.resolveScannerCommonAsOfUnix(ctx)
      );
      state.scannerCommonPollCoalesce = SC_HELPERS.markScannerCommonPollRefreshed(
        state.scannerCommonPollCoalesce,
        closedOpen
      );
    }
  }

  const SCANNER_COMMON_POLL_DEBOUNCE_MS = 80;

  function flushScannerCommonPollRefresh() {
    const co = state.scannerCommonPollCoalesce;
    if (!co || co.inflight || (!scannerPoolsCommonEnabled() && !causalLldLandscapeEnabled())) return;
    const pid = co.pendingPaneId;
    const closedOpen = co.pendingClosedOpen;
    if (!pid || closedOpen == null) return;
    const pane = state.panes[pid];
    if (!pane || pane.tf !== "15m") {
      co.pendingPaneId = null;
      co.pendingClosedOpen = null;
      return;
    }
    const target = paneForScannerCommon();
    if (!target || target.id !== pane.id) {
      co.pendingPaneId = null;
      co.pendingClosedOpen = null;
      return;
    }
    if (lastClosedBarTime(pane) !== closedOpen) {
      co.pendingPaneId = null;
      co.pendingClosedOpen = null;
      return;
    }
    co.inflight = true;
    co.pendingPaneId = null;
    co.pendingClosedOpen = null;
    const jobs = [];
    if (scannerPoolsCommonEnabled()) {
      jobs.push(refreshScannerCommonPools(pane, { gen: state.loadGen }));
    }
    if (causalLldLandscapeEnabled()) {
      jobs.push(refreshCausalLldLandscape(pane, { gen: state.loadGen }));
    }
    Promise.all(jobs)
      .catch(function (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] research pool poll refresh", err); } catch (e) { /* ignore */ }
        }
      })
      .finally(function () {
        co.inflight = false;
        if (co.pendingPaneId != null && co.pendingClosedOpen != null) {
          flushScannerCommonPollRefresh();
        }
      });
  }

  function scheduleLiveMicroLldV2RefreshOnNewClosedBar(pane, prevClosedOpen, nextClosedOpen) {
    if (!pane || !liveMicroLldV2Enabled() || !paneSupportsLiveMicroLldV2(pane)) return;
    if (isHistoricalReplay() || historyBlocksLive()) return;
    if (prevClosedOpen == null || nextClosedOpen == null) return;
    if (Number(prevClosedOpen) === Number(nextClosedOpen)) return;
    void refreshLiveMicroLldV2(pane, { gen: state.loadGen }).catch(function (err) {
      if (!(err && err.name === "AbortError")) {
        try { console.warn("[research] live-micro-lld-v2 poll refresh", err); } catch (e) { /* ignore */ }
      }
    });
  }

  function scheduleScannerCommonRefreshOnNewClosedBar(pane, prevClosedOpen, nextClosedOpen) {
    if (!pane || !SC_HELPERS) return;
    if (isHistoricalReplay()) return;
    const target = paneForScannerCommon();
    const should = SC_HELPERS.shouldScheduleScannerCommonPollRefresh({
      checkboxEnabled: scannerPoolsCommonEnabled() || causalLldLandscapeEnabled(),
      paneTf: pane.tf,
      isCommonTargetPane: !!(target && target.id === pane.id),
      hasLoadedCandles: !!(pane.pendingData && pane.pendingData.candles && pane.pendingData.candles.length),
      prevClosedOpen: prevClosedOpen,
      nextClosedOpen: nextClosedOpen,
      isHistoricalReplay: isHistoricalReplay(),
    });
    if (!should) return;
    const co = state.scannerCommonPollCoalesce;
    const decision = SC_HELPERS.coalesceScannerCommonPollSchedule(
      co,
      pane.id,
      nextClosedOpen
    );
    state.scannerCommonPollCoalesce = decision.bucket;
    if (!decision.schedule) return;
    if (co.timer) clearTimeout(co.timer);
    co.timer = setTimeout(function () {
      co.timer = null;
      flushScannerCommonPollRefresh();
    }, SCANNER_COMMON_POLL_DEBOUNCE_MS);
  }

  function drawToolbarTargetPaneId() {
    if (state.paneFs && state.panes[state.paneFs]) return state.paneFs;
    if (state.drawToolbarPane && visibleIds().indexOf(state.drawToolbarPane) >= 0) {
      return state.drawToolbarPane;
    }
    const vis = visibleIds();
    return vis.length ? vis[0] : PANE_IDS[0];
  }

  function mountDrawToolbar(paneId) {
    const pid = paneId || drawToolbarTargetPaneId();
    if (!pid || visibleIds().indexOf(pid) < 0) return;
    state.drawToolbarPane = pid;
    const pane = state.panes[pid];
    const bar = $("trpDrawToolbar");
    if (!pane || !bar) return;
    const host = pane.el.querySelector(".trp-pane-draw-host");
    if (!host) return;
    if (bar.parentElement !== host) host.appendChild(bar);
    const nav = $("trpPaneNavControls");
    if (nav && nav.parentElement !== host) host.appendChild(nav);
  }

  function buildTools() {
    const host = $("trpTools");
    if (!host) return;
    host.innerHTML = "";
    TOOLS.forEach(function (pair) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "trp-tool-btn" + (pair[0] === "select" ? " active" : "");
      btn.dataset.tool = pair[0];
      btn.title = pair[1];
      btn.setAttribute("aria-label", pair[1]);
      btn.textContent = {
        select: "↖",
        trend: "/",
        hline: "—",
        vline: "|",
        rectangle: "▭",
        circle: "○",
        arrow: "→",
        measure: "⤢",
        long_position: "L",
        short_position: "S",
      }[pair[0]] || pair[0];
      btn.addEventListener("click", function () { setTool(pair[0]); });
      host.appendChild(btn);
    });
  }

  function buildPanes() {
    const root = $("researchWorkspace");
    root.innerHTML = "";
    const paneSymbols = isMultiManualMode() ? readPaneSymbolsFromStorage() : {};
    const paneExactOrigin = isMultiManualMode() ? readPaneExactOriginFlags() : {};
    PANE_IDS.forEach(function (pid) {
      const wrap = document.createElement("div");
      wrap.className = "trp-pane" + (isMultiManualMode() ? " trp-pane-multi" : "");
      wrap.dataset.paneId = pid;
      const symControl = isMultiManualMode()
        ? '<select class="trp-pane-symbol trp-pane-symbol-select" title="Symbol"></select>'
        : '<span class="trp-pane-symbol"></span>';
      const multiPoolUi = isMultiManualMode()
        ? '<span class="trp-pane-sep">|</span>' +
          '<label class="trp-pane-pool-toggle" title="ACTIVE Pools nur diese Kachel">' +
          '<input type="checkbox" class="trp-pane-pool-active" autocomplete="off"> ACTIVE</label>' +
          '<span class="trp-pane-pool-status"></span>'
        : "";
      wrap.innerHTML =
        '<div class="trp-pane-header">' +
        symControl + '<span class="trp-pane-sep">|</span>' +
        '<select class="trp-pane-tf"></select>' +
        multiPoolUi +
        '<button type="button" class="trp-reset" title="Chartansicht zurücksetzen" aria-label="Chartansicht zurücksetzen">⟲</button>' +
        '<button type="button" class="trp-fs" title="Chart Vollbild" aria-label="Chart Vollbild">⛶</button>' +
        '<div class="trp-pane-draw-host"></div>' +
        '<span class="trp-pane-status"></span></div>' +
        '<iframe class="trp-pane-frame" title="' + pid + '"></iframe>';
      const tfSel = wrap.querySelector(".trp-pane-tf");
      const defaultTf = isMultiManualMode() ? (DEFAULT_TFS_MULTI[pid] || "5m") : DEFAULT_TFS[pid];
      TIMEFRAMES.forEach(function (tf) {
        const opt = document.createElement("option");
        opt.value = tf;
        opt.textContent = tf;
        tfSel.appendChild(opt);
      });
      tfSel.value = defaultTf;
      const iframe = wrap.querySelector("iframe");
      const gate = makeReadyGate();
      const pane = {
        id: pid,
        el: wrap,
        iframe: iframe,
        tf: defaultTf,
        symbol: isMultiManualMode() ? (paneSymbols[pid] || DEFAULT_PANE_SYMBOLS[pid]) : "",
        exactOriginEnabled: isMultiManualMode() ? !!paneExactOrigin[pid] : false,
        obl1000: {
          leaseId: null,
          leaseSymbol: null,
          leaseDepth: null,
          leaseGen: 0,
          uiState: "DISABLED",
        },
        ready: false,
        phase: "IFRAME_LOADING",
        readyPromise: gate.promise,
        _resolveReady: gate.resolve,
        overlayPayloads: {},
        lastTimes: new Set(),
        paneGen: 0,
        vpGen: 0,
        vpTimer: null,
        vpAbort: null,
        obpGen: 0,
        obpTimer: null,
        obpAbort: null,
        oblGen: 0,
        oblTimer: null,
        oblAbort: null,
        oblInflight: false,
        ptbGen: 0,
        ptbTimer: null,
        ptbAbort: null,
        opiGen: 0,
        opiTimer: null,
        opiAbort: null,
        opiInflight: false,
        opiPending: false,
        opiRangeWait: 0,
        opiRangeTimer: null,
        opiRetryTimer: null,
        opiRetryCount: 0,
        opiLastFinal1mWatermark: null,
        opiDisplayStore: null,
        opiDisplayStoreCtx: null,
        opiLastAppliedBars: null,
      };
      state.panes[pid] = pane;
      iframe.addEventListener("load", function () {
        attachBridge(pane);
      });
      iframe.src = dashUrl("/static/research_trp/pane.html?v=" + ASSET_V);
      tfSel.addEventListener("change", function () {
        pane.tf = tfSel.value;
        abortStalePaneWork(pane);
        if (isHistoricalReplay() && state.replayWindow && state.replayTargetTs != null) {
          const rw = state.replayWindow;
          const reqReplayGen = state.replayGen;
          loadPane(pid, {
            force: false,
            sourceAction: "tf-change-replay",
            from: rw.from,
            to: rw.to,
            jumpToUnix: state.replayTargetTs,
            jumpPadSec: rw.viewPad,
            replayGen: reqReplayGen,
          }).then(function () {
            if (reqReplayGen !== state.replayGen) return;
            return jumpChartsToUnix(state.replayTargetTs, rw.viewPad);
          }).then(function () {
            enforceReplayViewOnAllPanes();
          }).catch(function (err) {
            setStatus("TF-Wechsel Replay fehlgeschlagen: " + (err.message || err), "error");
          });
        } else {
          readHistoryFromUi();
          let center = null;
          if (state.gotoNavViewCenterTs != null && Number.isFinite(Number(state.gotoNavViewCenterTs))) {
            center = Math.floor(Number(state.gotoNavViewCenterTs));
          } else if (state.gotoNavTargetTs != null && Number.isFinite(Number(state.gotoNavTargetTs))) {
            center = Math.floor(Number(state.gotoNavTargetTs));
          }
          const target = center;
          const gen = state.loadGen;
          const needJump = !isHistoricalReplay() && Number.isFinite(target);
          const win = needJump && typeof ResearchGotoTime !== "undefined" && ResearchGotoTime.gotoLoadWindow
            ? ResearchGotoTime.gotoLoadWindow(target)
            : null;
          const pad = win && win.viewPad != null ? win.viewPad : 4 * 3600;
          loadPane(pid, { force: true, sourceAction: "tf-change", gen: gen }).then(function () {
            if (gen !== state.loadGen || !needJump) return;
            return whenReady(pane, 8000).then(function () {
              if (gen !== state.loadGen) return;
              return jumpChartsToUnix(target, pad);
            });
          }).catch(function (err) {
            setStatus("TF-Wechsel fehlgeschlagen: " + (err.message || err), "error");
          });
        }
        if (exactOriginEnabledForPane(pane) && window.PD1ExactOriginResearch) {
          PD1ExactOriginResearch.onPaneTimeframeChange(pane);
        }
      });
      const poolMini = wrap.querySelector(".trp-pane-pool-active");
      if (poolMini) {
        poolMini.checked = !!pane.exactOriginEnabled;
        poolMini.addEventListener("change", function () {
          if (suppressExactOriginToolbarEvent) return;
          syncFocusSymbolFromPane(pane);
          void setMultiPaneExactOriginEnabled(pane, poolMini.checked, "mini");
        });
      }
      wrap.querySelector(".trp-reset").addEventListener("click", function () {
        const chart = api(pane);
        if (chart && chart.resetView) chart.resetView();
        // P7E-D: overlay reload drops stale price lines — P8B resetView no longer waits on it.
        void loadOverlays(pid).catch(function () {
          /* overlay refresh optional — center already applied */
        });
      });
      wrap.querySelector(".trp-fs").addEventListener("click", function (ev) {
        ev.preventDefault();
        ev.stopPropagation();
        if (isMultiManualMode()) {
          toggleMultiPaneTileFullscreen(pid);
          return;
        }
        onResearchFullscreenUserClick();
      });
      wrap.querySelector(".trp-pane-header").addEventListener("mousedown", function () {
        syncFocusSymbolFromPane(pane);
        mountDrawToolbar(pid);
      });
      let resizeTimer = null;
      let lastBox = "0x0";
      new ResizeObserver(function () {
        if (wrap.classList.contains("pooled-hidden")) return;
        const box = wrap.clientWidth + "x" + wrap.clientHeight;
        if (box === lastBox) return;
        lastBox = box;
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(function () {
          const chart = api(pane);
          if (chart && chart.resize) chart.resize();
        }, 80);
      }).observe(wrap);
      root.appendChild(wrap);
    });
    applyLayout(state.layout, true);
    mountDrawToolbar();
  }

  function applyLayout(layout, force) {
    layout = layoutAllowedForViewMode(layout);
    if (!PANE_COUNT[layout]) layout = "1";
    if (!force && layout === state.layout && !state.paneFs) return;
    state.layout = layout;
    try { localStorage.setItem(LAYOUT_KEY, layout); } catch (e) {}
    const root = $("researchWorkspace");
    root.className = "trp-workspace layout-" + layout + (state.paneFs ? " pane-fs" : "");
    const vis = new Set(visibleIds());
    PANE_IDS.forEach(function (pid) {
      const pane = state.panes[pid];
      if (!pane) return;
      pane.el.classList.toggle("pooled-hidden", !vis.has(pid));
      pane.el.classList.toggle("pane-fs-active", state.paneFs === pid);
      const fsBtn = pane.el.querySelector(".trp-fs");
      if (fsBtn) fsBtn.classList.toggle("active", state.paneFs === pid);
    });
    document.querySelectorAll(".trp-layout-btn").forEach(function (btn) {
      btn.classList.toggle("active", btn.dataset.layout === layout);
    });
    requestAnimationFrame(function () {
      mountDrawToolbar();
      visibleIds().forEach(function (pid) {
        if (state.paneFs && pid !== state.paneFs) return;
        const chart = api(state.panes[pid]);
        if (chart) chart.resize();
      });
    });
  }

  function waitPaneSize(pane, timeoutMs) {
    return new Promise(function (resolve) {
      const t0 = Date.now();
      function tick() {
        const frame = pane && pane.iframe;
        if (frame && frame.clientWidth >= 16 && frame.clientHeight >= 16) {
          resolve(true);
          return;
        }
        if (Date.now() - t0 > (timeoutMs || 900)) {
          resolve(false);
          return;
        }
        requestAnimationFrame(tick);
      }
      tick();
    });
  }

  async function loadNewlyVisiblePanes() {
    const ids = visibleIds().filter(function (pid) {
      const pane = state.panes[pid];
      return pane && !(pane.lastTimes && pane.lastTimes.size);
    });
    if (!ids.length) return;
    await Promise.all(ids.map(function (pid) { return waitPaneSize(state.panes[pid]); }));
    await mapLimit(ids, PANE_HTTP_LIMIT, function (pid) {
      return loadPane(pid, { sourceAction: "layout-change" });
    });
    requestAnimationFrame(function () {
      ids.forEach(function (pid) {
        const chart = api(state.panes[pid]);
        if (chart && chart.resize) chart.resize();
      });
    });
  }

  function resizeVisibleChartsWithOb() {
    visibleIds().forEach(function (pid) {
      const pane = state.panes[pid];
      if (!pane) return;
      const chart = api(pane);
      if (chart && chart.resize) chart.resize();
      if (isMultiManualMode()) syncMultiPaneObLayout(pane);
    });
  }

  function isMultiGridFs() {
    return document.body.classList.contains("research-multi-grid-fs");
  }

  function setMultiGridFs(on) {
    if (on && state.paneFs) exitMultiPaneTileFullscreen();
    document.body.classList.toggle("research-multi-grid-fs", !!on);
    const btn = $("researchMultiGridFsBtn");
    if (btn) btn.classList.toggle("active", !!on);
    requestAnimationFrame(resizeVisibleChartsWithOb);
  }

  function exitMultiPaneTileFullscreen() {
    state.paneFs = null;
    document.body.classList.remove("research-multi-tile-fs");
    setResearchChartImmersiveFs(false);
    restoreWorkspaceGeomFromFs();
    applyLayout(state.layout, true);
    requestAnimationFrame(resizeVisibleChartsWithOb);
    syncPaneFullscreenButtons();
  }

  function syncPaneFullscreenButtons() {
    PANE_IDS.forEach(function (pid) {
      const pane = state.panes[pid];
      if (!pane || !pane.el) return;
      const fsBtn = pane.el.querySelector(".trp-fs");
      if (!fsBtn) return;
      const active = state.paneFs === pid;
      fsBtn.classList.toggle("active", active);
      fsBtn.title = active
        ? "2×2 wiederherstellen"
        : (isMultiManualMode() ? "Kachel maximieren" : "Chart Vollbild");
      fsBtn.setAttribute("aria-label", fsBtn.title);
    });
  }

  function toggleMultiPaneTileFullscreen(paneId) {
    if (!isMultiManualMode()) {
      togglePaneFullscreen(paneId);
      return;
    }
    const entering = state.paneFs !== paneId;
    if (entering && state.panes[paneId]) syncFocusSymbolFromPane(state.panes[paneId]);
    state.paneFs = entering ? paneId : null;
    document.body.classList.toggle("research-multi-tile-fs", !!entering);
    applyLayout(state.layout, true);
    if (entering) {
      rememberWorkspaceGeomForFs();
      setResearchChartImmersiveFs(true);
      applyResearchImmersiveWorkspaceGeom();
    } else {
      setResearchChartImmersiveFs(false);
      restoreWorkspaceGeomFromFs();
    }
    syncPaneFullscreenButtons();
    requestAnimationFrame(resizeVisibleChartsWithOb);
  }

  function togglePaneFullscreen(paneId) {
    const entering = state.paneFs !== paneId;
    state.paneFs = entering ? paneId : null;
    applyLayout(state.layout, true);
    setBrowserFs(entering);
    if (entering) loadNewlyVisiblePanes();
    syncPaneFullscreenButtons();
  }

  function isBrowserFs() {
    return document.body.classList.contains("research-browser-fs");
  }

  function setResearchChartImmersiveFs(on) {
    const host = researchFullscreenRoot();
    document.body.classList.toggle("research-chart-immersive-fs", !!on);
    if (host) host.classList.toggle("research-chart-immersive-fs", !!on);
  }

  function applyResearchImmersiveWorkspaceGeom() {
    const root = $("researchWorkspace");
    const dock = $("researchChartDock");
    if (!root || !dock) return;
    dock.style.marginTop = "0";
    const shell = document.querySelector(".dashboard-content.research-trp-shell");
    const rect = shell ? shell.getBoundingClientRect() : null;
    const top = rect ? Math.max(0, Math.floor(rect.top)) : 0;
    const h = Math.max(240, window.innerHeight - top - 8);
    root.style.height = h + "px";
    root.style.minHeight = h + "px";
  }

  function setBrowserFs(on) {
    document.body.classList.toggle("research-browser-fs", !!on);
    setResearchChartImmersiveFs(!!on);
    if (on) applyResearchImmersiveWorkspaceGeom();
    const btn = $("researchFullscreenBtn");
    if (btn) btn.classList.toggle("active", !!on);
    requestAnimationFrame(function () {
      resizeVisibleCharts();
    });
  }

  let researchFsRestore = null;

  function researchFullscreenRoot() {
    return $("researchFullscreenHost") || $("researchChartDock");
  }

  function isNativeResearchFullscreen() {
    const root = researchFullscreenRoot();
    const el = document.fullscreenElement || document.webkitFullscreenElement;
    return !!(root && el && (el === root || root.contains(el)));
  }

  function rememberWorkspaceGeomForFs() {
    const root = $("researchWorkspace");
    const dock = $("researchChartDock");
    if (!root || !dock) return;
    researchFsRestore = {
      height: root.style.height,
      minHeight: root.style.minHeight,
      marginTop: dock.style.marginTop,
      dockMax: dock.classList.contains("is-max"),
    };
  }

  function restoreWorkspaceGeomFromFs() {
    if (!researchFsRestore) return;
    const root = $("researchWorkspace");
    const dock = $("researchChartDock");
    if (root) {
      root.style.height = researchFsRestore.height || "";
      root.style.minHeight = researchFsRestore.minHeight || "";
    }
    if (dock) {
      dock.style.marginTop = researchFsRestore.marginTop || "";
      dock.classList.toggle("is-max", !!researchFsRestore.dockMax);
    }
    researchFsRestore = null;
  }

  function syncResearchFullscreenUi() {
    const nativeOn = isNativeResearchFullscreen();
    const cssOn = isBrowserFs();
    const fsActive = nativeOn || cssOn;
    const btn = $("researchFullscreenBtn");
    if (btn) {
      btn.classList.toggle("active", fsActive);
      btn.title = fsActive
        ? (nativeOn ? "Vollbild beenden" : "Vollbild beenden (Fallback)")
        : "Vollbild";
    }
    if (isMultiManualMode() && state.paneFs && document.body.classList.contains("research-multi-tile-fs")) {
      syncPaneFullscreenButtons();
    } else {
      document.querySelectorAll(".trp-pane .trp-fs").forEach(function (el) {
        el.classList.toggle("active", fsActive);
      });
    }
    setResearchChartImmersiveFs(fsActive);
    if (fsActive) {
      applyResearchImmersiveWorkspaceGeom();
    } else {
      restoreWorkspaceGeomFromFs();
    }
    resizeVisibleCharts();
  }

  function exitNativeResearchFullscreen() {
    const ex =
      document.exitFullscreen ||
      document.webkitExitFullscreen ||
      document.msExitFullscreen;
    if (ex && (document.fullscreenElement || document.webkitFullscreenElement)) {
      return Promise.resolve(ex.call(document));
    }
    return Promise.resolve();
  }

  function researchFullscreenFallbackReason(err) {
    if (window.top !== window.self) {
      return "Seite läuft in einem Frame ohne Fullscreen-Erlaubnis (allow=\"fullscreen\").";
    }
    const msg = err && (err.message || String(err));
    if (msg && /gesture|activation|user/i.test(msg)) {
      return "Fullscreen wurde nicht als direkte Klickaktion akzeptiert.";
    }
    return msg || "requestFullscreen abgelehnt";
  }

  function applyResearchFullscreenCssFallback() {
    const btn = $("researchFullscreenBtn");
    if (researchFsRestore) restoreWorkspaceGeomFromFs();
    const dock = $("researchChartDock");
    if (dock && dock.classList.contains("is-max")) {
      resetWorkspaceHeight();
      setBrowserFs(false);
      return;
    }
    rememberWorkspaceGeomForFs();
    setBrowserFs(true);
    applyResearchImmersiveWorkspaceGeom();
    if (btn) btn.title = "Vollbild beenden (Fallback)";
    setStatus(
      "Vollbild: Chart-Modus (obere Leisten ausgeblendet).",
      ""
    );
    syncResearchFullscreenUi();
  }

  /** Must call requestFullscreen synchronously inside the user click stack. */
  function enterNativeResearchFullscreenFromUserGesture() {
    setResearchChartImmersiveFs(true);
    applyResearchImmersiveWorkspaceGeom();
    const root = researchFullscreenRoot();
    if (!root) {
      applyResearchFullscreenCssFallback();
      return;
    }
    const req =
      root.requestFullscreen ||
      root.webkitRequestFullscreen ||
      root.msRequestFullscreen;
    if (!req) {
      applyResearchFullscreenCssFallback();
      return;
    }
    rememberWorkspaceGeomForFs();
    let promise;
    try {
      if (root.requestFullscreen) {
        promise = root.requestFullscreen({ navigationUI: "hide" });
      } else {
        promise = req.call(root);
      }
    } catch (err) {
      try {
        console.warn("[research] native fullscreen throw", err);
      } catch (e) { /* ignore */ }
      applyResearchFullscreenCssFallback();
      return;
    }
    if (promise && typeof promise.then === "function") {
      promise.catch(function (err) {
        try {
          console.warn(
            "[research] native fullscreen rejected:",
            researchFullscreenFallbackReason(err),
            err
          );
        } catch (e) { /* ignore */ }
        applyResearchFullscreenCssFallback();
      });
    }
  }

  function onResearchFullscreenUserClick() {
    state.paneFs = null;
    if (isNativeResearchFullscreen()) {
      exitNativeResearchFullscreen().then(function () {
        syncResearchFullscreenUi();
      });
      return;
    }
    if (isBrowserFs()) {
      setBrowserFs(false);
      setResearchChartImmersiveFs(false);
      restoreWorkspaceGeomFromFs();
      applyLayout(state.layout, true);
      syncResearchFullscreenUi();
      return;
    }
    enterNativeResearchFullscreenFromUserGesture();
  }

  function toggleResearchTrueFullscreen() {
    onResearchFullscreenUserClick();
  }

  function toggleWorkspaceFullscreen() {
    onResearchFullscreenUserClick();
  }

  function resizeVisibleCharts() {
    requestAnimationFrame(function () {
      visibleIds().forEach(function (pid) {
        const chart = api(state.panes[pid]);
        if (chart && chart.resize) chart.resize();
      });
    });
  }

  function applyWorkspaceHeight(height, marginTop) {
    const dock = $("researchChartDock");
    const root = $("researchWorkspace");
    const handle = $("researchHeightHandle");
    const bar = $("researchDockBar");
    if (!dock || !root) return;
    const handleH = (bar && bar.offsetHeight) || (handle && handle.offsetHeight) || 36;
    const maxH = Math.max(240, window.innerHeight - handleH - 8);
    const h = Math.min(maxH, Math.max(240, Math.round(height)));
    let m = Math.round(marginTop);
    dock.style.marginTop = m + "px";
    const top = dock.getBoundingClientRect().top;
    if (top < 0) {
      m -= Math.round(top);
      dock.style.marginTop = m + "px";
    }
    root.style.height = h + "px";
    root.style.minHeight = h + "px";
    root.style.marginTop = "0px";
    const btn = $("researchFullscreenBtn");
    const maxed = dock.getBoundingClientRect().top <= 4 && h >= maxH - 8;
    dock.classList.toggle("is-max", maxed);
    if (btn) {
      btn.classList.toggle("active", maxed);
      btn.title = maxed ? "Zurück" : "Aufziehen";
    }
    try {
      localStorage.setItem("research.workspace_h", String(h));
      localStorage.setItem("research.workspace_mt", String(m));
    } catch (e) {}
    resizeVisibleCharts();
  }

  function resetWorkspaceHeight() {
    applyWorkspaceHeight(Math.min(640, Math.max(240, window.innerHeight - 280)), 0);
  }

  function expandWorkspaceUp() {
    const dock = $("researchChartDock");
    const handle = $("researchHeightHandle");
    if (!dock) return;
    if (dock.classList.contains("is-max")) {
      resetWorkspaceHeight();
      return;
    }
    const rect = dock.getBoundingClientRect();
    const m = parseFloat(dock.style.marginTop) || 0;
    const handleH = ($("researchDockBar") && $("researchDockBar").offsetHeight) || 36;
    applyWorkspaceHeight(window.innerHeight - handleH - 8, m - Math.max(0, rect.top));
  }

  function restoreWorkspaceHeight() {
    try {
      const h = parseInt(localStorage.getItem("research.workspace_h") || "", 10);
      const m = parseInt(localStorage.getItem("research.workspace_mt") || "", 10);
      if (!Number.isFinite(h) || h < 240 || h > window.innerHeight + 40) {
        resetWorkspaceHeight();
        return;
      }
      applyWorkspaceHeight(h, Number.isFinite(m) ? m : 0);
    } catch (e) {
      resetWorkspaceHeight();
    }
  }

  function bindHeightDrag() {
    const handle = $("researchHeightHandle");
    const dock = $("researchChartDock");
    const root = $("researchWorkspace");
    if (!handle || !dock || !root) return;
    handle.addEventListener("dblclick", function () { expandWorkspaceUp(); });
    handle.addEventListener("pointerdown", function (ev) {
      if (ev.button !== 0) return;
      ev.preventDefault();
      handle.classList.add("dragging");
      handle.setPointerCapture(ev.pointerId);
      const startY = ev.clientY;
      const startH = root.getBoundingClientRect().height;
      const startM = parseFloat(dock.style.marginTop) || 0;
      const startTop = dock.getBoundingClientRect().top;
      function onMove(e) {
        const maxUp = Math.max(0, startTop);
        const maxDown = startH - 240;
        let up = startY - e.clientY;
        up = Math.max(-maxDown, Math.min(maxUp, up));
        applyWorkspaceHeight(startH + up, startM - up);
      }
      function onUp() {
        handle.classList.remove("dragging");
        handle.removeEventListener("pointermove", onMove);
        handle.removeEventListener("pointerup", onUp);
        handle.removeEventListener("pointercancel", onUp);
      }
      handle.addEventListener("pointermove", onMove);
      handle.addEventListener("pointerup", onUp);
      handle.addEventListener("pointercancel", onUp);
    });
  }

  function refreshStatusLine() {
    const ws = state.workspace || {};
    const parts = [
      state.symbol || "—",
      "layout " + state.layout,
      isHistoricalReplay() ? "REPLAY" : "LIVE",
      "hover " + fmtUtc(state.hoverUnix),
      "sel " + fmtUtcSeconds(state.selectedUnix),
    ];
    if (state.gotoTsUtc != null) {
      parts.push("GO TO " + fmtUtcSeconds(state.gotoTsUtc));
    }
    if (state.liquidityLocationAsOf) {
      parts.push("LLD as-of " + state.liquidityLocationAsOf);
    }
    if (!state.sync) parts.push("sync off");
    if (ws.tool && ws.tool !== "select") parts.push("tool " + ws.tool);
    if (ws.selected_id) parts.push("draw " + ws.selected_id);
    const el = $("researchSelected");
    if (el) el.textContent = parts.join("  ·  ");
  }

  function defaultOrderbookProfile() {
    return { enabled: false, width: "normal", mode: "snapshot_at" };
  }

  function readStoredOrderbookProfile() {
    try {
      const raw = localStorage.getItem(OBP_KEY);
      if (!raw) return defaultOrderbookProfile();
      const out = Object.assign(defaultOrderbookProfile(), JSON.parse(raw));
      // Always current snapshot in the UI (ignore legacy history mashup).
      out.mode = "snapshot_at";
      return out;
    } catch (e) {
      return defaultOrderbookProfile();
    }
  }

  function persistOrderbookProfile() {
    try { localStorage.setItem(OBP_KEY, JSON.stringify(state.obp)); } catch (e) {}
  }

  function fillOrderbookProfileControls() {
    const obp = state.obp || defaultOrderbookProfile();
    const en = $("researchObpEnabled");
    if (en) en.checked = !!obp.enabled;
    const legend = $("researchObpLegend");
    if (legend) legend.hidden = !obp.enabled;
  }

  function applyOrderbookProfileSettings(raw, skipPersist) {
    state.obp = Object.assign(defaultOrderbookProfile(), raw || {});
    fillOrderbookProfileControls();
    if (!skipPersist) persistOrderbookProfile();
    if (!state.obp.enabled) {
      stopOrderbookProfileRefresh();
      visibleIds().forEach(function (pid) { clearPaneOrderbookProfile(state.panes[pid]); });
      return;
    }
    startOrderbookProfileRefresh();
    visibleIds().forEach(function (pid) { scheduleOrderbookProfile(state.panes[pid]); });
  }

  function obpSettingsPayload() {
    const obp = state.obp || defaultOrderbookProfile();
    return { enabled: !!obp.enabled, width: obp.width || "normal" };
  }

  function clearPaneOrderbookProfile(pane) {
    if (!pane) return;
    pane.obpGen += 1;
    if (pane.obpTimer) {
      clearTimeout(pane.obpTimer);
      pane.obpTimer = null;
    }
    if (pane.obpAbort) {
      try { pane.obpAbort.abort(); } catch (e) {}
      pane.obpAbort = null;
    }
    const chart = api(pane);
    if (chart && chart.clearOrderbookProfile) chart.clearOrderbookProfile();
  }

  function scheduleOrderbookProfile(pane) {
    if (!pane) return;
    if (pane.obpTimer) clearTimeout(pane.obpTimer);
    pane.obpTimer = setTimeout(function () {
      pane.obpTimer = null;
      refreshPaneOrderbookProfile(pane);
    }, VP_DEBOUNCE_MS);
  }

  function refreshOrderbookProfileVisible() {
    if (!state.obp || !state.obp.enabled) return;
    visibleIds().forEach(function (pid) {
      scheduleOrderbookProfile(state.panes[pid]);
    });
  }

  function stopOrderbookProfileRefresh() {
    if (state.obpRefreshTimer) {
      clearInterval(state.obpRefreshTimer);
      state.obpRefreshTimer = null;
    }
  }

  function startOrderbookProfileRefresh() {
    stopOrderbookProfileRefresh();
    if (!state.obp || !state.obp.enabled) return;
    state.obpRefreshTimer = setInterval(function () {
      if (!state.obp || !state.obp.enabled || !state.initialLoadDone) return;
      if (document.hidden) return;
      refreshOrderbookProfileVisible();
    }, OBP_REFRESH_MS);
  }

  function defaultOrderbookLevels() {
    return { enabled: false, depth: 0, mode: "aggregated", scale: "sqrt", width_px: 140 };
  }

  function oblDataDepth() {
    const d = state.obl && state.obl.depth != null ? Number(state.obl.depth) : 1000;
    if (d === 200) return 200;
    if (d === 0) return 0; // FULL extra channel
    return 1000;
  }

  function isOnDemandBookMode() {
    const d = oblDataDepth();
    return !!(state.obl && state.obl.enabled && (d === 1000 || d === 0) && !isHistoricalReplay());
  }

  function isOb1000Mode() {
    // Back-compat alias: any live on-demand book (OB1000 or FULL).
    return isOnDemandBookMode();
  }

  function oblDepthLabel(depth) {
    const d = depth != null ? Number(depth) : oblDataDepth();
    if (d === 0) return "FULL";
    if (d === 1000) return "OB1000";
    return "OB200";
  }

  function obLeaseStore(pane) {
    if (pane && isMultiManualMode()) return pane.obl1000;
    return state.obl1000;
  }

  function obLeaseStorageKey(pane) {
    if (pane && isMultiManualMode()) return OBL1000_LEASE_KEY + "." + pane.id;
    return OBL1000_LEASE_KEY;
  }

  function getOb1000LeaseId(pane) {
    const key = obLeaseStorageKey(pane);
    try {
      let id = sessionStorage.getItem(key);
      if (!id) {
        id = "tab-" + (pane && pane.id ? pane.id + "-" : "") + Math.random().toString(36).slice(2) + "-" + Date.now();
        sessionStorage.setItem(key, id);
      }
      return id;
    } catch (e) {
      return "tab-" + Date.now();
    }
  }

  function parseOb1000ApiError(err) {
    if (window.ResearchOrderbookGuard) {
      return window.ResearchOrderbookGuard.classifyOb1000Error(err);
    }
    if (!err) return null;
    const msg = String(err.message || err);
    if (msg.indexOf("symbol_not_in_pilot") >= 0 ||
        msg.indexOf("invalid_symbol") >= 0 ||
        msg.indexOf("invalid_symbol_syntax") >= 0) {
      return { code: "symbol_not_in_pilot", status: 400 };
    }
    if (msg.indexOf("unknown_lease") >= 0 || msg.indexOf("no_active_lease") >= 0) {
      return { code: "unknown_lease", status: 409 };
    }
    if (msg.indexOf("disabled") >= 0) return { code: "disabled", status: 503 };
    if (msg.indexOf("collector_unavailable") >= 0 || msg.indexOf("503") >= 0) {
      return { code: "collector_unavailable", status: 503 };
    }
    if (msg.indexOf("capacity_reached") >= 0) {
      return { code: "capacity_reached", status: 429 };
    }
    if (msg.indexOf("Too many concurrent requests") >= 0 || msg.indexOf("429") >= 0) {
      return { code: "rate_limited", status: 429 };
    }
    return { code: "error", message: msg };
  }

  function ob1000UiLabel(code) {
    const prefix = oblDepthLabel();
    const map = {
      DISABLED: prefix + " DISABLED",
      STARTING: prefix + " STARTING",
      LIVE: prefix + " LIVE",
      DELAYED: prefix + " DELAYED",
      STALE: prefix + " STALE",
      CAPACITY: prefix + " CAPACITY",
      OFFLINE: prefix + " COLLECTOR OFFLINE",
      NO_DATA: prefix + " NO DATA",
      NOT_PILOT: prefix + " ungültiges Symbol",
    };
    return map[code] || code;
  }

  function computeOb1000UiState(payload, err) {
    if (!state.obl || !state.obl.enabled) return "DISABLED";
    if (!isOnDemandBookMode()) return "DISABLED";
    if (isHistoricalReplay()) return "DISABLED";
    if (err && err.code === "symbol_not_in_pilot") return "NOT_PILOT";
    if (err && err.code === "disabled") return "DISABLED";
    if (err && (err.code === "collector_unavailable" || err.status === 503)) return "OFFLINE";
    if (err && err.code === "rate_limited") return "RATE_LIMITED";
    if (err && err.code === "capacity_reached") return "CAPACITY";
    const sub = payload && payload.subscription_state ? String(payload.subscription_state) : "starting";
    if (sub === "capacity") return "CAPACITY";
    if (sub === "starting" || sub === "grace") return "STARTING";
    const fresh = payload && payload.freshness_state ? String(payload.freshness_state) : "unknown";
    const hasLevels = payload && ((payload.bids && payload.bids.length) || (payload.asks && payload.asks.length));
    if (!hasLevels) return sub === "live" ? "NO_DATA" : "STARTING";
    if (fresh === "stale") return "STALE";
    if (fresh === "delayed") return "DELAYED";
    if (fresh === "fresh") return "LIVE";
    return "NO_DATA";
  }

  function stopOb1000Heartbeat() {
    if (state.obl1000 && state.obl1000.heartbeatTimer) {
      clearInterval(state.obl1000.heartbeatTimer);
      state.obl1000.heartbeatTimer = null;
    }
  }

  function releaseOb1000LeaseBestEffort() {
    const stores = isMultiManualMode()
      ? PANE_IDS.map(function (pid) { return state.panes[pid] && state.panes[pid].obl1000; }).filter(Boolean)
      : [state.obl1000];
    stores.forEach(function (ls) {
      if (!ls || !ls.leaseId) return;
      const body = {
        op: "release",
        lease_id: ls.leaseId,
        depth: ls.leaseDepth != null ? ls.leaseDepth : oblDataDepth(),
      };
      try {
        if (navigator.sendBeacon) {
          navigator.sendBeacon(dashUrl("/api/research/ob1000/lease"), new Blob([JSON.stringify(body)], { type: "application/json" }));
        } else {
          fetch(dashUrl("/api/research/ob1000/lease"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
            keepalive: true,
          }).catch(function () {});
        }
      } catch (e) {}
    });
  }

  async function stopOb1000Lease(pane) {
    if (!pane && isMultiManualMode()) {
      await Promise.all(PANE_IDS.map(function (pid) {
        return stopOb1000Lease(state.panes[pid]);
      }));
      return;
    }
    const ls = obLeaseStore(pane);
    ls.leaseGen += 1;
    const leaseId = ls.leaseId;
    const leaseDepth = ls.leaseDepth;
    ls.leaseId = null;
    ls.leaseSymbol = null;
    ls.leaseDepth = null;
    ls.uiState = "DISABLED";
    if (!leaseId) return;
    try {
      await sendJson("/api/research/ob1000/lease", "POST", {
        op: "release",
        lease_id: leaseId,
        depth: leaseDepth != null ? leaseDepth : oblDataDepth(),
      }, { sourceAction: "ob1000-release", pane: pane && pane.id });
    } catch (e) {}
  }

  function invalidateOb1000LeaseLocal(pane) {
    const ls = obLeaseStore(pane);
    ls.leaseId = null;
    ls.leaseSymbol = null;
    ls.leaseDepth = null;
  }

  async function ensureOb1000Lease(symbol, opts, pane) {
    if (!isOnDemandBookMode() || !symbol) return false;
    const force = !!(opts && opts.force);
    const ls = obLeaseStore(pane);
    const leaseId = getOb1000LeaseId(pane);
    const depth = oblDataDepth();
    if (
      !force &&
      ls.leaseId === leaseId &&
      ls.leaseSymbol === symbol &&
      ls.leaseDepth === depth
    ) {
      return true;
    }
    const gen = ++ls.leaseGen;
    if (
      ls.leaseId &&
      (ls.leaseSymbol !== symbol || ls.leaseDepth !== depth)
    ) {
      await stopOb1000Lease(pane);
      if (gen !== ls.leaseGen) return false;
    }
    try {
      const resp = await sendJson("/api/research/ob1000/lease", "POST", {
        op: "acquire",
        symbol: symbol,
        lease_id: leaseId,
        depth: depth,
      }, { sourceAction: "ob1000-acquire", pane: pane && pane.id });
      if (gen !== ls.leaseGen) return false;
      ls.leaseId = leaseId;
      ls.leaseSymbol = symbol;
      ls.leaseDepth = depth;
      ls.uiState = computeOb1000UiState(resp, null);
      return true;
    } catch (err) {
      if (gen !== ls.leaseGen) return false;
      ls.uiState = computeOb1000UiState(null, parseOb1000ApiError(err));
      invalidateOb1000LeaseLocal(pane);
      return false;
    }
  }

  function heartbeatOb1000Lease(pane) {
    const ls = obLeaseStore(pane);
    const sym = pane ? paneSymbol(pane) : state.symbol;
    if (!sym) return;
    const leaseId = ls.leaseId;
    if (!leaseId) {
      ensureOb1000Lease(sym, { force: true }, pane).catch(function () {});
      return;
    }
    sendJson("/api/research/ob1000/lease", "POST", {
      op: "heartbeat",
      lease_id: leaseId,
      symbol: sym,
      depth: ls.leaseDepth != null ? ls.leaseDepth : oblDataDepth(),
    }, { sourceAction: "ob1000-heartbeat", pane: pane && pane.id }).catch(function (err) {
      const parsed = parseOb1000ApiError(err);
      if (parsed && parsed.code === "unknown_lease") {
        invalidateOb1000LeaseLocal(pane);
        ensureOb1000Lease(sym, { force: true }, pane).catch(function () {});
      }
    });
  }

  function startOb1000Heartbeat() {
    stopOb1000Heartbeat();
    if (!isOnDemandBookMode()) return;
    state.obl1000.heartbeatTimer = setInterval(function () {
      if (!isOnDemandBookMode()) return;
      if (isMultiManualMode()) {
        visibleIds().forEach(function (pid) {
          heartbeatOb1000Lease(state.panes[pid]);
        });
        return;
      }
      if (!state.symbol) return;
      heartbeatOb1000Lease(null);
    }, OBL1000_HEARTBEAT_MS);
  }

  function readStoredOrderbookLevels() {
    try {
      const raw = localStorage.getItem(OBL_KEY);
      if (!raw) return defaultOrderbookLevels();
      return Object.assign(defaultOrderbookLevels(), JSON.parse(raw));
    } catch (e) {
      return defaultOrderbookLevels();
    }
  }

  function persistOrderbookLevels() {
    try { localStorage.setItem(OBL_KEY, JSON.stringify(state.obl)); } catch (e) {}
  }

  function fillOrderbookLevelsControls() {
    const obl = state.obl || defaultOrderbookLevels();
    const en = $("researchOblEnabled");
    if (en) en.checked = !!obl.enabled;
    const depth = $("researchOblDepth");
    if (depth) {
      const d = oblDataDepth();
      depth.value = d === 0 ? "0" : (d === 1000 ? "1000" : "200");
    }
    const mode = $("researchOblMode");
    if (mode) mode.value = obl.mode === "raw" ? "raw" : "aggregated";
    const scale = $("researchOblScale");
    if (scale) scale.value = ["sqrt", "linear", "log"].indexOf(obl.scale) >= 0 ? obl.scale : "sqrt";
    const wrap = $("researchOblControls");
    if (wrap) wrap.hidden = !obl.enabled;
  }

  function applyOrderbookLevelsSettings(raw, skipPersist) {
    const prevDepth = oblDataDepth();
    state.obl = Object.assign(defaultOrderbookLevels(), raw || {});
    if (state.obl.width_px != null) {
      state.obl.width_px = Math.max(100, Math.min(220, Number(state.obl.width_px) || 140));
    }
    if (state.obl.depth != null) {
      const d = Number(state.obl.depth);
      if (d === 0) state.obl.depth = 0;
      else if (d === 1000) state.obl.depth = 1000;
      else state.obl.depth = 200;
    }
    fillOrderbookLevelsControls();
    if (!skipPersist) persistOrderbookLevels();
    if (!state.obl.enabled) {
      stopOrderbookLevelsRefresh();
      stopOb1000Lease();
      visibleIds().forEach(function (pid) { clearPaneOrderbookLevels(state.panes[pid]); });
      return;
    }
    const wasOnDemand = prevDepth === 1000 || prevDepth === 0;
    const nowOnDemand = isOnDemandBookMode();
    if (wasOnDemand && (!nowOnDemand || prevDepth !== oblDataDepth())) {
      stopOb1000Lease();
      // Drop cached OB1000 paint when switching to FULL (or vice versa).
      visibleIds().forEach(function (pid) {
        const pane = state.panes[pid];
        if (!pane) return;
        pane._oblHadLive = false;
        pane._oblPaintSig = null;
      });
    }
    if (isOnDemandBookMode()) {
      if (isMultiManualMode()) {
        Promise.all(visibleIds().map(function (pid) {
          const pane = state.panes[pid];
          return ensureOb1000Lease(paneSymbol(pane), {}, pane);
        })).then(function () { startOb1000Heartbeat(); });
      } else {
        ensureOb1000Lease(state.symbol).then(function () { startOb1000Heartbeat(); });
      }
    } else {
      stopOb1000Lease();
    }
    startOrderbookLevelsRefresh();
    scheduleVisibleOrderbookLevelsStaggered();
  }

  function oblSettingsPayload() {
    const obl = state.obl || defaultOrderbookLevels();
    const payload = {
      enabled: isMultiManualMode() ? true : !!obl.enabled,
      depth: oblDataDepth(),
      mode: obl.mode === "raw" ? "raw" : "aggregated",
      scale: ["sqrt", "linear", "log"].indexOf(obl.scale) >= 0 ? obl.scale : "sqrt",
      width_px: Math.max(100, Math.min(220, Number(obl.width_px) || 140)),
    };
    if (isMultiManualMode()) payload.tileSplit = MULTI_OB_TILE_SPLIT;
    return payload;
  }

  function clearPaneOrderbookLevels(pane) {
    if (!pane) return;
    pane.oblGen += 1;
    pane.oblInflight = false;
    if (pane.oblTimer) {
      clearTimeout(pane.oblTimer);
      pane.oblTimer = null;
    }
    if (pane.oblAbort) {
      try { pane.oblAbort.abort(); } catch (e) {}
      pane.oblAbort = null;
    }
    const chart = api(pane);
    if (chart && chart.clearOrderbookLevels) chart.clearOrderbookLevels();
    if (chart && chart.setOrderbookLevels) {
      chart.setOrderbookLevels(null, { enabled: false, width_px: oblSettingsPayload().width_px });
    }
  }

  function orderbookRefreshIntervalMs() {
    if (!isOnDemandBookMode()) return OBL_REFRESH_MS;
    return oblDataDepth() === 0 ? OBL_FULL_REFRESH_MS : OBL1000_REFRESH_MS;
  }

  function scheduleOrderbookLevels(pane, opts) {
    if (!pane) return;
    const reason = opts && opts.reason;
    if (reason === "viewport" && window.ResearchOrderbookGuard) {
      const interval = orderbookRefreshIntervalMs();
      if (window.ResearchOrderbookGuard.viewportSkipsOrderbookFetch({
        inflight: !!pane.oblInflight,
        timerPending: !!pane.oblTimer,
        lastOkAt: pane._oblLastOkAt,
      }, Date.now(), interval)) {
        return;
      }
    }
    if (pane.oblTimer) clearTimeout(pane.oblTimer);
    const delay = opts && opts.delayMs != null ? opts.delayMs : 200;
    pane.oblTimer = setTimeout(function () {
      pane.oblTimer = null;
      refreshPaneOrderbookLevels(pane);
    }, delay);
  }

  function scheduleVisibleOrderbookLevelsStaggered() {
    const ids = visibleIds();
    const interval = orderbookRefreshIntervalMs();
    ids.forEach(function (pid, index) {
      const delay = window.ResearchOrderbookGuard
        ? window.ResearchOrderbookGuard.staggerOffsetMs(index, ids.length, interval)
        : Math.round((index * interval) / Math.max(1, ids.length));
      scheduleOrderbookLevels(state.panes[pid], { delayMs: delay, reason: "interval" });
    });
  }

  function refreshOrderbookLevelsVisible() {
    if (!state.obl || !state.obl.enabled) return;
    scheduleVisibleOrderbookLevelsStaggered();
  }

  function stopOrderbookLevelsRefresh() {
    if (state.oblRefreshTimer) {
      clearInterval(state.oblRefreshTimer);
      state.oblRefreshTimer = null;
    }
    stopOb1000Heartbeat();
  }

  function startOrderbookLevelsRefresh() {
    if (state.oblRefreshTimer) {
      clearInterval(state.oblRefreshTimer);
      state.oblRefreshTimer = null;
    }
    if (!state.obl || !state.obl.enabled) {
      stopOb1000Heartbeat();
      return;
    }
    // Keep an existing on-demand heartbeat across poll restarts (startPoll calls this often).
    if (isOnDemandBookMode()) {
      if (!state.obl1000.heartbeatTimer) startOb1000Heartbeat();
    } else {
      stopOb1000Heartbeat();
    }
    const interval = isOnDemandBookMode()
      ? (oblDataDepth() === 0 ? OBL_FULL_REFRESH_MS : OBL1000_REFRESH_MS)
      : OBL_REFRESH_MS;
    state.oblRefreshTimer = setInterval(function () {
      if (!state.obl || !state.obl.enabled || !state.initialLoadDone) return;
      if (document.hidden) return;
      refreshOrderbookLevelsVisible();
    }, interval);
  }

  function oblEmptyPayload(reqSymbol, depth, uiState) {
    return {
      symbol: reqSymbol,
      bids: [],
      asks: [],
      freshness_state: "unknown",
      freshness_ms: null,
      timestamp_utc: null,
      source: (depth === 1000 || depth === 0) ? "orderbook_v3_live_on_demand" : null,
      depth: depth,
      sequence: null,
      ui_state: uiState || null,
      subscription_state: uiState === "OFFLINE" ? "error" : "stopped",
    };
  }

  function oblSymbolStillCurrent(pane, reqSymbol) {
    return String(reqSymbol).toUpperCase() === paneSymbol(pane);
  }

  const oblSymbolFetch = Object.create(null);

  function fetchObLevelsShared(url, pane, symbol, depth, sourceAction) {
    const key = String(symbol || "").toUpperCase() + "|" + String(depth);
    if (oblSymbolFetch[key]) return oblSymbolFetch[key];
    const pending = getJson(url, {
      signal: pane.oblAbort ? pane.oblAbort.signal : undefined,
      sourceAction: sourceAction,
    }).finally(function () {
      if (oblSymbolFetch[key] === pending) delete oblSymbolFetch[key];
    });
    oblSymbolFetch[key] = pending;
    return pending;
  }

  async function refreshPaneOrderbookLevels(pane) {
    const reqSymbolBoot = paneSymbol(pane);
    if (!pane || !state.obl || (!state.obl.enabled && !isMultiManualMode()) || !reqSymbolBoot) {
      clearPaneOrderbookLevels(pane);
      return;
    }
    if (pane.oblInflight) return;
    const chart = api(pane);
    if (!chart) return;
    const gen = ++pane.oblGen;
    const reqSymbol = reqSymbolBoot;
    const reqDepth = oblDataDepth();
    const paneLease = obLeaseStore(pane);
    if (pane.oblAbort) {
      try { pane.oblAbort.abort(); } catch (e) {}
    }
    pane.oblAbort = (typeof AbortController !== "undefined") ? new AbortController() : null;
    pane.oblInflight = true;
    try {
    if (reqDepth === 1000 || reqDepth === 0) {
      if (isHistoricalReplay()) {
        if (gen !== pane.oblGen || !oblSymbolStillCurrent(pane, reqSymbol)) return;
        const live = api(pane);
        if (live && live.setOrderbookLevels) {
          live.setOrderbookLevels(oblEmptyPayload(reqSymbol, reqDepth, "DISABLED"), oblSettingsPayload());
        }
        return;
      }
      const leased = await ensureOb1000Lease(reqSymbol, {}, pane);
      if (gen !== pane.oblGen || !oblSymbolStillCurrent(pane, reqSymbol) || oblDataDepth() !== reqDepth) return;
      if (!leased) {
        const uiState = paneLease.uiState || "NO_DATA";
        if (uiState === "NOT_PILOT") {
          setStatus(oblDepthLabel(reqDepth) + " ungültiges Symbol (aktuell " + reqSymbol + ")", "empty");
        }
        const live = api(pane);
        if (live && live.setOrderbookLevels) {
          live.setOrderbookLevels(oblEmptyPayload(reqSymbol, reqDepth, uiState), oblSettingsPayload());
        }
        return;
      }
      let url = "/api/research/ob1000-levels?symbol=" + encodeURIComponent(reqSymbol) +
        "&depth=" + encodeURIComponent(String(reqDepth));
      if (paneLease.leaseId) {
        url += "&lease_id=" + encodeURIComponent(paneLease.leaseId);
      }
      try {
        let body = await fetchObLevelsShared(url, pane, reqSymbol, reqDepth, "ob1000-levels");
        if (gen !== pane.oblGen) return;
        if (!oblSymbolStillCurrent(pane, reqSymbol) || oblDataDepth() !== reqDepth) return;
        const emptyBook = !(body.bids && body.bids.length) && !(body.asks && body.asks.length);
        if (emptyBook && (body.data_status === "no_data" || body.subscription_state === "stopped" || body.subscription_state === "grace")) {
          // Stale client lease after TTL/expiry — re-acquire once before blanking the panel.
          invalidateOb1000LeaseLocal(pane);
          const again = await ensureOb1000Lease(reqSymbol, { force: true }, pane);
          if (gen !== pane.oblGen || !oblSymbolStillCurrent(pane, reqSymbol) || oblDataDepth() !== reqDepth) return;
          if (again) {
            startOb1000Heartbeat();
            let retryUrl = "/api/research/ob1000-levels?symbol=" + encodeURIComponent(reqSymbol) +
              "&depth=" + encodeURIComponent(String(reqDepth));
            if (paneLease.leaseId) {
              retryUrl += "&lease_id=" + encodeURIComponent(paneLease.leaseId);
            }
            body = await fetchObLevelsShared(retryUrl, pane, reqSymbol, reqDepth, "ob1000-levels-retry");
            if (gen !== pane.oblGen) return;
            if (!oblSymbolStillCurrent(pane, reqSymbol) || oblDataDepth() !== reqDepth) return;
          }
        }
        const stillEmpty = !(body.bids && body.bids.length) && !(body.asks && body.asks.length);
        // Never overwrite server depth/book_mode — prevents labeling OB1000 as FULL.
        if (body.depth == null) body.depth = reqDepth;
        const gotDepth = body.depth != null ? Number(body.depth) : reqDepth;
        const gotMode = body.book_mode != null ? String(body.book_mode) : "";
        if (reqDepth === 0 && (gotDepth !== 0 || (gotMode && gotMode !== "full"))) {
          // Stale dashboard API without FULL support still serves OB1000.
          body.bids = [];
          body.asks = [];
          body.ui_state = "OFFLINE";
          body.subscription_state = "error";
          body._mismatch = "expected_full_got_" + (gotMode || ("depth_" + String(gotDepth)));
          paneLease.uiState = "OFFLINE";
          setStatus("FULL braucht Dashboard-Restart (API liefert noch OB1000). sudo systemctl restart dashboard.service", "empty");
          const live = api(pane);
          if (live && live.setOrderbookLevels) {
            live.setOrderbookLevels(body, oblSettingsPayload());
            pane._oblHadLive = false;
            pane._oblPaintSig = null;
          }
          return;
        }
        body.ui_state = computeOb1000UiState(body, null);
        paneLease.uiState = body.ui_state;
        const live = api(pane);
        if (live && live.setOrderbookLevels) {
          const sig = String(body.timestamp_utc || "") + "|" + String(body.sequence || "") + "|" +
            String((body.bids && body.bids.length) || 0) + "|" + String((body.asks && body.asks.length) || 0) + "|" +
            String(body.ui_state || "") + "|" + String(body.raw_bid_count || "") + "|" + String(body.raw_ask_count || "") + "|" +
            String(body.depth) + "|" + String(body.book_mode || "");
            if (!stillEmpty) {
            if (pane._oblPaintSig !== sig) {
              live.setOrderbookLevels(body, oblSettingsPayload());
              pane._oblPaintSig = sig;
            }
            pane._oblHadLive = true;
            pane._oblLastOkAt = Date.now();
          } else if (!pane._oblHadLive) {
            live.setOrderbookLevels(body, oblSettingsPayload());
            pane._oblPaintSig = sig;
          }
          // else: keep last live frame to avoid empty flicker while re-subscribing
        }
      } catch (err) {
        if (err && err.name === "AbortError") return;
        if (gen !== pane.oblGen) return;
        if (!oblSymbolStillCurrent(pane, reqSymbol) || oblDataDepth() !== reqDepth) return;
        const parsed = parseOb1000ApiError(err);
        if (parsed && parsed.code === "unknown_lease") {
          invalidateOb1000LeaseLocal(pane);
          await ensureOb1000Lease(reqSymbol, { force: true }, pane);
          if (gen !== pane.oblGen) return;
          return;
        }
        const uiState = computeOb1000UiState(null, parsed);
        paneLease.uiState = uiState;
        if (uiState === "NOT_PILOT") {
          setStatus(oblDepthLabel(reqDepth) + " ungültiges Symbol (aktuell " + reqSymbol + ")", "empty");
        }
        // Keep last painted book on transient errors (except explicit not-pilot/offline/disabled).
        const clearBook = window.ResearchOrderbookGuard
          ? window.ResearchOrderbookGuard.clearsOrderbook(uiState)
          : (uiState === "NOT_PILOT" || uiState === "OFFLINE" || uiState === "DISABLED" || uiState === "CAPACITY");
        if (clearBook) {
          const live = api(pane);
          if (live && live.setOrderbookLevels) {
            live.setOrderbookLevels(oblEmptyPayload(reqSymbol, reqDepth, uiState), oblSettingsPayload());
          }
        }
      }
      return;
    }
    let url = "/api/research/ob200-levels?symbol=" + encodeURIComponent(reqSymbol);
    if (isHistoricalReplay() && state.gotoTsUtc != null) {
      url += "&at=" + encodeURIComponent(String(Math.floor(Number(state.gotoTsUtc))));
    }
    try {
      const body = await getJson(url, {
        signal: pane.oblAbort ? pane.oblAbort.signal : undefined,
        sourceAction: "ob-levels",
      });
      if (gen !== pane.oblGen) return;
      if (!oblSymbolStillCurrent(pane, reqSymbol) || oblDataDepth() !== 200) return;
      body.depth = 200;
      const live = api(pane);
      if (live && live.setOrderbookLevels) {
        live.setOrderbookLevels(body, oblSettingsPayload());
      }
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (gen !== pane.oblGen) return;
      if (!oblSymbolStillCurrent(pane, reqSymbol) || oblDataDepth() !== 200) return;
      const live = api(pane);
      if (live && live.setOrderbookLevels) {
        live.setOrderbookLevels(oblEmptyPayload(reqSymbol, 200, null), oblSettingsPayload());
      }
    }
    } finally {
      if (gen === pane.oblGen) pane.oblInflight = false;
      else pane.oblInflight = false;
    }
  }

  async function refreshPaneOrderbookProfile(pane) {
    if (!pane || !state.obp || !state.obp.enabled || !state.symbol) {
      clearPaneOrderbookProfile(pane);
      return;
    }
    const chart = api(pane);
    if (!chart || !chart.getVisibleTimeRange) return;
    const range = chart.getVisibleTimeRange();
    if (!range || range.firstCandle == null || range.lastCandle == null) return;
    const step = TF_SEC[pane.tf] || 60;
    const start = Number(range.firstCandle);
    const end = Number(range.lastCandle) + step;
    if (!(end > start)) return;
    const gen = ++pane.obpGen;
    if (pane.obpAbort) {
      try { pane.obpAbort.abort(); } catch (e) {}
    }
    pane.obpAbort = (typeof AbortController !== "undefined") ? new AbortController() : null;
    const tip = Number(range.lastCandle) + step;
    const nowSec = Math.floor(Date.now() / 1000);
    // Live tip → use wall-clock now; scrolled history → as-of right edge.
    const atSec = (nowSec - tip <= 180) ? nowSec : Math.floor(tip);
    let url = "/api/research/orderbook-profile?symbol=" + encodeURIComponent(state.symbol) +
      "&start=" + encodeURIComponent(String(start)) +
      "&end=" + encodeURIComponent(String(Math.max(end, atSec + 1))) +
      "&at=" + encodeURIComponent(String(atSec)) +
      "&mode=snapshot_at";
    try {
      const body = await getJson(url, {
        sourceAction: "orderbook-profile",
        pane: pane.id,
        timeframe: pane.tf,
        signal: pane.obpAbort && pane.obpAbort.signal,
      });
      if (gen !== pane.obpGen) return;
      if (!state.obp.enabled) return;
      const live = api(pane);
      if (live && live.setOrderbookProfile) {
        live.setOrderbookProfile(body, obpSettingsPayload());
      } else {
        setStatus("Orderbook Profile: Chart-API fehlt (iframe neu laden)", "error");
      }
      if (body && body.warning === "no_ob200_archive") {
        setStatus(
          "Orderbook Walls: kein OB200-Archiv für " + String(state.symbol || "") +
            " (USDT linear)",
          "empty"
        );
      } else if (body && body.warning === "no_wall_data") {
        setStatus("Orderbook Walls: keine aktuellen Daten", "empty");
      } else if (body && body.bar_count > 0) {
        const pk = String(body.profile_kind || "");
        let src = "Features";
        if (pk.indexOf("ob1000_on_demand") >= 0) src = "OB1000 WS";
        else if (pk.indexOf("ob1000_rest") >= 0) src = "OB1000 REST";
        else if (pk === "ob200_multi_walls") src = "OB200";
        const ob = body.ob200 || {};
        const live = ob.live_open ? " · live" : "";
        const lag = (ob.live_open && ob.lag_seconds != null) ? (" · lag " + Math.round(ob.lag_seconds) + "s") : "";
        const clamp = body.warning === "ob200_clamped_to_coverage_end" ? " · clamped" : "";
        setStatus(
          "Orderbook Walls · " + src + live + " · " + body.bar_count +
            " (B" + (body.bid_count || 0) + "/A" + (body.ask_count || 0) +
            (body.as_of ? " @" + fmtUtc(body.as_of) : "") + lag + clamp + ")",
          body.warning ? "empty" : ""
        );
      }
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (gen !== pane.obpGen) return;
      setStatus("Orderbook Profile fehlgeschlagen: " + String((err && err.message) || err), "error");
    }
  }

  function defaultVolumeProfile() {
    return {
      enabled: false,
      rows: "auto",
      display: "buy_sell",
      poc: true,
      value_area: true,
      width: "normal",
      volume_mode: "base",
    };
  }

  function readStoredVolumeProfile() {
    try {
      const raw = localStorage.getItem(VP_KEY);
      if (!raw) return defaultVolumeProfile();
      return Object.assign(defaultVolumeProfile(), JSON.parse(raw));
    } catch (e) {
      return defaultVolumeProfile();
    }
  }

  function persistVolumeProfile() {
    try { localStorage.setItem(VP_KEY, JSON.stringify(state.vp)); } catch (e) {}
  }

  function fillVolumeProfileControls() {
    const vp = state.vp || defaultVolumeProfile();
    const en = $("researchVpEnabled");
    if (en) en.checked = !!vp.enabled;
    const rows = $("researchVpRows");
    if (rows) rows.value = String(vp.rows || "auto");
    const display = $("researchVpDisplay");
    if (display) display.value = vp.display || "buy_sell";
    const poc = $("researchVpPoc");
    if (poc) poc.checked = vp.poc !== false;
    const va = $("researchVpVa");
    if (va) va.checked = vp.value_area !== false;
    const width = $("researchVpWidth");
    if (width) width.value = vp.width || "normal";
    const mode = $("researchVpMode");
    if (mode) mode.value = vp.volume_mode || "base";
  }

  function applyVolumeProfileSettings(raw, skipPersist) {
    state.vp = Object.assign(defaultVolumeProfile(), raw || {});
    fillVolumeProfileControls();
    if (!skipPersist) persistVolumeProfile();
    if (!state.vp.enabled) {
      visibleIds().forEach(function (pid) { clearPaneVolumeProfile(state.panes[pid]); });
      return;
    }
    visibleIds().forEach(function (pid) { scheduleVolumeProfile(state.panes[pid]); });
  }

  function vpSettingsPayload() {
    const vp = state.vp || defaultVolumeProfile();
    return {
      enabled: !!vp.enabled,
      display: vp.display || "buy_sell",
      poc: vp.poc !== false,
      value_area: vp.value_area !== false,
      width: vp.width || "normal",
    };
  }

  function clearPaneVolumeProfile(pane) {
    if (!pane) return;
    pane.vpGen += 1;
    if (pane.vpTimer) {
      clearTimeout(pane.vpTimer);
      pane.vpTimer = null;
    }
    if (pane.vpAbort) {
      try { pane.vpAbort.abort(); } catch (e) {}
      pane.vpAbort = null;
    }
    const chart = api(pane);
    if (chart && chart.clearVolumeProfile) chart.clearVolumeProfile();
  }

  function scheduleVolumeProfile(pane) {
    if (!pane) return;
    if (pane.vpTimer) clearTimeout(pane.vpTimer);
    pane.vpTimer = setTimeout(function () {
      pane.vpTimer = null;
      fetchPaneVolumeProfile(pane);
    }, VP_DEBOUNCE_MS);
  }

  async function fetchPaneVolumeProfile(pane) {
    if (!pane || !state.symbol) return;
    if (!state.vp || !state.vp.enabled) {
      clearPaneVolumeProfile(pane);
      return;
    }
    const chart = api(pane);
    if (!chart || !chart.getVisibleTimeRange) return;
    const range = chart.getVisibleTimeRange();
    if (!range || range.firstCandle == null || range.lastCandle == null) return;
    const step = TF_SEC[pane.tf] || 60;
    const start = Number(range.firstCandle);
    const end = Number(range.lastCandle) + step;
    if (!(end > start)) return;
    const gen = ++pane.vpGen;
    if (pane.vpAbort) {
      try { pane.vpAbort.abort(); } catch (e) {}
    }
    pane.vpAbort = (typeof AbortController !== "undefined") ? new AbortController() : null;
    const rows = state.vp.rows || "auto";
    const url = "/api/research/volume-profile?symbol=" + encodeURIComponent(state.symbol) +
      "&start=" + encodeURIComponent(String(start)) +
      "&end=" + encodeURIComponent(String(end)) +
      "&rows=" + encodeURIComponent(String(rows)) +
      "&volume_mode=" + encodeURIComponent(state.vp.volume_mode || "base");
    try {
      const body = await getJson(url, {
        sourceAction: "volume-profile",
        pane: pane.id,
        timeframe: pane.tf,
        signal: pane.vpAbort && pane.vpAbort.signal,
      });
      if (gen !== pane.vpGen) return;
      if (!state.vp.enabled) return;
      const live = api(pane);
      if (live && live.setVolumeProfile) live.setVolumeProfile(body, vpSettingsPayload());
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (gen !== pane.vpGen) return;
    }
  }

  function defaultOpi() {
    return { enabled: false, window_minutes: 15 };
  }

  function readStoredOpi() {
    try {
      const raw = localStorage.getItem(OPI_KEY);
      if (!raw) return defaultOpi();
      const merged = Object.assign(defaultOpi(), JSON.parse(raw));
      merged.window_minutes = opiWindowMinutesOrDefault(merged.window_minutes);
      return merged;
    } catch (e) {
      return defaultOpi();
    }
  }

  function persistOpi() {
    try { localStorage.setItem(OPI_KEY, JSON.stringify(state.opi)); } catch (e) {}
  }

  function defaultMarketActivity() {
    return { enabled: false };
  }

  function readStoredMarketActivity() {
    try {
      const raw = localStorage.getItem(MARKET_ACTIVITY_KEY);
      if (!raw) return defaultMarketActivity();
      return Object.assign(defaultMarketActivity(), JSON.parse(raw));
    } catch (e) {
      return defaultMarketActivity();
    }
  }

  function persistMarketActivity() {
    try { localStorage.setItem(MARKET_ACTIVITY_KEY, JSON.stringify(state.marketActivity)); } catch (e) {}
  }

  function fillMarketActivityControls() {
    const cb = $("researchIndMarketActivity");
    if (!state.marketActivity) state.marketActivity = defaultMarketActivity();
    if (cb) cb.checked = !!state.marketActivity.enabled;
  }

  function updateMarketActivitySingleOnlyUi() {
    const wrap = $("researchMarketActivityWrap");
    const cb = $("researchIndMarketActivity");
    if (wrap) wrap.hidden = isMultiManualMode();
    if (isMultiManualMode()) {
      if (cb) cb.checked = false;
      clearPaneMarketActivity(state.panes["pane-0"]);
      return;
    }
    if (cb && state.marketActivity) cb.checked = !!state.marketActivity.enabled;
  }

  function clearPaneMarketActivity(pane) {
    if (!pane) return;
    pane.marketActivityGen = (pane.marketActivityGen || 0) + 1;
    if (pane.marketActivityTimer) {
      clearTimeout(pane.marketActivityTimer);
      pane.marketActivityTimer = null;
    }
    const chart = api(pane);
    if (chart && chart.clearMarketActivityPane) chart.clearMarketActivityPane();
  }

  function scheduleMarketActivity(pane) {
    if (isMultiManualMode()) return;
    if (!pane || pane.id !== "pane-0") return;
    if (!state.marketActivity || !state.marketActivity.enabled) return;
    if (pane.marketActivityTimer) clearTimeout(pane.marketActivityTimer);
    pane.marketActivityTimer = setTimeout(function () {
      pane.marketActivityTimer = null;
      fetchPaneMarketActivity(pane);
    }, VP_DEBOUNCE_MS);
  }

  function maybeScheduleMarketActivityOnFinal1m(pane, forming) {
    if (isMultiManualMode()) return;
    if (!pane || pane.id !== "pane-0") return;
    if (!state.marketActivity || !state.marketActivity.enabled) return;
    const open1m = lastFinal1mOpenFromForming(forming);
    if (open1m == null) return;
    const prev = pane.marketActivityLastFinal1m;
    if (prev != null && open1m <= prev) return;
    pane.marketActivityLastFinal1m = open1m;
    scheduleMarketActivity(pane);
  }

  async function fetchPaneMarketActivity(pane) {
    if (isMultiManualMode()) return;
    if (!pane || pane.id !== "pane-0" || !state.symbol) return;
    if (!state.marketActivity || !state.marketActivity.enabled) {
      clearPaneMarketActivity(pane);
      return;
    }
    const chart = api(pane);
    if (!chart || !chart.getVisibleTimeRange || !chart.setMarketActivityPane) return;
    const range = chart.getVisibleTimeRange();
    if (!range || range.firstCandle == null || range.lastCandle == null) return;
    const step = TF_SEC[pane.tf] || 60;
    const visStart = Number(range.firstCandle);
    const visEnd = Number(range.lastCandle) + step;
    if (!(visEnd > visStart)) return;
    const reqSymbol = String(state.symbol).toUpperCase();
    const reqTf = pane.tf;
    const gen = (pane.marketActivityGen = (pane.marketActivityGen || 0) + 1);
    const url = "/api/research/market-activity?symbol=" + encodeURIComponent(reqSymbol) +
      "&timeframe=" + encodeURIComponent(reqTf) +
      "&start=" + encodeURIComponent(String(Math.floor(visStart))) +
      "&end=" + encodeURIComponent(String(Math.floor(visEnd)));
    try {
      const body = await getJson(url, { sourceAction: "market-activity", pane: pane.id, timeframe: reqTf });
      if (gen !== pane.marketActivityGen) return;
      if (!state.marketActivity || !state.marketActivity.enabled || isMultiManualMode()) return;
      if (String(state.symbol).toUpperCase() !== reqSymbol || pane.tf !== reqTf) return;
      chart.setMarketActivityPane(Object.assign({ visible: true }, body || {}));
    } catch (err) {
      if (gen !== pane.marketActivityGen) return;
      chart.setMarketActivityPane({
        visible: true,
        status: "STALE",
        model: "ATR_WILDER_PCT_1M_15",
        points: [],
        explanation: String(err && err.message ? err.message : err),
      });
    }
  }

  function resolveOpiAsOfUnix(viewEndUnix) {
    if (state.liquidityLocationAsOf) {
      const parsed = Date.parse(state.liquidityLocationAsOf);
      if (Number.isFinite(parsed)) return Math.floor(parsed / 1000);
    }
    return resolveBtD26AsOfUnix(viewEndUnix);
  }

  /** Last fully closed 1m candle open from collector/CH forming payload (not wall clock alone). */
  function lastFinal1mOpenFromForming(forming) {
    if (!forming) return null;
    const ft = Math.floor(Number(forming.time));
    if (!Number.isFinite(ft) || ft <= 0) return null;
    const now = Math.floor(Date.now() / 1000);
    if (ft + 60 <= now) {
      return ft;
    }
    return ft - 60;
  }

  function opiDisplayContextKey(pane, sym, wm) {
    return String(sym).toUpperCase() + "|" + String(pane && pane.tf ? pane.tf : "") + "|" + wm;
  }

  function clearPaneOpiDisplayStore(pane) {
    if (!pane) return;
    pane.opiDisplayStore = null;
    pane.opiDisplayStoreCtx = null;
    pane.opiLastAppliedBars = null;
    pane.opiLastFinal1mWatermark = null;
  }

  function ensurePaneOpiDisplayStore(pane, ctx) {
    if (!pane.opiDisplayStore || pane.opiDisplayStoreCtx !== ctx) {
      pane.opiDisplayStore = new Map();
      pane.opiDisplayStoreCtx = ctx;
    }
    return pane.opiDisplayStore;
  }

  function opiPruneDisplayStore(pane, visStart, visEnd) {
    if (!pane || !pane.opiDisplayStore) return;
    const lo = Number(visStart) - OPI_DISPLAY_STORE_MARGIN_SEC;
    const hi = Number(visEnd) + OPI_DISPLAY_STORE_MARGIN_SEC;
    const store = pane.opiDisplayStore;
    const keys = Array.from(store.keys());
    keys.forEach(function (t) {
      if (t < lo || t > hi) store.delete(t);
    });
    while (store.size > OPI_DISPLAY_STORE_MAX) {
      let oldest = null;
      store.forEach(function (_, t) {
        if (oldest == null || t < oldest) oldest = t;
      });
      if (oldest == null) break;
      store.delete(oldest);
    }
  }

  function opiUpsertDisplayBars(pane, ctx, bars) {
    if (!pane) return;
    const store = ensurePaneOpiDisplayStore(pane, ctx);
    (bars || []).forEach(function (b) {
      const t = Number(b.time);
      if (!Number.isFinite(t)) return;
      store.set(t, b);
    });
  }

  function opiBarsFromDisplayStore(pane, visStart, visEnd) {
    if (!pane || !pane.opiDisplayStore) return [];
    const from = Number(visStart);
    const to = Number(visEnd);
    const out = [];
    pane.opiDisplayStore.forEach(function (b, t) {
      if (t >= from && t < to) out.push(b);
    });
    out.sort(function (a, b) { return a.time - b.time; });
    return out;
  }

  function opiMergeVisibleDisplayBars(pane, ctx, freshBars, visStart, visEnd) {
    opiUpsertDisplayBars(pane, ctx, freshBars);
    opiPruneDisplayStore(pane, visStart, visEnd);
    return opiBarsFromDisplayStore(pane, visStart, visEnd);
  }

  function maybeScheduleOpiOnFinal1m(pane, forming, meta) {
    if (isMultiManualMode()) return;
    if (!pane || pane.id !== "pane-0") return;
    if (!state.opi || !state.opi.enabled) return;
    const open1m = lastFinal1mOpenFromForming(forming);
    if (open1m == null) return;
    const prev = pane.opiLastFinal1mWatermark;
    if (prev != null && open1m <= prev) return;
    const missed = prev == null ? 0 : Math.max(0, Math.floor((open1m - prev) / 60) - 1);
    pane.opiLastFinal1mWatermark = open1m;
    opiTracePush("opiFinal1m_advanced", {
      prev: prev,
      open1m: open1m,
      missedMinutes: missed,
      source: meta && meta.source ? meta.source : null,
    });
    opiTracePush("scheduleOpi_from_final1m", { open1m: open1m, missedMinutes: missed });
    scheduleOpi(pane);
  }

  function fillOpiControls() {
    const cb = $("researchIndOpi");
    const win = $("researchOpiWindow");
    if (!state.opi) state.opi = defaultOpi();
    if (cb) cb.checked = !!state.opi.enabled;
    if (win) win.value = String(opiWindowMinutesOrDefault(state.opi.window_minutes));
  }

  function opiNoPublicTradesMessage(symbol) {
    const sym = String(symbol || state.symbol || "").toUpperCase() || "?";
    return "OPI nicht verfügbar – keine Public-Trade-Daten für " + sym;
  }

  function showPaneOpiError(pane, message, opts) {
    const live = api(pane);
    if (!live || !live.setOpiPane) return;
    const transient = !!(opts && opts.preserveData);
    opiTracePush("showPaneOpiError", {
      preserveData: transient,
      message: String(message).slice(0, 120),
    });
    live.setOpiPane({
      visible: true,
      error: message,
      preserveData: transient,
    });
  }

  function parseOpiFetchError(err) {
    if (!err) return null;
    if (err.apiError === "no_public_trades") {
      return { code: "no_public_trades", status: err.status || 400 };
    }
    const msg = String(err.message || err);
    if (msg.indexOf("no_public_trades") >= 0) {
      return { code: "no_public_trades", status: err.status || 400 };
    }
    if (err.status === 429 || msg.indexOf("429") >= 0 || msg.indexOf("Too many concurrent") >= 0) {
      return {
        code: "rate_limited",
        status: 429,
        retryAfterSec: err.retryAfterSec,
      };
    }
    return { code: "error", status: err.status, message: msg };
  }

  function scheduleOpiRangeWait(pane) {
    if (!pane || isMultiManualMode()) return;
    if (!state.opi || !state.opi.enabled) return;
    pane.opiRangeWait = (pane.opiRangeWait || 0) + 1;
    if (pane.opiRangeWait > OPI_RANGE_RETRY_MAX) return;
    if (pane.opiRangeTimer) return;
    pane.opiRangeTimer = setTimeout(function () {
      pane.opiRangeTimer = null;
      scheduleOpi(pane);
    }, OPI_RANGE_RETRY_MS);
  }

  function clearOpiRetryTimers(pane) {
    if (!pane) return;
    if (pane.opiRetryTimer) {
      clearTimeout(pane.opiRetryTimer);
      pane.opiRetryTimer = null;
    }
    if (pane.opiRangeTimer) {
      clearTimeout(pane.opiRangeTimer);
      pane.opiRangeTimer = null;
    }
  }

  function finishOpiInflight(pane) {
    if (!pane) return;
    pane.opiInflight = false;
    pane.opiAbort = null;
    const pending = !!pane.opiPending;
    pane.opiPending = false;
    if (
      pending &&
      state.opi &&
      state.opi.enabled &&
      !isMultiManualMode() &&
      pane.id === "pane-0"
    ) {
      scheduleOpi(pane);
    }
  }

  function clearPaneOpi(pane) {
    if (!pane) return;
    opiTracePush("clearPaneOpi", { reason: "clearPaneOpi" });
    clearPaneOpiDisplayStore(pane);
    pane.opiGen += 1;
    pane.opiInflight = false;
    pane.opiPending = false;
    pane.opiRangeWait = 0;
    pane.opiRetryCount = 0;
    clearOpiRetryTimers(pane);
    if (pane.opiTimer) {
      clearTimeout(pane.opiTimer);
      pane.opiTimer = null;
    }
    if (pane.opiAbort) {
      try { pane.opiAbort.abort(); } catch (e) {}
      pane.opiAbort = null;
    }
    clearPaneOpiChunkCache(pane);
    const chart = api(pane);
    if (chart && chart.clearOpiPane) chart.clearOpiPane();
  }

  function scheduleOpi(pane) {
    if (isMultiManualMode()) return;
    if (!pane || pane.id !== "pane-0") return;
    if (pane.opiTimer) clearTimeout(pane.opiTimer);
    pane.opiTimer = setTimeout(function () {
      pane.opiTimer = null;
      opiTracePush("scheduleOpi_fire", { debounceMs: VP_DEBOUNCE_MS });
      fetchPaneOpi(pane);
    }, VP_DEBOUNCE_MS);
  }

  function scheduleOpi429Retry(pane, delayMs) {
    if (!pane || pane.opiRetryTimer) return;
    if (!state.opi || !state.opi.enabled || isMultiManualMode()) return;
    const wait = Math.min(15000, Math.max(500, Number(delayMs) || OPI_429_BASE_MS));
    pane.opiRetryTimer = setTimeout(function () {
      pane.opiRetryTimer = null;
      fetchPaneOpi(pane);
    }, wait);
  }

  function opiAlignChunkStart(unix) {
    const chunk = OPI_CHUNK_SECONDS;
    return Math.floor(Number(unix) / chunk) * chunk;
  }

  function opiChunksCoveringRange(start, end) {
    const chunk = OPI_CHUNK_SECONDS;
    const out = [];
    let cs = opiAlignChunkStart(start);
    const e = Number(end);
    while (cs < e) {
      const ce = Math.min(cs + chunk, e);
      if (ce > cs) out.push({ start: cs, end: ce, chunkStart: cs });
      cs += chunk;
    }
    return out;
  }

  function opiChunkContext(sym, tf, wm, asOf) {
    return String(sym).toUpperCase() + "|" + tf + "|" + wm + "|" + asOf;
  }

  function opiChunkStoreKey(ctx, chunkStart) {
    return ctx + "|" + chunkStart;
  }

  function clearPaneOpiChunkCache(pane) {
    if (!pane) return;
    pane.opiChunkCache = null;
    pane.opiChunkCtx = null;
    pane.opiChunkLru = null;
  }

  function ensurePaneOpiChunkCache(pane, ctx) {
    if (!pane.opiChunkCache || pane.opiChunkCtx !== ctx) {
      pane.opiChunkCache = new Map();
      pane.opiChunkCtx = ctx;
      pane.opiChunkLru = [];
    }
  }

  function opiGetCachedChunk(pane, ctx, chunkStart) {
    if (!pane || !pane.opiChunkCache) return null;
    const key = opiChunkStoreKey(ctx, chunkStart);
    const entry = pane.opiChunkCache.get(key);
    if (!entry) return null;
    if (Date.now() - entry.fetchedAt > OPI_CHUNK_CACHE_TTL_MS) {
      pane.opiChunkCache.delete(key);
      const lru = pane.opiChunkLru || [];
      const idx = lru.indexOf(key);
      if (idx >= 0) lru.splice(idx, 1);
      return null;
    }
    return entry;
  }

  function opiPutCachedChunk(pane, ctx, chunkStart, body) {
    ensurePaneOpiChunkCache(pane, ctx);
    const key = opiChunkStoreKey(ctx, chunkStart);
    pane.opiChunkCache.set(key, {
      fetchedAt: Date.now(),
      bars: (body && body.bars) ? body.bars.slice() : [],
      meta: body,
    });
    const lru = pane.opiChunkLru;
    const idx = lru.indexOf(key);
    if (idx >= 0) lru.splice(idx, 1);
    lru.push(key);
    while (lru.length > OPI_CHUNK_CACHE_MAX) {
      const old = lru.shift();
      pane.opiChunkCache.delete(old);
    }
  }

  function opiMergeVisibleBars(pane, ctx, rangeStart, rangeEnd) {
    const chunks = opiChunksCoveringRange(rangeStart, rangeEnd);
    const byTime = new Map();
    let meta = null;
    chunks.forEach(function (ch) {
      const entry = opiGetCachedChunk(pane, ctx, ch.chunkStart);
      if (!entry) return;
      if (!meta && entry.meta) meta = entry.meta;
      (entry.bars || []).forEach(function (b) {
        const t = Number(b.time);
        if (!Number.isFinite(t)) return;
        if (t < rangeStart || t >= rangeEnd) return;
        byTime.set(t, b);
      });
    });
    const merged = Array.from(byTime.values()).sort(function (a, b) {
      return a.time - b.time;
    });
    return { bars: merged, meta: meta };
  }

  function opiMissingChunks(pane, ctx, chunks) {
    return chunks.filter(function (ch) {
      return !opiGetCachedChunk(pane, ctx, ch.chunkStart);
    }).sort(function (a, b) {
      return a.start - b.start;
    });
  }

  function opiE2eActive() {
    return !!(window.OpiE2eDiag && window.OpiE2eDiag.active);
  }

  function opiApplyMergedPane(pane, merge, sym, wm, visRange) {
    const live = api(pane);
    if (!live || !live.setOpiPane) return;
    const visStart = visRange && visRange.start != null ? Number(visRange.start) : null;
    const visEnd = visRange && visRange.end != null ? Number(visRange.end) : null;
    const ctx = opiDisplayContextKey(pane, sym, wm);
    let bars = merge.bars || [];
    if (visStart != null && visEnd != null && visEnd > visStart) {
      bars = opiMergeVisibleDisplayBars(pane, ctx, bars, visStart, visEnd);
    } else if (bars.length) {
      opiUpsertDisplayBars(pane, ctx, bars);
    }
    if (!bars.length && pane.opiLastAppliedBars && pane.opiLastAppliedBars.length) {
      opiTracePush("opiApplyMergedPane_skip_empty", {
        kept: pane.opiLastAppliedBars.length,
      });
      return;
    }
    if (!bars.length) return;
    let firstBar = null;
    let lastBar = null;
    if (bars.length) {
      firstBar = Number(bars[0].time);
      lastBar = Number(bars[bars.length - 1].time);
    }
    pane.opiLastAppliedBars = bars.slice();
    const diagOn = !!(window.OpiViewportDiag && window.OpiViewportDiag.enabled);
    const updateId = nextOpiDiagUpdateId(pane);
    if (opiE2eActive()) {
      let validTotal = 0;
      let validDelta = 0;
      let validPrice = 0;
      (bars || []).forEach(function (b) {
        if (!b) return;
        if (b.opi_total != null) validTotal += 1;
        if (b.delta_usdt != null) validDelta += 1;
        if (b.price_change_pct != null) validPrice += 1;
      });
      window.OpiE2eDiag.hostEvent("opiApplyMergedPane", {
        phase: "before_setOpiPane",
        updateId: updateId,
        symbol: sym,
        timeframe: pane.tf,
        windowMinutes: wm,
        barCount: bars.length,
        firstBar: firstBar,
        lastBar: lastBar,
        visStart: visStart,
        visEnd: visEnd,
        displayStoreSize: pane.opiDisplayStore ? pane.opiDisplayStore.size : 0,
        validTotal: validTotal,
        validDelta: validDelta,
        validPrice: validPrice,
        paneGen: pane.opiGen,
      });
    }
    opiTracePush("opiApplyMergedPane", {
      phase: "before_setOpiPane",
      updateId: updateId,
      barCount: bars.length,
      firstBar: firstBar,
      lastBar: lastBar,
      displayStoreSize: pane.opiDisplayStore ? pane.opiDisplayStore.size : 0,
    });
    const meta = merge.meta || {};
    live.setOpiPane({
      visible: true,
      success: true,
      symbol: meta.symbol || sym,
      timeframe: meta.timeframe || pane.tf,
      window_minutes: meta.window_minutes != null ? meta.window_minutes : wm,
      formulas: meta.formulas,
      thresholds: meta.thresholds,
      as_of: meta.as_of,
      bars: bars,
      _diagUpdateId: updateId,
    });
    if (opiE2eActive()) {
      window.OpiE2eDiag.hostEvent("opiApplyMergedPane", {
        phase: "after_setOpiPane",
        updateId: updateId,
        barCount: bars.length,
      });
    }
    opiTracePush("opiApplyMergedPane", {
      phase: "after_setOpiPane",
      updateId: updateId,
      barCount: bars.length,
    });
  }

  async function fetchPaneOpi(pane) {
    if (isMultiManualMode()) return;
    if (!pane || pane.id !== "pane-0" || !state.symbol) return;
    if (!state.opi || !state.opi.enabled) {
      opiTracePush("fetchPaneOpi_abort", { reason: "opi_disabled" });
      clearPaneOpi(pane);
      return;
    }
    const sym = String(state.symbol).toUpperCase();
    if (sym === "XAUUSDT") {
      showPaneOpiError(pane, opiNoPublicTradesMessage(sym));
      return;
    }
    if (pane.opiInflight) {
      pane.opiPending = true;
      opiTracePush("fetchPaneOpi_defer", { reason: "opiInflight" });
      return;
    }
    const chart = api(pane);
    if (!chart || !chart.getVisibleTimeRange) {
      scheduleOpiRangeWait(pane);
      return;
    }
    const range = chart.getVisibleTimeRange();
    if (!range || range.firstCandle == null || range.lastCandle == null) {
      scheduleOpiRangeWait(pane);
      return;
    }
    pane.opiRangeWait = 0;
    const step = TF_SEC[pane.tf] || 60;
    const visStart = Number(range.firstCandle);
    const visEnd = Number(range.lastCandle) + step;
    if (!(visEnd > visStart)) return;
    const wm = opiWindowMinutesOrDefault(state.opi.window_minutes);
    const asOf = resolveOpiAsOfUnix(visEnd);
    const reqSymbol = sym;
    const reqTf = pane.tf;
    const ctx = opiChunkContext(reqSymbol, reqTf, wm, asOf);
    ensurePaneOpiChunkCache(pane, ctx);
    const chunks = opiChunksCoveringRange(visStart, visEnd);
    const missing = opiMissingChunks(pane, ctx, chunks);
    const mergeNow = opiMergeVisibleBars(pane, ctx, visStart, visEnd);
    const visRange = { start: visStart, end: visEnd };
    const displayCtx = opiDisplayContextKey(pane, reqSymbol, wm);
    if (pane.opiDisplayStoreCtx && pane.opiDisplayStoreCtx !== displayCtx) {
      clearPaneOpiDisplayStore(pane);
    }
    const e2eRequestId = opiE2eActive() ? window.OpiE2eDiag.nextRequestId() : null;
    const fetchT0 = opiE2eActive() ? performance.now() : 0;
    opiTracePush("fetchPaneOpi_start", {
      visStart: visStart,
      visEnd: visEnd,
      asOf: asOf,
      ctx: ctx,
      missingChunks: missing.length,
      mergeBarCount: mergeNow.bars.length,
      displayStoreSize: pane.opiDisplayStore ? pane.opiDisplayStore.size : 0,
    });
    if (opiE2eActive()) {
      window.OpiE2eDiag.hostEvent("fetchPaneOpi_start", {
        requestId: e2eRequestId,
        symbol: reqSymbol,
        timeframe: reqTf,
        windowMinutes: wm,
        visStart: visStart,
        visEnd: visEnd,
        asOf: asOf,
        missingChunks: missing.length,
        mergeBarCount: mergeNow.bars.length,
        cacheHit: missing.length === 0,
        displayStoreSize: pane.opiDisplayStore ? pane.opiDisplayStore.size : 0,
        opiGen: pane.opiGen,
        trigger: pane.opiPending ? "pending" : "schedule",
      });
    }
    if (missing.length === 0) {
      if (mergeNow.bars.length) {
        opiApplyMergedPane(pane, mergeNow, reqSymbol, wm, visRange);
      } else {
        opiApplyMergedPane(pane, { bars: [], meta: mergeNow.meta }, reqSymbol, wm, visRange);
      }
      if (opiE2eActive()) {
        window.OpiE2eDiag.hostEvent("fetchPaneOpi_done", {
          requestId: e2eRequestId,
          reason: "cache_satisfied",
          mergeBarCount: mergeNow.bars.length,
        });
      }
      opiTracePush("fetchPaneOpi_done", { reason: "cache_satisfied" });
      return;
    }
    if (mergeNow.bars.length) {
      opiApplyMergedPane(pane, mergeNow, reqSymbol, wm, visRange);
    }
    const target = missing[0];
    const gen = ++pane.opiGen;
    pane.opiAbort = (typeof AbortController !== "undefined") ? new AbortController() : null;
    pane.opiInflight = true;
    const url = "/api/research/orderflow-price-impact?symbol=" + encodeURIComponent(reqSymbol) +
      "&timeframe=" + encodeURIComponent(reqTf) +
      "&start=" + encodeURIComponent(String(Math.floor(target.start))) +
      "&end=" + encodeURIComponent(String(Math.floor(target.end))) +
      "&as_of=" + encodeURIComponent(String(asOf)) +
      "&window_minutes=" + encodeURIComponent(String(wm));
    if (opiE2eActive()) {
      window.OpiE2eDiag.hostEvent("fetchPaneOpi_network", {
        requestId: e2eRequestId,
        urlPath: "/api/research/orderflow-price-impact",
        chunkStart: target.start,
        chunkEnd: target.end,
        asOf: asOf,
      });
    }
    try {
      const body = await getJson(url, {
        sourceAction: "opi",
        pane: pane.id,
        timeframe: reqTf,
        signal: pane.opiAbort && pane.opiAbort.signal,
      });
      if (gen !== pane.opiGen) {
        opiTracePush("fetchPaneOpi_drop", { reason: "stale_gen", gen: gen, liveGen: pane.opiGen });
        return;
      }
      if (!state.opi || !state.opi.enabled || isMultiManualMode()) return;
      if (String(state.symbol).toUpperCase() !== reqSymbol || pane.tf !== reqTf) return;
      if (Number(state.opi.window_minutes) !== wm) return;
      pane.opiRetryCount = 0;
      opiPutCachedChunk(pane, ctx, target.chunkStart, body);
      const merge = opiMergeVisibleBars(pane, ctx, visStart, visEnd);
      if (merge.bars.length) {
        opiApplyMergedPane(pane, merge, reqSymbol, wm, visRange);
      } else {
        opiApplyMergedPane(pane, { bars: [], meta: merge.meta }, reqSymbol, wm, visRange);
      }
      if (opiE2eActive()) {
        const barsIn = (body && body.bars) ? body.bars : [];
        window.OpiE2eDiag.hostEvent("fetchPaneOpi_ok", {
          requestId: e2eRequestId,
          ms: Math.round(performance.now() - fetchT0),
          http: "ok",
          barsReturned: barsIn.length,
          asOf: body && body.as_of != null ? body.as_of : asOf,
          mergeBarCount: merge.bars.length,
          stillMissing: opiMissingChunks(pane, ctx, chunks).length,
        });
      }
      opiTracePush("fetchPaneOpi_chunk_ok", {
        chunkStart: target.chunkStart,
        mergeBarCount: merge.bars.length,
        stillMissing: opiMissingChunks(pane, ctx, chunks).length,
      });
      if (opiMissingChunks(pane, ctx, chunks).length > 0) {
        pane.opiPending = true;
      }
    } catch (err) {
      if (err && err.name === "AbortError") {
        opiTracePush("fetchPaneOpi_abort", { reason: "AbortError" });
        return;
      }
      if (gen !== pane.opiGen) {
        opiTracePush("fetchPaneOpi_drop", { reason: "stale_gen_catch", gen: gen, liveGen: pane.opiGen });
        return;
      }
      const parsed = parseOpiFetchError(err);
      if (parsed && parsed.code === "no_public_trades") {
        showPaneOpiError(pane, opiNoPublicTradesMessage(reqSymbol));
        return;
      }
      if (opiE2eActive()) {
        window.OpiE2eDiag.hostEvent("fetchPaneOpi_err", {
          requestId: e2eRequestId,
          ms: Math.round(performance.now() - fetchT0),
          message: err && err.message ? String(err.message).slice(0, 160) : "error",
          parsed: parsed || null,
        });
      }
      if (parsed && parsed.code === "rate_limited") {
        pane.opiRetryCount = (pane.opiRetryCount || 0) + 1;
        if (pane.opiRetryCount <= OPI_429_MAX_RETRIES) {
          const backoff = OPI_429_BASE_MS * Math.pow(2, pane.opiRetryCount - 1);
          const delay = parsed.retryAfterSec != null
            ? parsed.retryAfterSec * 1000
            : backoff;
          showPaneOpiError(pane, "OPI vorübergehend ausgelastet – erneuter Versuch …", {
            preserveData: true,
          });
          scheduleOpi429Retry(pane, delay);
          return;
        }
        showPaneOpiError(pane, "OPI konnte nicht geladen werden – Server ausgelastet.", {
          preserveData: true,
        });
        return;
      }
      if (parsed && parsed.code === "error") {
        showPaneOpiError(pane, "OPI vorübergehend nicht erreichbar – erneuter Versuch …", {
          preserveData: true,
        });
        pane.opiRetryCount = (pane.opiRetryCount || 0) + 1;
        if (pane.opiRetryCount <= OPI_429_MAX_RETRIES) {
          scheduleOpi429Retry(pane, OPI_429_BASE_MS);
        }
        return;
      }
    } finally {
      if (pane.opiInflight) finishOpiInflight(pane);
    }
  }

  function defaultTradeBubbles() {
    return {
      enabled: false,
      min_notional: 5000,
      max_bubbles: 80,
    };
  }

  function normalizeTradeBubbles(raw) {
    const base = defaultTradeBubbles();
    const src = Object.assign({}, raw || {});
    if (src.min_notional == null && src.mode) {
      const m = String(src.mode);
      if (m === "off") src.enabled = false;
      else if (m === "large") src.min_notional = 15000;
      else if (m === "large_medium" || m === "large+medium") src.min_notional = 5000;
      else if (m === "all" || m === "delta_debug") src.min_notional = 0;
      if (m !== "off") src.enabled = src.enabled !== false;
    }
    const minN = Number(src.min_notional);
    const maxB = Number(src.max_bubbles);
    return {
      enabled: !!src.enabled,
      min_notional: Number.isFinite(minN) && minN >= 0 ? minN : base.min_notional,
      max_bubbles: Number.isFinite(maxB) ? Math.min(500, Math.max(5, Math.round(maxB))) : base.max_bubbles,
    };
  }

  function readStoredTradeBubbles() {
    try {
      const raw = localStorage.getItem(PTB_KEY);
      if (!raw) return defaultTradeBubbles();
      return normalizeTradeBubbles(JSON.parse(raw));
    } catch (e) {
      return defaultTradeBubbles();
    }
  }

  function persistTradeBubbles() {
    try { localStorage.setItem(PTB_KEY, JSON.stringify(state.ptb)); } catch (e) {}
  }

  function fillTradeBubblesControls() {
    const ptb = state.ptb || defaultTradeBubbles();
    const en = $("researchPtbEnabled");
    if (en) en.checked = !!ptb.enabled;
    const minEl = $("researchPtbMin");
    if (minEl) minEl.value = String(ptb.min_notional != null ? ptb.min_notional : 5000);
    const maxEl = $("researchPtbMax");
    if (maxEl) maxEl.value = String(ptb.max_bubbles != null ? ptb.max_bubbles : 80);
  }

  function filterTradeBubblesForDisplay(bubbles) {
    const ptb = state.ptb || defaultTradeBubbles();
    const minN = Number(ptb.min_notional) || 0;
    const maxB = Math.min(500, Math.max(5, Number(ptb.max_bubbles) || 80));
    const list = (bubbles || []).filter(function (b) {
      return Number(b.total_notional) >= minN;
    });
    list.sort(function (a, b) {
      return Number(b.total_notional) - Number(a.total_notional);
    });
    return list.slice(0, maxB);
  }

  function applyTradeBubblesToPane(pane, rawBubbles) {
    if (!pane) return;
    const live = api(pane);
    if (!live || !live.setTradeBubbles) return;
    const shown = filterTradeBubblesForDisplay(rawBubbles || []);
    live.setTradeBubbles(shown, { alpha: 0.5 });
    pane.lastPtbShown = shown.length;
  }

  function refilterVisibleTradeBubbles() {
    visibleIds().forEach(function (pid) {
      const pane = state.panes[pid];
      if (!pane) return;
      if (!state.ptb || !state.ptb.enabled) {
        clearPaneTradeBubbles(pane);
        return;
      }
      if (pane.lastPtb && pane.lastPtb.bubbles) {
        applyTradeBubblesToPane(pane, pane.lastPtb.bubbles);
      } else {
        scheduleTradeBubbles(pane);
      }
    });
  }

  function clearPaneTradeBubbles(pane) {
    if (!pane) return;
    pane.ptbGen = (pane.ptbGen || 0) + 1;
    if (pane.ptbTimer) {
      clearTimeout(pane.ptbTimer);
      pane.ptbTimer = null;
    }
    if (pane.ptbAbort) {
      try { pane.ptbAbort.abort(); } catch (e) {}
      pane.ptbAbort = null;
    }
    const chart = api(pane);
    if (chart && chart.clearTradeBubbles) chart.clearTradeBubbles();
    const tip = pane.iframe && pane.iframe.contentDocument && pane.iframe.contentDocument.getElementById("ptb-tooltip");
    if (tip) {
      tip.hidden = true;
      tip.textContent = "";
    }
  }

  function scheduleTradeBubbles(pane) {
    if (!pane) return;
    if (pane.ptbTimer) clearTimeout(pane.ptbTimer);
    pane.ptbTimer = setTimeout(function () {
      pane.ptbTimer = null;
      fetchPaneTradeBubbles(pane);
    }, VP_DEBOUNCE_MS);
  }

  async function fetchPaneTradeBubbles(pane) {
    if (!pane || !state.symbol) return;
    const ptb = state.ptb || defaultTradeBubbles();
    if (!ptb.enabled) {
      clearPaneTradeBubbles(pane);
      return;
    }
    const chart = api(pane);
    if (!chart || !chart.getVisibleTimeRange) return;
    const range = chart.getVisibleTimeRange();
    if (!range || range.firstCandle == null || range.lastCandle == null) return;
    const step = TF_SEC[pane.tf] || 60;
    const start = Number(range.firstCandle);
    const end = Number(range.lastCandle) + step;
    if (!(end > start)) return;
    // Cap client request so visible+warmup stays within server limits (~6h visible)
    const maxVisible = 5 * 3600 + 50 * 60; // 5h50m < server 6h
    if (end - start > maxVisible) {
      const cappedStart = end - maxVisible;
      return fetchPaneTradeBubblesRange(pane, cappedStart, end);
    }
    return fetchPaneTradeBubblesRange(pane, start, end);
  }

  async function fetchPaneTradeBubblesRange(pane, start, end) {
    const ptb = state.ptb || defaultTradeBubbles();
    const gen = ++pane.ptbGen;
    if (pane.ptbAbort) {
      try { pane.ptbAbort.abort(); } catch (e) {}
    }
    pane.ptbAbort = (typeof AbortController !== "undefined") ? new AbortController() : null;
    const asOf = Math.min(end, Math.floor(Date.now() / 1000));
    const url = "/api/research/trade-bubbles?symbol=" + encodeURIComponent(state.symbol) +
      "&start=" + encodeURIComponent(String(Math.floor(start))) +
      "&end=" + encodeURIComponent(String(Math.floor(end))) +
      "&as_of=" + encodeURIComponent(String(asOf)) +
      "&mode=all";
    try {
      const body = await getJson(url, {
        sourceAction: "trade-bubbles",
        pane: pane.id,
        timeframe: pane.tf,
        signal: pane.ptbAbort && pane.ptbAbort.signal,
      });
      if (gen !== pane.ptbGen) return;
      if (!state.ptb || !state.ptb.enabled) return;
      const bubbles = (body && body.bubbles) || [];
      if (!bubbles.length && pane.lastPtbCount > 0 && body && body.success === false) {
        return;
      }
      pane.lastPtb = body;
      pane.lastPtbCount = bubbles.length;
      applyTradeBubblesToPane(pane, bubbles);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (gen !== pane.ptbGen) return;
      console.warn("[trade-bubbles]", err && err.message ? err.message : err);
      setStatus("Trade Bubbles: " + String((err && err.message) || err), "error");
    }
  }

  function showTradeBubbleTooltip(pane, bubble) {
    if (!pane || !pane.iframe || !pane.iframe.contentDocument) return;
    const tip = pane.iframe.contentDocument.getElementById("ptb-tooltip");
    if (!tip) return;
    if (!bubble) {
      tip.hidden = true;
      tip.textContent = "";
      return;
    }
    const fmt = function (n) {
      const v = Number(n);
      if (!Number.isFinite(v)) return "—";
      if (Math.abs(v) >= 1000) return v.toFixed(0);
      if (Math.abs(v) >= 1) return v.toFixed(2);
      return v.toPrecision(4);
    };
    const utc = bubble.known_at || (bubble.timestamp
      ? new Date(bubble.timestamp * 1000).toISOString().replace(".000Z", "Z")
      : "—");
    tip.textContent = [
      "RESEARCH ONLY · Public Trade Bubble",
      "UTC " + utc,
      "price " + fmt(bubble.price),
      "buy " + fmt(bubble.buy_notional) + " · sell " + fmt(bubble.sell_notional),
      "delta " + fmt(bubble.delta_notional) + " · total " + fmt(bubble.total_notional),
      "trades " + bubble.trade_count + " · max " + fmt(bubble.max_single_trade_notional),
      "side " + bubble.dominant_side + " · class " + bubble.size_class +
        (bubble.forming ? " · FORMING" : ""),
      "known_at " + (bubble.known_at || "—") + " · " + (bubble.source_quality || "ok"),
    ].join("\n");
    tip.hidden = false;
    tip.style.left = "12px";
    tip.style.top = "12px";
  }

  function btStrategy() {
    const el = $("researchBtStrategy");
    return el ? el.value : "stoch_fade";
  }

  function isExitPoolStrategy(sid) {
    const s = String(sid || "");
    return (
      s === "ob_exit_pool_liquidity_v1"
      || s === "ob_exit_pool_liquidity_v1_phase1h"
      || s === "ob_exit_pool_liquidity_v1_phase1e"
      || s === "exit_pool"
      || s === "exit_pool_phase1e"
    );
  }

  function isBtD7PoolLandscapeStrategy(sid) {
    return String(sid || "") === "pool_landscape_v1_candidate_bt_d7";
  }

  function isBtD23SetupScannerStrategy(sid) {
    return String(sid || "") === "pool_first_setup_scanner_bt_d23";
  }

  function isBtD26DynamicSelectorStrategy(sid) {
    return String(sid || "") === "pool_dynamic_selector_bt_d26";
  }

  function isBtD46ChronologicalBacktesterStrategy(sid) {
    return String(sid || "") === "chronological_short_backtester_bt_d46";
  }

  const BT_FROZEN_MONTH_RESEARCH = {
    bt_d94_june_ema_v3_no_pause_research: {
      loadUrl: "/api/research/backtester/bt-d94-june/load",
      label: "BT-D94R · Juni 2026 · EMA V3 · 34 Trades",
    },
    bt_d100a_june_gap_anchor_research: {
      loadUrl: "/api/research/backtester/bt-d100a-june/load",
      label: "BT-D100-A · Juni 2026 · Gap-Anker · 14 Trades",
    },
    bt_d85_july_ema_v3_no_pause_research: {
      loadUrl: "/api/research/backtester/bt-d85-july/load",
      label: "BT-D85 · Juli 2026 · EMA V3 · 25 Trades",
    },
    ema59_e1c_long_signals_july_2026_research: {
      loadUrl: "/api/research/backtester/ema59-e1c-july/load",
      label: "EMA59 −2σ Signale — Juli 2026",
    },
    bt_d91_august_ema_v3_no_pause_research: {
      loadUrl: "/api/research/backtester/bt-d91-august/load",
      label: "BT-D91 · August 2026 · EMA V3 · 25 Trades",
    },
    bt_d108_aug_structural_sl_research: {
      loadUrl: "/api/research/backtester/bt-d108-aug-structural-sl/load",
      label: "BT-D108 · August 2026 · Struktur-SL 1,2 % · 3 Trades",
    },
    short_main_v2_june_combined_exit_research: {
      loadUrl: "/api/research/backtester/bt-short-main-v2-june/load",
      label: "SHORT MAIN V2 · Juni 2026 · D107 SL + Dynamic TP · 10 Trades",
    },
    short_main_v2_july_combined_exit_research: {
      loadUrl: "/api/research/backtester/bt-short-main-v2-july/load",
      label: "SHORT MAIN V2 · Juli 2026 · D107 SL + Dynamic TP · 8 Trades",
    },
    short_main_v2_august_combined_exit_research: {
      loadUrl: "/api/research/backtester/bt-short-main-v2-august/load",
      label: "SHORT MAIN V2 · August 2026 · D107 SL + Dynamic TP · 3 Trades",
    },
    short_main_v2_september_partial_combined_exit_research: {
      loadUrl: "/api/research/backtester/bt-short-main-v2-september-partial/load",
      label: "SHORT MAIN V2 · September 2026 PARTIAL · D107 SL + Dynamic TP · 6 Trades",
    },
    long_v3_phase3a_jun_sep_frozen_a_research: {
      loadUrl: "/api/research/backtester/bt-long-v3-phase3a/load",
      label: "LONG V3 — Phase 3A — Juni–September 2026 — Frozen A",
    },
    long_v3_phase3g_sept_2026_sl_cap_1p2_research: {
      loadUrl: "/api/research/backtester/bt-long-v3-phase3g-sept-sl-cap/load",
      label: "LONG V3 — September 2026 — SL max. 1,2 %",
    },
  };

  function isBtFrozenMonthResearchStrategy(sid) {
    return Object.prototype.hasOwnProperty.call(BT_FROZEN_MONTH_RESEARCH, String(sid || ""));
  }

  function isBtD85JulyResearchStrategy(sid) {
    return String(sid || "") === "bt_d85_july_ema_v3_no_pause_research";
  }

  const BT_D23_DEFAULT_RUN = "bt_d23_pilot_sep11_24h_v1";
  const BT_D26_DEFAULT_RUN = "bt_d26_dynamic_referenz_sep11_24h_v1";
  const BT_D23_VIEWPORT_DEBOUNCE_MS = 180;
  const BT_D26_VIEWPORT_DEBOUNCE_MS = 180;
  const BT_D46_VIEWPORT_DEBOUNCE_MS = 180;

  async function loadBtD23Runs() {
    if (!state.symbol) return;
    const sel = $("researchBtD23Run");
    if (!sel) return;
    try {
      const url = "/api/research/backtester/bt-d23-setup-scanner/runs?symbol="
        + encodeURIComponent(state.symbol);
      const res = await fetch(url, { method: "GET", credentials: "same-origin" }).then(function (r) {
        return r.json();
      });
      const runs = (res && res.runs) || [];
      sel.innerHTML = "";
      if (!runs.length) {
        const opt = document.createElement("option");
        opt.value = BT_D23_DEFAULT_RUN;
        opt.textContent = BT_D23_DEFAULT_RUN + " (default)";
        sel.appendChild(opt);
        return;
      }
      runs.forEach(function (r) {
        const opt = document.createElement("option");
        opt.value = r.run_id;
        opt.textContent = r.run_id + " · " + (r.setup_count || 0) + " PLANNED setups";
        sel.appendChild(opt);
      });
    } catch (e) {
      sel.innerHTML = "<option value=\"" + BT_D23_DEFAULT_RUN + "\">" + BT_D23_DEFAULT_RUN + "</option>";
    }
  }

  function renderBtD23Summary(snap) {
    const el = $("researchBtD7Summary");
    if (!el) return;
    const bt = (snap && snap.bt_d23_setup_scanner) || {};
    const sum = bt.summary || (snap && snap.backtester && snap.backtester.summary) || {};
    if (!isBtD23SetupScannerStrategy(btStrategy()) || !bt.visible) {
      if (!isBtD7PoolLandscapeStrategy(btStrategy())) {
        el.hidden = true;
        el.textContent = "";
      }
      return;
    }
    const parts = [
      "Pool-First Setup Scanner · PLANNED SHORT — NOT EXECUTED",
      sum.run_id ? ("run " + sum.run_id) : "",
      sum.config_hash ? ("hash " + String(sum.config_hash).slice(0, 12) + "…") : "",
      "depth 2 · 5m PD1",
      sum.time_span && sum.time_span.start
        ? (String(sum.time_span.start).slice(0, 16) + " … " + String(sum.time_span.end || "").slice(0, 16))
        : "",
      (bt.setup_count_total != null ? (bt.setup_count_total + " setups (catalog)") : ""),
      (bt.setup_count_rendered != null ? (bt.setup_count_rendered + " gezeichnet (viewport)") : ""),
      "kein PnL · keine Fills",
    ].filter(Boolean);
    el.textContent = parts.join(" · ");
    el.hidden = !parts.length;
  }

  async function syncBtD23ViewportRange(pane, startUnix, endUnix) {
    if (!pane || pane.tf !== "5m") return;
    if (!isBtD23SetupScannerStrategy(btStrategy())) return;
    const cat = (state.workspace && state.workspace.bt_d23_setup_scanner) || {};
    if (!cat.visible) return;
    if (!(endUnix > startUnix)) return;
    const gen = (pane.btD23Gen = (pane.btD23Gen || 0) + 1);
    try {
      const snap = await sendJson("/api/research/backtester/bt-d23-setup-scanner/sync-viewport", "POST", {
        symbol: state.symbol,
        view_start_unix: Math.floor(startUnix),
        view_end_unix: Math.floor(endUnix),
      }, { sourceAction: "bt-d23-viewport" });
      if (gen !== pane.btD23Gen) return;
      applyWorkspace(snap);
      renderBtD23Summary(snap);
      await refreshOverlaysVisible();
    } catch (e) { /* ignore */ }
  }

  function scheduleBtD23SetupScanner(pane, from, to) {
    if (!pane) return;
    if (pane.btD23Timer) clearTimeout(pane.btD23Timer);
    pane.btD23Timer = setTimeout(function () {
      pane.btD23Timer = null;
      let start = from;
      let end = to;
      if (start == null || end == null) {
        const chart = api(pane);
        if (!chart || !chart.getVisibleTimeRange) return;
        const range = chart.getVisibleTimeRange();
        if (!range || range.firstCandle == null || range.lastCandle == null) return;
        const step = TF_SEC[pane.tf] || 300;
        start = Number(range.firstCandle);
        end = Number(range.lastCandle) + step;
      }
      syncBtD23ViewportRange(pane, start, end);
    }, BT_D23_VIEWPORT_DEBOUNCE_MS);
  }

  async function loadBtD26Runs() {
    if (!state.symbol) return;
    const sel = $("researchBtD26Run");
    if (!sel) return;
    try {
      const url = "/api/research/backtester/bt-d26-dynamic-selector/runs?symbol="
        + encodeURIComponent(state.symbol);
      const res = await fetch(url, { method: "GET", credentials: "same-origin" }).then(function (r) {
        return r.json();
      });
      const runs = (res && res.runs) || [];
      sel.innerHTML = "";
      if (!runs.length) {
        [
          { run_id: "bt_d26_dynamic_referenz_sep11_24h_v1", setup_count: 102 },
          { run_id: "bt_d26_entry_offset_0p1_sep11_24h_v1", setup_count: 102 },
        ].forEach(function (r) {
          const opt = document.createElement("option");
          opt.value = r.run_id;
          opt.textContent = r.run_id + " · " + r.setup_count + " PLANNED";
          sel.appendChild(opt);
        });
        return;
      }
      runs.forEach(function (r) {
        const opt = document.createElement("option");
        opt.value = r.run_id;
        const label = r.display_label || r.run_id;
        opt.textContent = label + " · " + (r.setup_count || 0) + " PLANNED";
        sel.appendChild(opt);
      });
    } catch (e) {
      sel.innerHTML = ""
        + "<option value=\"bt_d26_dynamic_referenz_sep11_24h_v1\">bt_d26_dynamic_referenz_sep11_24h_v1</option>"
        + "<option value=\"bt_d26_entry_offset_0p1_sep11_24h_v1\">bt_d26_entry_offset_0p1_sep11_24h_v1</option>";
    }
  }

  function btD26DisplayMode() {
    const sel = $("researchBtD26DisplayMode");
    const v = sel && sel.value ? String(sel.value) : "current_candidate";
    return v === "all_setups" ? "all_setups" : "current_candidate";
  }

  function syncBtD26DisplayModeUi() {
    const sel = $("researchBtD26DisplayMode");
    if (!sel) return;
    try {
      const stored = localStorage.getItem(BT_D26_DISPLAY_MODE_KEY);
      if (stored && (stored === "all_setups" || stored === "current_candidate")) {
        sel.value = stored;
      }
    } catch (e) { /* ignore */ }
  }

  function resolveBtD26AsOfUnix(viewEndUnix) {
    if (isHistoricalReplay() && state.replayTargetTs != null) {
      return Math.floor(Number(state.replayTargetTs));
    }
    if (viewEndUnix != null && Number.isFinite(Number(viewEndUnix))) {
      return Math.floor(Number(viewEndUnix));
    }
    return Math.floor(Date.now() / 1000);
  }

  function renderBtD26CandidateDetail(snap) {
    const box = $("researchBtD26CandidateDetail");
    if (!box) return;
    const bt = (snap && snap.bt_d26_dynamic_selector) || {};
    if (!isBtD26DynamicSelectorStrategy(btStrategy()) || !bt.visible) {
      box.hidden = true;
      box.textContent = "";
      return;
    }
    if (bt.display_mode === "all_setups") {
      box.hidden = true;
      box.textContent = "";
      return;
    }
    const cv = bt.candidate_view || {};
    const lines = [
      "PLANNED SHORT — NOT EXECUTED",
      "Modus: Aktueller Kandidat (kausal as-of)",
      cv.as_of_utc ? ("as-of UTC " + cv.as_of_utc) : "",
      cv.status ? ("Status " + cv.status) : "",
    ];
    if (cv.status === "UNRESOLVED") {
      lines.push("Keine eindeutige Kandidatenzuordnung — UNRESOLVED");
    } else if (cv.status === "NONE") {
      lines.push("Kein aktiver Kandidat zu diesem Zeitpunkt");
    } else if (cv.active) {
      const a = cv.active;
      lines.push(
        "Auswahl UTC " + (a.decision_utc || "—"),
        "pool_lower " + a.pool_lower + " · pool_upper " + a.pool_upper,
        "origins " + (a.upper_origin_ids || a.origin_set_key || "—"),
        "gap_pct " + (a.upper_gap_pct != null ? a.upper_gap_pct : "—"),
        "entry_mode " + (a.entry_price_mode || "—") +
          (a.entry_offset_pct != null ? (" · offset_pct " + a.entry_offset_pct) : ""),
        "entry " + a.planned_entry + " · SL " + a.planned_sl + " · TP " + a.planned_tp,
        "selection_reason " + (a.selection_reason || "—"),
        "dynamic_state " + (a.dynamic_state || "—"),
        a.invalidation_reason ? ("invalidation " + a.invalidation_reason) : ""
      );
    }
    if (bt.setup_count_markers != null) {
      lines.push("Prior markers in viewport: " + bt.setup_count_markers);
    }
    box.textContent = lines.filter(Boolean).join("\n");
    box.hidden = !lines.length;
  }

  function renderBtD26Summary(snap) {
    const el = $("researchBtD7Summary");
    if (!el) return;
    const bt = (snap && snap.bt_d26_dynamic_selector) || {};
    const sum = bt.summary || (snap && snap.backtester && snap.backtester.summary) || {};
    if (!isBtD26DynamicSelectorStrategy(btStrategy()) || !bt.visible) {
      if (!isBtD7PoolLandscapeStrategy(btStrategy()) && !isBtD23SetupScannerStrategy(btStrategy())) {
        el.hidden = true;
        el.textContent = "";
      }
      renderBtD26CandidateDetail(snap || state.workspace);
      return;
    }
    const modeLabel =
      bt.display_mode === "all_setups" ? "Alle Setups" : "Aktueller Kandidat";
    const parts = [
      "Dynamic Upper Pool Selector · PLANNED SHORT — NOT EXECUTED",
      "Anzeige " + modeLabel,
      sum.run_id ? ("run " + sum.run_id) : "",
      sum.config_hash ? ("hash " + String(sum.config_hash).slice(0, 12) + "…") : "",
      sum.config_path ? ("yaml " + String(sum.config_path).split("/").pop()) : "",
      sum.entry_offset_pct != null ? ("entry_offset_pct " + sum.entry_offset_pct) : "entry at pool lower edge",
      "depth 2 · 5m PD1",
      sum.time_span && sum.time_span.start
        ? (String(sum.time_span.start).slice(0, 16) + " … " + String(sum.time_span.end || "").slice(0, 16))
        : "",
      (bt.setup_count_total != null ? (bt.setup_count_total + " setups (catalog)") : ""),
      bt.display_mode === "current_candidate" && bt.setup_count_boxes != null
        ? (bt.setup_count_boxes + " Kandidaten-Box · " + (bt.setup_count_markers || 0) + " Marker")
        : (bt.setup_count_rendered != null ? (bt.setup_count_rendered + " gezeichnet (viewport)") : ""),
      "kein PnL · keine Fills",
    ].filter(Boolean);
    el.textContent = parts.join(" · ");
    el.hidden = !parts.length;
    renderBtD26CandidateDetail(snap);
  }

  async function syncBtD26ViewportRange(pane, startUnix, endUnix) {
    if (!pane || pane.tf !== "5m") return;
    if (!isBtD26DynamicSelectorStrategy(btStrategy())) return;
    const cat = (state.workspace && state.workspace.bt_d26_dynamic_selector) || {};
    if (!cat.visible) return;
    if (!(endUnix > startUnix)) return;
    const gen = (pane.btD26Gen = (pane.btD26Gen || 0) + 1);
    try {
      const endUx = Math.floor(endUnix);
      const snap = await sendJson("/api/research/backtester/bt-d26-dynamic-selector/sync-viewport", "POST", {
        symbol: state.symbol,
        view_start_unix: Math.floor(startUnix),
        view_end_unix: endUx,
        display_mode: btD26DisplayMode(),
        as_of_unix: resolveBtD26AsOfUnix(endUx),
      }, { sourceAction: "bt-d26-viewport" });
      if (gen !== pane.btD26Gen) return;
      applyWorkspace(snap);
      renderBtD26Summary(snap);
      await refreshOverlaysVisible();
      repaintExactOriginDensityFromCache(pane);
    } catch (e) {
      try {
        console.warn("[research] bt-d26 viewport sync", e);
      } catch (ignore) { /* ignore */ }
    }
  }

  function scheduleBtD26DynamicSelector(pane, from, to) {
    if (!pane) return;
    if (pane.btD26Timer) clearTimeout(pane.btD26Timer);
    pane.btD26Timer = setTimeout(function () {
      pane.btD26Timer = null;
      let start = from;
      let end = to;
      if (start == null || end == null) {
        const chart = api(pane);
        if (!chart || !chart.getVisibleTimeRange) return;
        const range = chart.getVisibleTimeRange();
        if (!range || range.firstCandle == null || range.lastCandle == null) return;
        const step = TF_SEC[pane.tf] || 300;
        start = Number(range.firstCandle);
        end = Number(range.lastCandle) + step;
      }
      syncBtD26ViewportRange(pane, start, end);
    }, BT_D26_VIEWPORT_DEBOUNCE_MS);
  }

  async function applyBtD26DynamicSelectorBacktester(visible) {
    if (!state.symbol) return null;
    const runSel = $("researchBtD26Run");
    const runId = (runSel && runSel.value) ? runSel.value : BT_D26_DEFAULT_RUN;
    const snap = await sendJson("/api/research/backtester/bt-d26-dynamic-selector/load", "POST", {
      symbol: state.symbol,
      run_id: runId,
      visible: visible !== false,
      display_mode: btD26DisplayMode(),
    }, { sourceAction: "backtester" });
    applyWorkspace(snap);
    syncBtD7Ui(snap);
    await refreshOverlaysVisible();
    repaintExactOriginDensityAllVisiblePanes();
    visibleIds().forEach(function (pid) {
      const pane = state.panes[pid];
      if (pane) scheduleBtD26DynamicSelector(pane);
    });
    setStatus((snap.backtester && snap.backtester.message) || "BT-D26 Dynamic Selector geladen");
    const span = (snap.backtester && snap.backtester.summary && snap.backtester.summary.time_span) || {};
    if (span.start && span.end) {
      try {
        await zoomChartToIsoRange(span.start, span.end, span.start);
      } catch (zoomErr) {
        try {
          console.warn("[research] bt-d26 zoom after load", zoomErr);
        } catch (ignore) { /* ignore */ }
      }
    }
    repaintExactOriginDensityAllVisiblePanes();
    return snap;
  }

  function renderBtD46PositionDetail(snap) {
    const box = $("researchBtD46PositionDetail");
    if (!box) return;
    const bt = (snap && snap.bt_d46_chronological) || {};
    if (!isBtD46ChronologicalBacktesterStrategy(btStrategy()) || !bt.visible) {
      box.hidden = true;
      box.textContent = "";
      return;
    }
    const sel = bt.selected_position;
    if (!sel) {
      box.hidden = true;
      box.textContent = "";
      return;
    }
    const lines = [
      "SIMULATED TOUCH FILL — NOT EXCHANGE CONFIRMED",
      "position_id " + (sel.position_id || "—"),
      "order_id " + (sel.order_id || "—"),
      "pool_lower " + sel.pool_lower + " · pool_upper " + sel.pool_upper,
      "origins " + (sel.origin_set_key || "—"),
      "decision_close " + (sel.decision_close_utc || "—"),
      "pending_activation " + (sel.pending_activation_utc || "—"),
      "entry_bar " + (sel.entry_bar_utc || "—") + " · entry " + (sel.entry_price || "—"),
      "frozen SL " + (sel.frozen_sl || "—") + " · frozen TP " + (sel.frozen_tp || "—"),
      "exit " + (sel.exit_reason || "—") + " @ " + (sel.exit_bar_utc || "—"),
      sel.execution_assumption || "",
      sel.data_resolution_limitation || "",
      sel.same_bar_order_unresolved ? "SAME_BAR_ORDER_UNRESOLVED" : "",
    ];
    box.textContent = lines.filter(Boolean).join("\n");
    box.hidden = !lines.length;
  }

  function renderBtD85Summary(snap) {
    renderBtFrozenMonthSummary(snap);
  }

  function renderBtFrozenMonthSummary(snap) {
    const el = $("researchBtD7Summary");
    if (!el) return;
    const sid = btStrategy();
    if (!isBtFrozenMonthResearchStrategy(sid)) {
      if (
        !isBtD7PoolLandscapeStrategy(sid) &&
        !isBtD23SetupScannerStrategy(sid) &&
        !isBtD26DynamicSelectorStrategy(sid) &&
        !isBtD46ChronologicalBacktesterStrategy(sid)
      ) {
        el.hidden = true;
        el.textContent = "";
      }
      return;
    }
    const bt = snap && snap.backtester;
    const sum = (bt && bt.summary) || {};
    const cfg = BT_FROZEN_MONTH_RESEARCH[sid] || {};
    if (!bt || bt.strategy_id !== sid || !bt.visible) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    const parts = [
      cfg.label || sid,
      sum.trade_count != null ? (sum.trade_count + " fills") : "",
      sum.gap_tp_count != null ? (sum.gap_tp_count + " Gap-TP") : "",
      sum.tp_count != null && sum.gap_tp_count == null ? (sum.tp_count + " TP") : "",
      sum.sl_count != null ? (sum.sl_count + " SL") : "",
      sum.ema_exit_count != null ? (sum.ema_exit_count + " EMA") : "",
      sum.tp_limit_partial_count != null && sum.tp_limit_partial_count > 0
        ? (sum.tp_limit_partial_count + " TP-Audit unvollständig")
        : "",
      sum.coverage === "PARTIAL" ? "PARTIAL coverage" : "",
      sum.fill_disclaimer || "SIMULATED — NOT EXCHANGE CONFIRMED",
    ].filter(Boolean);
    el.textContent = parts.join(" · ");
    el.hidden = !parts.length;
  }

  function renderBtD46Summary(snap) {
    const el = $("researchBtD7Summary");
    if (!el) return;
    const bt = (snap && snap.bt_d46_chronological) || {};
    const sum = bt.summary || (snap && snap.backtester && snap.backtester.summary) || {};
    if (!isBtD46ChronologicalBacktesterStrategy(btStrategy()) || !bt.visible) {
      if (
        !isBtD7PoolLandscapeStrategy(btStrategy()) &&
        !isBtD23SetupScannerStrategy(btStrategy()) &&
        !isBtD26DynamicSelectorStrategy(btStrategy()) &&
        !isBtFrozenMonthResearchStrategy(btStrategy())
      ) {
        el.hidden = true;
        el.textContent = "";
      }
      renderBtD46PositionDetail(snap || state.workspace);
      return;
    }
    const ec = sum.event_counts || {};
    const parts = [
      "Chronological Short Backtester · BT-D46/D47",
      "SIMULATED TOUCH FILL — NOT EXCHANGE CONFIRMED",
      sum.run_id ? ("run " + sum.run_id) : "",
      (sum.marker_count_total != null ? (sum.marker_count_total + " modeled events") : ""),
      ec.SIMULATED_ENTRY != null ? (ec.SIMULATED_ENTRY + " ENTRY") : "",
      ec.SIMULATED_EXIT_SL != null ? (ec.SIMULATED_EXIT_SL + " SL") : "",
      ec.SIMULATED_EXIT_TP != null ? (ec.SIMULATED_EXIT_TP + " TP") : "",
      ec.SIMULATED_POSITION_OPEN != null ? (ec.SIMULATED_POSITION_OPEN + " OPEN") : "",
      "box-only · no scanner · no PnL",
      bt.display_mode ? String(bt.display_mode) : "box_only_short_position_v1",
      bt.as_of_utc ? ("as-of " + bt.as_of_utc) : "",
      bt.box_count_rendered != null ? (bt.box_count_rendered + " trade boxes (viewport)") : "",
    ].filter(Boolean);
    el.textContent = parts.join(" · ");
    el.hidden = !parts.length;
    renderBtD46PositionDetail(snap);
  }

  function resolveBtD46AsOfUnix(viewEndUnix) {
    return resolveBtD26AsOfUnix(viewEndUnix);
  }

  async function syncBtD46ViewportRange(pane, startUnix, endUnix, positionId) {
    if (!pane || pane.tf !== "5m") return;
    if (!isBtD46ChronologicalBacktesterStrategy(btStrategy())) return;
    const cat = (state.workspace && state.workspace.bt_d46_chronological) || {};
    if (!cat.visible) return;
    if (!(endUnix > startUnix)) return;
    const gen = (pane.btD46Gen = (pane.btD46Gen || 0) + 1);
    try {
      const endUx = Math.floor(endUnix);
      const body = {
        symbol: state.symbol,
        view_start_unix: Math.floor(startUnix),
        view_end_unix: endUx,
        as_of_unix: resolveBtD46AsOfUnix(endUx),
      };
      if (positionId) body.position_id = positionId;
      const snap = await sendJson(
        "/api/research/backtester/bt-d46-chronological/sync-viewport",
        "POST",
        body,
        { sourceAction: "bt-d46-viewport" }
      );
      if (gen !== pane.btD46Gen) return;
      applyWorkspace(snap);
      renderBtD46Summary(snap);
      await refreshOverlaysVisible();
      repaintExactOriginDensityFromCache(pane);
    } catch (e) {
      try {
        console.warn("[research] bt-d46 viewport sync", e);
      } catch (ignore) { /* ignore */ }
    }
  }

  function scheduleBtD46Chronological(pane, from, to) {
    if (!pane) return;
    if (pane.btD46Timer) clearTimeout(pane.btD46Timer);
    pane.btD46Timer = setTimeout(function () {
      pane.btD46Timer = null;
      let start = from;
      let end = to;
      if (start == null || end == null) {
        const chart = api(pane);
        const range = chart && chart.getVisibleTimeRange && chart.getVisibleTimeRange();
        if (!range || range.firstCandle == null || range.lastCandle == null) return;
        const step = TF_SEC[pane.tf] || 300;
        start = Number(range.firstCandle);
        end = Number(range.lastCandle) + step;
      }
      syncBtD46ViewportRange(pane, start, end);
    }, BT_D46_VIEWPORT_DEBOUNCE_MS);
  }

  async function clearBtD26DynamicSelectorLayer() {
    if (!state.symbol) return null;
    try {
      const snap = await sendJson("/api/research/backtester/bt-d26-dynamic-selector/load", "POST", {
        symbol: state.symbol,
        visible: false,
      }, { sourceAction: "bt-d26-clear" });
      applyWorkspace(snap);
      await refreshOverlaysVisible();
      return snap;
    } catch (e) {
      return null;
    }
  }

  async function clearAllBtFrozenMonthResearchLayers() {
    if (!state.symbol) return;
    for (const sid of Object.keys(BT_FROZEN_MONTH_RESEARCH)) {
      const cfg = BT_FROZEN_MONTH_RESEARCH[sid];
      try {
        const snap = await sendJson(cfg.loadUrl, "POST", {
          symbol: state.symbol,
          visible: false,
        }, { sourceAction: "bt-frozen-month-clear" });
        applyWorkspace(snap);
      } catch (e) { /* ignore */ }
    }
    await refreshOverlaysVisible();
  }

  async function clearBtD85JulyLayer() {
    return clearAllBtFrozenMonthResearchLayers();
  }

  async function clearBtD46ChronologicalLayer() {
    if (!state.symbol) return null;
    try {
      const snap = await sendJson("/api/research/backtester/bt-d46-chronological/load", "POST", {
        symbol: state.symbol,
        visible: false,
      }, { sourceAction: "bt-d46-clear" });
      applyWorkspace(snap);
      await refreshOverlaysVisible();
      return snap;
    } catch (e) {
      return null;
    }
  }

  async function clearBtD23SetupScannerLayer() {
    if (!state.symbol) return null;
    try {
      const snap = await sendJson("/api/research/backtester/bt-d23-setup-scanner/load", "POST", {
        symbol: state.symbol,
        visible: false,
      }, { sourceAction: "bt-d23-clear" });
      applyWorkspace(snap);
      await refreshOverlaysVisible();
      return snap;
    } catch (e) {
      return null;
    }
  }

  async function syncResearchBacktesterLayersOnStrategyChange(sid) {
    if (!state.symbol) return;
    if (isBtFrozenMonthResearchStrategy(sid)) {
      await clearAllBtFrozenMonthResearchLayers();
      await clearBtD26DynamicSelectorLayer();
      await clearBtD23SetupScannerLayer();
      await clearBtD46ChronologicalLayer();
      return;
    }
    if (isBtD46ChronologicalBacktesterStrategy(sid)) {
      await clearBtD26DynamicSelectorLayer();
      await clearBtD23SetupScannerLayer();
      await clearBtD85JulyLayer();
      return;
    }
    if (isBtD26DynamicSelectorStrategy(sid)) {
      await clearBtD46ChronologicalLayer();
      await clearBtD23SetupScannerLayer();
      await clearBtD85JulyLayer();
      return;
    }
    if (isBtD23SetupScannerStrategy(sid)) {
      await clearBtD26DynamicSelectorLayer();
      await clearBtD46ChronologicalLayer();
      await clearBtD85JulyLayer();
      return;
    }
    await clearBtD26DynamicSelectorLayer();
    await clearBtD46ChronologicalLayer();
    await clearBtD23SetupScannerLayer();
    await clearBtD85JulyLayer();
  }

  async function applyBtD46ChronologicalBacktester(visible) {
    if (!state.symbol) return null;
    await clearBtD26DynamicSelectorLayer();
    await clearBtD23SetupScannerLayer();
    await clearBtD85JulyLayer();
    const snap = await sendJson("/api/research/backtester/bt-d46-chronological/load", "POST", {
      symbol: state.symbol,
      visible: visible !== false,
    }, { sourceAction: "backtester" });
    applyWorkspace(snap);
    syncBtD7Ui(snap);
    await refreshOverlaysVisible();
    repaintExactOriginDensityAllVisiblePanes();
    visibleIds().forEach(function (pid) {
      const pane = state.panes[pid];
      if (pane) scheduleBtD46Chronological(pane);
    });
    setStatus(
      (snap.backtester && snap.backtester.message) ||
      "BT-D46 Chronological Backtester geladen"
    );
    const span = (snap.backtester && snap.backtester.time_span) ||
      (snap.backtester && snap.backtester.summary && snap.backtester.summary.time_span) || {};
    if (span.start && span.end) {
      try {
        await zoomChartToIsoRange(span.start, span.end, span.start);
      } catch (zoomErr) {
        try {
          console.warn("[research] bt-d46 zoom after load", zoomErr);
        } catch (ignore) { /* ignore */ }
      }
    }
    repaintExactOriginDensityAllVisiblePanes();
    return snap;
  }

  async function applyBtFrozenMonthResearchBacktester(sid, visible) {
    if (!state.symbol || !isBtFrozenMonthResearchStrategy(sid)) return null;
    const cfg = BT_FROZEN_MONTH_RESEARCH[sid];
    await clearBtD26DynamicSelectorLayer();
    await clearBtD23SetupScannerLayer();
    await clearBtD46ChronologicalLayer();
    const snap = await sendJson(cfg.loadUrl, "POST", {
      symbol: state.symbol,
      visible: visible !== false,
    }, { sourceAction: "backtester" });
    applyWorkspace(snap);
    syncBtD7Ui(snap);
    await refreshOverlaysVisible();
    repaintExactOriginDensityAllVisiblePanes();
    const span = (snap.backtester && snap.backtester.time_span) ||
      (snap.backtester && snap.backtester.summary && snap.backtester.summary.time_span) || {};
    if (span.start && span.end) {
      try {
        await zoomChartToIsoRange(span.start, span.end, span.start);
      } catch (zoomErr) {
        try {
          console.warn("[research] frozen-month zoom after load", zoomErr);
        } catch (ignore) { /* ignore */ }
      }
    }
    setStatus(
      (snap.backtester && snap.backtester.message) ||
      (cfg.label + " overlay geladen")
    );
    repaintExactOriginDensityAllVisiblePanes();
    return snap;
  }

  async function applyBtD85JulyResearchBacktester(visible) {
    return applyBtFrozenMonthResearchBacktester("bt_d85_july_ema_v3_no_pause_research", visible);
  }

  async function applyBtD23SetupScannerBacktester(visible) {
    if (!state.symbol) return null;
    const runSel = $("researchBtD23Run");
    const runId = (runSel && runSel.value) ? runSel.value : BT_D23_DEFAULT_RUN;
    const snap = await sendJson("/api/research/backtester/bt-d23-setup-scanner/load", "POST", {
      symbol: state.symbol,
      run_id: runId,
      visible: visible !== false,
    }, { sourceAction: "backtester" });
    applyWorkspace(snap);
    syncBtD7Ui(snap);
    await refreshOverlaysVisible();
    const span = (snap.backtester && snap.backtester.summary && snap.backtester.summary.time_span) || {};
    if (span.start && span.end) {
      await zoomChartToIsoRange(span.start, span.end, span.start);
    }
    visibleIds().forEach(function (pid) {
      const pane = state.panes[pid];
      if (pane) {
        scheduleBtD23SetupScanner(pane);
        scheduleBtD26DynamicSelector(pane);
      }
    });
    setStatus((snap.backtester && snap.backtester.message) || "BT-D23 Setup Scanner geladen");
    return snap;
  }

  function renderBtD7Summary(snap) {
    const el = $("researchBtD7Summary");
    if (!el) return;
    const bt = (snap && snap.bt_d7_short_research) || {};
    const sum = bt.summary || (snap && snap.backtester && snap.backtester.summary) || {};
    if (isBtD23SetupScannerStrategy(btStrategy())) {
      renderBtD23Summary(snap);
      return;
    }
    if (isBtD26DynamicSelectorStrategy(btStrategy())) {
      renderBtD26Summary(snap);
      return;
    }
    if (isBtD46ChronologicalBacktesterStrategy(btStrategy())) {
      renderBtD46Summary(snap);
      return;
    }
    if (isBtFrozenMonthResearchStrategy(btStrategy())) {
      renderBtD85Summary(snap);
      return;
    }
    if (!isBtD7PoolLandscapeStrategy(btStrategy()) || !bt.visible) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    const parts = [
      "Pool Landscape SHORT · latest_result.json · NOT_FINAL_APPROVED",
      sum.run_id ? ("run " + sum.run_id) : "",
      (sum.signal_count != null ? (sum.signal_count + " Signale") : ""),
      (sum.filled_trade_count != null ? (sum.filled_trade_count + " Trades") : ""),
      sum.net_pnl_usdt != null ? ("Netto " + Number(sum.net_pnl_usdt).toFixed(2) + " USDT") : "",
      sum.zero_trades_note || "",
    ].filter(Boolean);
    el.textContent = parts.join(" · ");
    el.hidden = !parts.length;
  }

  function syncBtD7Ui(snap) {
    const wrapD23 = $("researchBtD23Wrap");
    const wrapD26 = $("researchBtD26Wrap");
    const onD23 = isBtD23SetupScannerStrategy(btStrategy());
    const onD26 = isBtD26DynamicSelectorStrategy(btStrategy());
    if (wrapD23) wrapD23.hidden = !onD23;
    if (wrapD26) wrapD26.hidden = !onD26;
    if (onD23) loadBtD23Runs();
    if (onD26) {
      loadBtD26Runs();
      syncBtD26DisplayModeUi();
    }
    renderBtD7Summary(snap || state.workspace);
    renderBtD23Summary(snap || state.workspace);
    renderBtD26Summary(snap || state.workspace);
    renderBtD46Summary(snap || state.workspace);
    renderBtD85Summary(snap || state.workspace);
  }

  async function applyBtD12PoolLandscapeBacktester(visible) {
    if (!state.symbol) return null;
    const snap = await sendJson("/api/research/backtester/bt-d12/load-latest", "POST", {
      symbol: state.symbol,
      visible: visible !== false,
    }, { sourceAction: "backtester" });
    applyWorkspace(snap);
    syncBtD7Ui(snap);
    await refreshOverlaysVisible();
    const bt = snap.backtester || {};
    const span = bt.time_span || (bt.summary && bt.summary.time_span) || {};
    if (span.start && span.end) {
      await zoomChartToIsoRange(span.start, span.end, span.start);
    }
    setStatus(bt.message || "BT-D12 latest_result geladen");
    return snap;
  }

  function ezmLayerMode() {
    const el = $("researchEzmLayerMode");
    return el ? el.value : "both";
  }

  function ezmComputationMode() {
    const el = $("researchEzmComputationMode");
    return el ? el.value : "ema_plus_microstructure";
  }

  function ezmComputationModeLabel(mode) {
    if (mode === "ema_only") return "Nur EMA";
    return "EMA plus Orderbuch";
  }

  function ezmLayerModeLabel(mode) {
    if (mode === "ema_only") return "Nur EMA";
    if (mode === "micro_only") return "Nur Mikrostruktur";
    return "EMA und Mikrostruktur";
  }

  function poolSignalsMode() {
    const el = $("researchPoolSignalsMode");
    return el ? el.value : "confirmed";
  }

  function poolSignalsModeLabel(mode) {
    if (mode === "off") return "Aus";
    if (mode === "debug") return "Debug";
    if (mode === "active") return "Aktive Pläne";
    if (mode === "all_states") return "Alle Zustände";
    return "Bestätigte Signale";
  }

  function syncPoolSignalsUi(snap) {
    const isAps = btStrategy() === "a_plus_liquidity_pool_signal_scanner_v1";
    const wrap = $("researchPoolSignalsWrap");
    const sel = $("researchPoolSignalsMode");
    if (wrap) wrap.hidden = !isAps;
    if (!isAps) return;
    const ps = (snap && snap.pool_signals) || (state.workspace && state.workspace.pool_signals) || {};
    if (sel && ps.display_mode) sel.value = ps.display_mode;
  }

  function syncEzmLayerUi(snap) {
    const isEzm = btStrategy() === "ema_zone_microstructure_confirmation_v1";
    const wrap = $("researchEzmLayerWrap");
    const compWrap = $("researchEzmComputationWrap");
    const legend = $("researchEzmLegend");
    const sel = $("researchEzmLayerMode");
    if (wrap) wrap.hidden = !isEzm;
    if (compWrap) compWrap.hidden = !isEzm;
    if (legend) legend.hidden = !isEzm;
    if (!isEzm) return;
    const ez = (snap && snap.ezm) || (state.workspace && state.workspace.ezm) || {};
    if (sel && ez.layer_mode) sel.value = ez.layer_mode;
  }

  function syncCurrentBacktestCatalog(snap) {
    const cbt = $("researchCurrentBacktestSelect");
    if (!cbt || !snap) return;
    const catalog = snap.current_backtests_catalog || [];
    const cur = snap.current_backtest_id || "";
    cbt.innerHTML = "<option value=\"\">— Backtest wählen —</option>";
    catalog.forEach(function (entry) {
      const opt = document.createElement("option");
      opt.value = entry.id || "";
      opt.textContent = (entry.label || entry.id || "") + (entry.research_disclaimer ? " (FORSCHUNG)" : "");
      cbt.appendChild(opt);
    });
    cbt.value = cur;
  }

  function syncEma59ResearchOverlayUi(snap) {
    const pilot = $("researchEma59PilotOverlay");
    if (pilot && snap) pilot.checked = !!snap.ema59_pilot_overlay;
    const band = $("researchEma59_6mBandOverlay");
    if (band && snap) band.checked = !!snap.ema59_6m_band_overlay;
    const p17 = $("researchEma59P17Landscape");
    if (p17 && snap) p17.checked = !!snap.ema59_p17_landscape_overlay;
    const p17Jump = $("researchEma59P17Jump");
    if (p17Jump && snap) p17Jump.hidden = !snap.ema59_p17_landscape_overlay;
    const p17AbEl = $("researchP17AbDiagnosticOverlay");
    const p17AbMode = $("researchP17AbFilterMode");
    if (p17AbEl && snap && typeof snap.p17_ab_diagnostic_overlay === "boolean") {
      p17AbEl.checked = snap.p17_ab_diagnostic_overlay;
    }
    if (p17AbMode && snap && snap.p17_ab_filter_mode) {
      p17AbMode.value = snap.p17_ab_filter_mode;
    }
    const p17AgEl = $("researchP17AgRestoredOverlay");
    if (p17AgEl && snap && typeof snap.p17_ag_restored_overlay === "boolean") {
      p17AgEl.checked = snap.p17_ag_restored_overlay;
    }
    const jump = $("researchEma59_6mCrossJump");
    if (jump && snap) jump.hidden = !snap.ema59_6m_band_overlay;
    const cbt = $("researchCurrentBacktestSelect");
    if (cbt && snap) {
      syncCurrentBacktestCatalog(snap);
    }
    applyResearchToolbarMode(snap);
  }

  function applyResearchToolbarMode(snap) {
    const legacy = !!(snap && snap.research_legacy_mode);
    const legacyEl = $("researchLegacyMode");
    if (legacyEl && snap) legacyEl.checked = legacy;
    const panel = $("researchLegacyArchivePanel");
    if (panel) panel.hidden = !legacy;
    const secBt = $("researchSecCurrentBacktests");
    if (secBt) secBt.hidden = legacy;
    const ot = $("researchOverlayTest");
    if (ot && !legacy) ot.checked = false;
    const pilot = $("researchEma59PilotOverlay");
    if (pilot && !legacy) pilot.checked = false;
  }

  async function setResearchLegacyMode(enabled) {
    const snap = await sendJson("/api/research/legacy-mode", "POST", {
      enabled: !!enabled,
    }, { sourceAction: "research-legacy-mode" });
    applyWorkspace(snap);
    await reloadVisible();
    await refreshOverlaysVisible();
    if (!enabled) {
      setStatus("Legacy aus · archivierte Backtest-Zeichnungen entfernt");
    } else {
      setStatus("Legacy / Archiv aktiv — alte Backtester & P5-Pilot verfügbar");
    }
    return snap;
  }

  function syncP17AqSelect(sel, signals, placeholder) {
    if (!sel) return;
    const prev = sel.value;
    sel.textContent = "";
    const opt0 = document.createElement("option");
    opt0.value = "";
    opt0.textContent = placeholder || "— Signal —";
    sel.appendChild(opt0);
    (signals || []).forEach(function (s) {
      const o = document.createElement("option");
      o.value = String(s.signal_id || "");
      o.textContent = String(s.label || s.signal_id || "");
      const gotoUtc = String(s.goto_ts_utc || s.entry_utc || "");
      o.dataset.gotoUtc = gotoUtc;
      sel.appendChild(o);
    });
    if (prev && sel.querySelector('option[value="' + prev + '"]')) sel.value = prev;
  }
  function p17NavGroupKey() {
    const g = ($("researchP17SignalGroup") || {}).value || "executed";
    return g === "august_diagnostic" ? "august_diagnostic" : "executed";
  }
  function p17NavLegacySelect(groupKey) {
    return groupKey === "august_diagnostic"
      ? $("researchP17AqAugustDiagSignal")
      : $("researchP17AqExecutedSignal");
  }
  function syncP17CentralNavUi(pq) {
    pq = pq || {};
    const hint = $("researchP17NavHint");
    if (hint) {
      const exN = pq.executed_count != null ? pq.executed_count : (pq.executed_signals || []).length;
      const augN = pq.august_count != null ? pq.august_count : (pq.august_signals || []).length;
      hint.textContent = exN + " Executed · " + augN + " Aug · Entry-Zeit sortiert";
    }
    const groupKey = p17NavGroupKey();
    const legacySel = p17NavLegacySelect(groupKey);
    const pick = $("researchP17SignalPick");
    if (pick && legacySel) {
      const prev = pick.value;
      pick.textContent = "";
      for (let i = 0; i < legacySel.options.length; i++) {
        pick.appendChild(legacySel.options[i].cloneNode(true));
      }
      if (prev && pick.querySelector('option[value="' + prev + '"]')) pick.value = prev;
      else pick.value = "";
    }
    const mt = $("researchP17MarkersToggle");
    const exCb = $("researchP17AqExecutedOverlay");
    const augCb = $("researchP17AqAugustDiagOverlay");
    if (mt) {
      mt.checked = groupKey === "august_diagnostic"
        ? !!(augCb && augCb.checked)
        : !!(exCb && exCb.checked);
    }
  }
  function syncP17AqUi(snap) {
    const pq = (snap && snap.p17aq) || {};
    const exCb = $("researchP17AqExecutedOverlay");
    const augCb = $("researchP17AqAugustDiagOverlay");
    if (exCb && typeof pq.executed_visible === "boolean") exCb.checked = pq.executed_visible;
    if (augCb && typeof pq.august_visible === "boolean") augCb.checked = pq.august_visible;
    syncP17AqSelect($("researchP17AqExecutedSignal"), pq.executed_signals, "— Executed Signal —");
    syncP17AqSelect($("researchP17AqAugustDiagSignal"), pq.august_signals, "— August Kandidat —");
    syncP17CentralNavUi(pq);
  }
  async function jumpP17AqFromSelect(sel, group) {
    if (!sel || !sel.value) return;
    const opt = sel.options[sel.selectedIndex];
    const raw = (opt && (opt.dataset.gotoUtc || opt.getAttribute("data-goto-utc"))) || "";
    if (!raw) return;
    const cbId = group === "august"
      ? "researchP17AqAugustDiagOverlay"
      : "researchP17AqExecutedOverlay";
    const cb = $(cbId);
    if (cb && !cb.checked) {
      cb.checked = true;
      if (group === "august") await applyP17AqAugustDiagOverlay();
      else await applyP17AqExecutedOverlay();
    }
    const gt = window.ResearchGotoTime;
    const unix = gt && gt.parseGotoUtcToUnix
      ? gt.parseGotoUtcToUnix(raw)
      : null;
    const input = $("researchGoTo");
    if (input) {
      input.value = unix != null && gt && gt.fmtUtcSeconds
        ? gt.fmtUtcSeconds(unix)
        : String(raw).replace("T", " ").replace("Z", " UTC");
    }
    const replayCb = $("researchGoToReplayMode");
    const prevReplay = replayCb && replayCb.checked;
    if (replayCb) replayCb.checked = true;
    try {
      await goToDateTime();
    } finally {
      if (replayCb) replayCb.checked = !!prevReplay;
    }
    await refreshOverlaysVisible();
  }
  async function applyP17AqExecutedOverlay() {
    const cb = $("researchP17AqExecutedOverlay");
    if (!cb) return;
    applyWorkspace(await sendJson("/api/research/p17aq-executed-overlay", "POST", {
      enabled: cb.checked,
      symbol: state.symbol || "DOGEUSDT",
    }));
    await reloadVisible();
    await refreshOverlaysVisible();
  }
  async function applyP17AqAugustDiagOverlay() {
    const cb = $("researchP17AqAugustDiagOverlay");
    if (!cb) return;
    applyWorkspace(await sendJson("/api/research/p17aq-august-diagnostic-overlay", "POST", {
      enabled: cb.checked,
      symbol: state.symbol || "DOGEUSDT",
    }));
    await reloadVisible();
    await refreshOverlaysVisible();
  }

  function applyWorkspace(snap) {
    if (!snap || snap.success === false) return;
    state.workspace = snap;
    syncEma59ResearchOverlayUi(snap);
    if (typeof syncP17AqUi === "function") syncP17AqUi(snap);
    document.querySelectorAll(".trp-tool-btn[data-tool]").forEach(function (btn) {
      btn.classList.toggle("active", btn.dataset.tool === snap.tool);
    });
    if (snap.style) {
      if (snap.style.color && snap.style.color.startsWith("#")) $("trpDrawColor").value = snap.style.color;
      if (snap.style.width) $("trpDrawWidth").value = String(Math.round(snap.style.width));
    }
    $("trpPositionSettings").disabled = !snap.position_settings;
    const erBtn = $("trpExtendRight");
    if (erBtn) {
      const er = snap.extend_right || {};
      erBtn.disabled = !er.available;
      erBtn.classList.toggle("active", !!er.enabled);
      erBtn.setAttribute("aria-pressed", er.enabled ? "true" : "false");
    }
    $("researchIndStoch").checked = !!(snap.stochastic && snap.stochastic.enabled);
    if ($("researchIndOi")) {
      $("researchIndOi").checked = !!(snap.open_interest && snap.open_interest.enabled);
    }
    $("researchIndLld").checked = !!(snap.liquidity && snap.liquidity.enabled);
    if (snap.volume_profile) applyVolumeProfileSettings(snap.volume_profile, true);
    if (snap.orderbook_profile) applyOrderbookProfileSettings(snap.orderbook_profile, true);
    const ema = snap.ema || { lines: [] };
    const enabled = (ema.lines || []).filter(function (l) { return l.enabled; }).map(function (l) { return "EMA" + l.period; });
    $("trpEmaSummary").textContent = enabled.length ? enabled.join(", ") : "off";
    syncEzmLayerUi(snap);
    syncPoolSignalsUi(snap);
    const mode = toolMode();
    PANE_IDS.forEach(function (pid) {
      const pane = state.panes[pid];
      if (!pane) return;
      pane.pendingMode = mode;
      const chart = api(pane);
      if (chart) {
        chart.setInteractionMode(mode);
        if (snap.preview_anchor) chart.setPreviewAnchor(snap.preview_anchor);
        else chart.clearPreview();
      }
    });
    updateLldModalGuardsFromWorkspace(snap);
    refreshStatusLine();
    if (snap.hlm && window.HlmHedgeManager && window.HlmHedgeManager.refresh) {
      window.HlmHedgeManager.renderFromSnap && window.HlmHedgeManager.renderFromSnap(snap.hlm);
    }
  }

  async function pushInteractionMode() {
    const mode = toolMode();
    syncInteractionModeVisibleReady();
    PANE_IDS.forEach(function (pid) {
      if (visibleIds().indexOf(pid) >= 0) return;
      const pane = state.panes[pid];
      if (!pane) return;
      pane.pendingMode = mode;
      const chart = api(pane);
      if (chart) {
        chart.setInteractionMode(mode);
        return;
      }
      void whenReady(pane, 4000).then(function (c) {
        if (c && pane.pendingMode) c.setInteractionMode(pane.pendingMode);
      });
    });
  }

  function setTool(tool) {
    if (multiBlocksPositionTool(tool)) {
      setStatus("Long/Short-Position in Multi 2×2 deaktiviert — für Positions-Boxen Single-Chart nutzen.", "empty");
      return;
    }
    const prevTool = toolMode();
    state._toolActivateGen = (state._toolActivateGen || 0) + 1;
    const gen = state._toolActivateGen;
    activateDrawingToolLocal(tool);
    const syncPromise = sendJson("/api/research/drawings/tool", "POST", { tool: tool }, {
      sourceAction: "set-tool",
    })
      .then(function (snap) {
        if (gen !== state._toolActivateGen) return snap;
        if (!snap || snap.success === false) {
          rememberToolSyncResult(gen, tool, snap);
          activateDrawingToolLocal(prevTool === tool ? "select" : prevTool);
          setStatus("Werkzeug: Server-Sync fehlgeschlagen", "error");
          return snap;
        }
        rememberToolSyncResult(gen, tool, snap);
        applyWorkspace(snap);
        syncInteractionModeVisibleReady();
        return snap;
      })
      .catch(function () {
        if (gen !== state._toolActivateGen) return;
        rememberToolSyncResult(gen, tool, null);
        activateDrawingToolLocal(prevTool);
        setStatus("Werkzeug: Server-Sync fehlgeschlagen", "error");
      })
      .finally(function () {
        if (state._pendingToolSync === syncPromise) state._pendingToolSync = null;
      });
    state._pendingToolSync = syncPromise;
  }

  async function handleChartKey(key) {
    if (key === "escape") applyWorkspace(await sendJson("/api/research/drawings/cancel", "POST", {}));
    else if (key === "delete") {
      const body = await sendJson("/api/research/drawings/delete", "POST", {});
      const dd = body && body.drawing_delete;
      if (dd && dd.success === false) {
        setStatus("Löschen: " + (dd.reason === "no_selection" ? "keine Auswahl" : dd.reason || "fehlgeschlagen"), "empty");
      }
      applyWorkspace(body);
      await refreshOverlaysVisible();
      if (window.HlmHedgeManager && window.HlmHedgeManager.refresh) {
        await window.HlmHedgeManager.refresh();
      }
    }
  }

  function hlmTradingDragRoleFromData(data) {
    if (window.HlmHedgeManager && window.HlmHedgeManager.resolveTradingDragRoleFromEvent) {
      return window.HlmHedgeManager.resolveTradingDragRoleFromEvent(data || {});
    }
    return null;
  }

  function hlmFinishExitDragSyncUi(wsBody, errMsg, commandRef) {
    if (!window.HlmHedgeManager || !window.HlmHedgeManager.finishHlmExitDragSyncUi) return;
    window.HlmHedgeManager.finishHlmExitDragSyncUi({
      preview: wsBody && wsBody.preview,
      validation: wsBody && wsBody.validation,
      error: errMsg || null,
      commandRef: commandRef,
    });
  }

  function maybeBeginHlmLiveDragPending(data, commandRef) {
    const role = hlmTradingDragRoleFromData(data);
    if (!role || !window.HlmHedgeManager || !window.HlmHedgeManager.setLiveDragPending) return null;
    const meta = data.metadata || {};
    window.HlmHedgeManager.setLiveDragPending(data.symbol, role, data.price, {
      overlayId: data.overlay_id,
      orderId: meta.order_id || meta.exchange_order_id,
      exitKind: meta.hlm_exit_kind,
      commandRef: commandRef,
    });
    return role;
  }

  function hlmRejectLiveDrag(sym, errBody, errMsg, revertPrice, commandRef) {
    const msg =
      window.HlmHedgeManager && window.HlmHedgeManager.hlmDragRejectMessage
        ? window.HlmHedgeManager.hlmDragRejectMessage(errBody, errMsg)
        : errMsg || "Linienänderung abgelehnt.";
    if (window.HlmHedgeManager && window.HlmHedgeManager.rejectLiveDragPriceDisplay) {
      window.HlmHedgeManager.rejectLiveDragPriceDisplay(msg, revertPrice, sym, commandRef);
    }
    return msg;
  }

  function hlmChartDragTraceKey(data) {
    const m = (data && data.metadata) || {};
    return (
      String((data && data.symbol) || "").toUpperCase() +
      "|" +
      String((data && data.overlay_id) || m.drawing_id || m.sim_drawing_id || "")
    );
  }

  function hlmChartDragTraceMeta(data, extra) {
    const m = (data && data.metadata) || {};
    return Object.assign(
      {
        overlay_id: data.overlay_id,
        drawing_id: m.drawing_id || m.sim_drawing_id,
        hedge_action: m.hedge_action || m.hlm_exit_kind,
        symbol: data.symbol,
        new_price: data.price,
        event_type: data.type,
      },
      extra || {}
    );
  }

  function hlmChartDragRelevant(data) {
    if (hlmTradingDragRoleFromData(data)) return true;
    if (String(data.overlay_id || "").indexOf("hlm-exit:") === 0) return true;
    if (
      window.__RESEARCH_HLM_LIVE_PREVIEW_ENABLED === true &&
      window.__HLM_LIVE_PREVIEW_ACTIVE === true &&
      String(data.overlay_id || "").indexOf("hlm-exit:") !== 0
    ) {
      return true;
    }
    return false;
  }

  function hlmChartDragTraceRelease(key, detail) {
    if (!key || !window.HlmExecutionTrace || !window.HlmExecutionTrace.isActive()) return;
    window.HlmExecutionTrace.dragRelease(key, detail || {});
  }

  function hlmChartDragExitOldPrice(data) {
    const m = (data && data.metadata) || {};
    return (
      m.confirmed_price ||
      m.limit_price ||
      m.trigger_price_exchange ||
      m.trigger_price ||
      null
    );
  }

  function hlmChartDragTraceExitOutcome(key, data, oldPrice, apiPayload, apiResponse, extra) {
    const body = apiResponse || {};
    const rea =
      body.real_entry_amend ||
      body.real_hedge_stop_amend ||
      body.real_partial_tp_amend ||
      body.real_exit_drag;
    const rollback =
      !!(body.chart_rollback || (rea && rea.ok === false && (rea.revert_price || body.chart_rollback)));
    hlmChartDragTraceRelease(
      key,
      hlmChartDragTraceMeta(data, {
        handler: "hlm_exit_drag",
        old_price: oldPrice,
        api_payload: apiPayload,
        api_response: body,
        confirmed_price:
          (rea && (rea.confirmed_price || rea.price_normalized)) ||
          (body.prepared_entry_drag && body.prepared_entry_drag.price_normalized) ||
          (rollback ? oldPrice : data.price),
        rollback: rollback,
        rollback_cause: rollback
          ? (rea && (rea.reason || rea.error)) || body.reason || body.error || "chart_rollback"
          : null,
        hedge_amend: rea || body.prepared_entry_drag || null,
        actual_exchange_writes:
          rea && rea.actual_exchange_writes != null ? rea.actual_exchange_writes : undefined,
      })
    );
  }

  async function handleDrawingEvent(paneId, blob) {
    let data = {};
    try { data = typeof blob === "string" ? JSON.parse(blob) : blob || {}; } catch (e) { return; }
    if (
      data.type === "drag" &&
      String(data.overlay_id || "").indexOf("hlm-exit:") === 0 &&
      (data.metadata || {}).hlm_exit_kind
    ) {
      window.__HLM_LAST_EXIT_DRAG_RECEIVED = {
        pane_id: paneId,
        overlay_id: data.overlay_id,
        hlm_exit_kind: (data.metadata || {}).hlm_exit_kind,
        price: data.price,
        client_ms: Date.now(),
        interaction_corr: "hlm-drag:" + String(data.overlay_id || "") + ":" + Date.now(),
      };
    }
    if (data.type === "cancel_preview") {
      return;
    }
    const pane = state.panes[paneId];
    if (!pane) return;
    if (data.type !== "drag_move") {
      syncFocusSymbolFromPane(pane);
    }
    if (data.type === "drag_move") {
      if (!hlmChartInteractionAllowedForOperatorMode(data)) {
        return;
      }
      const role = hlmTradingDragRoleFromData(data);
      if (role && window.HlmHedgeManager && window.HlmHedgeManager.updateLiveDragPriceDisplay) {
        window.HlmHedgeManager.updateLiveDragPriceDisplay(data.symbol, role, data.price);
      }
      if (hlmChartDragRelevant(data) && window.HlmExecutionTrace) {
        window.HlmExecutionTrace.dragMove(hlmChartDragTraceKey(data), data.price);
      }
      return;
    }
    if (data.type === "drag_start") {
      if (!hlmChartInteractionAllowedForOperatorMode(data)) {
        return;
      }
      const prevEvtType = data.type;
      data.type = "drag";
      const hedgeStartCoerce = coerceCanonicalRealExitDrag(data);
      data.type = prevEvtType;
      const role = hlmTradingDragRoleFromData(data);
      if (role && window.HlmHedgeManager && window.HlmHedgeManager.beginLiveDragPriceDisplay) {
        window.HlmHedgeManager.beginLiveDragPriceDisplay({
          sym: data.symbol,
          role: role,
          price: data.price,
          overlayId: data.overlay_id,
        });
      }
      if (hlmChartDragRelevant(data) && window.HlmExecutionTrace) {
        window.HlmExecutionTrace.dragStart(
          hlmChartDragTraceKey(data),
          hlmChartDragTraceMeta(data, {
            old_price: hlmChartDragExitOldPrice(data) || data.price,
            drag_role: role,
            routing: hedgeStartCoerce.routing || null,
            coerced_start: Boolean(hedgeStartCoerce.coerced),
          })
        );
      }
      return;
    }
    if (isMultiManualMode() && MULTI_BLOCK_POSITION_TOOLS.indexOf(state.workspace && state.workspace.tool) >= 0) {
      setStatus("Long/Short-Position in Multi 2×2 deaktiviert.", "empty");
      return;
    }
    data.pane_id = paneId;
    data.timeframe = pane.tf;
    data.symbol = paneSymbol(pane);
    if (
      data.type === "drag" &&
      window.HlmExecutionTrace &&
      window.HlmExecutionTrace.isActive &&
      window.HlmExecutionTrace.isActive() &&
      window.HlmExecutionTrace.emit
    ) {
      const dragRoleEarly = hlmTradingDragRoleFromData(data);
      const hlmActionDrag =
        dragRoleEarly === "hedge_open_50" ||
        dragRoleEarly === "hedge_close_25" ||
        dragRoleEarly === "re_hedge_50";
      if (hlmActionDrag) {
        const dm = data.metadata || {};
        const exitDrag = window.__HLM_LAST_EXIT_DRAG_RECEIVED;
        const exitCorr =
          exitDrag &&
          exitDrag.overlay_id === data.overlay_id &&
          exitDrag.interaction_corr
            ? exitDrag.interaction_corr
            : null;
        window.HlmExecutionTrace.emit("chart", "hlm_host_drag_message_received", {
          message_type: data.type,
          drawing_id: dm.drawing_id || dm.sim_drawing_id || null,
          overlay_id: data.overlay_id || null,
          action_line_role: dragRoleEarly,
          received_price: data.price,
          global_revision: window.__HLM_LIVE_PREVIEW_REVISION,
          interaction_corr: exitCorr,
          interaction_corr_limitation: exitCorr
            ? null
            : "no_shared_preview_action_corr_id",
          drag_trace_key: hlmChartDragTraceKey(data),
          trace_id: window.HlmExecutionTrace.ensureTraceId
            ? window.HlmExecutionTrace.ensureTraceId()
            : null,
          host_drag_received_mono_ms:
            typeof performance !== "undefined" && performance.now ? performance.now() : null,
        });
      }
    }
    if (
      (data.type === "drag" || data.type === "hit" || data.type === "point") &&
      !hlmChartInteractionAllowedForOperatorMode(data)
    ) {
      if (
        data.type === "drag" &&
        window.HlmHedgeManager &&
        window.HlmHedgeManager.rejectLiveDragPriceDisplay
      ) {
        window.HlmHedgeManager.rejectLiveDragPriceDisplay(
          "Linie gehört zum anderen Betriebsmodus (REAL/SIM).",
          null,
          data.symbol
        );
      }
      return;
    }
    const hedgeCoerce = coerceCanonicalRealExitDrag(data);
    if (!hedgeCoerce.ok) {
      setStatus(
        "REAL Hedge Drag gesperrt: " + (hedgeCoerce.error || "binding_mismatch"),
        "error"
      );
      await refreshOverlaysVisible(data.symbol);
      return;
    }
    const plainHlinePoint = isPlainHlinePoint(data);
    let hlineOptimistic = null;
    let hlinePersistDone = null;
    let hlinePersistFail = null;
    const hlineSyncGen = plainHlinePoint ? state._toolActivateGen : null;
    if (plainHlinePoint) {
      hlineOptimistic = applyOptimisticHlinePlacement(data.symbol, data.price);
      var persistEntry = beginHlinePersistForClient(hlineOptimistic.drawingId);
      hlinePersistDone = persistEntry.resolve;
      hlinePersistFail = persistEntry.reject;
    }
    const hlmExitDragEarly =
      data.type === "drag" && String(data.overlay_id || "").indexOf("hlm-exit:") === 0;
    if ((data.type === "point" || data.type === "hit" || data.type === "drag") && !hlmExitDragEarly) {
      await awaitPendingToolSync();
    }
    if (plainHlinePoint && hlineOptimistic && !toolSyncOkForGen(hlineSyncGen, "hline")) {
      rollbackOptimisticHline(hlineOptimistic);
      setStatus("Horizontale Linie: Werkzeug-Sync fehlgeschlagen", "error");
      return;
    }
    if (data.type === "edit") {
      applyWorkspace(await sendJson("/api/research/drawings/event", "POST", data));
      openPositionModal();
      return;
    }
    let hlmExitDragCommandRef = null;
    const isHlmExitDrag =
      data.type === "drag" && String(data.overlay_id || "").indexOf("hlm-exit:") === 0;
    if (isHlmExitDrag && data.type === "drag") {
      const meta = data.metadata || {};
      const exitKind =
        meta.hlm_exit_kind ||
        (String(data.overlay_id || "").indexOf("long_limit_prepared") >= 0
          ? "long_limit_prepared"
          : String(data.overlay_id || "").indexOf("long_limit_real") >= 0
            ? "long_limit_real"
            : String(data.overlay_id || "").indexOf("hedge_open_real") >= 0
              ? "hedge_open_real"
              : String(data.overlay_id || "").indexOf("hedge_close_25_real") >= 0
                ? "hedge_close_25_real"
                : String(data.overlay_id || "").indexOf("hedge_close_rest_real") >= 0
                  ? "hedge_close_rest_real"
                  : String(data.overlay_id || "").indexOf(":re_hedge_real") >= 0
                    ? "re_hedge_real"
                    : String(data.overlay_id || "").indexOf(":long_tp") >= 0
                      ? "long_tp"
                      : String(data.overlay_id || "").indexOf(":short_sl") >= 0
                        ? "short_sl"
                        : String(data.overlay_id || "").indexOf(":short_tp") >= 0
                          ? "short_tp"
                          : String(data.overlay_id || "").indexOf(":long_sl") >= 0
                            ? "long_sl"
                            : "");
      const pendingReal =
        window.__HLM_PENDING_ENTRY_SESSION === true ||
        window.__HLM_REAL_SESSION_ACTIVE === true ||
        window.__HLM_ENTRY_COORDINATION_ACTIVE === true;
      if (exitKind === "long_limit_prepared" && pendingReal) {
        const auditRow = {
          symbol: data.symbol,
          overlay_id: data.overlay_id,
          overlay_role: exitKind,
          phase: "release_blocked_local",
          local_blocker: "prepared_overlay_exclusive_real_pending",
          entry_generation: window.__HLM_ENTRY_LINK_GENERATION,
          requested_price: data.price,
          handler: "prepared_entry_limit_drag",
          will_dispatch: false,
          drag_release_ms:
            typeof performance !== "undefined" && performance.now ? performance.now() : null,
        };
        void sendHlmEntryDragFrontendAudit(auditRow);
        hlmChartDragTraceRelease(hlmChartDragTraceKey(data), {
          handler: "prepared_entry_drag_blocked",
          old_price: hlmChartDragExitOldPrice(data),
          new_price: data.price,
          rollback: true,
          rollback_cause: "prepared_overlay_exclusive_real_pending",
          local_blocker: auditRow.local_blocker,
        });
        setStatus(
          "Prepared-Limit gesperrt — REAL Pending Entry Linie verwenden.",
          "error"
        );
        await refreshOverlaysVisible();
        return;
      }
      data.client_dispatch_mono_ms =
        typeof performance !== "undefined" && performance.now ? performance.now() : null;
      if (exitKind === "long_limit_real") {
        setStatus("REAL Entry Amend …", "info");
      }
      if (exitKind === "hedge_open_real") {
        setStatus("REAL Hedge Stop Amend …", "info");
      }
      if (exitKind === "hedge_close_25_real") {

        try {
          if (window.HlmExecutionTrace &&
              typeof window.HlmExecutionTrace.note === "function") {
            window.HlmExecutionTrace.note(
              "hlm_real_partial_tp_drag_dispatch",
              {
                symbol: data.symbol,
                overlay_id: data.overlay_id,
                overlay_kind: exitKind,
                requested_price: data.price,
                client_dispatch_mono_ms: data.client_dispatch_mono_ms,
                order_id: meta.order_id || meta.exchange_order_id || null,
                live_line_ref: meta.live_line_ref || null
              }
            );
          }
        } catch (_) {}
        setStatus("REAL Partial TP Amend …", "info");
      }
      if (exitKind === "hedge_close_rest_real") {
        setStatus("REAL Close Rest Amend …", "info");
      }
      if (exitKind === "long_tp") {
        setStatus("REAL LONG TP …", "info");
      }
      if (exitKind === "short_sl") {
        setStatus("REAL SHORT SL …", "info");
      }
      if (exitKind === "short_tp") {
        setStatus("REAL SHORT TP …", "info");
      }
      if (exitKind === "long_sl") {
        setStatus("REAL LONG SL …", "info");
      }
      hlmExitDragCommandRef = {
        symbol: data.symbol,
        overlay_id: data.overlay_id,
        trigger_price: data.price,
        kind: "hlm_exit_drag",
      };
      maybeBeginHlmLiveDragPending(data, hlmExitDragCommandRef);
    }
    const livePreviewDrag =
      data.type === "drag" &&
      window.__RESEARCH_HLM_LIVE_PREVIEW_ENABLED === true &&
      window.__HLM_LIVE_PREVIEW_ACTIVE === true &&
      String(data.overlay_id || "").indexOf("hlm-exit:") !== 0;
  if (
      livePreviewDrag &&
      hasRealPartialTpOrderBound() &&
      String((data.metadata || {}).hedge_action || "") === "hedge_close_25"
    ) {
      setStatus(
        "REAL Partial TP aktiv — orangefarbene REAL PARTIAL TP Linie verwenden.",
        "error"
      );
      await refreshOverlaysVisible(data.symbol || (pane && paneSymbol(pane)));
      return;
    }
    const symEarly = data.symbol || (pane && paneSymbol(pane));
    const hedgeActionPreview = livePreviewDrag ? resolveHedgeActionForPreviewDrag(data) : "";
    const dragMetaEarly = data.metadata || {};
    const initialTpExchangeAmendDrag =
      livePreviewDrag &&
      (hedgeActionPreview === "initial_long_tp" ||
        hedgeActionPreview === "initial_short_tp") &&
      window.__HLM_REAL_SESSION_ACTIVE === true &&
      window.__HLM_DYNAMIC_EXITS_ARMED !== true &&
      realSessionIdentityMatchesDrag(symEarly) &&
      previewStrategyPreSubmitEditable(hedgeActionPreview, symEarly, dragMetaEarly);
    /* HLM_TP_DIAG_BEGIN HOST_DECISION */
    hlmTpDiagHostDecision(
      data, symEarly, livePreviewDrag, initialTpExchangeAmendDrag
    );
    /* HLM_TP_DIAG_END HOST_DECISION */
    const rehedgePreSubmitDrag =
      livePreviewDrag &&
      previewStrategyPreSubmitEditable("re_hedge_50", symEarly, dragMetaEarly);
    const partialTpPreSubmitDrag =
      livePreviewDrag &&
      previewStrategyPreSubmitEditable("hedge_close_25", symEarly, dragMetaEarly);
    const preview = window.__HLM_LIVE_LAST_PREVIEW;
    const did = String(dragMetaEarly.drawing_id || dragMetaEarly.sim_drawing_id || "");
    const oid = String(data.overlay_id || "");
    const matchesPreviewDrawing = function (id) {
      const ref = String(id || "");
      return !!ref && (did ? did === ref : oid === ref || oid === ref + ":line");
    };
    const liveRef = String(dragMetaEarly.live_line_ref || "");
    const assignedPreviewDrawing =
      livePreviewDrag && preview &&
      String(preview.symbol || "").toUpperCase() === String(symEarly || "").toUpperCase() &&
      ((preview.action_lines || []).some(function (line) {
        return line && (matchesPreviewDrawing(line.sim_drawing_id) ||
          (liveRef && liveRef === String(line.live_line_ref || "")));
      }) ||
        matchesPreviewDrawing((window.__HLM_INITIAL_LONG_TP_CHART || {}).authoritative_sim_drawing_id));
    const owner = String(dragMetaEarly.owner || "");
    const hlmOwnedDrawing =
      owner === "HLM_SIM" || owner === "HLM_LIVE_PREVIEW" ||
      owner === "HLM_LIVE_REAL" || owner === "HLM_REAL" ||
      dragMetaEarly.ownership === "HLM_LIVE_PREVIEW" ||
      String(dragMetaEarly.source || "").toUpperCase() === "HLM" ||
      Boolean(dragMetaEarly.hlm_exit_kind);
    const genericPreviewDrag =
      livePreviewDrag && !hasRealHedgeOrderBound() &&
      (Boolean(hedgeActionPreview) || Boolean(assignedPreviewDrawing) || hlmOwnedDrawing);
  if (
      initialTpExchangeAmendDrag ||
      rehedgePreSubmitDrag ||
      partialTpPreSubmitDrag ||
      genericPreviewDrag
    ) {
      const sym = symEarly;
      const dragMeta = dragMetaEarly;
      const hedgeAction = hedgeActionPreview || String(dragMeta.hedge_action || "");
      if (
        typeof window.HlmExecutionTrace !== "undefined" &&
        window.HlmExecutionTrace &&
        typeof window.HlmExecutionTrace.note === "function"
      ) {
        window.HlmExecutionTrace.note("hlm_live_preview_drag_route", {
          hedge_action: hedgeAction,
          initial_tp_route: initialTpExchangeAmendDrag,
          rehedge_pre_submit: rehedgePreSubmitDrag,
          partial_tp_pre_submit: partialTpPreSubmitDrag,
          generic_preview: genericPreviewDrag,
          resolved_drawing_id: dragMeta.drawing_id || dragMeta.sim_drawing_id || null,
          block_reason:
            livePreviewDrag && hasRealHedgeOrderBound() && !initialTpExchangeAmendDrag &&
            !rehedgePreSubmitDrag && !partialTpPreSubmitDrag
              ? "hedge_bound_no_exception"
              : null,
        });
      }
      if (paneHasRealHedgeOpenOverlay(pane) && hedgeAction === "hedge_open_50") {
        setStatus(
          "REAL Hedge aktiv — REAL HEDGE STOP Linie verwenden (Order gebunden).",
          "error"
        );
        await refreshOverlaysVisible(sym);
        return;
      }
      const preDragConfirm = hlmLivePreviewPreDragConfirmPrice(hedgeAction, dragMeta);
      const rollbackDid =
        dragMeta.drawing_id || dragMeta.sim_drawing_id || undefined;
      const livePreviewDragTraceKey = hlmChartDragTraceKey(data);
      const livePreviewApiPayload = {
        symbol: sym,
        overlay_id: data.overlay_id,
        trigger_price: data.price,
        revision:
          window.__HLM_PREVIEW_CLIENT_LIFECYCLE &&
          window.__HLM_PREVIEW_CLIENT_LIFECYCLE.getRevisionWatermark
            ? window.__HLM_PREVIEW_CLIENT_LIFECYCLE.getRevisionWatermark(symEarly)
            : window.__HLM_LIVE_PREVIEW_REVISION,
        live_line_ref: dragMeta.live_line_ref || undefined,
        sim_drawing_id: dragMeta.drawing_id || dragMeta.sim_drawing_id || undefined,
        hedge_action: hedgeAction,
      };
      maybeBeginHlmLiveDragPending(data, livePreviewApiPayload);
      let dragBody = null;
      let dragMutation = null;
      hlmEmitPreviewDragPayloadConstruction(sym, livePreviewApiPayload);
      let callerDragAwaitMono0 =
        window.HlmExecutionTrace &&
        window.HlmExecutionTrace.isActive &&
        window.HlmExecutionTrace.isActive() &&
        typeof performance !== "undefined" &&
        performance.now
          ? performance.now()
          : null;
      try {
        dragMutation = await dispatchHlmLivePreviewDrag(sym, livePreviewApiPayload);
        if (dragMutation && dragMutation.kind === "live_preview_drag_mutation") {
          dragBody = dragMutation.dragBody;
        } else {
          dragBody = dragMutation;
        }
        const callerElapsed =
          callerDragAwaitMono0 != null && performance.now
            ? Math.round((performance.now() - callerDragAwaitMono0) * 1000) / 1000
            : null;
        hlmEmitPreviewDragHttpObserved(sym, livePreviewApiPayload, {
          body: dragBody,
          caller_await_elapsed_ms: callerElapsed,
        });
      } catch (dragErr) {
        const callerElapsedErr =
          callerDragAwaitMono0 != null && performance.now
            ? Math.round((performance.now() - callerDragAwaitMono0) * 1000) / 1000
            : null;
        hlmEmitPreviewDragHttpObserved(sym, livePreviewApiPayload, {
          err: dragErr,
          caller_await_elapsed_ms: callerElapsedErr,
        });
        const body = dragErr && dragErr.body ? dragErr.body : {};
        const rev = body.revert_price || preDragConfirm;
        const rollbackDrawingId = body.sim_drawing_id || rollbackDid;
        if (body.revert_price) {
          await rollbackHedgePreviewDragChart(sym, body.revert_price, rollbackDrawingId);
        } else if (preDragConfirm) {
          await rollbackHedgePreviewDragChart(sym, preDragConfirm, rollbackDrawingId);
        }
        const rejectMsg = hlmRejectLiveDrag(
          sym,
          body,
          dragErr && dragErr.message,
          rev,
          livePreviewApiPayload
        );
        hlmChartDragTraceRelease(livePreviewDragTraceKey, {
          handler: "live_preview_drag",
          old_price: preDragConfirm,
          new_price: data.price,
          api_payload: livePreviewApiPayload,
          api_response: body,
          confirmed_price: rev,
          rollback: true,
          rollback_cause: body.reason || body.error || rejectMsg,
        });
        setStatus("LIVE Preview Drag abgelehnt — " + rejectMsg, "error");
        await refreshOverlaysVisible(sym);
        return;
      }
      if (dragMutation && dragMutation.kind === "live_preview_drag_mutation") {
        if (dragMutation.authority_recovered && !dragMutation.operator_command_committed) {
          if (typeof refreshOverlaysVisible === "function") {
            await refreshOverlaysVisible(sym);
          }
          setStatus(
            "LIVE Preview: Revision veraltet — Ansicht aktualisiert, Ziehen bitte wiederholen",
            "error"
          );
          hlmRejectLiveDrag(
            sym,
            dragBody || {},
            "Revision veraltet — bitte erneut ziehen",
            preDragConfirm,
            livePreviewApiPayload
          );
          return;
        }
        if (dragMutation.recovery_failed) {
          hlmRejectLiveDrag(
            sym,
            dragBody || {},
            "Revision veraltet — bitte Preview aktualisieren und erneut ziehen",
            preDragConfirm,
            livePreviewApiPayload
          );
          setStatus(
            "LIVE Preview: Revision veraltet — bitte Preview aktualisieren und erneut ziehen",
            "error"
          );
          await refreshOverlaysVisible(sym);
          return;
        }
        if (!dragMutation.operator_command_committed) {
          const rejectMsg =
            (dragBody && (dragBody.reason || dragBody.message || dragBody.error)) ||
            "Mutation nicht übernommen";
          hlmRejectLiveDrag(sym, dragBody || {}, rejectMsg, preDragConfirm, livePreviewApiPayload);
          setStatus("LIVE Preview Drag abgelehnt — " + rejectMsg, "error");
          await refreshOverlaysVisible(sym);
          return;
        }
      }
      if (dragBody && dragBody.ok && (!dragMutation || dragMutation.operator_command_committed)) {
        const openLine = (dragBody.preview && dragBody.preview.action_lines || []).find(function (l) {
          return l && l.hedge_action === "hedge_open_50";
        });
        if (openLine && openLine.trigger_price_exchange) {
          window.__HLM_LIVE_PREVIEW_HEDGE_CONFIRMED_TRIGGER = String(openLine.trigger_price_exchange);
        }
        if (dragBody.workspace && typeof applyWorkspace === "function") {
          applyWorkspace(dragBody.workspace);
        }
        if (typeof refreshOverlaysVisible === "function") {
          await refreshOverlaysVisible(sym);
        }
        if (window.HlmHedgeManager && window.HlmHedgeManager.confirmLiveDragPriceDisplay) {
          window.HlmHedgeManager.confirmLiveDragPriceDisplay(
            dragBody.preview,
            dragBody.validation || { valid: false },
            livePreviewApiPayload
          );
        }
        if (
          dragMeta.hedge_action === "hedge_open_50" &&
          window.HlmHedgeManager &&
          window.HlmHedgeManager.scheduleCloseRestTriggerPreviewRefresh
        ) {
          window.HlmHedgeManager.scheduleCloseRestTriggerPreviewRefresh(sym, "hedge_open_drag_commit");
        }
        const cr = dragBody.real_cancel_replace;
        const writes = cr && cr.actual_exchange_writes != null ? cr.actual_exchange_writes : 0;
        setStatus(
          cr && cr.ok
            ? "REAL: Linie verschoben — Cancel/Replace (writes: " + writes + ")"
            : "LIVE Preview: Trigger bestätigt" + (cr ? " (REAL: " + (cr.reason || "pending") + ")" : ""),
          cr && cr.ok ? "ok" : "info"
        );
        if (window.HlmHedgeManager && window.HlmHedgeManager.refreshRealState) {
          await window.HlmHedgeManager.refreshRealState(sym);
        }
        if (cr && cr.ok) {
          hlmFinishExitDragSyncUi(dragBody, null, livePreviewApiPayload);
        }
        if (
          window.HlmHedgeManager &&
          window.HlmHedgeManager.scheduleCanonicalLiveSync &&
          !(cr && cr.ok)
        ) {
          window.HlmHedgeManager.scheduleCanonicalLiveSync(sym, "preview_drag");
        }
        const ackHo = (dragBody.preview && dragBody.preview.action_lines || []).find(function (ln) {
          return ln && ln.hedge_action === "hedge_open_50";
        });
        const ackLine =
          (dragBody.preview && dragBody.preview.action_lines || []).find(function (ln) {
            return (
              ln &&
              (ln.sim_drawing_id === (dragMeta.drawing_id || dragMeta.sim_drawing_id) ||
                ln.hedge_action === hedgeAction)
            );
          }) || ackHo;
        hlmChartDragTraceRelease(livePreviewDragTraceKey, {
          handler: "live_preview_drag",
          overlay_id: data.overlay_id,
          drawing_id: dragMeta.drawing_id || dragMeta.sim_drawing_id || null,
          old_price: preDragConfirm,
          new_price: data.price,
          api_payload: livePreviewApiPayload,
          api_response: dragBody,
          confirmed_price: data.price,
          rollback: false,
          real_cancel_replace: cr || null,
          authoritative_trigger_price_exchange:
            (ackLine && ackLine.trigger_price_exchange) ||
            (dragBody.chart_line_unified && dragBody.chart_line_unified.trigger_price_exchange) ||
            null,
          live_line_ref: (ackLine && ackLine.live_line_ref) || null,
          preview_revision:
            dragBody.preview && dragBody.preview.revision != null ? dragBody.preview.revision : null,
          chart_line_unified: dragBody.chart_line_unified || null,
        });
        return;
      }
      const revertPx =
        (dragBody && (dragBody.revert_price || dragBody.confirmed_trigger)) || preDragConfirm;
      const failRollbackDid =
        (dragBody && dragBody.sim_drawing_id) || rollbackDid || undefined;
      if (dragBody && dragBody.chart_rollback && revertPx) {
        await rollbackHedgePreviewDragChart(sym, revertPx, failRollbackDid);
      }
      const rejectMsg = hlmRejectLiveDrag(
        sym,
        dragBody || {},
        dragBody && (dragBody.reason || dragBody.message),
        revertPx,
        livePreviewApiPayload
      );
      hlmChartDragTraceRelease(livePreviewDragTraceKey, {
        handler: "live_preview_drag",
        old_price: preDragConfirm,
        new_price: data.price,
        api_payload: livePreviewApiPayload,
        api_response: dragBody || {},
        confirmed_price: revertPx,
        rollback: !!(dragBody && dragBody.chart_rollback),
        rollback_cause: (dragBody && (dragBody.reason || dragBody.message)) || rejectMsg,
      });
      setStatus("LIVE Preview Drag fehlgeschlagen — " + rejectMsg, "error");
      await refreshOverlaysVisible(sym);
      return;
    }
    const hlmExitDragTraceKey = isHlmExitDrag ? hlmChartDragTraceKey(data) : null;
    const hlmExitDragOldPrice = isHlmExitDrag ? hlmChartDragExitOldPrice(data) : null;
    const hlmExitDragApiPayload = isHlmExitDrag
      ? {
          type: data.type,
          overlay_id: data.overlay_id,
          price: data.price,
          metadata: data.metadata,
          symbol: data.symbol,
        }
      : null;
    if (isHlmExitDrag && window.__HLM_LAST_EXIT_DRAG_RECEIVED) {
      window.__HLM_LAST_EXIT_DRAG_POSTING = Object.assign({}, window.__HLM_LAST_EXIT_DRAG_RECEIVED, {
        posting_ms: Date.now(),
        api_payload: hlmExitDragApiPayload,
      });
    }
    const wsBody = await sendJson("/api/research/drawings/event", "POST", data);
    const wsBodyExitBranch =
      wsBody &&
      (wsBody.confirm_required ||
        wsBody.prepared_entry_drag ||
        wsBody.real_entry_amend ||
        wsBody.real_hedge_stop_amend ||
        wsBody.real_partial_tp_amend ||
        wsBody.real_rehedge_amend ||
        wsBody.real_close_rest_amend ||
        wsBody.real_exit_drag);
    if (isHlmExitDrag && hlmExitDragTraceKey && !wsBodyExitBranch) {
      hlmChartDragTraceExitOutcome(
        hlmExitDragTraceKey,
        data,
        hlmExitDragOldPrice,
        hlmExitDragApiPayload,
        wsBody
      );
    }
    if (
      isHlmExitDrag &&
      wsBody &&
      wsBody.confirm_required &&
      wsBody.prepared_entry_drag == null &&
      !wsBody.real_entry_amend
    ) {
      const go = window.confirm(
        "Der neue Limitpreis wäre sofort ausführbar (Prepared). Trotzdem übernehmen?"
      );
      if (go) {
        data.user_confirmed_immediate = true;
        const retry = await sendJson("/api/research/drawings/event", "POST", data);
        if (retry && retry.success !== false && retry.prepared_entry_drag && retry.prepared_entry_drag.ok) {
          applyWorkspace(retry);
          if (retry.hlm && window.HlmHedgeManager && window.HlmHedgeManager.renderFromSnap) {
            window.HlmHedgeManager.renderFromSnap(retry.hlm);
          }
          if (
            retry.prepared_entry_drag.pending_entry &&
            window.HlmHedgeManager &&
            window.HlmHedgeManager.applySimEntryEstimate
          ) {
            window.HlmHedgeManager.applySimEntryEstimate(
              retry.prepared_entry_drag.pending_entry,
              retry.prepared_entry_drag.pending_entry.price_normalized
            );
          }
          if (retry.preview && window.HlmHedgeManager && window.HlmHedgeManager.renderLivePreviewState) {
            window.HlmHedgeManager.renderLivePreviewState({
              preview: retry.preview,
              validation: retry.validation || { valid: true },
            });
          }
          await refreshOverlaysVisible();
          setStatus("Prepared LONG LIMIT aktualisiert", "ok");
          if (hlmExitDragTraceKey) {
            hlmChartDragTraceExitOutcome(
              hlmExitDragTraceKey,
              data,
              hlmExitDragOldPrice,
              hlmExitDragApiPayload,
              retry
            );
          }
          return;
        }
      }
      await refreshOverlaysVisible();
      setStatus("Prepared Entry Drag abgebrochen", "info");
      if (hlmExitDragTraceKey) {
        hlmChartDragTraceRelease(hlmExitDragTraceKey, {
          handler: "prepared_entry_drag",
          old_price: hlmExitDragOldPrice,
          new_price: data.price,
          api_payload: hlmExitDragApiPayload,
          api_response: wsBody,
          rollback: true,
          rollback_cause: "user_aborted_immediate_confirm",
        });
      }
      return;
    }
    if (isHlmExitDrag && wsBody && wsBody.prepared_entry_drag) {
      const ped = wsBody.prepared_entry_drag;
      if (ped.ok && wsBody.success !== false) {
        applyWorkspace(wsBody);
        if (wsBody.hlm && window.HlmHedgeManager && window.HlmHedgeManager.renderFromSnap) {
          window.HlmHedgeManager.renderFromSnap(wsBody.hlm);
        }
        if (ped.pending_entry && window.HlmHedgeManager && window.HlmHedgeManager.applySimEntryEstimate) {
          window.HlmHedgeManager.applySimEntryEstimate(ped.pending_entry, ped.pending_entry.price_normalized);
        }
        if (wsBody.preview && window.HlmHedgeManager && window.HlmHedgeManager.renderLivePreviewState) {
          window.HlmHedgeManager.renderLivePreviewState({
            preview: wsBody.preview,
            validation: wsBody.validation || { valid: true },
          });
        }
        await refreshOverlaysVisible();
        setStatus("Prepared LONG LIMIT · " + (ped.limit_price || ""), "ok");
        if (hlmExitDragTraceKey) {
          hlmChartDragTraceExitOutcome(
            hlmExitDragTraceKey,
            data,
            hlmExitDragOldPrice,
            hlmExitDragApiPayload,
            wsBody
          );
        }
        return;
      }
      if (wsBody.chart_rollback || wsBody.error === "stale_prepared_overlay_after_real_start") {
        if (window.HlmHedgeManager && window.HlmHedgeManager.refreshRealState) {
          await window.HlmHedgeManager.refreshRealState(paneSymbol(pane));
        }
        setStatus(
          "Prepared-Overlay veraltet — REAL-Limit verwenden. Chart zurückgesetzt.",
          "error"
        );
      } else {
        setStatus("Prepared Entry Drag: " + (wsBody.error || wsBody.reason || "fehlgeschlagen"), "error");
      }
      if (hlmExitDragTraceKey) {
        hlmChartDragTraceExitOutcome(
          hlmExitDragTraceKey,
          data,
          hlmExitDragOldPrice,
          hlmExitDragApiPayload,
          wsBody
        );
      }
      await refreshOverlaysVisible();
      return;
    }
    if (
      isHlmExitDrag &&
      wsBody &&
      wsBody.real_entry_amend
    ) {
      const rea = wsBody.real_entry_amend;
      if (rea.confirm_required) {
        const go = window.confirm(
          "Der neue Limitpreis wäre sofort ausführbar. Trotzdem an Bybit senden?"
        );
        if (go) {
          data.user_confirmed_immediate = true;
          const retry = await sendJson("/api/research/drawings/event", "POST", data);
          if (retry && retry.real_entry_amend && retry.real_entry_amend.ok) {
            applyWorkspace(retry);
            await refreshOverlaysVisible();
            if (window.HlmHedgeManager && window.HlmHedgeManager.refreshRealState) {
              await window.HlmHedgeManager.refreshRealState(paneSymbol(pane));
            }
            setStatus("REAL Entry Limit amend bestätigt", "ok");
            if (hlmExitDragTraceKey) {
              hlmChartDragTraceExitOutcome(
                hlmExitDragTraceKey,
                data,
                hlmExitDragOldPrice,
                hlmExitDragApiPayload,
                retry
              );
            }
            return;
          }
          if (retry && retry.real_entry_amend && retry.real_entry_amend.needs_reconcile) {
            setStatus("REAL Entry: UNKNOWN — weitere Amends gesperrt bis Reconcile", "error");
            if (hlmExitDragTraceKey) {
              hlmChartDragTraceExitOutcome(
                hlmExitDragTraceKey,
                data,
                hlmExitDragOldPrice,
                hlmExitDragApiPayload,
                retry
              );
            }
            hlmFinishExitDragSyncUi(retry, null, hlmExitDragCommandRef);
            return;
          }
        }
        await refreshOverlaysVisible();
        if (window.HlmHedgeManager && window.HlmHedgeManager.refreshRealState) {
          await window.HlmHedgeManager.refreshRealState(paneSymbol(pane));
        }
        hlmFinishExitDragSyncUi(wsBody, "abgebrochen", hlmExitDragCommandRef);
        setStatus("REAL Entry Amend abgebrochen — Preis unverändert", "info");
        if (hlmExitDragTraceKey) {
          hlmChartDragTraceRelease(hlmExitDragTraceKey, {
            handler: "real_entry_amend",
            old_price: hlmExitDragOldPrice,
            new_price: data.price,
            api_payload: hlmExitDragApiPayload,
            api_response: wsBody,
            rollback: true,
            rollback_cause: "user_aborted_immediate_confirm",
          });
        }
        return;
      }
      setStatus(
        rea.ok
          ? "REAL LONG LIMIT amend (writes: " + (rea.actual_exchange_writes || 0) + ")"
          : "REAL Entry Amend: " + (rea.reason || rea.error || "fehlgeschlagen"),
        rea.ok ? "ok" : "error"
      );
      if (!rea.ok && (wsBody.chart_rollback || rea.revert_price)) {
        await refreshOverlaysVisible();
      }
      applyWorkspace(wsBody);
      await refreshOverlaysVisible();
      if (rea.ok) {
        if (window.HlmHedgeManager && window.HlmHedgeManager.refreshRealStateLight) {
          await window.HlmHedgeManager.refreshRealStateLight(paneSymbol(pane));
        }
        if (window.HlmHedgeManager && window.HlmHedgeManager.renderLivePreviewState) {
          const prev = await sendJson(
            "/api/research/hlm/live/preview?symbol=" + encodeURIComponent(paneSymbol(pane)),
            "GET"
          );
          if (prev && prev.preview) {
            window.HlmHedgeManager.renderLivePreviewState({
              preview: prev.preview,
              validation: prev.validation || { valid: false },
            });
          }
        }
      } else if (window.HlmHedgeManager && window.HlmHedgeManager.refreshRealState) {
        await window.HlmHedgeManager.refreshRealState(paneSymbol(pane));
      }
      if (!rea.ok) {
        hlmFinishExitDragSyncUi(wsBody, rea.reason || rea.error || "fehlgeschlagen", hlmExitDragCommandRef);
      }
      if (hlmExitDragTraceKey) {
        hlmChartDragTraceExitOutcome(
          hlmExitDragTraceKey,
          data,
          hlmExitDragOldPrice,
          hlmExitDragApiPayload,
          wsBody
        );
      }
      return;
    }
    if (
      isHlmExitDrag &&
      wsBody &&
      hlmHandleRealNativeAmendExitDrag(
        wsBody,
        data,
        pane,
        "real_hedge_stop_amend",
        "hedge_open_50",
        hlmExitDragCommandRef
      )
    ) {
      if (hlmExitDragTraceKey) {
        hlmChartDragTraceExitOutcome(
          hlmExitDragTraceKey,
          data,
          hlmExitDragOldPrice,
          hlmExitDragApiPayload,
          wsBody
        );
      }
      return;
    }
    if (
      isHlmExitDrag &&
      wsBody &&
      hlmHandleRealNativeAmendExitDrag(
        wsBody,
        data,
        pane,
        "real_partial_tp_amend",
        "hedge_close_25",
        hlmExitDragCommandRef
      )
    ) {
      if (hlmExitDragTraceKey) {
        hlmChartDragTraceExitOutcome(
          hlmExitDragTraceKey,
          data,
          hlmExitDragOldPrice,
          hlmExitDragApiPayload,
          wsBody
        );
      }
      return;
    }
    if (
      isHlmExitDrag &&
      wsBody &&
      hlmHandleRealNativeAmendExitDrag(
        wsBody,
        data,
        pane,
        "real_rehedge_amend",
        "re_hedge_50",
        hlmExitDragCommandRef
      )
    ) {
      if (hlmExitDragTraceKey) {
        hlmChartDragTraceExitOutcome(
          hlmExitDragTraceKey,
          data,
          hlmExitDragOldPrice,
          hlmExitDragApiPayload,
          wsBody
        );
      }
      return;
    }
    if (
      isHlmExitDrag &&
      wsBody &&
      hlmHandleRealNativeAmendExitDrag(
        wsBody,
        data,
        pane,
        "real_close_rest_amend",
        "hedge_close_rest",
        hlmExitDragCommandRef
      )
    ) {
      if (hlmExitDragTraceKey) {
        hlmChartDragTraceExitOutcome(
          hlmExitDragTraceKey,
          data,
          hlmExitDragOldPrice,
          hlmExitDragApiPayload,
          wsBody
        );
      }
      return;
    }
    if (
      isHlmExitDrag &&
      wsBody &&
      hlmHandleRealExitLegDrag(wsBody, data, pane, hlmExitDragCommandRef)
    ) {
      if (hlmExitDragTraceKey) {
        hlmChartDragTraceExitOutcome(
          hlmExitDragTraceKey,
          data,
          hlmExitDragOldPrice,
          hlmExitDragApiPayload,
          wsBody
        );
      }
      return;
    }
    if (isHlmExitDrag && (!wsBody || !wsBody.hlm || wsBody.success === false)) {
      setStatus(
        "HLM Exit: Preis konnte nicht gespeichert werden — Chart wird neu synchronisiert.",
        "error"
      );
      applyWorkspace(wsBody || {});
      await refreshOverlaysVisible();
      if (window.HlmHedgeManager && window.HlmHedgeManager.refresh) {
        await window.HlmHedgeManager.refresh(paneSymbol(pane));
      }
      return;
    }
    if (plainHlinePoint) {
      if (!wsBody || wsBody.success === false || !wsBody.selected_id) {
        rollbackOptimisticHline(hlineOptimistic);
        if (hlineOptimistic) failHlinePersistForClient(hlineOptimistic.drawingId, new Error("hline_persist_failed"));
        setStatus("Horizontale Linie: Speichern fehlgeschlagen", "error");
        applyWorkspace(wsBody || {});
        deactivateToolsLocal();
        await pushInteractionMode();
        return;
      }
      reconcileOptimisticHline(hlineOptimistic, wsBody.selected_id, wsBody.style);
      if (hlineOptimistic) completeHlinePersistForClient(hlineOptimistic.drawingId, String(wsBody.selected_id));
      if (window.__DRAWING_PERF_DEBUG && hlineOptimistic) {
        try {
          const t1 = typeof performance !== "undefined" ? performance.now() : Date.now();
          console.info("[draw-perf] hline optimistic_ms", Math.round(t1 - hlineOptimistic.t0));
        } catch (e) { /* ignore */ }
      }
    }
    applyWorkspace(wsBody);
    if (wsBody && wsBody.hlm) {
      cacheInstrumentFromPayload(wsBody.hlm);
      if (typeof window.__hlmRenderFromStatus === "function") {
        window.__hlmRenderFromStatus(wsBody.hlm);
      }
    }
    if (data.type !== "point" || (state.workspace && !state.workspace.pending)) {
      deactivateToolsLocal();
      await pushInteractionMode();
      if (!plainHlinePoint) {
        await refreshOverlaysVisible();
      }
    } else {
      visibleIds().forEach(function (pid) {
        const chart = api(state.panes[pid]);
        if (chart && state.workspace.preview_anchor) chart.setPreviewAnchor(state.workspace.preview_anchor);
      });
    }
  }

  function isEchoHover(paneId, unix) {
    if (state.hoverUnix == null || !state.hoverPane || paneId === state.hoverPane) return false;
    const tf = state.panes[paneId].tf;
    return floorUtc(unix, tf) === floorUtc(state.hoverUnix, tf);
  }

  function handleHover(paneId, unix) {
    if (isEchoHover(paneId, unix)) return;
    state.hoverUnix = Number(unix);
    state.hoverPane = paneId;
    if (state.sync) {
      const gen = ++state.syncGeneration;
      visibleIds().forEach(function (pid) {
        if (pid === paneId) return;
        const chart = api(state.panes[pid]);
        if (chart) chart.setSyncedCrosshair(floorUtc(unix, state.panes[pid].tf), gen);
      });
    }
    // Bubble tooltip is handled inside chart.js via pixel hit-test (no per-candle spam).
    refreshStatusLine();
  }

  function handleHoverLeft(paneId) {
    if (state.hoverPane !== paneId) return;
    state.hoverUnix = null;
    state.hoverPane = null;
    visibleIds().forEach(function (pid) {
      if (pid === paneId) return;
      const chart = api(state.panes[pid]);
      if (chart) chart.clearSyncedCrosshair();
    });
    refreshStatusLine();
  }

  function handleClick(paneId, unix) {
    mountDrawToolbar(paneId);
    state.selectedPane = paneId;
    syncFocusSymbolFromPane(state.panes[paneId]);
    state.selectedUnix = Number(unix);
    visibleIds().forEach(function (pid) {
      const chart = api(state.panes[pid]);
      if (chart) chart.setSelectedMarker(floorUtc(unix, state.panes[pid].tf));
    });
    refreshStatusLine();
    if (isHistoricalReplay() && (scannerPoolsCommonEnabled() || causalLldLandscapeEnabled())) {
      const commonPane = paneForScannerCommon();
      if (commonPane && commonPane.id === paneId) {
        if (state.scannerCommonReplayRefreshTimer) {
          clearTimeout(state.scannerCommonReplayRefreshTimer);
        }
        state.scannerCommonReplayRefreshTimer = setTimeout(function () {
          state.scannerCommonReplayRefreshTimer = null;
          const jobs = [];
          if (scannerPoolsCommonEnabled()) {
            jobs.push(refreshScannerCommonPools(commonPane, { force: true }));
          }
          if (causalLldLandscapeEnabled()) {
            jobs.push(refreshCausalLldLandscape(commonPane, { force: true }));
          }
          Promise.all(jobs).catch(function (err) {
            if (!(err && err.name === "AbortError")) {
              try { console.warn("[research] research pool replay click", err); } catch (e) { /* ignore */ }
            }
          });
        }, 80);
      }
    }
  }

  function candleFingerprint(candles) {
    if (!candles || !candles.length) return "0";
    const first = candles[0];
    const last = candles[candles.length - 1];
    return candles.length + ":" + first.time + ":" + last.time + ":" + last.close;
  }

  function closedCandleFingerprint(candles, tf) {
    const step = TF_SEC[tf] || 60;
    const now = Math.floor(Date.now() / 1000);
    const closed = (candles || []).filter(function (c) {
      return Number(c.time) + step <= now;
    });
    return candleFingerprint(closed);
  }

  function lastClosedBarTime(pane) {
    const step = TF_SEC[pane.tf] || 60;
    const now = Math.floor(Date.now() / 1000);
    const candles = (pane.pendingData && pane.pendingData.candles) || [];
    for (let i = candles.length - 1; i >= 0; i--) {
      const t = Number(candles[i].time);
      if (t + step <= now) return t;
    }
    return null;
  }

  /** Seconds between last closed bar close and wall clock (live mode). */
  function paneClosedTipLagSec(pane) {
    const step = TF_SEC[pane.tf] || 60;
    const last = lastClosedBarTime(pane);
    if (last == null) return null;
    return Math.floor(Date.now() / 1000) - (last + step);
  }

  function pollLimitForPaneLag(pane) {
    const step = TF_SEC[pane.tf] || 60;
    const lag = paneClosedTipLagSec(pane);
    if (lag == null || lag <= step * 2) return 50;
    return Math.min(3000, Math.ceil(lag / step) + 20);
  }

  const PANE_EMA_REFRESH_DEBOUNCE_MS = 400;
  const PANE_EMA_RELOAD_LIMIT_CAP = 50000;

  function maxEmaWarmupBars(ws) {
    const lines = (ws && ws.ema && ws.ema.lines) || [];
    let warm = 100;
    lines.forEach(function (line) {
      if (!line || line.enabled === false) return;
      const p = Number(line.period);
      if (Number.isFinite(p)) warm = Math.max(warm, p);
    });
    return warm + 20;
  }

  /** Pane candle span for indicator recompute (warmup before first visible bar). */
  function paneEmaCatchUpRange(pane, opts) {
    if (opts && opts.afterHistoryPhaseB) {
      const step = TF_SEC[pane.tf] || 60;
      const warm = maxEmaWarmupBars(state.workspace || {});
      const now = Math.floor(Date.now() / 1000);
      const limit = historyLoadLimitForTimeframe(pane.tf);
      const liveR = liveRestorePaneLoadRange();
      let from = liveR && liveR.from != null ? Math.floor(Number(liveR.from)) : null;
      if (from == null) from = now - (limit + warm) * step;
      return {
        from: from - warm * step,
        to: now,
        limit: Math.min(PANE_EMA_RELOAD_LIMIT_CAP, limit + warm + 5),
      };
    }
    return paneIndicatorReloadRange(pane);
  }

  function paneIndicatorReloadRange(pane) {
    const candles = (pane.pendingData && pane.pendingData.candles) || [];
    if (!candles.length) return null;
    const times = candles.map(function (c) { return Number(c.time); }).filter(Number.isFinite);
    const mm = minMaxUnixSeconds(times);
    if (!mm) return null;
    const step = TF_SEC[pane.tf] || 60;
    const warm = maxEmaWarmupBars(state.workspace || {});
    const now = Math.floor(Date.now() / 1000);
    return {
      from: mm.min - warm * step,
      to: Math.max(mm.max, Math.min(now, mm.max + step)),
      limit: Math.min(PANE_EMA_RELOAD_LIMIT_CAP, candles.length + warm + 5),
    };
  }

  function paneEmaStaleVsCandles(pane, meta) {
    if (isHistoricalReplay()) return false;
    const series = (pane.pendingEma && pane.pendingEma.series) || [];
    const candles = (pane.pendingData && pane.pendingData.candles) || [];
    if (!series.length || !candles.length) return false;
    const step = TF_SEC[pane.tf] || 60;
    const anchor = lastClosedBarTime(pane);
    const lastC = anchor != null ? anchor : Number(candles[candles.length - 1].time);
    if (!Number.isFinite(lastC)) return false;
    let maxEmaT = null;
    series.forEach(function (spec) {
      const data = spec.data || [];
      if (!data.length) return;
      const t = Number(data[data.length - 1].time);
      if (Number.isFinite(t)) maxEmaT = maxEmaT == null ? t : Math.max(maxEmaT, t);
    });
    if (maxEmaT == null) return true;
    if (meta && meta.afterPaneBundle && maxEmaT >= lastC - step) return false;
    return maxEmaT < lastC - step;
  }

  function scheduleRefreshPaneEmaOverlays(pane, opts) {
    if (!pane || isHistoricalReplay()) return;
    const ws = state.workspace || {};
    if (!ws.ema || !(ws.ema.lines && ws.ema.lines.length)) return;
    if (pane._emaOverlayRefreshTimer) clearTimeout(pane._emaOverlayRefreshTimer);
    pane._emaOverlayRefreshTimer = setTimeout(function () {
      pane._emaOverlayRefreshTimer = null;
      void refreshPaneEmaOverlays(pane, opts || {}).catch(function (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] pane ema refresh", err); } catch (e) { /* ignore */ }
        }
      });
    }, PANE_EMA_REFRESH_DEBOUNCE_MS);
  }

  async function refreshPaneEmaOverlays(pane, opts) {
    if (!pane || !state.symbol || isHistoricalReplay()) return;
    const ws = state.workspace || {};
    if (!ws.ema || !(ws.ema.lines && ws.ema.lines.length)) return;
    if (pane._mcLoadAwaitingHistoryB) {
      mcLoadDiagPushPhaseDecision({
        kind: "ema_catch_up",
        skipped: true,
        skip_reason: "awaiting_history_phase_b",
        source_action: (opts && opts.sourceAction) || "ema-refresh",
      });
      return;
    }
    const range = paneEmaCatchUpRange(pane, opts);
    if (!range) return;
    const gen = opts && opts.gen != null ? opts.gen : state.loadGen;
    if (pane._emaOverlayRefreshInflight) return;
    const emaPaneGen = pane.paneGen;
    pane._emaOverlayRefreshInflight = true;
    try {
      await loadPane(pane.id, {
        indicatorsOnly: true,
        allowStale: true,
        gen: gen,
        from: range.from,
        to: range.to,
        limit: range.limit,
        skipEmaRangeRestore: true,
        afterHistoryPhaseB: !!(opts && opts.afterHistoryPhaseB),
        sourceAction: (opts && opts.sourceAction) || "ema-candle-span-sync",
        signal: state.loadAbort && state.loadAbort.signal,
      });
    } finally {
      pane._emaOverlayRefreshInflight = false;
    }
  }

  function mergePollCandlesIntoPane(pane, incoming, packed) {
    if (pane._historyPhaseBInflight) return lastClosedBarTime(pane);
    if (packed && packed.timeframe && String(packed.timeframe) !== String(pane.tf)) {
      return lastClosedBarTime(pane);
    }
    const step = TF_SEC[pane.tf] || 60;
    const nowSec = Math.floor(Date.now() / 1000);
    const oldTip = (pane.pendingData.candles || [])[(pane.pendingData.candles || []).length - 1] || null;
    const byTime = {};
    (pane.pendingData.candles || []).forEach(function (c) { byTime[c.time] = c; });
    incoming.forEach(function (c) { byTime[c.time] = c; });
    if (oldTip && Number(oldTip.time) + step > nowSec) {
      const t = Number(oldTip.time);
      const cur = byTime[t];
      if (!cur) {
        byTime[t] = oldTip;
      } else {
        byTime[t] = Object.assign({}, cur);
      }
    }
    const merged = Object.keys(byTime).map(Number).sort(function (a, b) { return a - b; })
      .map(function (t) { return byTime[t]; });
    const prevClosedOpen = lastClosedBarTime(pane);
    pane.pendingData = Object.assign({}, pane.pendingData, { candles: merged });
    pane.lastTimes = new Set(merged.map(function (c) { return c.time; }));
    pane.candleFp = candleFingerprint(merged);
    pane.closedFp = closedCandleFingerprint(merged, pane.tf);
    const nextClosedOpen = lastClosedBarTime(pane);
    scheduleScannerCommonRefreshOnNewClosedBar(pane, prevClosedOpen, nextClosedOpen);
    scheduleLiveMicroLldV2RefreshOnNewClosedBar(pane, prevClosedOpen, nextClosedOpen);
    const chart = api(pane);
    if (chart) {
      chart.setData(pane.pendingData, {
        preserveView: true,
        skipDefaultView: isHistoricalReplay(),
      });
      if (isHistoricalReplay()) enforceReplayViewOnAllPanes();
    }
    if (
      state.opi &&
      state.opi.enabled &&
      pane.id === "pane-0" &&
      !isMultiManualMode()
    ) {
      const closedAdvanced = prevClosedOpen !== nextClosedOpen;
      opiTracePush("mergePollCandlesIntoPane", {
        incomingCount: incoming.length,
        candleCount: merged.length,
        closedBarAdvanced: closedAdvanced,
      });
      if (closedAdvanced) {
        scheduleOpi(pane);
      }
    }
    if (packed && packed.forming) {
      applyFormingToPane(pane, packed.forming);
    }
    if (
      !pane._mcLoadAwaitingHistoryB &&
      incoming && incoming.length &&
      (prevClosedOpen !== nextClosedOpen || paneEmaStaleVsCandles(pane, { afterPaneBundle: true }))
    ) {
      opiTracePush("scheduleRefreshPaneEmaOverlays", {
        source: "ema-after-candle-merge",
      });
      scheduleRefreshPaneEmaOverlays(pane, {
        gen: state.loadGen,
        sourceAction: "ema-after-candle-merge",
      });
    }
    return nextClosedOpen;
  }

  function scheduleGotoNavViewportPrefetch(paneId, fromUnix, toUnix) {
    const pane = state.panes[paneId];
    if (!pane) return;
    if (isHistoricalReplay()) return;
    if ($("researchGoToReplayMode") && $("researchGoToReplayMode").checked) return;
    if (pane._gotoNavPrefetchTimer) {
      clearTimeout(pane._gotoNavPrefetchTimer);
      pane._gotoNavPrefetchTimer = null;
    }
    pane._gotoNavPrefetchTimer = setTimeout(function () {
      pane._gotoNavPrefetchTimer = null;
      void extendPaneCandleRangeIfNeeded(paneId, fromUnix, toUnix).catch(function (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] goto-nav prefetch", err); } catch (e) { /* ignore */ }
        }
      });
    }, GOTO_NAV_PREFETCH_DEBOUNCE_MS);
  }

  function handleVisibleRangeForGotoNav(paneId, fromUnix, toUnix) {
    if (isHistoricalReplay()) return;
    if ($("researchGoToReplayMode") && $("researchGoToReplayMode").checked) return;
    scheduleGotoNavViewportPrefetch(paneId, fromUnix, toUnix);
  }

  function gotoNavExtendBatchLimit(pane) {
    const lim = historyLoadLimitForTimeframe(pane && pane.tf ? pane.tf : "5m");
    return Math.min(3000, Math.max(120, Math.floor(lim / 3)));
  }

  async function extendPaneCandleRangeIfNeeded(paneId, fromVisible, toVisible) {
    const pane = state.panes[paneId];
    const sym = paneSymbol(pane);
    if (!pane || !sym) return;
    if (isHistoricalReplay()) return;
    if ($("researchGoToReplayMode") && $("researchGoToReplayMode").checked) return;
    if (pane._gotoNavExtendInflight) return;
    const b = paneCandleBounds(pane);
    if (!b) return;
    const margin = (b.barSec || TF_SEC[pane.tf] || 900) * 4;
    const vFrom = Math.floor(Number(fromVisible));
    const vTo = Math.floor(Number(toVisible));
    if (!Number.isFinite(vFrom) || !Number.isFinite(vTo)) return;
    if (!isHistoricalReplay() && !($("researchGoToReplayMode") && $("researchGoToReplayMode").checked)) {
      state.gotoNavViewCenterTs = Math.floor((vFrom + vTo) / 2);
    }
    const needRight = vTo > b.to + margin;
    const needLeft = vFrom < b.from - margin;
    if (!needRight && !needLeft) return;
    const now = Math.floor(Date.now() / 1000);
    const batchLim = gotoNavExtendBatchLimit(pane);
    const gen = state.loadGen;
    pane._gotoNavExtendInflight = true;
    try {
      if (needRight) {
        const chunkEnd = Math.min(now, b.to + GOTO_NAV_EXTEND_BATCH_SEC);
        if (chunkEnd > b.to + margin) {
          const last = b.to;
          const pollLimit = Math.min(batchLim, pollLimitForPaneLag(pane));
          const url = "/api/research/candles?symbol=" + encodeURIComponent(sym) +
            "&timeframe=" + encodeURIComponent(pane.tf) + "&from=" + last + "&limit=" + pollLimit;
          const packed = await getJson(url, {
            sourceAction: "goto-nav-extend",
            pane: paneId,
            timeframe: pane.tf,
            start: last,
          });
          if (gen !== state.loadGen) return;
          const incoming = packed.candles || [];
          if (incoming.length) {
            mergePollCandlesIntoPane(pane, incoming, packed);
            const times = (pane.pendingData.candles || []).map(function (c) { return Number(c.time); }).filter(Number.isFinite);
            if (times.length) {
              state.history.loadedFrom = Math.min.apply(null, times);
              state.history.loadedTo = Math.max.apply(null, times);
              updateHistoryHint({ from: state.history.loadedFrom, to: state.history.loadedTo });
            }
          }
        }
      }
      if (needLeft) {
        const chunkStart = b.from - GOTO_NAV_EXTEND_BATCH_SEC;
        const anchorEnd = b.from - 1;
        if (anchorEnd > chunkStart + margin) {
          const fresh = paneCandleBounds(pane);
          if (!fresh) return;
          const leftUrl = "/api/research/candles?symbol=" + encodeURIComponent(sym) +
            "&timeframe=" + encodeURIComponent(pane.tf) + "&end=" + anchorEnd + "&limit=" + batchLim;
          const packedLeft = await getJson(leftUrl, {
            sourceAction: "goto-nav-extend-left",
            pane: paneId,
            timeframe: pane.tf,
            end: anchorEnd,
          });
          if (gen !== state.loadGen) return;
          const incomingLeft = packedLeft.candles || [];
          if (incomingLeft.length) {
            mergePollCandlesIntoPane(pane, incomingLeft, packedLeft);
            const timesL = (pane.pendingData.candles || []).map(function (c) { return Number(c.time); }).filter(Number.isFinite);
            if (timesL.length) {
              state.history.loadedFrom = Math.min.apply(null, timesL);
              state.history.loadedTo = Math.max.apply(null, timesL);
              updateHistoryHint({ from: state.history.loadedFrom, to: state.history.loadedTo });
            }
          }
        }
      }
    } finally {
      pane._gotoNavExtendInflight = false;
    }
  }

  async function ensurePaneCaughtUp(pane, opts) {
    const sym = paneSymbol(pane);
    if (!pane || !sym || isHistoricalReplay() || historyBlocksLive()) return;
    if (opts && opts.indicatorsOnly) return;
    const gen = opts && opts.gen != null ? opts.gen : state.loadGen;
    const reqPaneGen = opts && opts.paneGen != null ? opts.paneGen : pane.paneGen;
    const lag = paneClosedTipLagSec(pane);
    const step = TF_SEC[pane.tf] || 60;
    if (lag == null || lag <= step * 2) return;
    const last = lastClosedBarTime(pane);
    if (last == null || !pane.pendingData) return;
    const pollLimit = pollLimitForPaneLag(pane);
    const paneId = pane.id || pane.paneId;
    const url = "/api/research/candles?symbol=" + encodeURIComponent(sym) +
      "&timeframe=" + encodeURIComponent(pane.tf) + "&from=" + last + "&limit=" + pollLimit;
    const packed = await getJson(url, {
      sourceAction: "gap-backfill",
      pane: paneId,
      timeframe: pane.tf,
      start: last,
      signal: (opts && opts.signal) || (state.loadAbort && state.loadAbort.signal),
    });
    if (gen !== state.loadGen) return;
    if (reqPaneGen !== pane.paneGen) return;
    if (packed.timeframe && String(packed.timeframe) !== String(pane.tf)) return;
    const incoming = packed.candles || [];
    if (!incoming.length) return;
    mergePollCandlesIntoPane(pane, incoming, packed);
    const times = (pane.pendingData.candles || []).map(function (c) { return Number(c.time); }).filter(Number.isFinite);
    if (times.length) {
      const mm = minMaxUnixSeconds(times);
      if (mm) {
        state.history.loadedFrom = mm.min;
        state.history.loadedTo = mm.max;
        updateHistoryHint({ from: state.history.loadedFrom, to: state.history.loadedTo });
      }
    }
    if (liveMicroLldV2Enabled() && paneSupportsLiveMicroLldV2(pane)) {
      try {
        await refreshLiveMicroLldV2(pane, { force: true, gen: gen });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] live-micro-lld-v2 after gap-backfill", err); } catch (e) { /* ignore */ }
        }
      }
    }
    if (liveMicroLldV2ChTestEnabled() && paneSupportsLiveMicroLldV2ChTest(pane)) {
      try {
        await refreshLiveMicroLldV2ChTest(pane, { force: true, gen: gen });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] live-micro-lld-v2-ch-test after gap-backfill", err); } catch (e) { /* ignore */ }
        }
      }
    }
    if (historicalLmv2PoolsEnabled() && paneSupportsHistoricalLmv2(pane)) {
      try {
        await refreshHistoricalLmv2(pane, { force: true, gen: gen });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] historical-lmv2 after gap-backfill", err); } catch (e) { /* ignore */ }
        }
      }
    }
    if (exactOriginEnabledForPane(pane) && window.PD1ExactOriginResearch && PD1ExactOriginResearch.paneSupports(pane)) {
      try {
        await PD1ExactOriginResearch.refreshPane(pane, { force: true });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] exact-origin after gap-backfill", err); } catch (e) { /* ignore */ }
        }
      }
    }
  }

  function applyPaneBundle(pane, packed, opts) {
    let candleRows = packed.candles || [];
    if (opts && opts._historyPhaseB && pane.pendingData && !opts.indicatorsOnly) {
      candleRows = mergeLiveTailCandles(pane.pendingData.candles || [], candleRows, pane.tf);
    }
    const payload = {
      symbol: packed.symbol,
      timeframe: packed.timeframe,
      is_demo: false,
      candles: candleRows,
    };
    const nextFp = candleFingerprint(candleRows);
    const skipCandles = !!(opts && opts.indicatorsOnly && pane.pendingData);
    const preserveView = !!(opts && (opts.preserveView || opts.indicatorsOnly));
    const preserveViewTime = !!(opts && opts.preserveViewTime);
    const skipDefaultView = !!(opts && opts.skipDefaultView);
    if (!skipCandles) {
      pane.lastTimes = new Set(candleRows.map(function (c) { return c.time; }));
      pane.pendingData = payload;
      pane.candleFp = nextFp;
      pane.closedFp = closedCandleFingerprint(candleRows, pane.tf);
      updatePaneLoadStatusFromBundle(pane, packed, skipCandles);
    }
    pane.pendingEma = packed.ema || { series: [] };
    pane.pendingLower = packed.stochastic || { id: "stochastic", visible: false };
    pane.pendingOi = packed.open_interest || { id: "open_interest", visible: false };
    pane.pendingLldEma = packed.lld_ema || (packed.liquidity && packed.liquidity.ema) || {
      fast: [], slow: [], fast_visible: false, slow_visible: false,
    };
    pane.pendingOverlays = mergeOverlaysKeepingInFlightHlines(
      SC_HELPERS
        ? SC_HELPERS.mergePaneOverlaysPreservingScannerCommon(
          packed.overlays || [],
          pane.pendingOverlays || [],
          scannerPoolsCommonEnabled(),
          causalLldLandscapeEnabled(),
          liveMicroLldV2Enabled(),
          liveMicroLldV2ChTestEnabled(),
          historicalLmv2PoolsEnabled() && !exactOriginDensityEnabled(),
          exactOriginDensityEnabled()
        )
        : packed.overlays || [],
      pane.pendingOverlays || []
    );
    const symEl = pane.el.querySelector(".trp-pane-symbol");
    if (symEl && symEl.tagName !== "SELECT") symEl.textContent = packed.symbol || state.symbol;
    if (skipCandles) updatePaneLoadStatusFromBundle(pane, packed, skipCandles);
    const chart = api(pane);
    if (chart) {
      if (!skipCandles) {
        mcLoadDiagEmit("candle_normalization_completed", {
          count: (payload.candles || []).length,
        });
        mcLoadDiagEmit("chart_setdata_started", {
          count: (payload.candles || []).length,
          timing_key: "chart_setdata_started",
        });
        const tSet0 = typeof performance !== "undefined" ? performance.now() : Date.now();
        const viewportSnapshot = (opts && opts.viewportSnapshot) || capturePaneViewportSnapshot(pane);
        if (preserveViewTime) {
          mcLoadDiagEmit("chart_setdata_viewport_mode", { mode: "preserve_time", pane: pane.id });
        }
        chart.setData(payload, {
          preserveView: preserveView,
          preserveViewTime: preserveViewTime,
          skipDefaultView: skipDefaultView,
          viewportSnapshot: viewportSnapshot,
        });
        const tSet1 = typeof performance !== "undefined" ? performance.now() : Date.now();
        mcLoadDiagEmit("chart_setdata_completed", {
          count: (payload.candles || []).length,
          timing_key: "chart_setdata_completed",
          setdata_wall_ms: Math.round(tSet1 - tSet0),
        });
        if (mcLoadDiagOn() && window.__MC_LOAD_DIAG__.markRenderProxy) {
          requestAnimationFrame(function () {
            requestAnimationFrame(function () {
              window.__MC_LOAD_DIAG__.markRenderProxy("double_raf_after_setData");
            });
          });
        }
        pane.phase = "DATA_READY";
      }
      if (!preserveView && chart.resize) chart.resize();
      chart.setEmaOverlays(pane.pendingEma, {
        skipRangeRestore: !!(opts && opts.skipEmaRangeRestore) || preserveView || preserveViewTime,
      });
      chart.setLowerPane(pane.pendingLower);
      if (chart.setOiPane) chart.setOiPane(pane.pendingOi || { id: "open_interest", visible: false });
      chart.setLldEma(pane.pendingLldEma);
      chart.setInteractionMode(toolMode());
      if (chart.setHostShift) chart.setHostShift(!!state.hostShift);
      pane.phase = "INTERACTION_READY";
    }
    syncOverlays(pane, pane.pendingOverlays);
    repaintExactOriginDensityFromCache(pane);
    if (packed.clusters || (packed.liquidity && packed.liquidity.clusters)) {
      renderLegend((state.workspace || {}).liquidity, packed.clusters || packed.liquidity.clusters);
    }
  }

  async function loadPane(paneId, opts) {
    const pane = state.panes[paneId];
    const sym = paneSymbol(pane);
    if (!pane || !sym) return;
    const force = opts && opts.force;
    const gen = (opts && opts.gen != null) ? opts.gen : state.loadGen;
    const reqReplayGen = (opts && opts.replayGen != null) ? opts.replayGen : null;
    const paneGen = ++pane.paneGen;
    const owner = registerPaneLoadOwner(pane, paneId, paneGen, gen);
    const ws = state.workspace || {};
    const range = (opts && opts._historyPhaseB)
      ? mcLoadHistoryPhaseBRange(pane)
      : resolvePaneLoadRange(opts || {});
    if (opts && opts._historyPhaseB) pane._historyPhaseBInflight = true;
    const reqBody = {
      symbol: sym,
      timeframe: pane.tf,
      limit: (opts && opts.limit != null) ? opts.limit : historyLoadLimitForTimeframe(pane.tf),
      ema: ws.ema || { enabled: false },
      stochastic: ws.stochastic || { enabled: false },
      open_interest: ws.open_interest || { enabled: false },
      liquidity: ws.liquidity || { enabled: false },
      allow_stale: !!(opts && opts.allowStale),
    };
    const phaseDecision = mcLoadDiagEmitPhaseADecision(pane, opts || {}, range, gen);
    const phaseFallback = phaseDecision.fallback_reason;
    const phaseA = phaseDecision.decision === "A"
      ? {
        from: phaseDecision.phase_a_from,
        to: phaseDecision.phase_a_to,
        limit: phaseDecision.phase_a_effective_limit,
      }
      : null;
    if (phaseA) {
      reqBody.from = phaseA.from;
      reqBody.to = phaseA.to;
      reqBody.limit = phaseA.limit;
      pane._mcLoadPhaseA = true;
      pane._mcLoadAwaitingHistoryB = true;
      mcLoadDiagEmit("mc_load_phase_a_begin", {
        pane: paneId,
        limit: phaseA.limit,
        from: phaseA.from,
        to: phaseA.to,
        timing_key: "mc_load_phase_a_begin",
      });
    } else {
      pane._mcLoadPhaseA = false;
      if (range.from != null) reqBody.from = range.from;
      if (range.to != null) reqBody.to = range.to;
      if (opts && opts._historyPhaseB && range.limit != null) reqBody.limit = range.limit;
    }
    mcLoadDiagTrackPhaseRun(pane, opts || {}, phaseA, phaseFallback, gen, reqBody);
    if (
      state.liquidityLocationAsOf &&
      ws.liquidity &&
      ws.liquidity.enabled !== false &&
      ($("researchIndLld") || {}).checked
    ) {
      reqBody.liquidity_location_as_of = state.liquidityLocationAsOf;
    }
    const statusEl = paneStatusEl(pane);
    if (statusEl) {
      if (opts && opts._historyPhaseB) setPaneHistoryBackfillStatus(pane);
      else statusEl.textContent = "loading…";
    }
    mcLoadDiagEmit("load_started", {
      pane: paneId,
      symbol: sym,
      timeframe: pane.tf,
      gen: gen,
      phase: phaseA ? "A" : (opts && opts._historyPhaseB ? "B" : "full"),
      sourceAction: (opts && opts.sourceAction) || "pane-load",
    });
    let packed;
    try {
      packed = await sendJson("/api/research/pane", "POST", reqBody, {
      sourceAction: (opts && opts.sourceAction) || "pane-load",
      pane: paneId,
      timeframe: pane.tf,
      mcLoadPhase: phaseA ? "A" : (opts && opts._historyPhaseB ? "B" : "full"),
      mcLoadReqLimit: reqBody.limit,
      mcLoadHistoryWeeks: mcLoadHistoryWeeks(),
      signal: (opts && opts.signal) || (state.loadAbort && state.loadAbort.signal),
    });
    } catch (err) {
      if (opts && opts._historyPhaseB) pane._historyPhaseBInflight = false;
      if (err && err.name === "AbortError") {
        mcLoadDiagCompletePaneRequest(
          window.__MC_LOAD_DIAG__ && window.__MC_LOAD_DIAG__.getLatest
            ? window.__MC_LOAD_DIAG__.getLatest()
            : null,
          { request_completion_status: "aborted" }
        );
        discardPaneLoadResult(pane, paneId, owner);
        return;
      }
      mcLoadDiagCompletePaneRequest(
        window.__MC_LOAD_DIAG__ && window.__MC_LOAD_DIAG__.getLatest
          ? window.__MC_LOAD_DIAG__.getLatest()
          : null,
        { request_completion_status: "failed" }
      );
      setPaneLoadHttpError(pane, paneGen, gen, owner, err);
      throw err;
    }
    if (exitSupersededPaneLoad(pane, paneId, owner, paneGen, gen, reqReplayGen)) {
      if (opts && opts._historyPhaseB) pane._historyPhaseBInflight = false;
      return;
    }
    if (packed.timeframe && packed.timeframe !== pane.tf) {
      discardPaneLoadResult(pane, paneId, owner);
      return;
    }
    mcLoadDiagEmit("chart_iframe_ready_wait_begin", { pane: paneId });
    await whenReady(pane, 8000);
    mcLoadDiagEmit("chart_iframe_ready_wait_end", { pane: paneId, ready: !!api(pane) });
    if (exitSupersededPaneLoad(pane, paneId, owner, paneGen, gen, reqReplayGen)) return;
    const bundleOpts = {
      indicatorsOnly: !!(opts && opts.indicatorsOnly),
      // GO TO: never restore the previous live logical range onto a much longer
      // series (looks like the chart was "squeezed"). Jump sets the camera after.
      preserveView: !!(opts && opts.preserveView) || (isHistoricalReplay() && !(opts && opts.jumpToUnix != null)),
      preserveViewTime: !!(opts && opts._historyPhaseB),
      skipDefaultView: !!(opts && opts.jumpToUnix != null) || isHistoricalReplay(),
      skipEmaRangeRestore: !!(opts && opts.jumpToUnix != null) || isHistoricalReplay() ||
        !!(opts && opts.skipEmaRangeRestore) || !!(opts && opts._historyPhaseB),
    };
    if (opts && opts._historyPhaseB) {
      mcLoadDiagEmaSeriesSnapshot(pane, null, "before_phase_b_apply");
    }
    const viewportSnapshot = (opts && opts._historyPhaseB) ? capturePaneViewportSnapshot(pane) : null;
    try {
      applyPaneBundle(pane, packed, Object.assign({}, bundleOpts, {
        _historyPhaseB: !!(opts && opts._historyPhaseB),
        viewportSnapshot: viewportSnapshot,
      }));
      if (opts && opts._historyPhaseB) {
        pane._mcLoadAwaitingHistoryB = false;
      }
    } catch (applyErr) {
      if (opts && opts._historyPhaseB) pane._historyPhaseBInflight = false;
      if (paneLoadOwnerIsCurrent(pane, owner) && !paneLoadGenerationStale(pane, paneGen, gen, reqReplayGen)) {
        logPaneLoadFailure(paneId, pane, owner, applyErr, "applyPaneBundle");
        setPaneLoadApplyError(pane, paneGen, gen, owner, applyErr);
      }
      return;
    }
    let paneLoadReleasedEarly = false;
    if (!(opts && opts.indicatorsOnly)) {
      const deferPost = mcLoadPostLoadDeferred(opts || {}, phaseA);
      if (deferPost) {
        applyPaneFormingFromPacked(pane, packed);
        if (!exitSupersededPaneLoad(pane, paneId, owner, paneGen, gen, reqReplayGen)) {
          seedLiveViewportForPane(pane, opts);
        }
        mcLoadDiagEmit("first_candles_owner_release", {
          pane: paneId,
          phase: pane._mcLoadPhaseA ? "A" : "full",
          effective_fast_first: !!pane._mcLoadPhaseA,
          phase_executed: pane._mcLoadPhaseA ? "A" : "full",
          timing_key: "first_candles_owner_release",
        });
        releasePaneLoadOwner(pane, owner);
        paneLoadReleasedEarly = true;
        void runPaneDeferredPostLoad(pane, paneId, gen, paneGen, reqReplayGen, opts || {});
        if (pane._mcLoadPhaseA) {
          schedulePaneHistoryPhaseB(paneId, gen, reqReplayGen);
        }
      } else {
        try {
          mcLoadDiagEmit("ensure_pane_caught_up_begin", { pane: paneId });
          await ensurePaneCaughtUp(pane, { gen: gen, paneGen: paneGen, indicatorsOnly: false });
          mcLoadDiagEmit("ensure_pane_caught_up_end", { pane: paneId });
          if (!exitSupersededPaneLoad(pane, paneId, owner, paneGen, gen, reqReplayGen)) {
            seedLiveViewportForPane(pane, opts);
          }
          const emaSkip = mcLoadSkipEmaCatchUpAfterPaneBundle(pane, opts || {});
          const emaStale = paneEmaStaleVsCandles(pane, { afterPaneBundle: true });
          mcLoadDiagEmit("ema_catch_up_decision", {
            stale: emaStale,
            skipped: emaSkip.skip,
            skip_reason: emaSkip.reason,
            source_action: "ema-post-catch-up",
            timing_key: "ema_catch_up_decision",
          });
          mcLoadDiagPushPhaseDecision({
            kind: "ema_post_catch_up",
            stale: emaStale,
            skipped: emaSkip.skip,
            skip_reason: emaSkip.reason,
            source_action: (opts && opts.sourceAction) || "pane-load",
          });
          if (!emaSkip.skip && emaStale) {
            await refreshPaneEmaOverlays(pane, {
              gen: gen,
              sourceAction: "ema-post-catch-up",
              afterHistoryPhaseB: !!(opts && opts._historyPhaseB),
            });
          }
        } catch (err) {
          if (!(err && err.name === "AbortError")) {
            try { console.warn("[research] pane gap-backfill", err); } catch (e) { /* ignore */ }
          }
        }
      }
    }
    if (pane.tf === "15m") {
      if (scannerPoolsCommonEnabled()) {
        void refreshScannerCommonPools(pane, { gen, signal: opts && opts.signal }).catch(function (err) {
          if (!(err && err.name === "AbortError")) {
            try { console.warn("[research] scanner-common pools", err); } catch (e) { /* ignore */ }
          }
        });
      } else {
        syncOverlays(pane, stripScannerCommonOverlays(pane.pendingOverlays || []));
      }
      if (causalLldLandscapeEnabled()) {
        void refreshCausalLldLandscape(pane, { gen, signal: opts && opts.signal }).catch(function (err) {
          if (!(err && err.name === "AbortError")) {
            try { console.warn("[research] causal-lld landscape", err); } catch (e) { /* ignore */ }
          }
        });
      } else if (SC_HELPERS) {
        syncOverlays(pane, SC_HELPERS.stripCausalLldLandscapeOverlays(pane.pendingOverlays || []));
      }
    }
    if (paneSupportsLiveMicroLldV2(pane)) {
      void refreshLiveMicroLldV2(pane, { gen, signal: opts && opts.signal }).catch(function (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] live-micro-lld-v2", err); } catch (e) { /* ignore */ }
        }
      });
    }
    if (paneSupportsLiveMicroLldV2ChTest(pane)) {
      void refreshLiveMicroLldV2ChTest(pane, { gen, signal: opts && opts.signal }).catch(function (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] live-micro-lld-v2-ch-test", err); } catch (e) { /* ignore */ }
        }
      });
    }
    if (paneSupportsHistoricalLmv2(pane) && historicalLmv2PoolsEnabled() && !exactOriginDensityEnabled()) {
      void refreshHistoricalLmv2(pane, { gen, signal: opts && opts.signal }).catch(function (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] historical-lmv2", err); } catch (e) { /* ignore */ }
        }
      });
    }
    if (exitSupersededPaneLoad(pane, paneId, owner, paneGen, gen, reqReplayGen)) return;
    // Soft follow-lock only — do not yank visible range here (GO TO jump owns the camera).
    if (!(opts && opts.jumpToUnix != null)) {
      enforceReplayViewOnAllPanes();
    } else {
      lockReplayViewOnAllPanes(state.replayWindow);
    }
    if (packed.liquidity_location_as_of) {
      state.liquidityLocationAsOf = packed.liquidity_location_as_of;
    } else if ((opts && opts.sourceAction) === "lld-asof-clear") {
      state.liquidityLocationAsOf = null;
    }
    updateLldAsOfHint(packed.liquidity_location_as_of || null);
    // Geladen UTC must reflect actual candles on the pane — not the request
    // window and not indicator-only refreshes (those must not shrink History).
    if (!(opts && opts.indicatorsOnly)) {
      const candleRows = (pane.pendingData && pane.pendingData.candles) || packed.candles || [];
      const times = candleRows.map(function (c) { return Number(c.time); }).filter(Number.isFinite);
      if (times.length) {
        const mm = minMaxUnixSeconds(times);
        if (mm) {
          state.history.loadedFrom = mm.min;
          state.history.loadedTo = mm.max;
          updateHistoryHint({ from: state.history.loadedFrom, to: state.history.loadedTo });
        }
      }
    }
    if (
      force &&
      !(opts && opts.jumpToUnix != null) &&
      (opts && opts.sourceAction) !== "go-to" &&
      !(opts && opts.indicatorsOnly) &&
      !(opts && opts._historyPhaseB) &&
      !pane._mcLoadPhaseA &&
      !pane._mcLoadAwaitingHistoryB
    ) {
      const ready = api(pane);
      if (ready && ready.resetView) ready.resetView();
    }
    // Stamp live tip (skipped when already applied on fast-first deferred path).
    if (!historyBlocksLive() && !paneLoadReleasedEarly) {
      applyPaneFormingFromPacked(pane, packed);
    }
    scheduleVolumeProfile(pane);
    scheduleOpi(pane);
    scheduleOrderbookProfile(pane);
    scheduleOrderbookLevels(pane);
    scheduleTradeBubbles(pane);
    scheduleBtD23SetupScanner(pane);
    scheduleBtD26DynamicSelector(pane);
    scheduleBtD46Chronological(pane);
    if (
      exactOriginEnabledForPane(pane) &&
      window.PD1ExactOriginResearch &&
      PD1ExactOriginResearch.paneSupports(pane) &&
      !(isMultiManualMode() && opts && opts.sourceAction === "multi-boot") &&
      !exitSupersededPaneLoad(pane, paneId, owner, paneGen, gen, reqReplayGen)
    ) {
      const chartApi = api(pane);
      if (chartApi && chartApi.layoutOverlays) chartApi.layoutOverlays();
      const exactOriginRun = function () {
        return PD1ExactOriginResearch.refreshPane(pane, { force: !!(opts && opts.force) });
      };
      if (paneLoadReleasedEarly) {
        mcLoadDiagEmit("exact_origin_refresh_begin", { pane: paneId, deferred_async: true });
        void exactOriginRun().then(function () {
          mcLoadDiagEmit("exact_origin_refresh_end", { pane: paneId, deferred_async: true });
        }).catch(function (err) {
          if (!(err && err.name === "AbortError")) {
            try { console.warn("[research] exact-origin pane load", err); } catch (e) { /* ignore */ }
          }
        });
      } else {
        try {
          mcLoadDiagEmit("exact_origin_refresh_begin", { pane: paneId });
          await exactOriginRun();
          mcLoadDiagEmit("exact_origin_refresh_end", { pane: paneId });
        } catch (err) {
          if (!(err && err.name === "AbortError")) {
            try { console.warn("[research] exact-origin pane load", err); } catch (e) { /* ignore */ }
          }
        }
      }
    }
    mcLoadDiagEmit("all_optional_layers_scheduled", { pane: paneId });
    if (!paneLoadReleasedEarly) {
      releasePaneLoadOwner(pane, owner);
    }
    if (opts && opts._historyPhaseB) pane._historyPhaseBInflight = false;
    if (opts && opts._historyPhaseB && packed) {
      mcLoadDiagEmaSeriesSnapshot(pane, packed, "after_phase_b");
      clearStaleGotoNavCenterAfterLiveLoad(pane);
      const emaStillStale = paneEmaStaleVsCandles(pane, { afterPaneBundle: true });
      mcLoadDiagEmit("mc_load_phase_b_complete", {
        pane: paneId,
        count: (pane.pendingData && pane.pendingData.candles || []).length,
        ema_stale: emaStillStale,
        timing_key: "mc_load_phase_b_complete",
      });
      mcLoadDiagCompletePaneRequest(
        window.__MC_LOAD_DIAG__ && window.__MC_LOAD_DIAG__.getLatest
          ? window.__MC_LOAD_DIAG__.getLatest()
          : null,
        {
          phase_executed: "B",
          request_completion_status: emaStillStale ? "completed_ema_stale" : "completed",
          phase_b_candle_count: (pane.pendingData && pane.pendingData.candles || []).length,
          ema_stale: emaStillStale,
        }
      );
    }
    if (mcLoadDiagOn() && window.__MC_LOAD_DIAG__.getLatest && packed && !(opts && opts._historyPhaseB)) {
      const latestDiag = window.__MC_LOAD_DIAG__.getLatest();
      if (latestDiag && pane._mcLoadPhaseA) {
        mcLoadDiagCompletePaneRequest(latestDiag, {
          phase_executed: "A",
          request_completion_status: "completed",
          phase_a_candle_count: Array.isArray(packed.candles) ? packed.candles.length : null,
        });
      } else if (latestDiag) {
        mcLoadDiagCompletePaneRequest(latestDiag, {
          phase_executed: "full",
          effective_fast_first: false,
          request_completion_status: "completed",
        });
      }
    }
    const wasPhaseA = !!pane._mcLoadPhaseA;
    pane._mcLoadPhaseA = false;
    if (mcLoadShouldFinalizePaneView(pane, opts || {}, wasPhaseA)) {
      scheduleFinalPaneViewReset(pane, paneId, gen, paneGen, reqReplayGen, opts || {});
    }
    if (window.__MC_LOAD_DIAG__ && window.__MC_LOAD_DIAG__.getLatest && packed) {
      const latest = window.__MC_LOAD_DIAG__.getLatest();
      if (latest) {
        latest.candle_count = Array.isArray(packed.candles) ? packed.candles.length : null;
        if (opts && opts._historyPhaseB) {
          latest.history_phase_b_count = latest.candle_count;
        } else if (wasPhaseA) {
          latest.initial_fast_count = latest.candle_count;
        }
      }
    }
  }

  async function refreshIndicatorsVisible(sourceAction) {
    await mapLimit(visibleIds(), PANE_HTTP_LIMIT, function (pid) {
      return loadPane(pid, {
        allowStale: true,
        indicatorsOnly: true,
        sourceAction: sourceAction || "indicator-apply",
      });
    });
    if (scannerPoolsCommonEnabled()) {
      try {
        await refreshScannerCommonPools();
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] scanner-common after indicators", err); } catch (e) { /* ignore */ }
        }
      }
    }
    if (causalLldLandscapeEnabled()) {
      try {
        await refreshCausalLldLandscape(null, { force: true });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] causal-lld after indicators", err); } catch (e) { /* ignore */ }
        }
      }
    }
    if (liveMicroLldV2Enabled()) {
      try {
        await refreshLiveMicroLldV2(null, { force: true });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] live-micro-lld-v2 after indicators", err); } catch (e) { /* ignore */ }
        }
      }
    }
    if (liveMicroLldV2ChTestEnabled()) {
      try {
        await refreshLiveMicroLldV2ChTest(null, { force: true });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] live-micro-lld-v2-ch-test after indicators", err); } catch (e) { /* ignore */ }
        }
      }
    }
    if (historicalLmv2PoolsEnabled()) {
      try {
        await refreshHistoricalLmv2(null, { force: true });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] historical-lmv2 after indicators", err); } catch (e) { /* ignore */ }
        }
      }
    }
    if (exactOriginDensityEnabled() && window.PD1ExactOriginResearch) {
      try {
        await PD1ExactOriginResearch.refreshAll({ force: true });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] exact-origin after indicators", err); } catch (e) { /* ignore */ }
        }
      }
    }
  }

  var _HLM_HLINE_PRICE_ACTIONS = { hedge_open_50: 1, hedge_close_25: 1, re_hedge_50: 1 };

  /* P283_BEGIN */
  function p283PartialTpTrace(stage, overlays, identity, previous) {
    try {
      if (!window.HlmExecutionTrace ||
          !window.HlmExecutionTrace.isActive()) return;

      function collect(items) {
        const result = [];
        (items || []).forEach(function (o) {
          if (!o) return;
          const m = o.metadata || {};
          const oid = String(o.id || o.overlay_id || "");

          if (m.hedge_action !== "hedge_close_25" &&
              m.hlm_exit_kind !== "hedge_close_25_real" &&
              oid.indexOf("hedge_close_25_real") < 0) return;

          result.push({
            overlay_id: oid,
            symbol: o.symbol || null,
            drawing_id: m.drawing_id || m.sim_drawing_id || null,
            order_id: m.order_id || m.exchange_order_id ||
                      m.hlm_exchange_order_id || null,
            live_line_ref: m.live_line_ref || null,
            hedge_setup_id: m.hedge_setup_id || null,
            owner: m.owner || null,
            hedge_action: m.hedge_action || null,
            hlm_exit_kind: m.hlm_exit_kind || null,
            execution_status: m.execution_status || null,
            price: o.price,
            locked: m.locked,
            draggable: m.draggable,
            visible: o.visible
          });
        });
        return result;
      }

      const rows = collect(overlays);
      const prior = collect(previous);

      if (!rows.length && !prior.length &&
          !(identity && identity.force)) return;

      const idn = window.__HLM_REAL_SESSION_IDENTITY || {};

      hlmOverlayDeliveryTrace(
        "hlm_overlay_sync_operation",
        Object.assign({
          diagnostic: "P28.3",
          p283_stage: stage,
          trade_generation: idn.trade_generation,
          live_setup_id: idn.live_setup_id,
          observed_at_ms: Date.now(),
          partial_tp_count: rows.length,
          partial_tp_rows: rows.slice(0, 64),
          previous_partial_tp_count: prior.length,
          previous_partial_tp_rows: prior.slice(0, 64),
          truncated: rows.length > 64 || prior.length > 64
        }, identity || {})
      );
    } catch (_) {
      /* Passive diagnostics only. */
    }
  }
  /* P283_END */
  function hlmHlinePriceTraceRows(overlays, limit) {
    limit = limit == null ? 6 : limit;
    const rows = [];
    (overlays || []).forEach(function (ov) {
      if (rows.length >= limit || !ov) return;
      const m = ov.metadata || {};
      const ha = m.hedge_action;
      const did = m.drawing_id || m.sim_drawing_id;
      const oid = String(ov.id || "");
      const relevant =
        !!_HLM_HLINE_PRICE_ACTIONS[ha] ||
        (did && String(did).indexOf("d-") === 0) ||
        oid.indexOf("d-") === 0;
      if (!relevant) return;
      rows.push({
        overlay_id: ov.id,
        drawing_id: did || null,
        hedge_action: ha || null,
        price: ov.price != null ? ov.price : ov.end_price,
        axis_price_label: ov.axis_price_label != null ? ov.axis_price_label : null,
        hlm_exit_kind: m.hlm_exit_kind || null,
      });
    });
    return rows;
  }

  function hlmChartPriceDiagEmit(eventType, payload) {
    try {
      if (!window.HlmExecutionTrace || !window.HlmExecutionTrace.isActive || !window.HlmExecutionTrace.isActive()) {
        return;
      }
      window.HlmExecutionTrace.emit("hlm_chart_price", eventType, payload || {});
    } catch (e) {
      /* passive observability */
    }
  }

  function hlmOverlayMergePriceDiag(sym, paneId, fetchGen, mergeStep, overlays, pendingOverlays) {
    const rows = hlmHlinePriceTraceRows(overlays);
    const pendingRows = hlmHlinePriceTraceRows(pendingOverlays);
    if (!rows.length && !pendingRows.length) return;
    hlmOverlayDeliveryTrace("hlm_overlay_merge_snapshot", {
      symbol: sym,
      pane_id: paneId,
      fetch_generation: fetchGen,
      merge_step: mergeStep,
      hlm_hline_prices: rows,
      pending_before_prices: pendingRows,
    });
  }

  function hlmOverlayDeliveryTrace(eventType, payload) {
    try {
      if (!window.HlmExecutionTrace || !window.HlmExecutionTrace.isActive || !window.HlmExecutionTrace.isActive()) {
        return;
      }
      window.HlmExecutionTrace.emit("hlm_overlay", eventType, payload || {});
    } catch (e) {
      /* passive */
    }
  }

  async function loadOverlays(paneId, meta) {
    meta = meta || {};
    const pane = state.panes[paneId];
    const sym = paneSymbol(pane);
    if (!sym) return;
    const fetchGen = hlmOverlayFetchGeneration(sym);
    hlmOverlayDeliveryTrace("hlm_overlay_refresh_dispatched", {
      symbol: sym,
      pane_id: paneId,
      fetch_generation: fetchGen,
      source_action: meta.sourceAction || "overlays",
    });
    const overlayFetchT0 =
      typeof performance !== "undefined" && performance.now ? performance.now() : null;
    const body = await getJson(
      "/api/research/overlays?symbol=" + encodeURIComponent(sym) +
      "&timeframe=" + encodeURIComponent(pane.tf),
      Object.assign({
        sourceAction: "overlays",
        pane: paneId,
        timeframe: pane.tf,
      }, meta)
    );
    const overlayFetchDurationMs =
      overlayFetchT0 != null
        ? Math.round((performance.now() - overlayFetchT0) * 1000) / 1000
        : null;
    /* P283_BEGIN */
    p283PartialTpTrace("frontend_http_response", body.overlays, {
      symbol: sym, pane_id: paneId, fetch_generation: fetchGen
    }, pane.pendingOverlays);
    /* P283_END */
    const responseRows = hlmHlinePriceTraceRows(body.overlays || []);
    if (responseRows.length) {
      hlmOverlayDeliveryTrace("hlm_overlay_response_received", {
        symbol: sym,
        pane_id: paneId,
        fetch_generation: fetchGen,
        source_action: meta.sourceAction || "overlays",
        hlm_hline_prices: responseRows,
      });
    }
    if (meta.symbolClearGen != null && meta.symbolClearGen !== symbolClearGeneration(sym)) {
      hlmOverlayDeliveryTrace("hlm_overlay_refresh_failed", {
        symbol: sym,
        reason: "stale_symbol_clear_generation",
        overlay_update_rejected: true,
        rejection_reason: "stale_symbol_clear_generation",
        duration_ms: overlayFetchDurationMs,
      });
      return;
    }
    let nextOverlays = body.overlays || [];
    hlmOverlayMergePriceDiag(sym, paneId, fetchGen, "after_server_response", nextOverlays, pane.pendingOverlays);
    if (SC_HELPERS) {
      nextOverlays = SC_HELPERS.mergePaneOverlaysPreservingScannerCommon(
        nextOverlays,
        pane.pendingOverlays || [],
        false,
        false,
        false,
        false,
        false,
        exactOriginEnabledForPane(pane)
      );
    }
    if (fetchGen !== hlmOverlayFetchGeneration(sym)) {
      hlmOverlayDeliveryTrace("hlm_overlay_refresh_failed", {
        symbol: sym,
        reason: "stale_fetch_generation",
        expected_generation: fetchGen,
        current_generation: hlmOverlayFetchGeneration(sym),
        overlay_update_rejected: true,
        rejection_reason: "stale_fetch_generation",
        duration_ms: overlayFetchDurationMs,
      });
      return;
    }
    nextOverlays = mergeHlmEntryOverlayExclusivity(
      nextOverlays,
      pane.pendingOverlays || [],
      sym
    );
    nextOverlays = mergeHlmHedgeOverlayExclusivity(nextOverlays, sym);
    /* P283_BEGIN */
    p283PartialTpTrace("frontend_partial_tp_merge_before", nextOverlays, {
      symbol: sym, pane_id: paneId, fetch_generation: fetchGen
    });
    /* P283_END */
    nextOverlays = mergeHlmPartialTpOverlayExclusivity(nextOverlays, sym);
    /* P283_BEGIN */
    p283PartialTpTrace("frontend_partial_tp_merge_after", nextOverlays, {
      symbol: sym, pane_id: paneId, fetch_generation: fetchGen
    }, body.overlays);
    /* P283_END */
    nextOverlays = mergeHlmNativeAmendOverlayAuthority(nextOverlays, sym, pane.pendingOverlays || []);
    hlmOverlayMergePriceDiag(sym, paneId, fetchGen, "after_client_merge", nextOverlays, pane.pendingOverlays);
    syncOverlays(pane, nextOverlays);
    const hlmKinds = {};
    (nextOverlays || []).forEach(function (ov) {
      const m = (ov && ov.metadata) || {};
      const k = m.hlm_exit_kind || m.hedge_action || ov.id || "other";
      hlmKinds[k] = (hlmKinds[k] || 0) + 1;
    });
    hlmOverlayDeliveryTrace("hlm_overlay_refresh_completed", {
      symbol: sym,
      pane_id: paneId,
      fetch_generation: fetchGen,
      overlay_count: (nextOverlays || []).length,
      hlm_exit_kinds: hlmKinds,
      hlm_hline_prices: hlmHlinePriceTraceRows(nextOverlays),
      overlay_sync_invoked: true,
      duration_ms: overlayFetchDurationMs,
    });
    if (
      exactOriginEnabledForPane(pane) &&
      window.PD1ExactOriginResearch &&
      PD1ExactOriginResearch.paneSupports(pane)
    ) {
      const canvasOn =
        PD1ExactOriginResearch.isCanvasPathEnabled &&
        PD1ExactOriginResearch.isCanvasPathEnabled();
      if (canvasOn && repaintExactOriginDensityFromCache(pane)) {
        /* canvas density kept in iframe — do not force CH reload on drawing overlay sync */
      } else {
        const hasEod =
          SC_HELPERS && SC_HELPERS.isExactOriginDensityOverlay
            ? (pane.pendingOverlays || []).some(function (p) {
              return SC_HELPERS.isExactOriginDensityOverlay(p);
            })
            : false;
        if (!hasEod) {
          void PD1ExactOriginResearch.refreshPane(pane, { force: true }).catch(function (err) {
            if (!(err && err.name === "AbortError")) {
              try { console.warn("[research] exact-origin after overlays load", err); } catch (e) { /* ignore */ }
            }
          });
        }
      }
    }
    const chart = api(pane);
    if (chart && body.lld_ema) chart.setLldEma(body.lld_ema);
    if (body.clusters) renderLegend((state.workspace || {}).liquidity, body.clusters);
  }

  async function refreshOverlaysVisible() {
    await mapLimit(visibleIds(), PANE_HTTP_LIMIT, loadOverlays);
  }

  function renderLegend(cfg, clusters) {
    const box = $("trpLldLegend");
    if (!box) return;
    const on = !!(cfg && cfg.enabled);
    box.hidden = !on;
    if (!on) return;
    const sup = $("trpVolSupport");
    const res = $("trpVolResistance");
    sup.innerHTML = "";
    res.innerHTML = "";
    for (let i = 0; i <= 10; i++) {
      const t = i / 10;
      const s = document.createElement("span");
      const r = document.createElement("span");
      s.className = r.className = "trp-vol-cell";
      s.textContent = r.textContent = String(i);
      s.style.background = mix(cfg.support_color || "#228bab", t);
      r.style.background = mix(cfg.resistance_color || "#ec4079", t);
      sup.appendChild(s);
      res.appendChild(r);
    }
    const c = clusters || {};
    $("trpClusterCounts").textContent = cfg.clusters_enabled
      ? ("Cl 3P:" + (c["3"] || 0) + "  4-5P:" + (c["4-5"] || 0) + "  6+:" + (c["6+"] || 0))
      : "";
  }

  function mix(hex, t) {
    const n = hex.replace("#", "");
    const r = parseInt(n.slice(0, 2), 16);
    const g = parseInt(n.slice(2, 4), 16);
    const b = parseInt(n.slice(4, 6), 16);
    return "rgba(" + r + "," + g + "," + b + "," + (0.25 + 0.55 * t).toFixed(2) + ")";
  }

  function stopPoll() {
    state.pollGen += 1;
    if (state.pollTimer) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
    if (state.formingTimer) {
      clearInterval(state.formingTimer);
      state.formingTimer = null;
    }
  }

  function startPoll() {
    if (!state.initialLoadDone) return;
    stopPoll();
    const gen = state.pollGen;
    state.pollTimer = setInterval(function () {
      if (gen !== state.pollGen || !state.initialLoadDone) return;
      if (document.hidden) return;
      pollIncremental(gen);
      refreshLiveBar(false);
    }, POLL_MS);
    state.formingTimer = setInterval(function () {
      if (gen !== state.pollGen || !state.initialLoadDone) return;
      if (document.hidden) return;
      pollForming(gen);
    }, FORMING_MS);
    // Immediate first tick so price moves without waiting for the interval.
    if (!document.hidden) {
      pollForming(gen);
      pollIncremental(gen);
    }
    // Do not re-enable followLive here — pan/zoom stays until Zentrieren.
    if (state.obp && state.obp.enabled) startOrderbookProfileRefresh();
    if (state.obl && state.obl.enabled) startOrderbookLevelsRefresh();
  }

  function formingBarForTf(forming, tfSec, lastCandle) {
    const t1 = Number(forming && forming.time);
    const px = Number(forming && forming.close);
    if (!Number.isFinite(t1) || !Number.isFinite(px) || !tfSec) return null;
    const bucket = Math.floor(t1 / tfSec) * tfSec;
    const fHigh = Number(forming.high);
    const fLow = Number(forming.low);
    const hlFromForming = tfSec <= 60;
    const hi = hlFromForming && Number.isFinite(fHigh) ? fHigh : px;
    const lo = hlFromForming && Number.isFinite(fLow) ? fLow : px;

    if (!lastCandle) {
      const o = Number(forming.open);
      return {
        time: bucket,
        open: Number.isFinite(o) ? o : px,
        high: Math.max(px, hi),
        low: Math.min(px, lo),
        close: px,
      };
    }

    const lastT = Number(lastCandle.time);
    if (!Number.isFinite(lastT)) return null;

    // Normal: extend / update current TF bucket.
    if (lastT === bucket) {
      return {
        time: bucket,
        open: Number(lastCandle.open),
        high: hlFromForming ? Math.max(Number(lastCandle.high), hi, px) : Math.max(Number(lastCandle.high), px),
        low: hlFromForming ? Math.min(Number(lastCandle.low), lo, px) : Math.min(Number(lastCandle.low), px),
        close: px,
      };
    }
    // Gap: CH lags behind forming → open a new tip bucket.
    if (lastT < bucket) {
      const o = Number(lastCandle.close);
      return {
        time: bucket,
        open: Number.isFinite(o) ? o : px,
        high: Math.max(o, hi, px),
        low: Math.min(o, lo, px),
        close: px,
      };
    }
    // Desync: tip is ahead of forming bucket — move close only (no cross-bucket wick merge).
    return {
      time: lastT,
      open: Number(lastCandle.open),
      high: Number(lastCandle.high),
      low: Number(lastCandle.low),
      close: px,
    };
  }

  function postLiveDiag(row) {
    if (!LIVE_DIAG) return;
    try {
      fetch(dashUrl("/api/research/live-diag"), {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(Object.assign({ t: Date.now() }, row || {})),
      }).catch(function () {});
    } catch (e) {}
  }

  function applyFormingToPane(pane, forming) {
    if (isHistoricalReplay()) return false;
    const diag = {
      symbol: state.symbol,
      pane: pane && pane.id,
      tf: pane && pane.tf,
      forming_close: forming && forming.close,
      forming_time: forming && forming.time,
      poll_gen: state.pollGen,
      blocked_history: !!historyBlocksLive(),
    };
    function emit(reason, extra) {
      // Always log failures; throttle successful paints to keep the ring useful.
      if (reason === "painted" || reason === "skipped_unchanged") {
        const now = Date.now();
        const key = "_diagOkAt_" + reason;
        if (pane && now - (pane[key] || 0) < 1500 && reason === "skipped_unchanged") return;
        if (pane && reason === "painted") {
          const closeKey = String(diag.bar_close);
          if (pane._diagPaintClose === closeKey && now - (pane._diagOkAt_painted || 0) < 2000) return;
          pane._diagPaintClose = closeKey;
          pane._diagOkAt_painted = now;
        } else if (pane) {
          pane[key] = now;
        }
      }
      postLiveDiag(Object.assign({}, diag, extra || {}, { reason: reason }));
    }
    if (!pane || !pane.tf) {
      emit("no_pending", { detail: "no_pane" });
      return false;
    }
    if (!pane.pendingData || !(pane.pendingData.candles || []).length) {
      emit("no_pending");
      return false;
    }
    const candles = pane.pendingData.candles;
    const last = candles[candles.length - 1];
    diag.last_time = last && last.time;
    diag.last_close = last && last.close;
    const bar = formingBarForTf(forming, TF_SEC[pane.tf] || 60, last);
    if (!bar) {
      emit("no_pending", { detail: "formingBar_null" });
      return false;
    }
    diag.bar_time = bar.time;
    diag.bar_close = bar.close;
    const prev = candles[candles.length - 1];
    const unchanged = !!(
      prev &&
      Number(prev.time) === Number(bar.time) &&
      Number(prev.open) === Number(bar.open) &&
      Number(prev.high) === Number(bar.high) &&
      Number(prev.low) === Number(bar.low) &&
      Number(prev.close) === Number(bar.close)
    );
    const chart = api(pane);
    if (!chart) {
      emit("no_chart_api", { unchanged: unchanged });
      return false;
    }
    // Paint the series BEFORE mutating pendingData. pendingData === chart lastPayload
    // (same object); pre-mutating made updateFormingBar think OHLC was unchanged and
    // only move the live price line.
    let painted = false;
    let updateOk = null;
    if (chart.updateFormingBar) {
      updateOk = !!chart.updateFormingBar(bar);
      painted = updateOk;
      if (!updateOk) emit("update_false", { unchanged: unchanged });
    } else {
      emit("no_chart_api", { detail: "missing_updateFormingBar" });
    }
    if (!unchanged) {
      if (prev && Number(prev.time) === Number(bar.time)) {
        candles[candles.length - 1] = Object.assign({}, prev, bar);
      } else if (prev && Number(bar.time) > Number(prev.time)) {
        candles.push(bar);
      } else {
        candles[candles.length - 1] = Object.assign({}, prev, bar);
      }
      pane.pendingData.candles = candles;
    }
    // If incremental update is unavailable/rejected, push full tip via setData (throttled).
    if (!painted && chart.setData) {
      const now = Date.now();
      if (now - (pane._lastFormingSetDataAt || 0) >= 400) {
        pane._lastFormingSetDataAt = now;
        chart.setData(pane.pendingData, {
          preserveView: true,
          skipDefaultView: true,
          viewportSnapshot: capturePaneViewportSnapshot(pane),
        });
        painted = true;
        emit("setdata_fallback", { unchanged: unchanged });
      }
    }
    if (painted) {
      emit("painted", { unchanged: unchanged, updateOk: updateOk });
    } else if (unchanged) {
      emit("skipped_unchanged");
    } else {
      emit("update_false", { detail: "unpainted_changed", unchanged: unchanged });
    }
    if (painted || !unchanged) {
      const st = pane.el && pane.el.querySelector(".trp-pane-status");
      if (st) st.textContent = "live " + Number(bar.close);
    }
    if (pane.id === "pane-0" && forming) {
      maybeScheduleOpiOnFinal1m(pane, forming, { source: "applyForming" });
      maybeScheduleMarketActivityOnFinal1m(pane, forming);
    }
    return painted || !unchanged;
  }

  let formingInflight = null;
  let formingWantRestart = false;
  function visiblePaneSymbolsUnique() {
    const out = [];
    const seen = {};
    visibleIds().forEach(function (pid) {
      const sym = paneSymbol(state.panes[pid]);
      if (!sym || seen[sym]) return;
      seen[sym] = true;
      out.push(sym);
    });
    return out;
  }

  async function pollForming(gen) {
    const formingSymbols = isMultiManualMode() ? visiblePaneSymbolsUnique() : (state.symbol ? [state.symbol] : []);
    if (gen !== state.pollGen || !formingSymbols.length || !state.initialLoadDone) return;
    if (isHistoricalReplay()) return;
    if (historyBlocksLive()) {
      postLiveDiag({
        reason: "blocked_history",
        symbol: formingSymbols[0],
        pinned: !!(state.history && state.history.pinned),
        preset: state.history && state.history.preset,
      });
      return;
    }
    if (formingInflight) {
      formingWantRestart = true;
      return;
    }
    formingInflight = true;
    try {
      do {
        formingWantRestart = false;
        for (let si = 0; si < formingSymbols.length; si += 1) {
          const symPoll = formingSymbols[si];
          let formingStatus = 0;
          const body = await fetch(
            "/api/research/forming-bar?symbol=" + encodeURIComponent(symPoll),
            { credentials: "same-origin" }
          ).then(async function (res) {
            formingStatus = res.status;
            const j = await res.json().catch(function () { return null; });
            if (!res.ok) return null;
            return j;
          }).catch(function () { return null; });
          if (gen !== state.pollGen) return;
          if (formingStatus === 401) {
            const now = Date.now();
            if (now - (pollForming._lastAuthDiagAt || 0) >= 3000) {
              pollForming._lastAuthDiagAt = now;
              postLiveDiag({ reason: "auth_401", symbol: symPoll, status: 401 });
            }
            continue;
          }
          const forming = body && body.forming;
          if (!forming) {
            postLiveDiag({ reason: "no_forming", symbol: symPoll, status: formingStatus });
            continue;
          }
          visibleIds().forEach(function (pid) {
            const pane = state.panes[pid];
            if (!pane || paneSymbol(pane) !== symPoll) return;
            applyFormingToPane(pane, forming);
          });
        }
      } while (formingWantRestart && gen === state.pollGen);
    } finally {
      formingInflight = null;
    }
  }

  async function pollIncremental(gen) {
    const canPoll = isMultiManualMode() ? visiblePaneSymbolsUnique().length > 0 : !!state.symbol;
    if (gen !== state.pollGen || !canPoll || !state.initialLoadDone) return;
    if (isHistoricalReplay()) return;
    try {
      await mapLimit(visibleIds(), PANE_HTTP_LIMIT, function (pid) {
        return pollPane(pid, gen);
      });
    } catch (err) {
      if (gen !== state.pollGen) return;
      setStatus(String(err.message || err), "error");
    }
  }

  async function pollPane(paneId, gen) {
    const pane = state.panes[paneId];
    const sym = paneSymbol(pane);
    if (!pane || !sym) return;
    if (gen !== state.pollGen) return;
    if (historyBlocksLive()) return;
    const last = lastClosedBarTime(pane);
    if (last == null || !pane.pendingData) return;
    const pollLimit = pollLimitForPaneLag(pane);
    let url = "/api/research/candles?symbol=" + encodeURIComponent(sym) +
      "&timeframe=" + encodeURIComponent(pane.tf) + "&from=" + last + "&limit=" + pollLimit;
    const packed = await getJson(url, {
      sourceAction: pollLimit > 50 ? "poll-gap" : "poll",
      pane: paneId,
      timeframe: pane.tf,
      start: last,
    });
    if (gen !== state.pollGen || paneSymbol(pane) !== sym) return;
    const incoming = packed.candles || [];
    if (!incoming.length) return;
    const nextClosedFp = (function () {
      const byTime = {};
      (pane.pendingData.candles || []).forEach(function (c) { byTime[c.time] = c; });
      incoming.forEach(function (c) { byTime[c.time] = c; });
      const merged = Object.keys(byTime).map(Number).sort(function (a, b) { return a - b; })
        .map(function (t) { return byTime[t]; });
      return closedCandleFingerprint(merged, pane.tf);
    })();
    if (nextClosedFp === pane.closedFp) {
      if (packed.live_tip && packed.forming) applyFormingToPane(pane, packed.forming);
      return;
    }
    mergePollCandlesIntoPane(pane, incoming, packed);
    if (!packed.forming) {
      try {
        const formingBody = await getJson(
          "/api/research/forming-bar?symbol=" + encodeURIComponent(sym),
          { sourceAction: "forming-after-poll", silent: true }
        );
        if (gen === state.pollGen && formingBody && formingBody.forming) {
          applyFormingToPane(pane, formingBody.forming);
        }
      } catch (e) {}
    }
  }

  async function refreshLiveBar(ensure) {
    if (isHistoricalReplay()) return;
    if (!state.symbol) return;
    const q = ensure ? "&ensure=true" : "&ensure=false";
    const body = await getJson(
      "/api/research/live-status?symbol=" + encodeURIComponent(state.symbol) + q
    );
    state.liveStatus = body;
    const ui = body.ui_status || body.status || "HISTORICAL";
    setChip("researchUiStatusChip",
      ui === "LIVE_NOT_AVAILABLE" ? "LIVE NOT AVAILABLE"
        : ui === "UNAVAILABLE" ? "COLLECTOR UNAVAILABLE"
        : ui
    );
    setChip("researchCollectorChip", body.collector_state || "–");
    setChip("researchSymbolStateChip", body.symbol_state || body.live_capability || "–");
    $("researchLiveDetail").textContent = body.detail || body.message || "–";
    if (ui === "UNAVAILABLE") setStatus("COLLECTOR UNAVAILABLE · History " + state.symbol, "empty");
    else if (ui === "LIVE_NOT_AVAILABLE") setStatus("LIVE NOT AVAILABLE · History " + state.symbol);
  }

  async function switchSymbol(symbol) {
    const next = String(symbol || "").trim().toUpperCase();
    if (!next) return;
    if (state.loadAbort) {
      try { state.loadAbort.abort(); } catch (e) {}
    }
    stopPoll();
    state.initialLoadDone = false;
    const gen = ++state.loadGen;
    state.loadAbort = (typeof AbortController !== "undefined") ? new AbortController() : null;
    state.symbol = next;
    mcLoadDiagEmit("symbol_selected", { symbol: next, load_gen: gen });
    state.gotoNavViewCenterTs = null;
    state.gotoNavTargetTs = null;
    state.scannerCommonCache = {};
    state.causalLldCache = {};
    state.liveMicroLldV2Cache = {};
    try { localStorage.setItem(SYMBOL_KEY, next); } catch (e) {}
    if (exactOriginDensityEnabled() && window.PD1ExactOriginResearch && PD1ExactOriginResearch.onSymbolSwitch) {
      PD1ExactOriginResearch.onSymbolSwitch();
    }
    const sel = $("researchSymbol");
    if (sel && sel.value !== next) sel.value = next;
    PANE_IDS.forEach(function (pid) {
      const pane = state.panes[pid];
      if (!pane) return;
      const symEl = pane.el.querySelector(".trp-pane-symbol");
      if (symEl && symEl.tagName !== "SELECT") symEl.textContent = next;
      pane.overlayPayloads = {};
      pane.pendingOverlays = [];
      pane.pendingData = null;
      pane.candleFp = null;
      pane.lastTimes = new Set();
      pane.paneGen += 1;
      const chart = api(pane);
      if (chart && chart.clearOverlays) chart.clearOverlays();
      clearPaneVolumeProfile(pane);
      clearPaneOpi(pane);
      clearPaneMarketActivity(pane);
      clearPaneOrderbookProfile(pane);
      clearPaneOrderbookLevels(pane);
    });
    if (state.obl && state.obl.enabled && isOb1000Mode()) {
      stopOb1000Lease().then(function () {
        if (state.symbol === next && isOb1000Mode()) {
          ensureOb1000Lease(next).then(function () { startOb1000Heartbeat(); });
        }
      });
    }
    if (state.overlayTest) {
      applyWorkspace(await sendJson("/api/research/overlay-test", "POST", { enabled: true, symbol: next }, {
        sourceAction: "overlay-test",
      }));
    }
    if (gen !== state.loadGen) return;
    await mapLimit(visibleIds(), PANE_HTTP_LIMIT, function (pid) {
      return loadPane(pid, { force: true, gen: gen, sourceAction: "symbol-switch" });
    });
    if (gen !== state.loadGen) return;
    await refreshLiveBar(true);
    if (gen !== state.loadGen) return;
    state.initialLoadDone = true;
    state.phase = "INTERACTION_READY";
    startPoll();
    if (state.opi && state.opi.enabled && !isMultiManualMode()) {
      scheduleOpi(state.panes["pane-0"]);
    }
    if (state.marketActivity && state.marketActivity.enabled && !isMultiManualMode()) {
      scheduleMarketActivity(state.panes["pane-0"]);
    }
  }

  async function switchPaneSymbol(paneId, symbol) {
    const pane = state.panes[paneId];
    const next = String(symbol || "").trim().toUpperCase();
    if (!pane || !next || pane.symbol === next) return;
    pane.symbol = next;
    persistPaneSymbols();
    const symSel = pane.el.querySelector(".trp-pane-symbol-select");
    if (symSel && symSel.value !== next) symSel.value = next;
    pane.overlayPayloads = {};
    pane.pendingOverlays = [];
    pane.pendingData = null;
    pane.candleFp = null;
    pane.lastTimes = new Set();
    pane.paneGen += 1;
    pane._oblHadLive = false;
    pane._oblPaintSig = null;
    const chart = api(pane);
    if (chart && chart.clearOverlays) chart.clearOverlays();
    clearPaneVolumeProfile(pane);
    clearPaneOrderbookProfile(pane);
    clearPaneOrderbookLevels(pane);
    if (state.obl && (state.obl.enabled || isMultiManualMode()) && isOnDemandBookMode()) {
      await stopOb1000Lease(pane);
      await ensureOb1000Lease(next, { force: true }, pane);
      startOb1000Heartbeat();
    }
    syncFocusSymbolFromPane(pane);
    if (exactOriginEnabledForPane(pane) && window.PD1ExactOriginResearch && PD1ExactOriginResearch.onPaneSymbolChange) {
      PD1ExactOriginResearch.onPaneSymbolChange(pane);
    }
    const gen = state.loadGen;
    await loadPane(paneId, { force: true, gen: gen, sourceAction: "pane-symbol-switch" });
    scheduleOrderbookLevels(pane);
  }

  function symbolHasPoolData(sym) {
    return !!POOL_DATA_SYMBOLS[String(sym || "").toUpperCase()];
  }

  function compareSymbolNames(a, b) {
    const ap = symbolHasPoolData(a) ? 0 : 1;
    const bp = symbolHasPoolData(b) ? 0 : 1;
    if (ap !== bp) return ap - bp;
    return a < b ? -1 : a > b ? 1 : 0;
  }

  function symbolMenuLabel(sym, row) {
    const name = String(sym || "").toUpperCase();
    if (symbolHasPoolData(name)) return name + " · pools";
    if (row && row.collector_configured) return name + " · live";
    return name;
  }

  function fillPaneSymbolSelects(names) {
    if (!isMultiManualMode()) return;
    const list = (names || []).slice().sort(compareSymbolNames);
    PANE_IDS.forEach(function (pid) {
      const pane = state.panes[pid];
      if (!pane) return;
      const sel = pane.el.querySelector(".trp-pane-symbol-select");
      if (!sel) return;
      sel.innerHTML = "";
      list.forEach(function (sym) {
        const opt = document.createElement("option");
        opt.value = sym;
        opt.textContent = symbolMenuLabel(sym);
        sel.appendChild(opt);
      });
      if (pane.symbol && list.indexOf(pane.symbol) >= 0) sel.value = pane.symbol;
      else if (list.length) {
        pane.symbol = list.indexOf(DEFAULT_PANE_SYMBOLS[pid]) >= 0 ? DEFAULT_PANE_SYMBOLS[pid] : list[0];
        sel.value = pane.symbol;
      }
      if (!sel._multiSymBound) {
        sel._multiSymBound = true;
        sel.addEventListener("change", function () {
          switchPaneSymbol(pid, sel.value).catch(function (err) {
            setStatus("Symbol-Wechsel fehlgeschlagen: " + (err.message || err), "error");
          });
        });
      }
    });
    persistPaneSymbols();
  }

  function applyMultiManualChrome() {
    if (!isMultiManualMode()) {
      clearMultiManualChrome();
      return;
    }
    document.body.classList.add("research-multi-manual");
    state.layout = "4";
    const toolbar = $("trpToolbar");
    if (toolbar) toolbar.classList.add("trp-toolbar-multi-manual");
    const symWrap = $("researchSymbol");
    const symLabel = $("researchSymbolLabel");
    if (symLabel) symLabel.style.display = "none";
    if (symWrap) symWrap.style.display = "none";
    const layouts = $("trpLayouts");
    if (layouts) layouts.style.display = "none";
    const titleSub = document.querySelector(".trp-app-sub");
    if (titleSub) titleSub.textContent = "Multi 4× · Manual Trading · UTC";
    const titleMain = document.querySelector(".trp-app-title");
    if (titleMain) titleMain.textContent = "Research Multi-Chart";
    updateMultiTradingGuard();
    updateViewModeButtons();
  }

  function bindViewModeToggle() {
    const group = $("researchViewMode");
    if (!group) return;
    updateViewModeButtons();
    group.querySelectorAll(".trp-view-mode-btn").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const next = btn.dataset.view === "multi" ? "multi" : "single";
        if ((next === "multi") === isMultiManualMode()) return;
        try { localStorage.setItem(VIEW_MODE_KEY, next); } catch (e) { /* ignore */ }
        let url = "/live-charts/research?view=" + encodeURIComponent(next);
        window.location.assign(url);
      });
    });
    const gridFsBtn = $("researchMultiGridFsBtn");
    if (gridFsBtn) {
      gridFsBtn.addEventListener("click", function () {
        if (isMultiManualMode()) setMultiGridFs(!isMultiGridFs());
      });
    }
    const gridFsExit = $("researchMultiGridFsExit");
    if (gridFsExit) gridFsExit.addEventListener("click", function () { setMultiGridFs(false); });
  }

  async function hydrateResearchWorkspaceFromServer() {
    try {
      applyWorkspace(await getJson("/api/research/workspace"));
    } catch (err) {
      setStatus(String(err.message || err), "error");
    }
    state.vp = Object.assign(
      defaultVolumeProfile(),
      (state.workspace && state.workspace.volume_profile) || {},
      readStoredVolumeProfile()
    );
    fillVolumeProfileControls();
    state.obp = Object.assign(
      defaultOrderbookProfile(),
      (state.workspace && state.workspace.orderbook_profile) || {},
      readStoredOrderbookProfile()
    );
    fillOrderbookProfileControls();
    state.obl = Object.assign(
      defaultOrderbookLevels(),
      (state.workspace && state.workspace.orderbook_levels) || {},
      readStoredOrderbookLevels()
    );
    if (state.obl.enabled) state.obl.depth = 0;
    fillOrderbookLevelsControls();
    state.ptb = normalizeTradeBubbles(readStoredTradeBubbles());
    fillTradeBubblesControls();
  }

  async function bootMultiManual(names) {
    await hydrateResearchWorkspaceFromServer();
    state.obl.enabled = true;
    state.obl.depth = 0;
    applyOrderbookLevelsSettings(state.obl, true);
    applyLayout("4", true);
    fillPaneSymbolSelects(names);
    state.symbol = paneSymbol(state.panes["pane-0"]) || names[0] || "";
    if ($("researchSymbol") && state.symbol) $("researchSymbol").value = state.symbol;
    PANE_IDS.forEach(function (pid) {
      const symEl = state.panes[pid] && state.panes[pid].el.querySelector(".trp-pane-symbol");
      if (symEl && symEl.tagName !== "SELECT") symEl.textContent = paneSymbol(state.panes[pid]);
    });
    stopPoll();
    state.initialLoadDone = false;
    const gen = ++state.loadGen;
    state.loadAbort = (typeof AbortController !== "undefined") ? new AbortController() : null;
    PANE_IDS.forEach(function (pid) {
      const p = state.panes[pid];
      if (p) p._suppressExactOriginViewport = true;
    });
    try {
      await mapLimit(PANE_IDS, PANE_HTTP_LIMIT, function (pid) {
        return loadPane(pid, { force: true, gen: gen, sourceAction: "multi-boot" });
      });
      if (gen !== state.loadGen) return;
      await Promise.all(PANE_IDS.map(function (pid) {
        return ensureOb1000Lease(paneSymbol(state.panes[pid]), {}, state.panes[pid]);
      }));
      startOb1000Heartbeat();
      if (state.symbol) await refreshLiveBar(true);
      state.initialLoadDone = true;
      state.phase = "INTERACTION_READY";
      startPoll();
      visibleIds().forEach(function (pid) {
        syncMultiPaneObLayout(state.panes[pid]);
      });
      scheduleVisibleOrderbookLevelsStaggered();
      if (window.PD1ExactOriginResearch) {
        try {
          for (let i = 0; i < PANE_IDS.length; i += 1) {
            const p = state.panes[PANE_IDS[i]];
            if (p && exactOriginEnabledForPane(p) && PD1ExactOriginResearch.paneSupports(p)) {
              await PD1ExactOriginResearch.refreshPane(p, { force: true });
            }
          }
        } catch (err) {
          if (!(err && err.name === "AbortError")) {
            try { console.warn("[research] exact-origin multi-boot", err); } catch (e) { /* ignore */ }
          }
        }
      }
      syncExactOriginToolbarFromFocusPane();
    } finally {
      PANE_IDS.forEach(function (pid) {
        const p = state.panes[pid];
        if (p) p._suppressExactOriginViewport = false;
      });
    }
    syncPaneFullscreenButtons();
  }

  function fillSymbolSelect(rows) {
    const sel = $("researchSymbol");
    if (!sel) return [];
    const list = (rows || [])
      .map(function (row) { return row && row.symbol ? String(row.symbol).toUpperCase() : ""; })
      .filter(Boolean)
      .sort(compareSymbolNames);
    const bySym = {};
    (rows || []).forEach(function (row) {
      if (row && row.symbol) bySym[String(row.symbol).toUpperCase()] = row;
    });
    sel.innerHTML = "";
    list.forEach(function (sym) {
      const opt = document.createElement("option");
      opt.value = sym;
      opt.textContent = symbolMenuLabel(sym, bySym[sym]);
      sel.appendChild(opt);
    });
    return list;
  }

  function lastStochStrategy() {
    try {
      return localStorage.getItem(STOCH_STRATEGY_KEY) || "wave_fade_no_be50_v1";
    } catch (e) {
      return "wave_fade_no_be50_v1";
    }
  }

  function lastStochResearchJob() {
    try {
      const source = localStorage.getItem(STOCH_SOURCE_KEY) || "";
      const jobId = localStorage.getItem(STOCH_JOB_KEY) || "";
      if (
        (source === "FROZEN_RESEARCH_JOB" || source === "FROZEN_RESEARCH_EVALUATION") &&
        /^[0-9a-f]{32}$/.test(jobId)
      ) {
        return jobId;
      }
    } catch (e) {}
    return "";
  }

  function lastStochEvaluation() {
    try {
      const evid = localStorage.getItem(STOCH_EVAL_KEY) || "";
      if (/^[0-9a-f]{32}$/.test(evid)) return evid;
    } catch (e) {}
    return "";
  }

  function applyResearchJobSourceNote() {
    const el = $("researchJobSourceNote");
    if (!el) return;
    const jobId = lastStochResearchJob();
    const evalId = lastStochEvaluation();
    if (!jobId) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    el.hidden = false;
    if (evalId) {
      el.textContent =
        "Frozen NO_BE50 Evaluation " + evalId +
        " · Job " + jobId +
        " · Signale wave_fade_frozen_f16ae32 · Exit NO_BE50 / SL_FIRST · WIN/LOSS/OPEN · PnL gross";
      return;
    }
    el.textContent =
      "Frozen Research Job " + jobId +
      " · wave_fade_frozen_f16ae32 · PLANNED_NO_OUTCOME · Job-Fenster aus Manifest · kein NO_BE50 · 4h nur visuelle Projektion";
  }

  function pickDefaultSymbol(names) {
    const list = (names || []).slice();
    let preferred = "";
    try {
      if (lastStochStrategy() === "POOL_ORDER_PLAN_V1") {
        preferred = localStorage.getItem(STOCH_SYMBOL_KEY) || "";
      }
      if (!preferred) preferred = localStorage.getItem(SYMBOL_KEY) || "";
    } catch (e) {}
    preferred = String(preferred).trim().toUpperCase();
    if (preferred && list.indexOf(preferred) >= 0) return preferred;
    return list[0] || "";
  }

  function openModal(id) { $(id).hidden = false; }
  function closeModal(id) { $(id).hidden = true; }

  function renderEmaRows(lines) {
    const host = $("emaRows");
    host.innerHTML = "";
    state.emaDraft = (lines || []).map(function (l) { return Object.assign({}, l); });
    state.emaDraft.forEach(function (line, idx) {
      const row = document.createElement("div");
      row.className = "trp-ema-row";
      row.innerHTML =
        '<label class="trp-check"><input type="checkbox" data-f="enabled"' + (line.enabled ? " checked" : "") + "> EMA</label>" +
        '<label>Periode <input type="number" min="1" max="5000" data-f="period" value="' + line.period + '"></label>' +
        '<label>Farbe <input type="color" data-f="color" value="' + (line.color || "#ff9800") + '"></label>' +
        '<label>Stärke <input type="number" min="1" max="4" data-f="line_width" value="' + line.line_width + '"></label>' +
        '<label>Transp. <input type="number" min="0" max="100" data-f="transparency" value="' + line.transparency + '"></label>' +
        '<button type="button" class="trp-text-btn" data-remove="' + line.ema_id + '">Entfernen</button>';
      row.querySelectorAll("[data-f]").forEach(function (inp) {
        inp.addEventListener("change", function () {
          const f = inp.getAttribute("data-f");
          state.emaDraft[idx][f] = inp.type === "checkbox" ? inp.checked
            : (inp.type === "number" ? Number(inp.value) : inp.value);
        });
      });
      row.querySelector("[data-remove]").addEventListener("click", function () {
        state.emaDraft = state.emaDraft.filter(function (x) { return x.ema_id !== line.ema_id; });
        renderEmaRows(state.emaDraft);
      });
      host.appendChild(row);
    });
  }

  function fillStoch(cfg) {
    $("stochKLen").value = cfg.k_length;
    $("stochKSmooth").value = cfg.k_smoothing;
    $("stochDSmooth").value = cfg.d_smoothing;
    $("stochOb").value = cfg.overbought_level;
    $("stochOs").value = cfg.oversold_level;
    $("stochShowLevels").checked = !!cfg.show_levels;
    $("stochShowK").checked = !!cfg.show_k;
    $("stochShowD").checked = !!cfg.show_d;
    $("stochKColor").value = cfg.k_color;
    $("stochDColor").value = cfg.d_color;
  }

  function fillScannerEngineLocked(engine) {
    const e = engine || {};
    const src = $("lldScannerEngineSource");
    if (src) src.textContent = e.source === "COMMON_FROZEN" ? "COMMON / FROZEN" : (e.source || "—");
    if ($("lldScannerEngineVersion")) $("lldScannerEngineVersion").textContent = String(e.config_version != null ? e.config_version : "—");
    if ($("lldScannerEngineEnabled")) $("lldScannerEngineEnabled").textContent = String(e.enabled != null ? e.enabled : "—");
    if ($("lldScannerEngineAmountBase")) $("lldScannerEngineAmountBase").textContent = String(e.amount_base != null ? e.amount_base : "—");
    if ($("lldScannerEngineAmountEff")) $("lldScannerEngineAmountEff").textContent = String(e.amount_effective != null ? e.amount_effective : "—");
    if ($("lldScannerEngineHigh")) $("lldScannerEngineHigh").textContent = String(e.highest_len != null ? e.highest_len : "—");
    if ($("lldScannerEngineLow")) $("lldScannerEngineLow").textContent = String(e.lowest_len != null ? e.lowest_len : "—");
  }

  function updateLldModalGuardsFromWorkspace(ws) {
    const snap = ws || state.workspace || {};
    const drift = $("lldWorkspaceFrozenDrift");
    if (drift) {
      const parity = snap.workspace_frozen_parity;
      drift.hidden = parity !== false;
    }
    const banner = $("lldScannerCommonActiveBanner");
    if (banner) {
      banner.hidden = !scannerPoolsCommonEnabled();
    }
  }

  async function refreshScannerPoolEngineLocked() {
    try {
      const body = await getJson("/api/research/scanner-pool-engine", { sourceAction: "scanner-pool-engine" });
      if (body && body.locked) fillScannerEngineLocked(body);
    } catch (err) {
      try { console.warn("[research] scanner-pool-engine", err); } catch (e) { /* ignore */ }
    }
  }

  function fillLld(cfg) {
    $("lldAmount").value = cfg.amount;
    $("lldHistoryWeeks").value = String(state.history.weeks || 12);
    $("lldHigh").value = cfg.highest_len;
    $("lldLow").value = cfg.lowest_len;
    $("lldBorders").checked = !!cfg.show_pool_borders;
    $("lldBorderW").value = cfg.pool_border_width;
    $("lldStrongW").value = cfg.strong_pool_border_width;
    $("lldBorderT").value = cfg.pool_border_transparency;
    $("lldClusters").checked = !!cfg.clusters_enabled;
    $("lldGap").value = cfg.cluster_gap_pct;
    $("lldMinPools").value = cfg.minimum_cluster_pools;
    $("lldShowSingle").checked = !!cfg.show_single_pools;
    $("lldClusterLabels").checked = !!cfg.show_cluster_labels;
    $("lldClusterFill").value = cfg.cluster_fill_transparency;
    $("lldClusterBorder").value = cfg.cluster_border_width;
    $("lldSupport").value = cfg.support_color;
    $("lldResist").value = cfg.resistance_color;
    $("lldFillT").value = cfg.fill_transparency;
    $("lldSupBorder").value = cfg.support_border_color;
    $("lldResBorder").value = cfg.resistance_border_color;
    $("lldEmaFast").checked = !!cfg.ema_fast_enabled;
    $("lldEmaFastLen").value = cfg.ema_fast_length;
    $("lldEmaFastColor").value = cfg.ema_fast_color;
    $("lldEmaSlow").checked = !!cfg.ema_slow_enabled;
    $("lldEmaSlowLen").value = cfg.ema_slow_length;
    $("lldEmaSlowColor").value = cfg.ema_slow_color;
  }

  function readLld() {
    return {
      enabled: $("researchIndLld").checked,
      amount: Number($("lldAmount").value),
      highest_len: Number($("lldHigh").value),
      lowest_len: Number($("lldLow").value),
      show_pool_borders: $("lldBorders").checked,
      pool_border_width: Number($("lldBorderW").value),
      strong_pool_border_width: Number($("lldStrongW").value),
      pool_border_transparency: Number($("lldBorderT").value),
      clusters_enabled: $("lldClusters").checked,
      cluster_gap_pct: Number($("lldGap").value),
      minimum_cluster_pools: Number($("lldMinPools").value),
      show_single_pools: $("lldShowSingle").checked,
      show_cluster_labels: $("lldClusterLabels").checked,
      cluster_fill_transparency: Number($("lldClusterFill").value),
      cluster_border_width: Number($("lldClusterBorder").value),
      support_color: $("lldSupport").value,
      resistance_color: $("lldResist").value,
      fill_transparency: Number($("lldFillT").value),
      support_border_color: $("lldSupBorder").value,
      resistance_border_color: $("lldResBorder").value,
      ema_fast_enabled: $("lldEmaFast").checked,
      ema_fast_length: Number($("lldEmaFastLen").value),
      ema_fast_color: $("lldEmaFastColor").value,
      ema_slow_enabled: $("lldEmaSlow").checked,
      ema_slow_length: Number($("lldEmaSlowLen").value),
      ema_slow_color: $("lldEmaSlowColor").value,
    };
  }

  function readStoch() {
    return Object.assign({}, (state.workspace || {}).stochastic || {}, {
      enabled: $("researchIndStoch").checked,
      k_length: Number($("stochKLen").value),
      k_smoothing: Number($("stochKSmooth").value),
      d_smoothing: Number($("stochDSmooth").value),
      overbought_level: Number($("stochOb").value),
      oversold_level: Number($("stochOs").value),
      show_levels: $("stochShowLevels").checked,
      show_k: $("stochShowK").checked,
      show_d: $("stochShowD").checked,
      k_color: $("stochKColor").value,
      d_color: $("stochDColor").value,
    });
  }

  async function reloadVisible() {
    await mapLimit(visibleIds(), PANE_HTTP_LIMIT, function (pid) {
      return loadPane(pid, { sourceAction: "reload-visible" });
    });
  }

  async function openPositionModal() {
    if (isMultiManualMode()) {
      setStatus("Positions-Modal in Multi 2×2 deaktiviert (Symbol-Isolation).", "empty");
      return;
    }
    const body = await getJson("/api/research/position").catch(function () { return null; });
    if (!body || !body.position) return;
    const p = body.position;
    $("posTitle").textContent = p.drawing_type === "short_position" ? "Short-Position" : "Long-Position";
    $("posEntry").value = p.entry_price;
    $("posStop").value = p.stop_price;
    $("posTarget").value = p.target_price;
    $("posNotional").value = p.position_notional;
    $("posQty").value = (p.position_notional || 0) / Math.max(p.entry_price || 1, 1e-9);
    $("posRr").value = p.default_risk_reward || 2;
    const st = p.style || {};
    $("posProfit").value = st.profit_color || "#3dcc91";
    $("posLoss").value = st.loss_color || "#f0616d";
    $("posEntryColor").value = (st.color && st.color.startsWith("#")) ? st.color : "#5b8def";
    $("posWidth").value = st.width || 2;
    $("posFill").value = Math.round((st.fill_opacity || 0.18) * 100);
    $("posPreview").textContent = "";
    openModal("modalPos");
  }

  function bindUi() {
    restoreLiveMicroLldV2Toggles();
    applyResearchUiLegacyCleanup();
    bindHistoryUi();
    restoreHistoryPrefs();
    bindViewModeToggle();
    document.querySelectorAll(".trp-layout-btn").forEach(function (btn) {
      btn.addEventListener("click", function () {
        if (!isMultiManualMode() && btn.dataset.layout !== "1") return;
        state.paneFs = null;
        applyLayout(btn.dataset.layout);
        loadNewlyVisiblePanes();
      });
    });
    $("researchSymbol").addEventListener("change", function () { switchSymbol($("researchSymbol").value); });
    const opiEn = $("researchIndOpi");
    const opiWin = $("researchOpiWindow");
    if (opiEn) {
      opiEn.addEventListener("change", function () {
        if (isMultiManualMode()) {
          opiEn.checked = false;
          return;
        }
        if (!state.opi) state.opi = defaultOpi();
        state.opi.enabled = opiEn.checked;
        persistOpi();
        if (!state.opi.enabled) {
          clearPaneOpi(state.panes["pane-0"]);
        } else {
          scheduleOpi(state.panes["pane-0"]);
        }
      });
    }
    if (opiWin) {
      opiWin.addEventListener("change", function () {
        if (isMultiManualMode()) return;
        if (!state.opi) state.opi = defaultOpi();
        state.opi.window_minutes = opiWindowMinutesOrDefault(opiWin.value);
        persistOpi();
        if (state.opi.enabled) scheduleOpi(state.panes["pane-0"]);
      });
    }
    const marketActivityEn = $("researchIndMarketActivity");
    if (marketActivityEn) {
      marketActivityEn.addEventListener("change", function () {
        if (isMultiManualMode()) {
          marketActivityEn.checked = false;
          return;
        }
        if (!state.marketActivity) state.marketActivity = defaultMarketActivity();
        state.marketActivity.enabled = marketActivityEn.checked;
        persistMarketActivity();
        if (!state.marketActivity.enabled) clearPaneMarketActivity(state.panes["pane-0"]);
        else scheduleMarketActivity(state.panes["pane-0"]);
      });
    }
    const vpEn = $("researchVpEnabled");
    if (vpEn) {
      vpEn.addEventListener("change", function () {
        state.vp.enabled = vpEn.checked;
        persistVolumeProfile();
        sendJson("/api/research/settings", "PUT", { volume_profile: state.vp }, { sourceAction: "vp-settings" }).catch(function () {});
        if (!state.vp.enabled) {
          visibleIds().forEach(function (pid) { clearPaneVolumeProfile(state.panes[pid]); });
        } else {
          visibleIds().forEach(function (pid) { scheduleVolumeProfile(state.panes[pid]); });
        }
      });
    }
    const obpEn = $("researchObpEnabled");
    if (obpEn) {
      obpEn.addEventListener("change", function () {
        state.obp.enabled = obpEn.checked;
        persistOrderbookProfile();
        fillOrderbookProfileControls();
        sendJson("/api/research/settings", "PUT", { orderbook_profile: state.obp }, { sourceAction: "obp-settings" }).catch(function () {});
        if (!state.obp.enabled) {
          stopOrderbookProfileRefresh();
          visibleIds().forEach(function (pid) { clearPaneOrderbookProfile(state.panes[pid]); });
        } else {
          startOrderbookProfileRefresh();
          visibleIds().forEach(function (pid) { scheduleOrderbookProfile(state.panes[pid]); });
        }
      });
    }
    const oblEn = $("researchOblEnabled");
    if (oblEn) {
      oblEn.addEventListener("change", function () {
        state.obl.enabled = oblEn.checked;
        if (state.obl.enabled) state.obl.depth = 0;
        persistOrderbookLevels();
        fillOrderbookLevelsControls();
        sendJson("/api/research/settings", "PUT", { orderbook_levels: state.obl }, { sourceAction: "obl-settings" }).catch(function () {});
        applyOrderbookLevelsSettings(state.obl, true);
      });
    }
    ["researchOblMode", "researchOblScale", "researchOblDepth"].forEach(function (id) {
      const el = $(id);
      if (!el) return;
      el.addEventListener("change", function () {
        if (!state.obl) state.obl = defaultOrderbookLevels();
        if (id === "researchOblDepth") {
          const v = $("researchOblDepth") ? $("researchOblDepth").value : "0";
          if (v === "0") state.obl.depth = 0;
          else if (v === "1000") state.obl.depth = 1000;
          else state.obl.depth = 200;
        } else {
          state.obl.mode = ($("researchOblMode") && $("researchOblMode").value) || "aggregated";
          state.obl.scale = ($("researchOblScale") && $("researchOblScale").value) || "sqrt";
        }
        persistOrderbookLevels();
        sendJson("/api/research/settings", "PUT", { orderbook_levels: state.obl }, { sourceAction: "obl-settings" }).catch(function () {});
        applyOrderbookLevelsSettings(state.obl, true);
      });
    });
    const ptbEn = $("researchPtbEnabled");
    if (ptbEn) {
      ptbEn.addEventListener("change", function () {
        if (!state.ptb) state.ptb = defaultTradeBubbles();
        state.ptb = normalizeTradeBubbles(state.ptb);
        state.ptb.enabled = ptbEn.checked;
        fillTradeBubblesControls();
        persistTradeBubbles();
        if (!state.ptb.enabled) {
          visibleIds().forEach(function (pid) { clearPaneTradeBubbles(state.panes[pid]); });
        } else {
          visibleIds().forEach(function (pid) { scheduleTradeBubbles(state.panes[pid]); });
        }
      });
    }
    function readPtbNumericFilters() {
      if (!state.ptb) state.ptb = defaultTradeBubbles();
      const minEl = $("researchPtbMin");
      const maxEl = $("researchPtbMax");
      if (minEl) {
        const v = Number(minEl.value);
        state.ptb.min_notional = Number.isFinite(v) && v >= 0 ? v : 0;
      }
      if (maxEl) {
        const v = Number(maxEl.value);
        state.ptb.max_bubbles = Number.isFinite(v) ? Math.min(500, Math.max(5, Math.round(v))) : 80;
      }
      state.ptb = normalizeTradeBubbles(state.ptb);
      fillTradeBubblesControls();
      persistTradeBubbles();
      refilterVisibleTradeBubbles();
    }
    ["researchPtbMin", "researchPtbMax"].forEach(function (id) {
      const el = $(id);
      if (!el) return;
      el.addEventListener("change", readPtbNumericFilters);
      el.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter") {
          ev.preventDefault();
          readPtbNumericFilters();
        }
      });
    });
    ["researchVpRows", "researchVpDisplay", "researchVpWidth", "researchVpMode"].forEach(function (id) {
      const el = $(id);
      if (!el) return;
      el.addEventListener("change", function () {
        if (id === "researchVpRows") state.vp.rows = el.value;
        if (id === "researchVpDisplay") state.vp.display = el.value;
        if (id === "researchVpWidth") state.vp.width = el.value;
        if (id === "researchVpMode") state.vp.volume_mode = el.value;
        persistVolumeProfile();
        sendJson("/api/research/settings", "PUT", { volume_profile: state.vp }, { sourceAction: "vp-settings" }).catch(function () {});
        visibleIds().forEach(function (pid) { scheduleVolumeProfile(state.panes[pid]); });
      });
    });
    ["researchVpPoc", "researchVpVa"].forEach(function (id) {
      const el = $(id);
      if (!el) return;
      el.addEventListener("change", function () {
        if (id === "researchVpPoc") state.vp.poc = el.checked;
        if (id === "researchVpVa") state.vp.value_area = el.checked;
        persistVolumeProfile();
        sendJson("/api/research/settings", "PUT", { volume_profile: state.vp }, { sourceAction: "vp-settings" }).catch(function () {});
        visibleIds().forEach(function (pid) {
          const pane = state.panes[pid];
          const chart = api(pane);
          if (chart && chart.setVolumeProfile && pane) {
            scheduleVolumeProfile(pane);
          }
        });
      });
    });
    $("researchCrosshairSync").addEventListener("change", function () {
      state.sync = $("researchCrosshairSync").checked;
      if (!state.sync) handleHoverLeft(state.hoverPane);
      refreshStatusLine();
    });
    $("researchOverlayTest").addEventListener("change", async function () {
      state.overlayTest = $("researchOverlayTest").checked;
      applyWorkspace(await sendJson("/api/research/overlay-test", "POST", {
        enabled: state.overlayTest, symbol: state.symbol,
      }));
      await refreshOverlaysVisible();
    });
    const ema59PilotEl = $("researchEma59PilotOverlay");
    if (ema59PilotEl) {
      ema59PilotEl.addEventListener("change", async function () {
        const snap = await sendJson("/api/research/ema59-pilot-overlay", "POST", {
          enabled: ema59PilotEl.checked, symbol: state.symbol || "DOGEUSDT",
        }, { sourceAction: "ema59-p5-pilot-overlay" });
        applyWorkspace(snap);
        await reloadVisible();
        const ep = snap.ema59_pilot || {};
        if (ema59PilotEl.checked && ep.visible && ep.time_span) {
          const span = ep.time_span;
          try {
            await zoomChartToIsoRange(span.start, span.end, span.start);
          } catch (zoomErr) {
            try {
              console.warn("[research] ema59 pilot zoom", zoomErr);
            } catch (ignore) { /* ignore */ }
          }
        }
        if (ep.message) setStatus(ep.message);
        else if (ep.error === "overlay_file_missing") {
          setStatus("EMA59 July Pilot: Overlay fehlt — " + (ep.expected_path || ""));
        } else if (ep.error === "symbol_not_dogeusdt") {
          setStatus("EMA59 July Pilot nur für DOGEUSDT");
        }
      });
    }
    const ema59P11ArchiveEl = $("researchEma59P11ArchiveOverlay");
    if (ema59P11ArchiveEl) {
      ema59P11ArchiveEl.addEventListener("change", async function () {
        const snap = await sendJson("/api/research/ema59-p11-archive-overlay", "POST", {
          enabled: ema59P11ArchiveEl.checked, symbol: state.symbol || "DOGEUSDT",
        }, { sourceAction: "ema59-p11-archive-overlay" });
        applyWorkspace(snap);
        await reloadVisible();
        const ar = snap.ema59_p11_archive || {};
        if (ar.message) setStatus(ar.message);
        else if (ar.error === "legacy_mode_required") {
          setStatus("P11 Archiv nur mit Legacy / Archiv");
          ema59P11ArchiveEl.checked = false;
        }
      });
    }
    const ema59P9bEl = $("researchEma59P9bDiagnostic");
    if (ema59P9bEl) {
      ema59P9bEl.addEventListener("change", async function () {
        if (!ema59P9bEl.checked) {
          const snap = await sendJson("/api/research/ema59-6m-watch-diagnostic", "POST", {
            cross_index: null,
            symbol: state.symbol || "DOGEUSDT",
          }, { sourceAction: "ema59-p9b-watch-diagnostic-off" });
          applyWorkspace(snap);
          await refreshOverlaysVisible();
          setStatus("WATCH A/B/C Diagnose aus");
        }
      });
    }
    const currentBtEl = $("researchCurrentBacktestSelect");
    if (currentBtEl) {
      currentBtEl.addEventListener("change", async function () {
        const bid = currentBtEl.value || null;
        const snap = await sendJson("/api/research/current-backtest", "POST", {
          backtest_id: bid,
          symbol: state.symbol || "DOGEUSDT",
        }, { sourceAction: "ema59-p11-current-backtest" });
        applyWorkspace(snap);
        await reloadVisible();
        const cb = snap.current_backtest || {};
        if (cb.zoom_july_2026 && typeof zoomChartToIsoRange === "function") {
          const z = cb.zoom_july_2026;
          await zoomChartToIsoRange(z.start, z.end, z.focus);
        }
        if (cb.message) setStatus(cb.message);
        else if (cb.error === "overlay_file_missing") {
          setStatus("P12 Overlay fehlt — " + (cb.expected_path || ""));
        } else if (!bid) {
          setStatus("Aktueller Backtest aus · Long-Boxen entfernt");
        }
      });
    }
    const ema59_6mBandEl = $("researchEma59_6mBandOverlay");
    const ema59_6mCrossJump = $("researchEma59_6mCrossJump");
    let ema59_6mCrossMeta = [];

    async function refreshEma59_6mCrossList() {
      if (!ema59_6mCrossJump) return;
      try {
        const meta = await getJson("/api/research/ema59-6m-band-overlay/meta");
        ema59_6mCrossMeta = (meta && meta.crosses) || [];
        ema59_6mCrossJump.innerHTML = "<option value=\"\">6M Cross / WATCH …</option>";
        ema59_6mCrossMeta.forEach(function (c, idx) {
          const opt = document.createElement("option");
          opt.value = String(idx);
          const label = c.watch_episode_id || c.cross_id || ("Cross " + (idx + 1));
          opt.textContent = label + " · " + (c.decision_close_utc || "");
          ema59_6mCrossJump.appendChild(opt);
        });
      } catch (e) {
        ema59_6mCrossMeta = [];
      }
    }

    function formatEma59_6mCrossStatus(c) {
      if (!c) return "";
      return [
        c.cross_id,
        "UTC " + (c.decision_close_utc || "—"),
        "close " + (c.close != null ? c.close : "—"),
        "EMA59 " + (c.ema59 != null ? c.ema59 : "—"),
        "dist " + (c.ema_dist_pct != null ? c.ema_dist_pct + "%" : "—"),
        "thr " + (c.thr_long != null ? c.thr_long + "%" : "—"),
        "E1C_V_MONTHLY_FIXED",
      ].join(" · ");
    }

    if (ema59_6mCrossJump) {
      ema59_6mCrossJump.addEventListener("change", async function () {
        const idx = ema59_6mCrossJump.value;
        if (idx === "" || !ema59_6mCrossMeta.length) return;
        const c = ema59_6mCrossMeta[Number(idx)];
        if (!c || !c.decision_close_utc) return;
        const focus = c.chart_open_utc || c.decision_close_utc;
        const start = c.decision_close_utc;
        const endEx = c.next_cross_decision_utc || null;
        try {
          await zoomChartToIsoRange(start, endEx || start, focus);
        } catch (zoomErr) {
          try { console.warn("[research] ema59 6m cross jump", zoomErr); } catch (ignore) { /* ignore */ }
        }
        const p9bEl = $("researchEma59P9bDiagnostic");
        if (p9bEl && p9bEl.checked) {
          try {
            const diagSnap = await sendJson("/api/research/ema59-6m-watch-diagnostic", "POST", {
              cross_index: Number(idx),
              symbol: state.symbol || "DOGEUSDT",
            }, { sourceAction: "ema59-p9b-watch-diagnostic" });
            applyWorkspace(diagSnap);
            await refreshOverlaysVisible();
            const p9b = diagSnap.ema59_p9b || {};
            if (p9b.message) {
              setStatus(p9b.message + " · " + formatEma59_6mCrossStatus(c));
            }
          } catch (diagErr) {
            try { console.warn("[research] ema59 p9b diagnostic", diagErr); } catch (ignore) { /* ignore */ }
          }
        } else {
          setStatus(formatEma59_6mCrossStatus(c) + " · Zoom (P9B aus)");
        }
        ema59_6mCrossJump.value = "";
      });
    }

    if (ema59_6mBandEl) {
      refreshEma59_6mCrossList();
      ema59_6mBandEl.addEventListener("change", async function () {
        const snap = await sendJson("/api/research/ema59-6m-band-overlay", "POST", {
          enabled: ema59_6mBandEl.checked, symbol: state.symbol || "DOGEUSDT",
        }, { sourceAction: "ema59-p7b-6m-band" });
        applyWorkspace(snap);
        await reloadVisible();
        await refreshOverlaysVisible();
        const band = snap.ema59_6m_band || {};
        if (ema59_6mCrossJump) {
          ema59_6mCrossJump.hidden = !ema59_6mBandEl.checked;
        }
        if (ema59_6mBandEl.checked && band.visible && band.time_span) {
          const span = band.time_span;
          try {
            await zoomChartToIsoRange(span.start, span.end, span.start);
          } catch (zoomErr) {
            try { console.warn("[research] ema59 6m band zoom", zoomErr); } catch (ignore) { /* ignore */ }
          }
        }
        if (band.message) {
          setStatus(band.message + (band.data_gap_note ? " — " + band.data_gap_note : ""));
        } else if (band.error === "symbol_not_dogeusdt") {
          setStatus("EMA59 6M + −2σ nur für DOGEUSDT");
        } else if (band.error === "crosses_unavailable") {
          setStatus("EMA59 6M: Cross-Daten fehlen");
        }
      });
    }
    const ema59P17El = $("researchEma59P17Landscape");
    const ema59P17Jump = $("researchEma59P17Jump");
    let ema59P17JumpMeta = [];

    function refreshEma59P17JumpList(jumpList) {
      if (!ema59P17Jump) return;
      ema59P17JumpMeta = jumpList || [];
      ema59P17Jump.innerHTML = "<option value=\"\">P17 Entry …</option>";
      ema59P17JumpMeta.forEach(function (row, idx) {
        const opt = document.createElement("option");
        opt.value = String(idx);
        opt.textContent = row.label || row.entry_decision_close_utc || ("Entry " + idx);
        ema59P17Jump.appendChild(opt);
      });
    }

    if (ema59P17Jump) {
      ema59P17Jump.addEventListener("change", async function () {
        const idx = ema59P17Jump.value;
        if (idx === "" || !ema59P17JumpMeta.length) return;
        const row = ema59P17JumpMeta[Number(idx)];
        if (!row || !row.entry_decision_close_utc) return;
        const focus = row.chart_open_utc || row.entry_decision_close_utc;
        try {
          await zoomChartToIsoRange(row.entry_decision_close_utc, row.entry_decision_close_utc, focus);
        } catch (zoomErr) {
          try { console.warn("[research] p17 jump", zoomErr); } catch (ignore) { /* ignore */ }
        }
        ema59P17Jump.value = "";
      });
    }

    if (ema59P17El) {
      ema59P17El.addEventListener("change", async function () {
        const snap = await sendJson("/api/research/ema59-p17-landscape-overlay", "POST", {
          enabled: ema59P17El.checked,
          symbol: state.symbol || "DOGEUSDT",
        }, { sourceAction: "ema59-p17-landscape" });
        applyWorkspace(snap);
        await reloadVisible();
        await refreshOverlaysVisible();
        const p17snap = snap.ema59_p17_landscape || {};
        if (ema59P17Jump) {
          ema59P17Jump.hidden = !ema59P17El.checked;
        }
        if (ema59P17El.checked && p17snap.jump_list) {
          refreshEma59P17JumpList(p17snap.jump_list);
        }
        if (p17snap.message) {
          setStatus(p17snap.message);
        } else if (p17snap.error === "artifact_missing") {
          setStatus("P17 Overlay: Audit-Artefakt fehlt — run_phase_ema59_bt_p17_july_audit_v1.py");
        } else if (p17snap.error === "symbol_not_dogeusdt") {
          setStatus("P17 Landscape LONG nur für DOGEUSDT");
        }
      });
    }
    async function applyP17AbDiagnosticOverlay() {
      const cb = $("researchP17AbDiagnosticOverlay");
      const sel = $("researchP17AbFilterMode");
      if (!cb) return;
      const snap = await sendJson("/api/research/p17-ab-diagnostic-overlay", "POST", {
        enabled: cb.checked,
        filter_mode: sel ? sel.value : "first_only",
        symbol: state.symbol || "DOGEUSDT",
      }, { sourceAction: "p17-ab-diagnostic-overlay" });
      applyWorkspace(snap);
      await reloadVisible();
      await refreshOverlaysVisible();
      const diag = snap.p17_ab_diagnostic || {};
      if (cb.checked && diag.loaded_positions && typeof zoomChartToIsoRange === "function") {
        try {
          await zoomChartToIsoRange("2026-07-07T11:00:00Z", "2026-07-08T12:00:00Z", "2026-07-07T11:10:00Z");
        } catch (zoomErr) {
          try { console.warn("[research] p17ab zoom", zoomErr); } catch (ignore) { /* ignore */ }
        }
      }
      if (diag.message) {
        setStatus(diag.message);
      } else if (diag.error === "symbol_not_dogeusdt") {
        setStatus("P17AB Diagnostic nur für DOGEUSDT");
      } else if (diag.error) {
        setStatus("P17AB: " + diag.error);
      } else if (!cb.checked) {
        setStatus("P17 – 0.20% Upper-Gate Diagnostic aus");
      }
    }
    const p17AbEl = $("researchP17AbDiagnosticOverlay");
    const p17AbModeEl = $("researchP17AbFilterMode");
    if (p17AbEl) {
      p17AbEl.addEventListener("change", applyP17AbDiagnosticOverlay);
    }
    if (p17AbModeEl) {
      p17AbModeEl.addEventListener("change", async function () {
        if (p17AbEl && p17AbEl.checked) await applyP17AbDiagnosticOverlay();
      });
    }
    const p17AqExCb = $("researchP17AqExecutedOverlay");
    const p17AqAugCb = $("researchP17AqAugustDiagOverlay");
    const p17AqExSel = $("researchP17AqExecutedSignal");
    const p17AqAugSel = $("researchP17AqAugustDiagSignal");
    if (p17AqExCb) p17AqExCb.addEventListener("change", applyP17AqExecutedOverlay);
    if (p17AqAugCb) p17AqAugCb.addEventListener("change", applyP17AqAugustDiagOverlay);
    if (p17AqExSel) {
      p17AqExSel.addEventListener("change", function () {
        void jumpP17AqFromSelect(p17AqExSel, "executed");
      });
    }
    if (p17AqAugSel) {
      p17AqAugSel.addEventListener("change", function () {
        void jumpP17AqFromSelect(p17AqAugSel, "august");
      });
    }
    const p17GroupEl = $("researchP17SignalGroup");
    const p17PickEl = $("researchP17SignalPick");
    const p17MarkersEl = $("researchP17MarkersToggle");
    if (p17GroupEl) {
      p17GroupEl.addEventListener("change", function () {
        syncP17CentralNavUi((state.workspace && state.workspace.p17aq) || {});
      });
    }
    if (p17PickEl) {
      p17PickEl.addEventListener("change", function () {
        const groupKey = p17NavGroupKey();
        const legacySel = p17NavLegacySelect(groupKey);
        if (!legacySel || !p17PickEl.value) return;
        legacySel.value = p17PickEl.value;
        void jumpP17AqFromSelect(
          legacySel,
          groupKey === "august_diagnostic" ? "august" : "executed",
        );
      });
    }
    if (p17MarkersEl) {
      p17MarkersEl.addEventListener("change", async function () {
        const groupKey = p17NavGroupKey();
        const on = p17MarkersEl.checked;
        const exCb = $("researchP17AqExecutedOverlay");
        const augCb = $("researchP17AqAugustDiagOverlay");
        if (groupKey === "august_diagnostic") {
          if (augCb) augCb.checked = on;
          await applyP17AqAugustDiagOverlay();
        } else {
          if (exCb) exCb.checked = on;
          await applyP17AqExecutedOverlay();
        }
      });
    }
    const p17AgEl = $("researchP17AgRestoredOverlay");
    if (p17AgEl) {
      p17AgEl.addEventListener("change", async function () {
        const snap = await sendJson("/api/research/p17-ag-restored-overlay", "POST", {
          enabled: p17AgEl.checked,
          symbol: state.symbol || "DOGEUSDT",
        }, { sourceAction: "p17-ag-restored-overlay" });
        applyWorkspace(snap);
        await reloadVisible();
        await refreshOverlaysVisible();
        const restored = snap.p17_ag_restored || {};
        if (p17AgEl.checked && restored.loaded_positions && typeof zoomChartToIsoRange === "function") {
          try {
            await zoomChartToIsoRange(
              "2026-07-01T00:00:00Z",
              "2026-07-31T23:55:00Z",
              "2026-07-07T11:10:00Z"
            );
          } catch (zoomErr) {
            try { console.warn("[research] p17ag zoom", zoomErr); } catch (ignore) { /* ignore */ }
          }
        }
        if (restored.message) {
          setStatus(restored.message);
        } else if (restored.error === "symbol_not_dogeusdt") {
          setStatus("P17AG Restored LONG nur für DOGEUSDT");
        } else if (restored.error) {
          setStatus("P17AG: " + restored.error);
        }
      });
    }
    const legacyModeEl = $("researchLegacyMode");
    if (legacyModeEl) {
      legacyModeEl.addEventListener("change", async function () {
        await setResearchLegacyMode(legacyModeEl.checked);
      });
    }
    applyResearchToolbarMode(state.workspace || {});
    const fsBtn = $("researchFullscreenBtn");
    if (fsBtn) {
      fsBtn.addEventListener("click", function (ev) {
        ev.preventDefault();
        onResearchFullscreenUserClick();
      });
    }
    bindHeightDrag();

    async function applyPoolSignalsMode(mode) {
      if (!state.symbol) return;
      const snap = await sendJson("/api/research/backtester/load", "POST", {
        strategy_id: "a_plus_liquidity_pool_signal_scanner_v1",
        symbol: state.symbol,
        display_mode: mode,
        layer_only: true,
        clear_other_strategies: true,
        auto_import: mode !== "off",
      }, { sourceAction: "pool-signals-mode" });
      applyWorkspace(snap);
      syncPoolSignalsUi(snap);
      await refreshOverlaysVisible();
      const ps = snap.pool_signals || {};
      setStatus(
        "A+ Pool Signals " + poolSignalsModeLabel(mode) + " · "
          + (ps.n_confirmed || 0) + " bestätigt · Research — keine Orders"
          + (ps.message ? " — " + ps.message : "")
      );
    }

    async function applyEzmLayerMode(mode) {
      if (!state.symbol) return;
      const snap = await sendJson("/api/research/backtester/load", "POST", {
        strategy_id: "ema_zone_microstructure_confirmation_v1",
        symbol: state.symbol,
        ezm_layer_mode: mode,
        layer_only: true,
      }, { sourceAction: "ezm-layer" });
      applyWorkspace(snap);
      syncEzmLayerUi(snap);
    syncPoolSignalsUi(snap);
      await refreshOverlaysVisible();
      const ez = snap.ezm || {};
      setStatus(
        "EZM " + ezmLayerModeLabel(mode) + " · "
          + (ez.n_setup_markers || 0) + " Setup · "
          + (ez.n_micro_markers || 0) + " Micro · keine Trades/PnL"
      );
    }

    function syncBtStrategyUi() {
      const sid = btStrategy();
      syncBtD7Ui(state.workspace);
      const isExitPool = isExitPoolStrategy(sid);
      const isCsw = sid === "cluster_sweep_ema_9_20_59";
      const isEdc = sid === "ema_dual_cross_multisource_v1";
      const isEzm = sid === "ema_zone_microstructure_confirmation_v1";
      const isAps = sid === "a_plus_liquidity_pool_signal_scanner_v1";
      const isNap = sid === "a_plus_nested_ask_pool_edge_short_v1";
      if ($("researchBtRunBtn")) {
        // Exit-pool uses the main Backtester button (report already computed).
        $("researchBtRunBtn").hidden = isExitPool || !(isCsw || isEdc || isEzm || isAps || isNap);
        if (isNap) $("researchBtRunBtn").title = "Nested Ask Pool Edge Short V1 Backtest starten";
        else if (isAps) $("researchBtRunBtn").title = "A+ Pool Signal Scanner starten (CH Replay)";
        else if (isEzm) $("researchBtRunBtn").title = "EZM Candidate Discovery starten";
        else if (isEdc) $("researchBtRunBtn").title = "EMA Dual Cross Backtest starten";
        else $("researchBtRunBtn").title = "Cluster-Sweep Backtest starten";
      }
      if ($("researchCswSettingsBtn")) $("researchCswSettingsBtn").hidden = !isCsw;
      if ($("researchCswNav")) $("researchCswNav").hidden = !isCsw;
      if ($("researchEdcSettingsBtn")) $("researchEdcSettingsBtn").hidden = !isEdc;
      if ($("researchEdcNav")) $("researchEdcNav").hidden = !isEdc;
      if ($("researchNapSettingsBtn")) $("researchNapSettingsBtn").hidden = !isNap;
      if ($("researchNapRejectedWrap")) $("researchNapRejectedWrap").hidden = !isNap;
      if ($("researchNapRangeHint")) {
        $("researchNapRangeHint").hidden = !isNap;
        if (isNap) {
          ensureNapDefaults();
          updateNapRangeHint();
        }
      }
      // Exit-pool mode: never show APS/EZM filter chrome (those paint foreign 21/09 markers).
      if (isExitPool) {
        if ($("researchPoolSignalsWrap")) $("researchPoolSignalsWrap").hidden = true;
        if ($("researchEzmLayerWrap")) $("researchEzmLayerWrap").hidden = true;
        if ($("researchEzmComputationWrap")) $("researchEzmComputationWrap").hidden = true;
        if ($("researchEzmLegend")) $("researchEzmLegend").hidden = true;
      } else {
        syncEzmLayerUi(state.workspace);
        syncPoolSignalsUi(state.workspace);
      }
      applyResearchJobSourceNote();
    }

    function fromLocalInputValue(v) {
      // Treat datetime-local as UTC for research (labeled UTC in modal)
      if (!v) return null;
      return String(v) + ":00Z";
    }

    function ensureEdcDefaults() {
      const end = new Date();
      const start = new Date(end.getTime() - 30 * 24 * 3600 * 1000);
      if ($("edcStart") && !$("edcStart").value) $("edcStart").value = toLocalInputValue(start);
      if ($("edcEnd") && !$("edcEnd").value) $("edcEnd").value = toLocalInputValue(end);
      const hint = $("edcRangeHint");
      if (hint && $("edcStart") && $("edcEnd") && $("edcStart").value && $("edcEnd").value) {
        hint.textContent = "Zeitraum UTC: " + $("edcStart").value.replace("T", " ")
          + " → " + $("edcEnd").value.replace("T", " ") + " · nur aktuelles Symbol";
      }
    }

    function updateEdcNav(snap) {
      const ed = (snap && snap.ema_dual_cross) || (state.workspace && state.workspace.ema_dual_cross) || {};
      const n = ed.n_candidates || 0;
      const idx = (ed.candidate_index || 0) + (n ? 1 : 0);
      if ($("researchEdcIndex")) $("researchEdcIndex").textContent = (n ? idx : 0) + "/" + n;
      const panel = $("edcCandidatePanel");
      const detail = $("edcCandidateDetail");
      if (panel && detail && ed.candidate) {
        panel.hidden = false;
        const c = ed.candidate;
        detail.textContent = JSON.stringify({
          setup: {
            candidate_id: c.candidate_id,
            episode_id: c.episode_id,
            direction: c.direction,
            candidate_type: c.candidate_type,
            candidate_at: c.candidate_at,
            decision_at: c.decision_at,
            entry_at: c.entry_at,
            entry_price: c.entry_price,
            final_verdict: c.final_verdict,
            reason_codes: c.reason_codes,
            policy_version: c.policy_version,
          },
          ema: {
            before: c.ema_before,
            after: c.ema_after,
            metrics: c.ema_metrics,
          },
          evidence: {
            source_verdicts: c.source_verdicts,
            features: c.features,
          },
          coverage: c.coverage,
          outcomes_1h_4h: fmtCswOutcomes(c.outcomes_1h_4h),
        }, null, 2);
      }
    }

    async function runEmaDualCrossBacktest() {
      if (!state.symbol) return;
      ensureEdcDefaults();
      const tf = (($("edcTf") || {}).value) || "15m";
      const body = {
        strategy_id: "ema_dual_cross_multisource_v1",
        symbol: state.symbol,
        timeframe: tf,
        start: fromLocalInputValue($("edcStart").value),
        end: fromLocalInputValue($("edcEnd").value),
        show_candidates: !!($("edcShowCand") && $("edcShowCand").checked),
        show_allow: !!($("edcShowAllow") && $("edcShowAllow").checked),
        show_block: !!($("edcShowBlock") && $("edcShowBlock").checked),
        show_inconclusive: !!($("edcShowInc") && $("edcShowInc").checked),
        show_rejected: !!($("edcShowRej") && $("edcShowRej").checked),
        enable_sync_cross: !!($("edcEnableSync") && $("edcEnableSync").checked),
        enable_compressed_rebound: !!($("edcEnableRebound") && $("edcEnableRebound").checked),
      };
      setStatus("EMA Dual Cross " + body.symbol + " " + body.timeframe + " …");
      try {
        const snap = await sendJson("/api/research/backtester/run", "POST", body, { sourceAction: "edc-run" });
        applyWorkspace(snap);
        updateEdcNav(snap);
        const meta = (snap.ema_dual_cross_result && snap.ema_dual_cross_result.meta) || {};
        const summary = (snap.ema_dual_cross_result && snap.ema_dual_cross_result.summary) || {};
        const nCand = snap.ema_dual_cross_result && snap.ema_dual_cross_result.n_candidates;
        setStatus(
          "EMA Dual Cross bereit · Kandidaten=" + (nCand != null ? nCand : (summary.n_candidates || 0))
            + " · ALLOW=" + (summary.n_allow || meta.n_allow || 0)
            + " BLOCK=" + (summary.n_block || meta.n_block || 0)
            + " INC=" + (summary.n_inconclusive || meta.n_inconclusive || 0)
            + " · Backtester klicken zum Einblenden"
        );
        const ed = snap.ema_dual_cross || {};
        const focus = ed.candidate && (ed.candidate.candidate_at || ed.candidate.decision_at);
        await syncChartAfterBacktest(body.start, body.end, focus);
      } catch (err) {
        setStatus("EMA Dual Cross fehlgeschlagen: " + (err.message || err), "error");
      }
    }

    function unixToIsoMinuteZ(unix) {
      const d = new Date(Math.floor(Number(unix)) * 1000);
      const p = (n) => String(n).padStart(2, "0");
      return d.getUTCFullYear() + "-" + p(d.getUTCMonth() + 1) + "-" + p(d.getUTCDate())
        + "T" + p(d.getUTCHours()) + ":" + p(d.getUTCMinutes()) + ":00Z";
    }

    function resolveEzmWindowIso() {
      readHistoryFromUi();
      let from = state.history.loadedFrom;
      let to = state.history.loadedTo;
      if (from == null || to == null) {
        const range = computeHistoryRangeUnix();
        from = range.from;
        to = range.to;
      }
      if (from == null || to == null || !(Number(to) > Number(from))) {
        return null;
      }
      // Floor to UTC minutes; end is exclusive signal window end.
      const startUnix = Math.floor(Number(from) / 60) * 60;
      let endUnix = Math.floor(Number(to) / 60) * 60;
      if (endUnix <= startUnix) endUnix = startUnix + 60;
      return {
        start: unixToIsoMinuteZ(startUnix),
        end: unixToIsoMinuteZ(endUnix),
        from: startUnix,
        to: endUnix,
      };
    }

    function ezmCoinFailureDetail(job) {
      const coin = (job.coins && job.coins[0]) || {};
      const st = String(coin.state || "");
      const msg = String(coin.message || coin.error_code || job.error_summary || job.message || st || "");
      if (st === "DATA_INCOMPLETE" && msg.indexOf("orderbook_ob200_v3_raw") >= 0
          && ezmComputationMode() === "ema_only") {
        return msg + " — Job lief vermutlich ohne computation_mode=ema_only (Dashboard neu starten, dann erneut starten)";
      }
      if (st === "DATA_INCOMPLETE" && msg.indexOf("orderbook_ob200_v3_raw") >= 0) {
        return msg + " — für Nur-EMA: Prüfung auf «Nur EMA» stellen (nicht nur Anzeige)";
      }
      return msg || st || String(job.state || "FAILED");
    }

    function formatEzmJobStatus(job) {
      const jobState = job.state || "?";
      const pct = job.progress_percent != null ? (job.progress_percent + "%") : "–";
      const sym = job.current_symbol || state.symbol || "–";
      const win = (job.signal_start && job.signal_end_exclusive)
        ? (job.signal_start + " → " + job.signal_end_exclusive)
        : "";
      const coin = (job.coins && job.coins[0]) || {};
      const cov = coin.state || coin.error_code || "";
      const fail = job.failed_coins != null ? (" · fail=" + job.failed_coins) : "";
      const msg = coin.message || job.message || job.error_summary || "";
      return "EZM " + jobState + " · " + pct + " · " + sym
        + (win ? (" · " + win) : "")
        + (cov ? (" · " + cov) : "")
        + fail
        + (msg ? (" — " + msg) : "");
    }

    async function pollEzmJob(jobId) {
      const url = "/api/research/ezm/status?job_id=" + encodeURIComponent(jobId);
      const res = await fetch(url, { credentials: "same-origin" });
      const body = await res.json().catch(function () { return {}; });
      if (!res.ok) throw httpError(res, body, url);
      return body;
    }

    async function runEzmCandidateDiscovery() {
      if (!state.symbol) return;
      if (state._ezmPollTimer) {
        clearTimeout(state._ezmPollTimer);
        state._ezmPollTimer = null;
      }
      const win = resolveEzmWindowIso();
      if (!win) {
        setStatus("EZM: History-Zeitraum laden (Preset/Custom anwenden)", "error");
        return;
      }
      const body = {
        symbol: state.symbol,
        start: win.start,
        end: win.end,
        strategy_id: "ema_zone_microstructure_confirmation_v1",
        computation_mode: ezmComputationMode(),
      };
      setStatus(
        "EZM Candidate Discovery startet · "
          + ezmComputationModeLabel(body.computation_mode) + " · "
          + body.symbol + " · " + body.start + " → " + body.end
      );
      try {
        const started = await sendJson("/api/research/ezm/run", "POST", body, { sourceAction: "ezm-run" });
        const jobId = started.job_id;
        if (!jobId) throw new Error(started.error || "job_id missing");
        state._ezmJobId = jobId;
        setStatus(formatEzmJobStatus(Object.assign({}, started, {
          signal_start: started.signal_start || body.start,
          signal_end_exclusive: started.signal_end_exclusive || body.end,
        })));

        const terminal = { COMPLETED: 1, COMPLETED_WITH_ERRORS: 1, FAILED: 1, CANCELLED: 1 };
        const pollOnce = async function () {
          const job = await pollEzmJob(jobId);
          setStatus(formatEzmJobStatus(job));
          const st = String(job.state || "");
          if (terminal[st]) {
            state._ezmPollTimer = null;
            const coin = (job.coins && job.coins[0]) || {};
            const coinState = String(coin.state || "");
            if (st === "FAILED" || st === "CANCELLED" || coinState === "DATA_INCOMPLETE" || coinState === "FAILED") {
              setStatus("EZM fehlgeschlagen: " + ezmCoinFailureDetail(job), "error");
              return;
            }
            const snap = await sendJson("/api/research/ezm/import", "POST", {
              job_id: jobId,
              symbol: state.symbol,
            }, { sourceAction: "ezm-import" });
            applyWorkspace(snap);
            const ez = snap.ezm_result || {};
            const ezmSnap = snap.ezm || {};
            const n = ez.n_markers != null ? ez.n_markers : (ezmSnap.n_markers_total || ezmSnap.n_markers || 0);
            setStatus(
              "EZM bereit · " + n + " Marker · "
                + (ezmSnap.n_ema_setup_events || 0) + " Setup · "
                + (ezmSnap.n_micro_events || 0) + " Micro · Job " + jobId
                + " · Backtester klicken"
                + (st === "COMPLETED_WITH_ERRORS" ? " · mit Fehlern" : "")
            );
            await syncChartAfterBacktest(body.start, body.end, null);
            return;
          }
          state._ezmPollTimer = setTimeout(function () {
            pollOnce().catch(function (err) {
              setStatus("EZM Statusfehler: " + (err.message || err), "error");
            });
          }, 3000);
        };
        await pollOnce();
      } catch (err) {
        setStatus("EZM Start fehlgeschlagen: " + (err.message || err), "error");
      }
    }

    async function runActiveBacktest() {
      if (btStrategy() === "ema_zone_microstructure_confirmation_v1") return runEzmCandidateDiscovery();
      if (btStrategy() === "ema_dual_cross_multisource_v1") return runEmaDualCrossBacktest();
      if (btStrategy() === "a_plus_liquidity_pool_signal_scanner_v1") return runPoolSignalsBacktest();
      if (btStrategy() === "a_plus_nested_ask_pool_edge_short_v1") return runNestedAskPoolBacktest();
      return runClusterSweepBacktest();
    }

    async function runNestedAskPoolBacktest() {
      if (!state.symbol) return;
      if (state._napPollTimer) {
        clearTimeout(state._napPollTimer);
        state._napPollTimer = null;
      }
      ensureNapDefaults();
      const win = resolveNapWindowIso();
      if (!win) {
        setStatus("Nested Ask Pool: Start/Ende UTC setzen (⚙ Nested)", "error");
        openModal("modalNap");
        return;
      }
      // Guard: warn on very long windows
      const spanH = (Date.parse(win.end) - Date.parse(win.start)) / 3600000;
      if (spanH > 72) {
        const ok = window.confirm(
          "Nested-Backtest-Fenster ist " + Math.round(spanH) + " Stunden lang.\n"
          + win.start + " → " + win.end + "\n\n"
          + "Lange Fenster sind langsam. Trotzdem starten?"
        );
        if (!ok) {
          openModal("modalNap");
          return;
        }
      }
      const showRejected = !!(($("napShowRejectedModal") && $("napShowRejectedModal").checked)
        || ($("researchNapShowRejected") && $("researchNapShowRejected").checked));
      if ($("researchNapShowRejected")) $("researchNapShowRejected").checked = showRejected;
      if ($("napShowRejectedModal")) $("napShowRejectedModal").checked = showRejected;
      const body = {
        strategy_id: "a_plus_nested_ask_pool_edge_short_v1",
        symbol: state.symbol,
        start: win.start,
        end: win.end,
        show_rejected: showRejected,
      };
      const runBtn = $("researchBtRunBtn");
      if (runBtn) runBtn.disabled = true;
      updateNapRangeHint();
      setStatus(
        "Nested Ask Pool Edge Short startet · "
          + body.symbol + " · " + body.start + " → " + body.end
          + " · Research, SHORT only"
      );
      try {
        const started = await sendJson("/api/research/backtester/run", "POST", body, {
          sourceAction: "nap-run",
        });
        const jobId = started.job_id;
        if (!jobId) {
          setStatus("Nested Ask Pool: keine Job-ID", "error");
          if (runBtn) runBtn.disabled = false;
          return;
        }
        setStatus("Nested Ask Pool Job " + jobId + " · " + (started.state || "queued")
          + " · " + body.start + " → " + body.end);
        const pollOnce = async function () {
          try {
            const url = "/api/research/nested-ask-pool/status?job_id=" + encodeURIComponent(jobId);
            const res = await fetch(url, { credentials: "same-origin" });
            const job = await res.json().catch(function () { return {}; });
            if (!res.ok) throw httpError(res, job, url);
            const st = job.state || "?";
            const pct = job.progress_percent != null ? (job.progress_percent + "%") : "–";
            setStatus(
              "Nested Ask Pool " + st + " · " + pct + " · Job " + jobId
                + " · " + (job.signal_start || body.start) + " → " + (job.signal_end_exclusive || body.end)
                + (job.message ? (" — " + job.message) : "")
            );
            if (st === "completed") {
              const snap = await sendJson("/api/research/nested-ask-pool/import", "POST", {
                job_id: jobId,
              }, { sourceAction: "nap-import" });
              applyWorkspace(snap);
              await refreshOverlaysVisible();
              const sum = (snap.nested_ask_pool_result || {}).summary
                || ((snap.nested_ask_pool || {}).summary) || {};
              const bits = [
                "Nested Ask Pool fertig",
                "Fenster " + (sum.start_utc || body.start) + " → " + (sum.end_utc || body.end),
                "Cand=" + (sum.candidates != null ? sum.candidates : "–"),
                "Fills=" + (sum.fills != null ? sum.fills : "–"),
                "WR=" + (sum.winrate != null ? Number(sum.winrate).toFixed(3) : "–"),
                "Exp=" + (sum.net_expectancy != null ? Number(sum.net_expectancy).toFixed(4) : "–"),
                "PF=" + (sum.profit_factor != null ? Number(sum.profit_factor).toFixed(3) : "–"),
                "Run=" + (sum.run_id != null ? sum.run_id : "–"),
                "Research simulation — keine Live-Trades",
              ];
              if (sum.sample_note) bits.push(sum.sample_note);
              setStatus(bits.join(" · "));
              if (runBtn) runBtn.disabled = false;
              return;
            }
            if (st === "failed") {
              setStatus(
                "Nested Ask Pool fehlgeschlagen: " + (job.message || job.error || "failed"),
                "error"
              );
              if (runBtn) runBtn.disabled = false;
              return;
            }
            state._napPollTimer = setTimeout(function () {
              pollOnce().catch(function (err) {
                setStatus("Nested Ask Pool Statusfehler: " + (err.message || err), "error");
                if (runBtn) runBtn.disabled = false;
              });
            }, 2500);
          } catch (err) {
            setStatus("Nested Ask Pool Statusfehler: " + (err.message || err), "error");
            if (runBtn) runBtn.disabled = false;
          }
        };
        await pollOnce();
      } catch (err) {
        setStatus("Nested Ask Pool Start fehlgeschlagen: " + (err.message || err), "error");
        if (runBtn) runBtn.disabled = false;
      }
    }

    function ensureNapDefaults() {
      // Prefer explicit modal values; otherwise seed from chart history or last 1 day.
      if ($("napStart") && $("napStart").value && $("napEnd") && $("napEnd").value) {
        updateNapRangeHint();
        return;
      }
      const chart = resolveEzmWindowIso();
      let start;
      let end;
      if (chart) {
        start = new Date(Date.parse(chart.start));
        end = new Date(Date.parse(chart.end));
        // If chart history is > 3d, default Nested to last 1d ending at chart end (safer).
        if ((end - start) > 3 * 86400000) {
          start = new Date(end.getTime() - 86400000);
        }
      } else {
        end = new Date();
        start = new Date(end.getTime() - 86400000);
      }
      if ($("napStart") && !$("napStart").value) $("napStart").value = toLocalInputValue(start);
      if ($("napEnd") && !$("napEnd").value) $("napEnd").value = toLocalInputValue(end);
      updateNapRangeHint();
    }

    function updateNapRangeHint() {
      const hint = $("researchNapRangeHint") || $("napRangeHint");
      const modalHint = $("napRangeHint");
      const s = ($("napStart") || {}).value || "";
      const e = ($("napEnd") || {}).value || "";
      const text = (s && e)
        ? ("Nested-Fenster UTC: " + s.replace("T", " ") + " → " + e.replace("T", " "))
        : "Nested-Fenster: bitte Start/Ende setzen (⚙ Nested)";
      if ($("researchNapRangeHint")) $("researchNapRangeHint").textContent = text;
      if (modalHint) modalHint.textContent = text + " · nur aktuelles Symbol · Research SHORT only";
    }

    function resolveNapWindowIso() {
      ensureNapDefaults();
      const s = fromLocalInputValue(($("napStart") || {}).value);
      const e = fromLocalInputValue(($("napEnd") || {}).value);
      if (!s || !e) return null;
      if (!(Date.parse(e) > Date.parse(s))) return null;
      return { start: s, end: e };
    }

    function setNapWindowFromUnix(fromUnix, toUnix) {
      if (fromUnix == null || toUnix == null) return;
      const start = new Date(Math.floor(Number(fromUnix)) * 1000);
      const end = new Date(Math.floor(Number(toUnix)) * 1000);
      if ($("napStart")) $("napStart").value = toLocalInputValue(start);
      if ($("napEnd")) $("napEnd").value = toLocalInputValue(end);
      updateNapRangeHint();
    }

    async function runPoolSignalsBacktest() {
      if (!state.symbol) return;
      const end = new Date();
      const start = new Date(end.getTime() - 3 * 86400 * 1000);
      // Prefer chart history custom range when set
      let startIso = start.toISOString();
      let endIso = end.toISOString();
      if (($("researchHistoryPreset") || {}).value === "custom"
          && ($("researchHistoryStart") || {}).value
          && ($("researchHistoryEnd") || {}).value) {
        startIso = fromLocalInputValue($("researchHistoryStart").value);
        endIso = fromLocalInputValue($("researchHistoryEnd").value);
      }
      const body = {
        strategy_id: "a_plus_liquidity_pool_signal_scanner_v1",
        symbol: state.symbol,
        start: startIso,
        end: endIso,
        display_mode: "confirmed",
      };
      setStatus("A+ Pool Signals Scan " + body.symbol + " …");
      try {
        const snap = await sendJson("/api/research/backtester/run", "POST", body, { sourceAction: "aps-run" });
        applyWorkspace(snap);
        syncPoolSignalsUi(snap);
        await refreshOverlaysVisible();
        const ps = snap.pool_signals || {};
        const res = snap.pool_signals_result || {};
        setStatus(
          "A+ Pool Signals bereit · "
            + (res.n_confirmed != null ? res.n_confirmed : (ps.n_confirmed || 0))
            + " bestätigt · Research — keine Orders"
            + (ps.message ? " — " + ps.message : "")
        );
      } catch (err) {
        setStatus("A+ Pool Signals fehlgeschlagen: " + (err.message || err), "error");
      }
    }

    function ensureCswDefaults() {
      const end = new Date();
      const start = new Date(end.getTime() - 8 * 3600 * 1000);
      if ($("cswStart") && !$("cswStart").value) $("cswStart").value = toLocalInputValue(start);
      if ($("cswEnd") && !$("cswEnd").value) $("cswEnd").value = toLocalInputValue(end);
    }

    function fmtPct(v) {
      if (v == null || v === "") return "—";
      const n = Number(v);
      return Number.isFinite(n) ? n.toFixed(3) + "%" : String(v);
    }

    function fmtCswHorizonOutcomes(o, label) {
      if (!o) return null;
      const p = label;
      return {
        mfe_pct: o["mfe_" + p + "_pct"],
        mfe_at: o["mfe_" + p + "_at"],
        minutes_to_mfe: o["minutes_to_mfe_" + p],
        mae_pct: o["mae_" + p + "_pct"],
        mae_at: o["mae_" + p + "_at"],
        minutes_to_mae: o["minutes_to_mae_" + p],
        close_return_pct: o["close_return_" + p + "_pct"],
        first_extreme: o["first_extreme_" + p],
        coverage: o["coverage_" + p],
        first_hit: o["first_hit_" + p] || null,
      };
    }

    function fmtCswOutcomes(o) {
      if (!o) return null;
      return {
        entry_variant: o.entry_variant || "AGGRESSIVE",
        mfe_1h_pct: o.mfe_1h_pct,
        mae_1h_pct: o.mae_1h_pct,
        mfe_4h_pct: o.mfe_4h_pct,
        mae_4h_pct: o.mae_4h_pct,
        "1h": fmtCswHorizonOutcomes(o, "1h"),
        "4h": fmtCswHorizonOutcomes(o, "4h"),
        ema9_side_at_entry: o.ema9_side_at_entry,
        overlapping_outcome: o.overlapping_outcome,
        same_cluster_family: o.same_cluster_family,
        previous_entry_still_in_horizon: o.previous_entry_still_in_horizon,
      };
    }

    function updateCswNav(snap) {
      const cs = (snap && snap.cluster_sweep) || (state.workspace && state.workspace.cluster_sweep) || {};
      const n = cs.n_events || 0;
      const idx = (cs.event_index || 0) + (n ? 1 : 0);
      if ($("researchCswIndex")) $("researchCswIndex").textContent = (n ? idx : 0) + "/" + n;
      const badge = $("researchCswDebugBadge");
      if (badge) {
        const debug = !!(cs.meta && cs.meta.debug_low_pool_zones);
        badge.hidden = !debug;
      }
      const panel = $("cswEventPanel");
      const detail = $("cswEventDetail");
      if (panel && detail && cs.event) {
        panel.hidden = false;
        const e = cs.event;
        const oc = e.outcomes_1h_4h || null;
        detail.textContent = JSON.stringify({
          setup: {
            event_id: e.event_id,
            direction: e.direction,
            status: e.final_status,
            confirmation_type: e.confirmation_type,
            confirmation_at: e.confirmation_at,
            entry_at: e.entry_at,
            entry_price: e.entry_price,
            invalidated_at: e.invalidated_at,
          },
          cluster: {
            cluster_id: e.cluster_id,
            pool_count: e.cluster_pool_count,
            bounds: [e.cluster_low, e.cluster_high],
            strength_mean: e.cluster_strength_mean,
            created_at: e.cluster_created_at,
            as_of: e.cluster_as_of,
            prior_touch_count: e.prior_touch_count,
          },
          ema_audit: e.ema_audit,
          coverage: e.orderflow_coverage,
          outcomes_1h_4h: fmtCswOutcomes(oc),
          outcomes_summary_line: oc ? (
            "MFE 1h " + fmtPct(oc.mfe_1h_pct) + " · MAE 1h " + fmtPct(oc.mae_1h_pct)
            + " · MFE 4h " + fmtPct(oc.mfe_4h_pct) + " · MAE 4h " + fmtPct(oc.mae_4h_pct)
            + " · 1h " + (oc.first_extreme_1h || "—")
            + " · cov1h " + (oc.coverage_1h || "—")
            + (oc.overlapping_outcome ? " · OVERLAP" : "")
          ) : null,
          legacy_bar_outcomes: { mfe: e.mfe, mae: e.mae },
        }, null, 2);
      }
    }

    async function runClusterSweepBacktest() {
      if (!state.symbol) return;
      ensureCswDefaults();
      const debug = !!($("cswDebugLowPool") && $("cswDebugLowPool").checked);
      let minPools = Number(($("cswMinPools") || {}).value || 3);
      if (debug) minPools = Math.min(minPools, 1);
      const tf = (($("cswTf") || {}).value) || "5m";
      const body = {
        strategy_id: "cluster_sweep_ema_9_20_59",
        symbol: state.symbol,
        timeframe: tf,
        start: fromLocalInputValue($("cswStart").value),
        end: fromLocalInputValue($("cswEnd").value),
        minimum_cluster_pools: minPools,
        debug_low_pool: debug,
        ema_fast: Number(($("cswEmaFast") || {}).value || 9),
        ema_medium: Number(($("cswEmaMed") || {}).value || 20),
        ema_slow: Number(($("cswEmaSlow") || {}).value || 59),
        show_detail_markers: !!($("cswDetailMarkers") && $("cswDetailMarkers").checked),
        expire_bars: Number(($("cswExpire") || {}).value || 24),
      };
      setStatus("Cluster Sweep Backtest " + body.symbol + " " + body.timeframe + " …");
      try {
        const snap = await sendJson("/api/research/backtester/run", "POST", body, { sourceAction: "csw-run" });
        applyWorkspace(snap);
        updateCswNav(snap);
        const meta = (snap.cluster_sweep_result && snap.cluster_sweep_result.meta) || {};
        setStatus(
          "Cluster Sweep bereit · " + (meta.n_events || 0) + " Events · "
            + "bull=" + (meta.n_bullish || 0) + " bear=" + (meta.n_bearish || 0)
            + " · Backtester klicken zum Einblenden"
            + (meta.debug_low_pool_zones ? " · LOW-POOL DEBUG" : "")
        );
        const cs = snap.cluster_sweep || {};
        const ev = cs.event || {};
        const focus = ev.confirmation_at || ev.entry_at || ev.approach_at || ev.first_touch_at;
        await syncChartAfterBacktest(body.start, body.end, focus);
      } catch (err) {
        setStatus("Cluster Sweep fehlgeschlagen: " + (err.message || err), "error");
      }
    }

    async function zoomToClusterEvent(ev) {
      if (!ev) return;
      const t0 = Date.parse(ev.approach_at || ev.first_touch_at || ev.cluster_entry_at || "");
      const t1 = Date.parse(ev.entry_at || ev.confirmation_at || ev.invalidated_at || ev.first_touch_at || "");
      if (!t0) return;
      const from = (t0 / 1000) - 30 * 60;
      const to = ((t1 || t0) / 1000) + 30 * 60;
      await Promise.all(PANE_IDS.map(async function (pid) {
        const pane = state.panes[pid];
        if (!pane) return;
        const chart = api(pane) || await whenReady(pane, 4000);
        if (!chart || !chart.setVisibleTimeRange) return;
        try { chart.setVisibleTimeRange(from, to); } catch (e) { /* ignore */ }
      }));
    }

    async function zoomToEdcCandidate(c) {
      if (!c) return;
      const t0 = Date.parse(c.candidate_at || c.decision_at || "");
      if (!t0) return;
      const tf = String(c.timeframe || "15m");
      const tfMin = tf.endsWith("m") ? parseInt(tf, 10) || 15 : 15;
      const pad = 25 * tfMin * 60;
      const from = (t0 / 1000) - pad;
      const to = (t0 / 1000) + pad;
      await Promise.all(PANE_IDS.map(async function (pid) {
        const pane = state.panes[pid];
        if (!pane) return;
        const chart = api(pane) || await whenReady(pane, 4000);
        if (!chart || !chart.setVisibleTimeRange) return;
        try { chart.setVisibleTimeRange(from, to); } catch (e) { /* ignore */ }
      }));
    }

    const btD26DisplaySel = $("researchBtD26DisplayMode");
    if (btD26DisplaySel) {
      syncBtD26DisplayModeUi();
      btD26DisplaySel.addEventListener("change", async function () {
        try {
          localStorage.setItem(BT_D26_DISPLAY_MODE_KEY, btD26DisplaySel.value);
        } catch (e) { /* ignore */ }
        if (!isBtD26DynamicSelectorStrategy(btStrategy())) return;
        visibleIds().forEach(function (pid) {
          const pane = state.panes[pid];
          if (pane) scheduleBtD26DynamicSelector(pane);
        });
      });
    }

    if ($("researchBtStrategy")) {
      $("researchBtStrategy").addEventListener("change", async function () {
        syncBtStrategyUi();
        const sid = btStrategy();
        if (isBtFrozenMonthResearchStrategy(sid)) {
          await clearAllBtFrozenMonthResearchLayers();
          await refreshOverlaysVisible();
          const cfg = BT_FROZEN_MONTH_RESEARCH[sid] || {};
          setStatus("Strategie: " + (cfg.label || sid) + " · Backtester lädt gespeicherte Research-Trades");
          return;
        }
        if (isBtD7PoolLandscapeStrategy(sid)) {
          await refreshOverlaysVisible();
          setStatus("Strategie: Pool Landscape SHORT · Backtester lädt latest_result.json");
          return;
        }
        try {
          applyWorkspace(await sendJson("/api/research/backtester/load", "POST", {
            strategy_id: "cluster_sweep_ema_9_20_59",
            symbol: state.symbol,
            visible: false,
          }, { sourceAction: "strategy-switch" }));
          applyWorkspace(await sendJson("/api/research/backtester/load", "POST", {
            strategy_id: "ema_dual_cross_multisource_v1",
            symbol: state.symbol,
            visible: false,
          }, { sourceAction: "strategy-switch" }));
          applyWorkspace(await sendJson("/api/research/backtester/load", "POST", {
            strategy_id: "ema_zone_microstructure_confirmation_v1",
            symbol: state.symbol,
            visible: false,
          }, { sourceAction: "strategy-switch" }));
          applyWorkspace(await sendJson("/api/research/backtester/load", "POST", {
            strategy_id: "a_plus_liquidity_pool_signal_scanner_v1",
            symbol: state.symbol,
            display_mode: "off",
            layer_only: true,
          }, { sourceAction: "strategy-switch" }));
        } catch (e) { /* ignore */ }
        try {
          await syncResearchBacktesterLayersOnStrategyChange(sid);
          repaintExactOriginDensityAllVisiblePanes();
        } catch (e) { /* ignore */ }
        await refreshOverlaysVisible();
        setStatus("Strategie: " + sid);
      });
      syncBtStrategyUi();
    }
    if ($("researchPoolSignalsMode")) {
      $("researchPoolSignalsMode").addEventListener("change", async function () {
        if (btStrategy() !== "a_plus_liquidity_pool_signal_scanner_v1") return;
        try {
          await applyPoolSignalsMode(poolSignalsMode());
        } catch (err) {
          setStatus("A+ Pool Signals fehlgeschlagen: " + (err.message || err), "error");
        }
      });
    }
    if ($("researchEzmLayerMode")) {
      $("researchEzmLayerMode").addEventListener("change", async function () {
        if (btStrategy() !== "ema_zone_microstructure_confirmation_v1") return;
        try {
          await applyEzmLayerMode(ezmLayerMode());
        } catch (err) {
          setStatus("EZM Layer fehlgeschlagen: " + (err.message || err), "error");
        }
      });
    }
    if ($("researchBtRunBtn")) $("researchBtRunBtn").addEventListener("click", runActiveBacktest);
    if ($("cswRunFromModal")) $("cswRunFromModal").addEventListener("click", async function () {
      await runClusterSweepBacktest();
    });
    if ($("edcRunFromModal")) $("edcRunFromModal").addEventListener("click", async function () {
      await runEmaDualCrossBacktest();
    });
    if ($("researchEdcSettingsBtn")) {
      $("researchEdcSettingsBtn").addEventListener("click", function () {
        ensureEdcDefaults();
        $("modalEdc").hidden = false;
      });
    }
    if ($("researchNapSettingsBtn")) {
      $("researchNapSettingsBtn").addEventListener("click", function () {
        ensureNapDefaults();
        if ($("napShowRejectedModal") && $("researchNapShowRejected")) {
          $("napShowRejectedModal").checked = !!$("researchNapShowRejected").checked;
        }
        openModal("modalNap");
      });
    }
    if ($("napRunFromModal")) {
      $("napRunFromModal").addEventListener("click", async function () {
        closeModal("modalNap");
        await runNestedAskPoolBacktest();
      });
    }
    if ($("napUseChartRange")) {
      $("napUseChartRange").addEventListener("click", function () {
        const chart = resolveEzmWindowIso();
        if (!chart) {
          setStatus("Keine Chart-History geladen — Preset/Custom anwenden", "error");
          return;
        }
        setNapWindowFromUnix(
          Math.floor(Date.parse(chart.start) / 1000),
          Math.floor(Date.parse(chart.end) / 1000)
        );
      });
    }
    if ($("napUse1d")) {
      $("napUse1d").addEventListener("click", function () {
        const end = new Date();
        const start = new Date(end.getTime() - 86400000);
        if ($("napStart")) $("napStart").value = toLocalInputValue(start);
        if ($("napEnd")) $("napEnd").value = toLocalInputValue(end);
        updateNapRangeHint();
      });
    }
    if ($("napUse3d")) {
      $("napUse3d").addEventListener("click", function () {
        const end = new Date();
        const start = new Date(end.getTime() - 3 * 86400000);
        if ($("napStart")) $("napStart").value = toLocalInputValue(start);
        if ($("napEnd")) $("napEnd").value = toLocalInputValue(end);
        updateNapRangeHint();
      });
    }
    ["napStart", "napEnd"].forEach(function (id) {
      if ($(id)) $(id).addEventListener("change", updateNapRangeHint);
    });
    if ($("napShowRejectedModal") && $("researchNapShowRejected")) {
      $("napShowRejectedModal").addEventListener("change", function () {
        $("researchNapShowRejected").checked = !!$("napShowRejectedModal").checked;
      });
      $("researchNapShowRejected").addEventListener("change", function () {
        $("napShowRejectedModal").checked = !!$("researchNapShowRejected").checked;
      });
    }
    if ($("researchEdcPrev")) {
      $("researchEdcPrev").addEventListener("click", async function () {
        const snap = await sendJson("/api/research/backtester/ema-dual-cross/nav", "POST", { delta: -1 });
        applyWorkspace(snap);
        updateEdcNav(snap);
        await zoomToEdcCandidate(((snap.ema_dual_cross || {}).candidate));
      });
    }
    if ($("researchEdcNext")) {
      $("researchEdcNext").addEventListener("click", async function () {
        const snap = await sendJson("/api/research/backtester/ema-dual-cross/nav", "POST", { delta: 1 });
        applyWorkspace(snap);
        updateEdcNav(snap);
        await zoomToEdcCandidate(((snap.ema_dual_cross || {}).candidate));
      });
    }
    if ($("researchEdcZoom")) {
      $("researchEdcZoom").addEventListener("click", async function () {
        const ed = (state.workspace || {}).ema_dual_cross || {};
        await zoomToEdcCandidate(ed.candidate);
      });
    }
    if ($("researchCswSettingsBtn")) {
      $("researchCswSettingsBtn").addEventListener("click", function () {
        ensureCswDefaults();
        $("modalCsw").hidden = false;
      });
    }
    if ($("researchCswPrev")) {
      $("researchCswPrev").addEventListener("click", async function () {
        const snap = await sendJson("/api/research/backtester/cluster-sweep/nav", "POST", { delta: -1 });
        applyWorkspace(snap);
        updateCswNav(snap);
        await zoomToClusterEvent((snap.cluster_sweep || {}).event);
      });
    }
    if ($("researchCswNext")) {
      $("researchCswNext").addEventListener("click", async function () {
        const snap = await sendJson("/api/research/backtester/cluster-sweep/nav", "POST", { delta: 1 });
        applyWorkspace(snap);
        updateCswNav(snap);
        await zoomToClusterEvent((snap.cluster_sweep || {}).event);
      });
    }
    if ($("researchCswZoom")) {
      $("researchCswZoom").addEventListener("click", async function () {
        const cs = (state.workspace || {}).cluster_sweep || {};
        await zoomToClusterEvent(cs.event);
      });
    }

    $("researchBacktesterBtn").addEventListener("click", async function () {
      if (!state.symbol) return;
      if (isBtD23SetupScannerStrategy(btStrategy())) {
        setStatus("Setup Scanner: lade PLANNED setups …");
        try {
          await applyBtD23SetupScannerBacktester(true);
        } catch (err) {
          setStatus("BT-D23 Laden fehlgeschlagen: " + (err.message || err), "error");
        }
        return;
      }
      if (isBtD26DynamicSelectorStrategy(btStrategy())) {
        setStatus("Dynamic Selector: lade PLANNED setups …");
        try {
          await applyBtD26DynamicSelectorBacktester(true);
        } catch (err) {
          setStatus("BT-D26 Laden fehlgeschlagen: " + (err.message || err), "error");
        }
        return;
      }
      if (isBtFrozenMonthResearchStrategy(btStrategy())) {
        const sid = btStrategy();
        const cfg = BT_FROZEN_MONTH_RESEARCH[sid] || {};
        const loadMsg = sid === "ema59_e1c_long_signals_july_2026_research"
          ? (cfg.label || sid) + ": lade EMA59-Signale …"
          : (cfg.label || sid) + ": lade gespeicherte Research-Trades …";
        setStatus(loadMsg);
        try {
          await applyBtFrozenMonthResearchBacktester(sid, true);
        } catch (err) {
          setStatus("Frozen month Laden fehlgeschlagen: " + (err.message || err), "error");
        }
        return;
      }
      if (isBtD46ChronologicalBacktesterStrategy(btStrategy())) {
        setStatus("Chronological Backtester: lade BT-D47 overlay …");
        try {
          await applyBtD46ChronologicalBacktester(true);
        } catch (err) {
          setStatus("BT-D46 Laden fehlgeschlagen: " + (err.message || err), "error");
        }
        return;
      }
      if (isBtD7PoolLandscapeStrategy(btStrategy())) {
        setStatus("Lade latest_result.json (BT-D12 Pool Landscape) …");
        try {
          await applyBtD12PoolLandscapeBacktester(true);
        } catch (err) {
          setStatus("BT-D12 Laden fehlgeschlagen: " + (err.message || err), "error");
        }
        return;
      }
      if (isExitPoolStrategy(btStrategy())) {
        const exitSid = btStrategy();
        setStatus("Exit-Pool Backtester: lade nur Longs Entry/SL/TP für " + state.symbol + " …");
        try {
          // Kill foreign A+/EZM marker layers first — they were painting 21/09 signals.
          try {
            applyWorkspace(await sendJson("/api/research/backtester/load", "POST", {
              strategy_id: "a_plus_liquidity_pool_signal_scanner_v1",
              symbol: state.symbol,
              display_mode: "off",
              layer_only: true,
            }, { sourceAction: "strategy-switch" }));
            applyWorkspace(await sendJson("/api/research/backtester/load", "POST", {
              strategy_id: "ema_zone_microstructure_confirmation_v1",
              symbol: state.symbol,
              visible: false,
            }, { sourceAction: "strategy-switch" }));
            applyWorkspace(await sendJson("/api/research/backtester/load", "POST", {
              strategy_id: "a_plus_nested_ask_pool_edge_short_v1",
              symbol: state.symbol,
              visible: false,
            }, { sourceAction: "strategy-switch" }));
          } catch (e) { /* ignore */ }
          syncBtStrategyUi();

          const snap = await sendJson("/api/research/backtester/load", "POST", {
            strategy_id: exitSid,
            symbol: state.symbol,
            clear_other_strategies: true,
            visible: true,
          }, { sourceAction: "backtester" });
          const bt = snap.backtester || {};
          if (bt.strategy_id && bt.strategy_id !== "ob_exit_pool_liquidity_v1") {
            setStatus(
              "Backtester-API liefert noch Strategie '" + bt.strategy_id
                + "' statt Exit-Pool — Dashboard neu starten nötig",
              "error"
            );
            return;
          }
          if (bt.source && bt.source !== "exit_pool_backtester") {
            setStatus(
              "Backtester-API source='" + bt.source
                + "' (erwartet exit_pool_backtester) — Dashboard neu starten",
              "error"
            );
            return;
          }
          applyWorkspace(snap);
          syncBtStrategyUi();
          const span = bt.time_span || {};
          let zoomed = false;
          const syncOn = $("researchSyncChartAfterBt") && $("researchSyncChartAfterBt").checked;
          if (syncOn && bt.loaded > 0 && span.start && span.end) {
            // Camera jump only — History Weeks / preset stays intact (see zoomChartToIsoRange).
            zoomed = !!(await zoomChartToIsoRange(span.start, span.end, span.focus || span.start));
            if (!zoomed && $("researchGoTo")) {
              $("researchGoTo").value = String(span.focus || span.start).replace("Z", "");
              try {
                await goToDateTime();
                zoomed = true;
              } catch (e) { /* ignore */ }
            }
          } else {
            await refreshOverlaysVisible();
          }
          const sum = bt.summary || {};
          const sumLabel = (sum.sum_pnl_pct != null)
            ? (" · Summe PnL " + Number(sum.sum_pnl_pct).toFixed(2) + "%")
            : "";
          const ignoreLabel = (bt.n_ignored != null && bt.n_ignored > 0)
            ? (" · ignored " + bt.n_ignored)
            : "";
          const reportLabel = bt.baseline_label
            || bt.report_name
            || bt.baseline
            || "";
          setStatus(
            "Backtester " + state.symbol + " · Exit Pool · NUR LONGS"
              + (reportLabel ? (" · " + reportLabel) : "") + " · "
              + (bt.visible === false ? "ausgeblendet · " : "")
              + (bt.loaded || 0) + "/" + (bt.n_expected_longs || bt.loaded || 0) + " gezeichnet"
              + ignoreLabel
              + (bt.tp_sl ? " · TP/SL " + bt.tp_sl : "")
              + sumLabel
              + (span.start ? " · Fenster " + String(span.start).slice(0, 16) + " … " + String(span.end).slice(5, 16) : "")
              + (bt.loaded > 0 && !zoomed ? " · Zoom fehlgeschlagen — GO TO 2026-09-07T08:45:00Z" : "")
              + (bt.message ? " — " + bt.message : "")
          );
        } catch (err) {
          setStatus("Backtester fehlgeschlagen: " + (err.message || err), "error");
        }
        return;
      }
      if (btStrategy() === "cluster_sweep_ema_9_20_59") {
        setStatus("Cluster Sweep Backtester umschalten …");
        try {
          const snap = await sendJson("/api/research/backtester/load", "POST", {
            strategy_id: "cluster_sweep_ema_9_20_59",
            symbol: state.symbol,
          }, { sourceAction: "backtester" });
          applyWorkspace(snap);
          updateCswNav(snap);
          await refreshOverlaysVisible();
          const bt = snap.backtester || {};
          const cs = snap.cluster_sweep || {};
          setStatus(
            "Cluster Sweep " + state.symbol + " · "
              + (bt.visible ? "sichtbar" : "ausgeblendet") + " · "
              + (cs.n_events || 0) + " Events"
              + ((cs.meta && cs.meta.debug_low_pool_zones) ? " · LOW-POOL DEBUG" : "")
          );
        } catch (err) {
          setStatus("Backtester fehlgeschlagen: " + (err.message || err), "error");
        }
        return;
      }
      if (btStrategy() === "ema_dual_cross_multisource_v1") {
        setStatus("EMA Dual Cross Backtester umschalten …");
        try {
          const snap = await sendJson("/api/research/backtester/load", "POST", {
            strategy_id: "ema_dual_cross_multisource_v1",
            symbol: state.symbol,
          }, { sourceAction: "backtester" });
          applyWorkspace(snap);
          updateEdcNav(snap);
          await refreshOverlaysVisible();
          const bt = snap.backtester || {};
          const ed = snap.ema_dual_cross || {};
          setStatus(
            "EMA Dual Cross " + state.symbol + " · "
              + (bt.visible ? "sichtbar" : "ausgeblendet") + " · "
              + (ed.n_candidates || 0) + " Kandidaten"
          );
        } catch (err) {
          setStatus("Backtester fehlgeschlagen: " + (err.message || err), "error");
        }
        return;
      }
      if (btStrategy() === "ema_zone_microstructure_confirmation_v1") {
        setStatus("EZM Backtester umschalten …");
        try {
          const snap = await sendJson("/api/research/backtester/load", "POST", {
            strategy_id: "ema_zone_microstructure_confirmation_v1",
            symbol: state.symbol,
            ezm_layer_mode: ezmLayerMode(),
          }, { sourceAction: "backtester" });
          applyWorkspace(snap);
          syncEzmLayerUi(snap);
    syncPoolSignalsUi(snap);
          await refreshOverlaysVisible();
          const bt = snap.backtester || {};
          const ez = snap.ezm || {};
          setStatus(
            "EZM " + state.symbol + " · "
              + ezmLayerModeLabel(ez.layer_mode || ezmLayerMode()) + " · "
              + (bt.visible ? "sichtbar" : "ausgeblendet") + " · "
              + (ez.n_setup_markers || bt.n_setup_markers || 0) + " Setup · "
              + (ez.n_micro_markers || bt.n_micro_markers || 0) + " Micro · keine Trades/PnL"
          );
        } catch (err) {
          setStatus("Backtester fehlgeschlagen: " + (err.message || err), "error");
        }
        return;
      }
      if (btStrategy() === "a_plus_liquidity_pool_signal_scanner_v1") {
        setStatus("A+ Pool Signals laden …");
        try {
          // Backtester prefers confirmed/debug/all_states. "Aktive Pläne" on historical
          // imports still paints confirmed as arrows only (no ENTRY/TP/SL axis spam).
          const desired = poolSignalsMode();
          const next = (desired === "off") ? "confirmed" : desired;
          const snap = await sendJson("/api/research/backtester/load", "POST", {
            strategy_id: "a_plus_liquidity_pool_signal_scanner_v1",
            symbol: state.symbol,
            display_mode: next,
            layer_only: true,
            clear_other_strategies: true,
            auto_import: true,
            force_reimport: true,
          }, { sourceAction: "backtester" });
          applyWorkspace(snap);
          syncPoolSignalsUi(snap);
          const ps = snap.pool_signals || {};
          const bt = snap.backtester || {};
          const n = (ps.n_confirmed != null ? ps.n_confirmed : (bt.loaded || 0));
          const span = ps.time_span || {};
          // Markers are time-anchored (unlike old ENTRY/TP/SL price lines). Zoom to the
          // signal window or they sit off-screen while the chart stays on the live tip.
          let zoomed = false;
          if (n > 0 && span.start && span.end) {
            zoomed = !!(await zoomChartToIsoRange(span.start, span.end, span.focus || span.start));
          } else {
            await refreshOverlaysVisible();
          }
          setStatus(
            "Backtester " + state.symbol + " · a_plus_liquidity_pool_signal_scanner_v1 · "
              + poolSignalsModeLabel(ps.display_mode || next)
              + ": "
              + n
              + " bestätigt · Research — keine Orders"
              + (ps.message ? " — " + ps.message : "")
              + (span.start ? " · Zoom " + String(span.start).slice(0, 16) + "…" + String(span.end).slice(5, 16) : "")
              + (n > 0 && !zoomed ? " · Zoom fehlgeschlagen — manuell zu 25.–28. Aug scrollen" : "")
              + (n === 0 ? " — kein Import? Dashboard neu starten oder „Backtest starten“" : "")
          );
        } catch (err) {
          setStatus("Backtester fehlgeschlagen: " + (err.message || err), "error");
        }
        return;
      }
      if (isBtD7PoolLandscapeStrategy(btStrategy())) {
        setStatus("Lade latest_result.json (BT-D12 Pool Landscape) …");
        try {
          await applyBtD12PoolLandscapeBacktester(true);
        } catch (err) {
          setStatus("BT-D12 Laden fehlgeschlagen: " + (err.message || err), "error");
        }
        return;
      }
      // Safety net: never hit legacy stoch /load when frozen month research is selected.
      if (isBtFrozenMonthResearchStrategy(btStrategy())) {
        const sid = btStrategy();
        const cfg = BT_FROZEN_MONTH_RESEARCH[sid] || {};
        const loadMsg = sid === "ema59_e1c_long_signals_july_2026_research"
          ? (cfg.label || sid) + ": lade EMA59-Signale …"
          : (cfg.label || sid) + ": lade gespeicherte Research-Trades …";
        setStatus(loadMsg);
        try {
          await applyBtFrozenMonthResearchBacktester(sid, true);
        } catch (err) {
          setStatus("Frozen month Laden fehlgeschlagen: " + (err.message || err), "error");
        }
        return;
      }
      const strategy = lastStochStrategy();
      const jobId = lastStochResearchJob();
      const evalId = lastStochEvaluation();
      applyResearchJobSourceNote();
      setStatus("Backtester: lade " + (evalId ? "Evaluation " + evalId : (jobId ? "Job " + jobId : strategy)) + " für " + state.symbol + " …");
      try {
        const body = { symbol: state.symbol, strategy_id: "stoch_fade" };
        if (jobId) {
          body.job_id = jobId;
          if (evalId) {
            body.source = "FROZEN_RESEARCH_EVALUATION";
            body.evaluation_id = evalId;
          } else {
            body.source = "FROZEN_RESEARCH_JOB";
          }
        } else {
          body.hours = 48;
          body.strategy_version = strategy;
        }
        const snap = await sendJson("/api/research/backtester/load", "POST", body, { sourceAction: "backtester" });
        applyWorkspace(snap);
        await refreshOverlaysVisible();
        const bt = snap.backtester || {};
        const windowLabel = (bt.signal_start && bt.signal_end_exclusive)
          ? (" · Fenster " + bt.signal_start + " – " + bt.signal_end_exclusive)
          : "";
        const modeLabel = evalId
          ? ("FROZEN_RESEARCH_EVALUATION " + (bt.display_mode || "FROZEN_NO_BE50_EVALUATED"))
          : (jobId ? ("FROZEN_RESEARCH_JOB " + (bt.display_mode || "PLANNED_NO_OUTCOME")) : (bt.strategy_version || strategy));
        setStatus(
          "Backtester " + state.symbol + " · "
            + modeLabel
            + windowLabel + ": "
            + (bt.loaded || 0) + " Long/Short (Entry/TP/SL)"
            + (bt.skipped ? ", " + bt.skipped + " übersprungen" : "")
            + (evalId ? " — echte Exit-Marker · NO_BE50 / SL_FIRST · keine BE-Exits" : (jobId ? " — 4h-Planhorizont nur visuelle Projektion · keine Exit-/OPEN-/PnL-Marker" : ""))
            + (bt.message ? " — " + bt.message : "")
        );
      } catch (err) {
        setStatus("Backtester fehlgeschlagen: " + (err.message || err), "error");
      }
    });
    $("researchIndStoch").addEventListener("change", async function () {
      applyWorkspace(await sendJson("/api/research/indicator-enabled", "POST", {
        name: "stochastic", enabled: $("researchIndStoch").checked,
      }, { sourceAction: "stoch-toggle" }));
      await refreshIndicatorsVisible("stoch-toggle");
    });
    if ($("researchIndOi")) {
      $("researchIndOi").addEventListener("change", async function () {
        applyWorkspace(await sendJson("/api/research/indicator-enabled", "POST", {
          name: "open_interest", enabled: $("researchIndOi").checked,
        }, { sourceAction: "oi-toggle" }));
        await refreshIndicatorsVisible("oi-toggle");
      });
    }
    $("researchIndLld").addEventListener("change", async function () {
      applyWorkspace(await sendJson("/api/research/indicator-enabled", "POST", {
        name: "liquidity", enabled: $("researchIndLld").checked,
      }, { sourceAction: "lld-toggle" }));
      await refreshIndicatorsVisible("lld-toggle");
    });
    if ($("researchIndScannerPoolsCommon")) {
      $("researchIndScannerPoolsCommon").addEventListener("change", async function () {
        updateLldModalGuardsFromWorkspace(state.workspace);
        try {
          await refreshScannerCommonPools();
        } catch (err) {
          setStatus("Scanner Pools (COMMON): " + (err && err.message ? err.message : err), "error");
        }
      });
    }
    if ($("researchIndCausalLldLandscape")) {
      $("researchIndCausalLldLandscape").addEventListener("change", async function () {
        try {
          await refreshCausalLldLandscape(null, { force: true });
        } catch (err) {
          setStatus("Causal LLD Landscape: " + (err && err.message ? err.message : err), "error");
        }
      });
    }
    if ($("researchIndLiveMicroLldV2")) {
      $("researchIndLiveMicroLldV2").addEventListener("change", async function () {
        rememberLiveMicroLldV2Toggles();
        try {
          await refreshLiveMicroLldV2(null, { force: true });
        } catch (err) {
          setStatus("Live Micro LLD V2: " + (err && err.message ? err.message : err), "error");
        }
      });
    }
    if ($("researchIndLiveMicroLldV2ChTest")) {
      $("researchIndLiveMicroLldV2ChTest").addEventListener("change", async function () {
        try {
          await refreshLiveMicroLldV2ChTest(null, { force: true });
        } catch (err) {
          setStatus("V2 CH Test Pools: " + (err && err.message ? err.message : err), "error");
        }
      });
    }
    if ($("researchIndHistoricalLmv2Pools")) {
      $("researchIndHistoricalLmv2Pools").addEventListener("change", async function () {
        if (historicalLmv2PoolsEnabled() && exactOriginDensityEnabled() && window.PD1ExactOriginResearch) {
          PD1ExactOriginResearch.disableExactOrigin();
        }
        state.historicalLmv2Cache = {};
        state.historicalLmv2ChunkStore = { chunks: {}, order: [] };
        updateHistoricalLmv2UiChrome();
        try {
          await refreshHistoricalLmv2(null, { force: true });
        } catch (err) {
          setStatus("Historical LLD V2 Pools: " + (err && err.message ? err.message : err), "error");
        }
      });
    }
    function onHistoricalLmv2LayerChange() {
      state.historicalLmv2Cache = {};
      state.historicalLmv2ChunkStore = { chunks: {}, order: [] };
      if (historicalLmv2PoolsEnabled()) {
        refreshHistoricalLmv2(null, { force: true }).catch(function (err) {
          setStatus("Historical LLD V2 Pools: " + (err && err.message ? err.message : err), "error");
        });
      }
    }
    if ($("researchIndHistoricalLmv2Active")) {
      $("researchIndHistoricalLmv2Active").addEventListener("change", onHistoricalLmv2LayerChange);
    }
    if ($("researchIndHistoricalLmv2Remaining")) {
      $("researchIndHistoricalLmv2Remaining").addEventListener("change", onHistoricalLmv2LayerChange);
    }
    if ($("researchIndHistoricalLmv2StaticTimeline")) {
      $("researchIndHistoricalLmv2StaticTimeline").addEventListener("change", async function () {
        state.historicalLmv2Cache = {};
        state.historicalLmv2ChunkStore = { chunks: {}, order: [] };
        state.historicalLmv2StaticBody = null;
        state.historicalLmv2StaticCache = { windows: {}, order: [] };
        resetHistoricalLmv2Preload(true);
        updateHistoricalLmv2UiChrome();
        try {
          await refreshHistoricalLmv2(null, { force: true });
        } catch (err) {
          setStatus("Historical static timeline: " + (err && err.message ? err.message : err), "error");
        }
      });
    }
    if ($("researchStaticTimelineLoad")) {
      $("researchStaticTimelineLoad").addEventListener("click", function () {
        if (state.historicalLmv2StaticInflight) {
          setStatus("Static load already running", "info");
          return;
        }
        if (historicalLmv2PreloadedStaticEnabled() && historicalLmv2PreloadReady()) {
          setStatus("Preload READY — use preloaded bundle or disable Preloaded static for lazy Load static", "info");
          return;
        }
        const histPd = historicalLmv2HistoricalPoolDetail();
        const parsed = SC_HELPERS
          ? SC_HELPERS.parseStaticTimelineSelectedRangeFromInputs()
          : null;
        state.historicalLmv2ExplicitLoad = true;
        updateHistoricalLmv2LoadStatus({
          phase: "STARTING",
          pd: histPd,
          selected_from: parsed ? unixToIsoZExact(parsed.from_close_unix) : null,
          selected_to: parsed ? unixToIsoZExact(parsed.to_close_unix) : null,
          message: parsed ? null : "invalid From/To — fix UTC fields",
        });
        if (!parsed) {
          state.historicalLmv2ExplicitLoad = false;
          updateHistoricalLmv2LoadStatus({ phase: "ERROR" });
          setStatus("Static: invalid From/To UTC", "error");
          return;
        }
        refreshHistoricalLmv2(null, { force: true, commitSelectedRange: true }).catch(function (err) {
          state.historicalLmv2ExplicitLoad = false;
          updateHistoricalLmv2LoadStatus({
            phase: "ERROR",
            message: err && err.message ? err.message : String(err),
          });
          setStatus("Historical static timeline: " + (err && err.message ? err.message : err), "error");
        });
      });
    }
    if ($("researchIndHistoricalLmv2PreloadedStatic")) {
      $("researchIndHistoricalLmv2PreloadedStatic").addEventListener("change", function () {
        resetHistoricalLmv2Preload(true);
        updateHistoricalLmv2UiChrome();
        refreshHistoricalLmv2(null, { force: true }).catch(function (err) {
          setStatus("Historical preload: " + (err && err.message ? err.message : err), "error");
        });
      });
    }
    document.querySelectorAll('input[name="researchHistoricalLmv2PoolDetail"]').forEach(function (el) {
      el.addEventListener("change", function () {
        invalidateHistoricalLmv2CachesForPdSwitch();
        updateHistoricalLmv2UiChrome();
        refreshHistoricalLmv2(null, { force: true }).catch(function (err) {
          setStatus("Historical PD switch: " + (err && err.message ? err.message : err), "error");
        });
      });
    });
    if ($("researchStaticTimelinePreload")) {
      $("researchStaticTimelinePreload").addEventListener("click", function () {
        runHistoricalLmv2Preload().catch(function (err) {
          setStatus("Historical preload: " + (err && err.message ? err.message : err), "error");
        });
      });
    }
    if ($("researchStaticTimelinePreloadCancel")) {
      $("researchStaticTimelinePreloadCancel").addEventListener("click", function () {
        cancelHistoricalLmv2Preload();
      });
    }
    if (window.PD1ExactOriginResearch && PD1ExactOriginResearch.install) {
      PD1ExactOriginResearch.install({
        $: $,
        state: state,
        paneSymbol: paneSymbol,
        isMultiManualMode: isMultiManualMode,
        visibleIds: visibleIds,
        syncOverlays: syncOverlays,
        api: api,
        SC_HELPERS: SC_HELPERS,
        isHistoricalReplay: isHistoricalReplay,
        decisionContext: liveMicroLldV2DecisionContext,
        historicalLmv2PoolsEnabled: historicalLmv2PoolsEnabled,
        historicalLmv2HistoricalPoolDetail: historicalLmv2HistoricalPoolDetail,
        updateHistoricalLmv2UiChrome: updateHistoricalLmv2UiChrome,
        updateHistoricalLmv2Hint: updateHistoricalLmv2Hint,
        VP_DEBOUNCE_MS: VP_DEBOUNCE_MS,
        setStatus: setStatus,
        mountDrawToolbar: mountDrawToolbar,
        exactOriginEnabledForPane: exactOriginEnabledForPane,
        focusPaneForExactOrigin: focusPaneForExactOrigin,
        setPaneExactOriginPoolStatus: setPaneExactOriginPoolStatus,
        persistPaneExactOriginFlag: persistPaneExactOriginFlag,
        syncExactOriginToolbarFromFocusPane: syncExactOriginToolbarFromFocusPane,
        suppressExactOriginToolbarEvent: function () {
          return suppressExactOriginToolbarEvent;
        },
        setMultiPaneExactOriginEnabled: setMultiPaneExactOriginEnabled,
      });
    }
    function onLiveMicroV2FilterChange() {
      rememberLiveMicroLldV2Toggles();
      state.liveMicroLldV2Cache = {};
      state.liveMicroLldV2ChTestCache = {};
    state.historicalLmv2Cache = {};
      state.historicalLmv2ChunkStore = { chunks: {}, order: [] };
      if (liveMicroLldV2Enabled()) {
        refreshLiveMicroLldV2(null, { force: true }).catch(function (err) {
          setStatus("Live Micro LLD V2: " + (err && err.message ? err.message : err), "error");
        });
      }
      if (liveMicroLldV2ChTestEnabled()) {
        refreshLiveMicroLldV2ChTest(null, { force: true }).catch(function (err) {
          setStatus("V2 CH Test Pools: " + (err && err.message ? err.message : err), "error");
        });
      }
    }
    if ($("researchLiveMicroV2PoolDetail")) {
      $("researchLiveMicroV2PoolDetail").addEventListener("change", onLiveMicroV2FilterChange);
    }
    if ($("researchIndLiveMicroLldV2Remaining")) {
      $("researchIndLiveMicroLldV2Remaining").addEventListener("change", onLiveMicroV2FilterChange);
    }
    document.querySelectorAll(".research-lmv2-type, .research-lmv2-strength").forEach(function (el) {
      el.addEventListener("change", onLiveMicroV2FilterChange);
    });
    if ($("researchScannerCommonMode")) {
      $("researchScannerCommonMode").addEventListener("change", async function () {
        if (!scannerPoolsCommonEnabled()) return;
        try {
          await refreshScannerCommonPools({ force: true });
        } catch (err) {
          setStatus("Scanner Pools (COMMON): " + (err && err.message ? err.message : err), "error");
        }
      });
    }
    $("trpEmaSettings").addEventListener("click", function () {
      renderEmaRows(((state.workspace || {}).ema || {}).lines || []);
      openModal("modalEma");
    });
    $("trpStochSettings").addEventListener("click", function () {
      fillStoch((state.workspace || {}).stochastic || {});
      openModal("modalStoch");
    });
    $("trpLldSettings").addEventListener("click", async function () {
      $("lldLicense").textContent = (state.workspace || {}).license_notice || "";
      fillLld((state.workspace || {}).liquidity || {});
      updateLldModalGuardsFromWorkspace(state.workspace);
      await refreshScannerPoolEngineLocked();
      openModal("modalLld");
    });
    $("emaAdd").addEventListener("click", function () {
      const used = new Set((state.emaDraft || []).map(function (l) { return l.period; }));
      let period = 50;
      while (used.has(period)) period += 1;
      state.emaDraft = (state.emaDraft || []).concat([{
        ema_id: "ema-" + Math.random().toString(16).slice(2, 12),
        enabled: true, period: period, color: "#3dcc91", line_width: 2, transparency: 0,
      }]);
      renderEmaRows(state.emaDraft);
    });
    $("emaApply").addEventListener("click", async function () {
      try {
        applyWorkspace(await sendJson("/api/research/settings", "PUT", { ema: { lines: state.emaDraft } }, {
          sourceAction: "ema-apply",
        }));
        closeModal("modalEma");
        await refreshIndicatorsVisible("ema-apply");
      } catch (err) {
        $("emaError").hidden = false;
        $("emaError").textContent = String(err.message || err);
      }
    });
    $("stochApply").addEventListener("click", async function () {
      try {
        applyWorkspace(await sendJson("/api/research/settings", "PUT", { stochastic: readStoch() }, {
          sourceAction: "stoch-apply",
        }));
        closeModal("modalStoch");
        await refreshIndicatorsVisible("stoch-apply");
      } catch (err) {
        $("stochError").hidden = false;
        $("stochError").textContent = String(err.message || err);
      }
    });
    $("lldApply").addEventListener("click", async function () {
      try {
        state.history.weeks = Math.max(1, Math.min(52, Number(($("lldHistoryWeeks") || {}).value || 12) || 12));
        if ($("lldHistoryWeeks")) $("lldHistoryWeeks").value = String(state.history.weeks);
        // Dense 21d policy: Amount 800 leaves large gaps — nudge to ~2000.
        if ($("lldAmount")) {
          let cur = Math.max(1, Number($("lldAmount").value) || 2000);
          if (cur > 2200) cur = 2200;
          if (cur < 1800) cur = 2000;
          $("lldAmount").value = String(cur);
        }
        try {
          localStorage.setItem(HISTORY_KEY, JSON.stringify({
            preset: state.history.preset,
            weeks: state.history.weeks,
            customStart: state.history.customStart,
            customEnd: state.history.customEnd,
          }));
        } catch (e) { /* ignore */ }
        const lldBody = readLld();
        applyWorkspace(await sendJson("/api/research/settings", "PUT", { liquidity: lldBody }, {
          sourceAction: "lld-apply",
        }));
        closeModal("modalLld");
        await reloadVisibleHistory({ sourceAction: "lld-weeks-history" });
        await refreshIndicatorsVisible("lld-apply");
        setStatus(
          "LLD Apply · Amount " + lldBody.amount
          + " (dichte 21d life≥1.5h + 50% shorts, Cap 2200) · History "
          + state.history.weeks + " Wochen"
        );
      } catch (err) {
        $("lldError").hidden = false;
        $("lldError").textContent = String(err.message || err);
      }
    });
    $("trpDelete").addEventListener("click", async function () {
      try {
        const body = await sendJson("/api/research/drawings/delete", "POST", {});
        const dd = body && body.drawing_delete;
        if (dd && dd.success === false) {
          const msg = (dd.message || dd.reason || "Zeichnung konnte nicht gelöscht werden");
          setStatus("Löschen fehlgeschlagen: " + msg, "error");
          if ($("lldError")) {
            $("lldError").hidden = false;
            $("lldError").textContent = msg;
          }
          return;
        }
        applyWorkspace(body);
        await refreshOverlaysVisible();
        if (window.HlmHedgeManager && window.HlmHedgeManager.refresh) {
          await window.HlmHedgeManager.refresh();
        }
        if (dd && dd.deleted_id) setStatus("Gelöscht: " + dd.deleted_id);
      } catch (err) {
        setStatus("Löschen fehlgeschlagen: " + String(err.message || err), "error");
        if ($("lldError")) {
          $("lldError").hidden = false;
          $("lldError").textContent = String(err.message || err);
        }
      }
    });
    const erToggle = $("trpExtendRight");
    if (erToggle) {
      erToggle.addEventListener("click", async function () {
        if (erToggle.disabled) return;
        applyWorkspace(await sendJson("/api/research/drawings/extend-right", "POST", {}));
        await refreshOverlaysVisible();
      });
    }
    $("trpClear").addEventListener("click", async function () {
      if (!window.confirm("Zeichnungen dieses Symbols löschen?")) return;
      const clearSym = (isMultiManualMode() && state.selectedPane && state.panes[state.selectedPane])
        ? paneSymbol(state.panes[state.selectedPane])
        : state.symbol;
      if (!clearSym) return;
      bustInflightOverlayGetsForSymbol(clearSym);
      bumpSymbolClearGeneration(clearSym);
      const rollback = applyOptimisticSymbolClear(clearSym);
      try {
        const body = await sendJson("/api/research/drawings/clear", "POST", { symbol: clearSym });
        if (!body || body.success === false) {
          rollbackOptimisticSymbolClear(rollback);
          const msg = (body && (body.message || body.error)) || "Zeichnungen konnten nicht gelöscht werden";
          setStatus("Löschen fehlgeschlagen: " + msg, "error");
          return;
        }
        applyWorkspace(body);
        await refreshOverlaysForSymbol(clearSym);
        if (window.HlmHedgeManager && window.HlmHedgeManager.refresh) {
          await window.HlmHedgeManager.refresh();
        }
      } catch (err) {
        rollbackOptimisticSymbolClear(rollback);
        setStatus("Löschen fehlgeschlagen: " + String(err.message || err), "error");
      }
    });
    $("trpDrawColor").addEventListener("change", async function () {
      applyWorkspace(await sendJson("/api/research/drawings/style", "POST", { color: $("trpDrawColor").value }));
      await refreshOverlaysVisible();
    });
    $("trpDrawWidth").addEventListener("change", async function () {
      applyWorkspace(await sendJson("/api/research/drawings/style", "POST", { width: Number($("trpDrawWidth").value) }));
      await refreshOverlaysVisible();
    });
    $("trpPositionSettings").addEventListener("click", openPositionModal);
    $("posNotional").addEventListener("change", function () {
      if (state.posGuard) return;
      state.posGuard = true;
      $("posQty").value = Number($("posNotional").value) / Math.max(Number($("posEntry").value) || 1, 1e-9);
      state.posGuard = false;
    });
    $("posQty").addEventListener("change", function () {
      if (state.posGuard) return;
      state.posGuard = true;
      $("posNotional").value = Number($("posQty").value) * Number($("posEntry").value);
      state.posGuard = false;
    });
    $("posApply").addEventListener("click", async function () {
      if (isMultiManualMode()) {
        setStatus("Positions-Modal in Multi 2×2 deaktiviert.", "empty");
        return;
      }
      applyWorkspace(await sendJson("/api/research/position", "POST", {
        drawing_id: (state.workspace || {}).selected_id,
        entry_price: Number($("posEntry").value),
        stop_price: Number($("posStop").value),
        target_price: Number($("posTarget").value),
        position_notional: Number($("posNotional").value),
        default_risk_reward: Number($("posRr").value),
        profit_color: $("posProfit").value,
        loss_color: $("posLoss").value,
        color: $("posEntryColor").value,
        width: Number($("posWidth").value),
        fill_opacity: Number($("posFill").value) / 100,
      }));
      closeModal("modalPos");
      await refreshOverlaysVisible();
    });
    document.querySelectorAll("[data-close]").forEach(function (btn) {
      btn.addEventListener("click", function () { closeModal(btn.getAttribute("data-close")); });
    });
    document.querySelectorAll("[data-reset]").forEach(function (btn) {
      btn.addEventListener("click", async function () {
        const kind = btn.getAttribute("data-reset");
        const defaults = await getJson("/api/research/settings/defaults");
        if (kind === "ema") renderEmaRows(defaults.ema.lines);
        if (kind === "stoch") fillStoch(Object.assign({}, defaults.stochastic, { enabled: $("researchIndStoch").checked }));
        if (kind === "lld") fillLld(Object.assign({}, defaults.liquidity, { enabled: $("researchIndLld").checked }));
      });
    });
    window.addEventListener("keydown", function (ev) {
      if (ev.key === "Shift") syncHostShift(true);
      if (ev.key === "Escape") {
        if (isNativeResearchFullscreen()) {
          return;
        }
        if (state.paneFs || isBrowserFs()) {
          if (isMultiManualMode() && state.paneFs) {
            exitMultiPaneTileFullscreen();
            return;
          }
          state.paneFs = null;
          document.body.classList.remove("research-multi-tile-fs");
          applyLayout(state.layout, true);
          setBrowserFs(false);
          restoreWorkspaceGeomFromFs();
          syncPaneFullscreenButtons();
          return;
        }
        if (isMultiGridFs()) {
          setMultiGridFs(false);
          return;
        }
        handleChartKey("escape");
      }
      if (ev.key === "Delete" || ev.key === "Backspace") {
        const tag = (ev.target && ev.target.tagName) || "";
        if (tag !== "INPUT" && tag !== "SELECT" && tag !== "TEXTAREA") handleChartKey("delete");
      }
    });
    window.addEventListener("keyup", function (ev) {
      if (ev.key === "Shift") syncHostShift(false);
    });
    window.addEventListener("blur", function () { syncHostShift(false); });
    document.addEventListener("fullscreenchange", function () {
      syncResearchFullscreenUi();
    });
    document.addEventListener("webkitfullscreenchange", function () {
      syncResearchFullscreenUi();
    });
    document.addEventListener("visibilitychange", function () {
      if (document.hidden) {
        // Background tab keeps the FULL lease heartbeat.
        return;
      }
      // Browser throttles background timers — kick live price immediately.
      if (state.initialLoadDone && !isHistoricalReplay()) {
        if (!state.formingTimer || !state.pollTimer) startPoll();
        else pollForming(state.pollGen);
      }
      if (isOb1000Mode() && state.symbol) {
        ensureOb1000Lease(state.symbol).then(function () {
          startOb1000Heartbeat();
          refreshOrderbookLevelsVisible();
        });
      }
    });
    window.addEventListener("pagehide", function () {
      releaseOb1000LeaseBestEffort();
    });
    window.addEventListener("beforeunload", function () {
      releaseOb1000LeaseBestEffort();
    });
  }

  async function boot() {
    const viewMode = resolveInitialViewMode();
    state.multiManual = viewMode === "multi";
    persistViewMode(viewMode);
    try {
      if (!isMultiManualMode()) {
        state.layout = "1";
      } else {
        state.layout = "4";
      }
    } catch (e) {}
    if (isMultiManualMode()) {
      applyMultiManualChrome();
      if (!state.selectedPane) state.selectedPane = "pane-0";
      syncExactOriginToolbarFromFocusPane();
      if (window.OpiE2eDiag && OpiE2eDiag.refreshUi) OpiE2eDiag.refreshUi();
    }
    else clearMultiManualChrome();
    buildTools();
    buildPanes();
    if (window.MCPriceAlert && MCPriceAlert.initHost) {
      MCPriceAlert.initHost({
        panes: state.panes,
        paneSymbol: paneSymbol,
        api: api,
        setStatus: setStatus,
      });
      const hdr = document.querySelector(".research-live-bar") || $("trpToolbar");
      if (MCPriceAlert.mountSoundButton) MCPriceAlert.mountSoundButton(hdr);
    }
    bindUi();
    restoreWorkspaceHeight();
    const symbols = await getJson("/api/research/symbols");
    state.symbols = symbols.symbols || [];
    if (SC_HELPERS && SC_HELPERS.applyDoge5mPd1ViewerBounds) {
      getJson("/api/research/doge-5m-pd1-viewer-bounds")
        .then(function (dogeBounds) {
          SC_HELPERS.applyDoge5mPd1ViewerBounds(dogeBounds);
          if (window.PD1ExactOriginResearch && PD1ExactOriginResearch.invalidateCapsCache) {
            PD1ExactOriginResearch.invalidateCapsCache();
          }
        })
        .catch(function () {
          /* fail-closed — do not block candle bootstrap on pool bounds */
        });
    }
    const names = fillSymbolSelect(state.symbols);
    if (!names.length) {
      setStatus("No symbols from /api/research/symbols", "empty");
      return;
    }
    if (isMultiManualMode()) {
      await bootMultiManual(names);
      updateMultiTradingGuard();
      return;
    }
    try {
      applyWorkspace(await getJson("/api/research/workspace"));
    } catch (err) {
      setStatus(String(err.message || err), "error");
    }
    state.vp = Object.assign(
      defaultVolumeProfile(),
      (state.workspace && state.workspace.volume_profile) || {},
      readStoredVolumeProfile()
    );
    fillVolumeProfileControls();
    state.obp = Object.assign(
      defaultOrderbookProfile(),
      (state.workspace && state.workspace.orderbook_profile) || {},
      readStoredOrderbookProfile()
    );
    fillOrderbookProfileControls();
    state.obl = Object.assign(
      defaultOrderbookLevels(),
      (state.workspace && state.workspace.orderbook_levels) || {},
      readStoredOrderbookLevels()
    );
    if (state.obl.enabled) state.obl.depth = 0;
    fillOrderbookLevelsControls();
    if (state.obl.enabled) startOrderbookLevelsRefresh();
    state.ptb = normalizeTradeBubbles(readStoredTradeBubbles());
    fillTradeBubblesControls();
    state.opi = readStoredOpi();
    fillOpiControls();
    state.marketActivity = readStoredMarketActivity();
    fillMarketActivityControls();
    const start = pickDefaultSymbol(names);
    if (!start) {
      setStatus("No selectable symbol", "empty");
      return;
    }
    $("researchSymbol").value = start;
    applyResearchJobSourceNote();
    await switchSymbol(start);
    if (liveMicroLldV2Enabled()) {
      try {
        await refreshLiveMicroLldV2(null, { force: true });
      } catch (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] live-micro-lld-v2 boot", err); } catch (e) { /* ignore */ }
        }
      }
    }
    updateMultiTradingGuard();
    updateViewModeButtons();
    if (window.OpiE2eDiag && OpiE2eDiag.refreshUi) OpiE2eDiag.refreshUi();
  }

  window.__researchDebug = state;
  window.OpiViewportDiag = {
    enabled: false,
    enable: function () {
      this.enabled = true;
      if (window.OpiRuntimeTrace && OpiRuntimeTrace.enable) OpiRuntimeTrace.enable();
      try {
        const pane = state.panes["pane-0"];
        const win = pane && pane.iframe && pane.iframe.contentWindow;
        if (win && win.OpiViewportDiag) win.OpiViewportDiag.enabled = true;
      } catch (err) { /* ignore */ }
      try { console.info("[OPI] OpiViewportDiag enabled — correlate by updateId"); } catch (e) { /* ignore */ }
      return true;
    },
    disable: function () {
      this.enabled = false;
      try {
        const pane = state.panes["pane-0"];
        const win = pane && pane.iframe && pane.iframe.contentWindow;
        if (win && win.OpiViewportDiag) win.OpiViewportDiag.enabled = false;
      } catch (err) { /* ignore */ }
      return false;
    },
    filterDump: function (updateId) {
      const d = window.OpiRuntimeTrace && OpiRuntimeTrace.dump ? OpiRuntimeTrace.dump() : { merged: [] };
      const id = Number(updateId);
      if (!Number.isFinite(id)) return d;
      const keep = function (row) {
        return row && (row.updateId === id || (row.extra && row.extra.updateId === id)
          || (row.stage && row.updateId === id));
      };
      return {
        host: (d.host || []).filter(keep),
        iframe: (d.iframe || []).filter(function (row) {
          return keep(row) || (row.event === "opiViewport" && row.updateId === id);
        }),
        merged: (d.merged || []).filter(function (row) {
          return keep(row) || row.updateId === id
            || (row.dFrom != null && row.updateId === id);
        }),
      };
    },
  };
  window.OpiRuntimeTrace = {
    enable: function () {
      opiRuntimeTraceCore.enable();
      try {
        const pane = state.panes["pane-0"];
        const win = pane && pane.iframe && pane.iframe.contentWindow;
        if (win && win.OpiRuntimeTrace && win.OpiRuntimeTrace.enable) {
          win.OpiRuntimeTrace.enable();
        }
      } catch (err) { /* ignore */ }
      return true;
    },
    disable: function () {
      try {
        const pane = state.panes["pane-0"];
        const win = pane && pane.iframe && pane.iframe.contentWindow;
        if (win && win.OpiRuntimeTrace && win.OpiRuntimeTrace.disable) {
          win.OpiRuntimeTrace.disable();
        }
      } catch (err) { /* ignore */ }
      opiRuntimeTraceCore.disable();
      return false;
    },
    clear: function () {
      opiRuntimeTraceCore.clear();
      try {
        const pane = state.panes["pane-0"];
        const win = pane && pane.iframe && pane.iframe.contentWindow;
        if (win && win.OpiRuntimeTrace && win.OpiRuntimeTrace.clear) {
          win.OpiRuntimeTrace.clear();
        }
      } catch (err) { /* ignore */ }
    },
    dump: function () {
      let iframe = [];
      try {
        const pane = state.panes["pane-0"];
        const win = pane && pane.iframe && pane.iframe.contentWindow;
        if (win && win.OpiRuntimeTrace && win.OpiRuntimeTrace.dump) {
          iframe = win.OpiRuntimeTrace.dump();
        }
      } catch (err) { /* ignore */ }
      const host = opiRuntimeTraceCore.dump();
      const merged = host.concat(iframe).sort(function (a, b) {
        return String(a.t).localeCompare(String(b.t));
      });
      return { host: host, iframe: iframe, merged: merged };
    },
    status: function () {
      let iframeOn = false;
      try {
        const pane = state.panes["pane-0"];
        const win = pane && pane.iframe && pane.iframe.contentWindow;
        if (win && win.OpiRuntimeTrace && win.OpiRuntimeTrace.isEnabled) {
          iframeOn = !!win.OpiRuntimeTrace.isEnabled();
        }
      } catch (err) { /* ignore */ }
      return {
        host: opiRuntimeTraceCore.isEnabled(),
        iframe: iframeOn,
        hostCount: opiRuntimeTraceCore.dump().length,
      };
    },
  };
  window.__researchEnablePaneSendJsonDiag = function () {
    try { window.__researchPaneSendJsonDiag = true; } catch (e) { /* ignore */ }
    try { localStorage.setItem("research.paneSendJsonDiag", "1"); } catch (e) { /* ignore */ }
    return true;
  };
  window.__researchDisablePaneSendJsonDiag = function () {
    try { window.__researchPaneSendJsonDiag = false; } catch (e) { /* ignore */ }
    try { localStorage.removeItem("research.paneSendJsonDiag"); } catch (e) { /* ignore */ }
    return false;
  };
  window.__researchPaneSendJsonDiagSummary = function (reqId) {
    const rows = (state.paneSendJsonDiagLog || []).filter(function (r) {
      return !reqId || r.reqId === reqId;
    });
    const phases = rows.map(function (r) { return r.phase; });
    return {
      enabled: paneSendJsonDiagEnabled(),
      count: rows.length,
      lastPhase: phases.length ? phases[phases.length - 1] : null,
      phases: phases,
      rows: rows,
    };
  };

  window.__researchApplyWorkspace = applyWorkspace;
  window.__researchPurgeChartDrawingsLocal = purgeResearchChartDrawingsLocal;
  window.__researchRefreshOverlaysForSymbol = refreshOverlaysForSymbol;
  window.__researchSymbolClearGeneration = symbolClearGeneration;
  window.__researchApplyOptimisticHlmAssign = applyOptimisticHlmAssign;
  window.__researchRefreshOverlays = refreshOverlaysVisible;
  window.__researchAwaitPendingToolSync = awaitPendingToolSync;
  window.__researchAwaitHlmAssignReady = awaitHlmAssignReady;
  window.__researchPrepareHlmAssign = prepareHlmAssign;
  window.__researchReloadVisible = reloadVisible;
  window.__researchSetStatus = setStatus;
  window.__researchHlmFocusSymbol = hlmFocusSymbol;
  window.__researchHlmEntryDragFrontendAudit = sendHlmEntryDragFrontendAudit;
  window.__researchFormatDisplayPrice = formatDisplayPriceForSymbol;
  window.__researchFormatPriceFixed = formatPriceFixed;
  window.__researchInferPricePrecision = inferPricePrecisionFromValue;
  window.__researchRoundPriceToTick = roundPriceToTick;
  window.__researchFormatTradePrice = formatTradePrice;
  window.__researchCacheInstrument = cacheInstrumentFromPayload;
  window.__researchFocusPaneForSymbol = focusPaneForSymbol;

  window.__researchDeleteDrawingAt = async function (blob, paneId) {
    let data = {};
    try {
      data = typeof blob === "string" ? JSON.parse(blob) : blob || {};
    } catch (e) {
      return;
    }
    const pane = state.panes[paneId];
    if (!pane) return;
    const overlayId = String(data.overlay_id || "");
    const drawingId = String(data.drawing_id || "");
    if (!overlayId) return;
    syncFocusSymbolFromPane(pane);
    const hitBody = await sendJson("/api/research/drawings/event", "POST", {
      type: "hit",
      overlay_id: overlayId,
      pane_id: paneId,
      symbol: paneSymbol(pane),
      timeframe: pane.tf || pane.timeframe || "5m",
    });
    if (window.__HLM_DELETE_DEBUG) {
      try {
        console.info("[hlm-delete] hit", {
          drawing_id: drawingId,
          overlay_id: overlayId,
          selected_id: hitBody && hitBody.selected_id,
        });
      } catch (dbgErr) {
        /* ignore */
      }
    }
    applyWorkspace(hitBody);
    const body = await sendJson("/api/research/drawings/delete", "POST", {});
    const dd = body && body.drawing_delete;
    if (dd && dd.success === false) {
      if (window.__HLM_DELETE_DEBUG) {
        try {
          console.warn("[hlm-delete] failed", dd);
        } catch (dbgErr) {
          /* ignore */
        }
      }
      setStatus("Löschen fehlgeschlagen: " + (dd.message || dd.reason || "unbekannt"), "error");
      return;
    }
    if (window.__HLM_DELETE_DEBUG) {
      try {
        console.info("[hlm-delete] ok", dd);
      } catch (dbgErr) {
        /* ignore */
      }
    }
    applyWorkspace(body);
    await refreshOverlaysVisible();
    if (window.HlmHedgeManager && window.HlmHedgeManager.refresh) {
      await window.HlmHedgeManager.refresh(paneSymbol(pane));
    }
    if (dd && dd.deleted_id) setStatus("Gelöscht: " + dd.deleted_id);
  };

  document.addEventListener("DOMContentLoaded", function () {
    boot().catch(function (err) {
      if (err && err.name === "AbortError") return;
      setStatus(String(err.message || err), "error");
    });
  });
  window.addEventListener("load", function () {
    setTimeout(function () {
      if (!liveMicroLldV2Enabled() || !state.symbol) return;
      refreshLiveMicroLldV2(null, { force: true }).catch(function (err) {
        if (!(err && err.name === "AbortError")) {
          try { console.warn("[research] live-micro-lld-v2 load", err); } catch (e) { /* ignore */ }
        }
      });
    }, 400);
  });
})();
