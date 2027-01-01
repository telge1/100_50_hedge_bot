/* === MpHotpathHelpers bootstrap (synced with market_profile_v1/hotpath_helpers.js) === */
/**
 * Pure Market-Profile frontend hotpath helpers (Node + browser).
 * No network, no DOM, no ClickHouse.
 */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.MpHotpathHelpers = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  /** Visible-tab forming poll interval (ms). Hidden tabs pause entirely. */
  var FORMING_MS = 1000;
  /** Legacy baseline interval (for offline before/after accounting). */
  var FORMING_MS_BASELINE = 250;

  function numOrNull(v) {
    var n = Number(v);
    return Number.isFinite(n) ? n : null;
  }

  /**
   * Signature of every forming field consumed by updateFormingBar / candle tip.
   */
  function formingConsumedSignature(bar) {
    if (!bar || typeof bar !== "object") return "";
    var parts = [
      numOrNull(bar.time),
      numOrNull(bar.open),
      numOrNull(bar.high),
      numOrNull(bar.low),
      numOrNull(bar.close),
      bar.volume == null ? "" : numOrNull(bar.volume),
      bar.final == null && bar.is_final == null
        ? ""
        : String(bar.final != null ? bar.final : bar.is_final),
      bar.forming == null ? "" : String(!!bar.forming),
      bar.seq == null && bar.sequence == null
        ? ""
        : String(bar.seq != null ? bar.seq : bar.sequence),
      bar.version == null ? "" : String(bar.version)
    ];
    return parts.join("|");
  }

  function shouldApplyForming(prevSignature, bar) {
    var next = formingConsumedSignature(bar);
    return {
      apply: next !== "" && next !== prevSignature,
      signature: next
    };
  }

  function createRafCoalescer(rafFn, cafFn) {
    var pending = false;
    var handle = null;
    var raf = rafFn || function (cb) {
      return setTimeout(cb, 0);
    };
    var caf = cafFn || function (id) {
      clearTimeout(id);
    };
    return {
      schedule: function (run) {
        pending = true;
        if (handle != null) return;
        handle = raf(function () {
          handle = null;
          if (!pending) return;
          pending = false;
          run();
        });
      },
      flush: function (run) {
        if (handle != null) {
          caf(handle);
          handle = null;
        }
        if (!pending) return;
        pending = false;
        run();
      },
      cancel: function () {
        pending = false;
        if (handle != null) {
          caf(handle);
          handle = null;
        }
      },
      isArmed: function () {
        return handle != null || pending;
      }
    };
  }

  function createFormingPollController(opts) {
    opts = opts || {};
    var intervalMs = opts.intervalMs != null ? opts.intervalMs : FORMING_MS;
    var setIntervalFn = opts.setInterval || setInterval;
    var clearIntervalFn = opts.clearInterval || clearInterval;
    var isHidden = opts.isHidden || function () { return false; };
    var fetchForming = opts.fetchForming;
    var onBar = opts.onBar || function () {};
    var gen = 0;
    var timer = null;
    var inflight = false;
    var lastSig = "";
    var stats = {
      fetches: 0,
      applied: 0,
      skippedSame: 0,
      skippedHidden: 0,
      skippedStale: 0,
      skippedInflight: 0
    };

    function stop() {
      gen += 1;
      if (timer != null) {
        clearIntervalFn(timer);
        timer = null;
      }
      inflight = false;
    }

    function pause() {
      if (timer != null) {
        clearIntervalFn(timer);
        timer = null;
      }
    }

    function poll(myGen) {
      if (myGen !== gen) return;
      if (isHidden()) {
        stats.skippedHidden += 1;
        return;
      }
      if (inflight) {
        stats.skippedInflight += 1;
        return;
      }
      if (typeof fetchForming !== "function") return;
      inflight = true;
      stats.fetches += 1;
      Promise.resolve()
        .then(function () { return fetchForming(); })
        .then(function (forming) {
          if (myGen !== gen) {
            stats.skippedStale += 1;
            return;
          }
          if (!forming) return;
          var decision = shouldApplyForming(lastSig, forming);
          if (!decision.apply) {
            stats.skippedSame += 1;
            return;
          }
          onBar(forming);
          lastSig = decision.signature;
          stats.applied += 1;
        })
        .catch(function () { /* best-effort */ })
        .then(function () {
          inflight = false;
        });
    }

    function start() {
      stop();
      lastSig = "";
      var myGen = gen;
      timer = setIntervalFn(function () {
        if (myGen !== gen) return;
        if (isHidden()) return;
        poll(myGen);
      }, intervalMs);
      poll(myGen);
    }

    function onVisibilityChange() {
      if (isHidden()) {
        pause();
        return;
      }
      start();
    }

    return {
      FORMING_MS: intervalMs,
      start: start,
      stop: stop,
      pause: pause,
      poll: poll,
      onVisibilityChange: onVisibilityChange,
      getGen: function () { return gen; },
      getStats: function () { return Object.assign({}, stats); },
      getLastSignature: function () { return lastSig; },
      hasTimer: function () { return timer != null; },
      resetStats: function () {
        stats = {
          fetches: 0,
          applied: 0,
          skippedSame: 0,
          skippedHidden: 0,
          skippedStale: 0,
          skippedInflight: 0
        };
      }
    };
  }

  function requestKey(parts) {
    var p = parts || {};
    return [
      p.layer || "",
      p.symbol || "",
      p.timeframe || "",
      p.mpTimeframe || "",
      p.start != null ? String(p.start) : "",
      p.end != null ? String(p.end) : "",
      p.config || "",
      p.generation != null ? String(p.generation) : ""
    ].join("\x1f");
  }

  function createInflightDedupe() {
    var map = Object.create(null);
    return {
      begin: function (key) {
        if (!key) return true;
        if (map[key]) return false;
        map[key] = true;
        return true;
      },
      end: function (key) {
        if (!key) return;
        delete map[key];
      },
      has: function (key) {
        return !!map[key];
      }
    };
  }

  /** Expected fetches per visible minute for a given interval. */
  function formingFetchesPerMinute(intervalMs) {
    return Math.floor(60000 / (intervalMs || FORMING_MS));
  }

  return {
    FORMING_MS: FORMING_MS,
    FORMING_MS_BASELINE: FORMING_MS_BASELINE,
    formingConsumedSignature: formingConsumedSignature,
    shouldApplyForming: shouldApplyForming,
    createRafCoalescer: createRafCoalescer,
    createFormingPollController: createFormingPollController,
    requestKey: requestKey,
    createInflightDedupe: createInflightDedupe,
    formingFetchesPerMinute: formingFetchesPerMinute
  };
});

/* === end MpHotpathHelpers bootstrap === */

/* Chart frontend: rendering and interaction only. No TF bucket math. */
(function () {
  "use strict";

  const COLORS = {
    bg: "#131722",
    text: "#d1d4dc",
    grid: "#1e222d",
    border: "#2a2e39",
    up: "#3dcc91",
    down: "#f0616d",
    ema20: "#5b8def",
    ema35: "#c9a227",
    selected: "#8b96a8",
    muted: "#8b93a7",
  };

  const DEFAULT_VISIBLE_BARS = 120;
  const DEFAULT_VISIBLE_BARS_1D = 90;
  /** Empty bars right of last candle (pan + anchors in kerzenfreiem Bereich). */
  const DEFAULT_RIGHT_OFFSET = 96;
  const DEFAULT_BAR_SPACING = 7;
  const PRICE_SCALE_MARGINS = { top: 0.08, bottom: 0.08 };
  const OSC_SCALE_MARGINS = { top: 0.04, bottom: 0.04 };

  let chart = null;
  let candleSeries = null;
  let emaOverlaySeries = new Map();
  let lastEmaOverlays = { series: [] };
  let lldEmaFastSeries = null;
  let lldEmaSlowSeries = null;
  let lastPayload = null;
  let cachedCandleTimeSet = null;
  let cachedCandleTimeSetSource = null;
  let lastClipOverlayStats = null;
  /** Keep the live tip in view unless the user scrolls away from the right edge. */
  let followLive = false;
  // After the user pans/zooms (or after the initial view is applied), never
  // programmatically yank time/price — only resetView / Zentrieren may recenter.
  let viewManual = false;
  let replayViewLock = null;
  let livePriceLine = null;
  let priceAlertLineRows = [];
  let chartContextMenuEl = null;
  let chartContextMenuOpen = false;
  let chartContextMenuNearAlert = null;
  let chartContextMenuStoredPrice = null;
  let chartContextMenuStoredText = "";
  let chartContextMenuHlmTarget = null;
  let chartContextMenuSimFillTarget = null;
  let chartContextMenuEntryTarget = null;
  let wallBreakpointLine = null;
  let wallBpDrag = null;
  let wallTargetGuideLines = [];
  let wallTargetHighlightIds = new Set();
  let wallXrayZoneLines = [];
  let wallXrayZone = null;
  let wallTargetLockedId = null;
  let lastCrosshairTime = null;
  let lastSelectedUnix = null;
  let suppressUntilTime = null;
  let candleByTime = new Map();
  let lastSetDataError = null;
  let lastCandleSetCount = 0;
  let lastAppliedSize = { w: 0, h: 0 };
  let candlePaintPending = false;
  const overlayRegistry = new Map();
  /** EZM / research point markers — canvas layer (DOM overlays freeze with 1k+ markers). */
  const researchMarkers = new Map();
  /** Public-trade bubbles (causal buckets) — own canvas above candles. */
  const tradeBubbles = new Map();
  let tradeBubbleAlpha = 0.55;
  let tradeBubbleHoverId = null;
  let tradeBubblePaintTimer = null;
  let tradeBubblePaintQueued = false;
  let tradeBubblePaintRaf = null;
  let researchPaintTimer = null;
  let researchPaintQueued = false;
  let researchPaintRaf = null;
  let interactionMode = "select";
  let toolClickCount = 0;
  const ONE_POINT_TOOLS = { hline: true, vline: true };
  const TWO_POINT_TOOLS = {
    trend: true,
    rectangle: true,
    circle: true,
    arrow: true,
    measure: true,
    long_position: true,
    short_position: true,
  };
  let previewAnchor = null;
  let dragState = null;
  /** pointerId → true while a gesture started on the right-hand price scale. */
  const priceScaleGestures = new Map();
  let suppressNextClick = false;
  let overlayLayoutCount = 0;
  // Coalesce layoutOverlays into one rAF per frame (forming/scale-watch bursts).
  const _overlayLayoutCoalesce =
    typeof globalThis !== "undefined" &&
    globalThis.MpHotpathHelpers &&
    typeof globalThis.MpHotpathHelpers.createRafCoalescer === "function"
      ? globalThis.MpHotpathHelpers.createRafCoalescer(
          typeof requestAnimationFrame === "function"
            ? function (cb) { return requestAnimationFrame(cb); }
            : null,
          typeof cancelAnimationFrame === "function"
            ? function (id) { return cancelAnimationFrame(id); }
            : null
        )
      : null;
  let scaleWatchRaf = null;
  let scaleWatchUntil = 0;
  let pointerScaleWatch = false;
  let lastPriceYSample = null;
  let lastPriceYPrice = null;
  let oscChart = null;
  let oscTimeBase = null;
  let oscSeriesById = new Map();
  let oscPriceLines = [];
  let lastLowerPayload = null;
  let lastStochPayload = null;
  let lastOiPayload = null;
  let oscSeriesMeta = new Map();
  let lowerVisible = false;
  let timeSyncLock = false;
  let programmaticNavDepth = 0;
  const TIME_SYNC_MAX_DEPTH = 6;
  let localXhairLock = false;
  let oscValueByTime = new Map();
  let lastAppliedOscSize = { w: 0, h: 0 };
  let resetViewCount = 0;
  let lastResetResult = null;
  let shiftMeasure = null;
  let shiftMeasureRaf = null;
  let shiftMeasurePendingXy = null;
  let shiftMeasureCaptureEl = null;
  let shiftMeasureHandlersBound = false;
  let hostShift = false;
  let lastCursorPrice = null;
  let lastCursorXy = null;
  let lastPriceFormat = { type: "price", precision: 2, minMove: 0.01 };
  let vpPayload = null;
  let vpSettings = {
    enabled: false,
    display: "buy_sell",
    poc: true,
    value_area: true,
    width: "normal",
  };
  let vpHoverIndex = -1;
  let eodDensityPayload = null;
  const EOD_DENSITY_MAX_DRAW_SEGMENTS = 8000;
  let eodDensityLastDraw = {
    ms: 0,
    segmentsDrawn: 0,
    segmentsTotal: 0,
    skipStrictCull: 0,
    skipCoordNull: 0,
    skipOffPlot: 0,
    skipCanvasNotReady: 0,
    skipNoPayload: 0,
  };
  let obpPayload = null;
  let obpSettings = {
    enabled: false,
    width: "normal",
  };
  let obpHoverIndex = -1;
  let oblPayload = null;
  let oblCollapsed = false;
  let oblSettings = {
    enabled: false,
    mode: "aggregated",
    scale: "sqrt",
    width_px: 140,
  };
  let oblHitBars = [];
  let oblHover = null;
  let oblListenersBound = false;
  let oblCanvasCssW = 0;
  let oblCanvasCssH = 0;
  let oblCanvasDpr = 0;
  let oblLayoutDrawTimer = null;
  let oblLayoutDrawPending = false;
  let oblCrosshairRaf = 0;

  function beginProgrammaticNav() {
    programmaticNavDepth += 1;
  }

  function endProgrammaticNav() {
    programmaticNavDepth = Math.max(0, programmaticNavDepth - 1);
  }

  function runProgrammaticNav(fn) {
    beginProgrammaticNav();
    try {
      return fn();
    } finally {
      endProgrammaticNav();
    }
  }

  function $(id) {
    return document.getElementById(id);
  }

  function chartSize() {
    const el = $("chart");
    return {
      w: el ? el.clientWidth : 0,
      h: el ? el.clientHeight : 0,
    };
  }

  function priceAxisWidth() {
    try {
      if (chart && typeof chart.priceScale === "function") {
        const ps = chart.priceScale("right");
        if (ps && typeof ps.width === "function") {
          const w = Number(ps.width());
          if (w > 0) return w;
        }
      }
    } catch (e) {}
    const host = $("chart");
    if (host) {
      const cells = host.querySelectorAll("td");
      if (cells.length) {
        const last = cells[cells.length - 1];
        const w = last.clientWidth;
        if (w > 8 && w < host.clientWidth * 0.45) return w;
      }
    }
    return 64;
  }

  function plotRightX() {
    const size = chartSize();
    try {
      if (chart && chart.timeScale) {
        const tw = Number(chart.timeScale().width());
        if (tw > 16 && tw < size.w) return tw;
      }
    } catch (e) {}
    return Math.max(0, size.w - priceAxisWidth());
  }

  function timeAxisHeight() {
    try {
      const host = $("chart");
      if (host) {
        const rows = host.querySelectorAll("table tr");
        if (rows.length >= 2) {
          const h = rows[rows.length - 1].clientHeight;
          if (h > 4 && h < host.clientHeight * 0.45) return h;
        }
      }
    } catch (e) {}
    return 28;
  }

  function plotBottomY() {
    return Math.max(0, chartSize().h - timeAxisHeight());
  }

  function crosshairTimeFormatter(unixSec) {
    if (
      typeof ResearchChartTimeUtc !== "undefined" &&
      ResearchChartTimeUtc.formatCrosshairTimeUtc
    ) {
      return ResearchChartTimeUtc.formatCrosshairTimeUtc(unixSec);
    }
    const n = Number(unixSec);
    if (!Number.isFinite(n)) return "";
    const d = new Date(n * 1000);
    const pad = function (x) {
      return String(x).padStart(2, "0");
    };
    return (
      d.getUTCFullYear() +
      "-" +
      pad(d.getUTCMonth() + 1) +
      "-" +
      pad(d.getUTCDate()) +
      " " +
      pad(d.getUTCHours()) +
      ":" +
      pad(d.getUTCMinutes()) +
      " UTC"
    );
  }

  function applyCrosshairTimeLocalization(targetChart) {
    const ch = targetChart || chart;
    if (!ch) return;
    try {
      ch.applyOptions({
        localization: {
          timeFormatter: crosshairTimeFormatter,
        },
      });
    } catch (e) {
      /* ignore */
    }
  }

  function formatVlineTimestampUtc(unixSec) {
    const n = Number(unixSec);
    if (!Number.isFinite(n)) return "";
    const d = new Date(n * 1000);
    const pad = function (x) {
      return String(x).padStart(2, "0");
    };
    return (
      d.getUTCFullYear() +
      "-" +
      pad(d.getUTCMonth() + 1) +
      "-" +
      pad(d.getUTCDate()) +
      " " +
      pad(d.getUTCHours()) +
      ":" +
      pad(d.getUTCMinutes()) +
      ":" +
      pad(d.getUTCSeconds()) +
      " UTC"
    );
  }

  function vlineAxisLabelLayer() {
    var host = document.getElementById("price-main") || $("chart");
    if (!host) return null;
    var layer = document.getElementById("vline-axis-labels");
    if (!layer) {
      layer = document.createElement("div");
      layer.id = "vline-axis-labels";
      layer.setAttribute("aria-hidden", "true");
      host.appendChild(layer);
    }
    return layer;
  }

  function clipVlineAxisLabelLayer() {
    const layer = vlineAxisLabelLayer();
    if (!layer) return;
    const ah = Math.max(18, timeAxisHeight());
    const plotW = Math.max(0, plotRightX());
    layer.style.left = "0px";
    layer.style.bottom = "0px";
    layer.style.top = "auto";
    layer.style.width = plotW + "px";
    layer.style.right = "auto";
    layer.style.height = ah + "px";
  }

  function clipOverlayLayerToPlot() {
    const layer = overlayLayer();
    if (!layer) return;
    layer.style.right = Math.max(0, priceAxisWidth()) + "px";
    layer.style.bottom = Math.max(0, timeAxisHeight()) + "px";
    clipVlineAxisLabelLayer();
  }

  function syncVlineAxisTimestampLabel(rec, x, text) {
    clipVlineAxisLabelLayer();
    const layer = vlineAxisLabelLayer();
    if (!layer || !rec || !rec.payload) return;
    const show = text && x != null && Number.isFinite(Number(x));
    if (!show) {
      if (rec.vlineAxisLabel && rec.vlineAxisLabel.parentNode) {
        rec.vlineAxisLabel.parentNode.removeChild(rec.vlineAxisLabel);
      }
      rec.vlineAxisLabel = null;
      return;
    }
    let el = rec.vlineAxisLabel;
    if (!el) {
      el = document.createElement("div");
      el.className = "ov-vline-ts-label";
      el.setAttribute("data-overlay-id", rec.payload.id || "");
      layer.appendChild(el);
      rec.vlineAxisLabel = el;
    }
    const color = (rec.payload.style && rec.payload.style.color) || "#9aa5bf";
    el.textContent = text;
    el.style.left = x + "px";
    el.style.color = color;
    el.style.borderColor = hexAlpha(color, 0.55);
    el.style.background = hexAlpha("#0f1218", 0.92);
    el.style.display = "block";
  }

  function toOhlc(candles) {
    return candles.map(function (c) {
      return {
        time: Number(c.time),
        open: Number(c.open),
        high: Number(c.high),
        low: Number(c.low),
        close: Number(c.close),
      };
    }).filter(function (c) {
      return Number.isFinite(c.time) && Number.isFinite(c.open) && Number.isFinite(c.close);
    });
  }

  function precisionFromMagnitude(maxAbs) {
    let precision = 2;
    if (maxAbs > 0 && maxAbs < 0.0001) precision = 8;
    else if (maxAbs < 0.001) precision = 8;
    else if (maxAbs < 0.01) precision = 7;
    else if (maxAbs < 0.1) precision = 6;
    else if (maxAbs < 1) precision = 5;
    else if (maxAbs < 10) precision = 4;
    else if (maxAbs < 100) precision = 3;
    else precision = 2;
    return precision;
  }

  function inferPriceFormat(candles) {
    let maxAbs = 0;
    const list = candles || [];
    for (let i = 0; i < list.length; i++) {
      const c = list[i];
      maxAbs = Math.max(
        maxAbs,
        Math.abs(Number(c.high) || 0),
        Math.abs(Number(c.low) || 0),
        Math.abs(Number(c.close) || 0),
        Math.abs(Number(c.open) || 0)
      );
    }
    const precision = precisionFromMagnitude(maxAbs);
    const minMove = Number((10 ** -precision).toFixed(precision));
    return { type: "price", precision: precision, minMove: minMove };
  }

  function applyPriceFormat(fmt) {
    lastPriceFormat = fmt || lastPriceFormat;
    if (candleSeries) candleSeries.applyOptions({ priceFormat: lastPriceFormat });
    emaOverlaySeries.forEach(function (series) {
      series.applyOptions({ priceFormat: lastPriceFormat, lastValueVisible: false, priceLineVisible: false });
    });
    if (lldEmaFastSeries) {
      lldEmaFastSeries.applyOptions({ priceFormat: lastPriceFormat, lastValueVisible: false, priceLineVisible: false });
    }
    if (lldEmaSlowSeries) {
      lldEmaSlowSeries.applyOptions({ priceFormat: lastPriceFormat, lastValueVisible: false, priceLineVisible: false });
    }
  }

  function applySeriesData(payload) {
    const candles = (payload && payload.candles) || [];
    if (!candleSeries) {
      return false;
    }
    if (!candles.length) {
      candleSeries.setData([]);
      emaOverlaySeries.forEach(function (series) {
        series.setData([]);
      });
      if (lldEmaFastSeries) lldEmaFastSeries.setData([]);
      if (lldEmaSlowSeries) lldEmaSlowSeries.setData([]);
      candleSeries.setMarkers([]);
      lastCandleSetCount = 0;
      lastSetDataError = null;
      return true;
    }
    applyPriceFormat(inferPriceFormat(candles));
    const ohlc = toOhlc(candles);
    try {
      candleSeries.setData(ohlc);
      lastCandleSetCount = ohlc.length;
      lastSetDataError = null;
    } catch (err) {
      lastSetDataError = String(err && err.message ? err.message : err);
      lastCandleSetCount = 0;
      return false;
    }
    return true;
  }

  function initChart() {
    const el = $("chart");
    const size = chartSize();
    const w = Math.max(size.w, 16);
    const h = Math.max(size.h, 16);
    chart = LightweightCharts.createChart(el, {
      layout: {
        background: { color: COLORS.bg },
        textColor: COLORS.text,
        fontFamily: 'Inter, "Segoe UI", Ubuntu, system-ui, sans-serif',
      },
      grid: {
        vertLines: { color: COLORS.grid },
        horzLines: { color: COLORS.grid },
      },
      crosshair: {
        mode: LightweightCharts.CrosshairMode.Normal,
        vertLine: { color: "#5b6478", width: 1, style: 3, labelBackgroundColor: "#2a2e39" },
        horzLine: { color: "#5b6478", width: 1, style: 3, labelBackgroundColor: "#2a2e39" },
      },
      rightPriceScale: {
        borderColor: COLORS.border,
        scaleMargins: PRICE_SCALE_MARGINS,
        autoScale: true,
        minimumWidth: 84,
      },
      timeScale: {
        borderColor: COLORS.border,
        timeVisible: true,
        secondsVisible: false,
        rightOffset: DEFAULT_RIGHT_OFFSET,
        barSpacing: DEFAULT_BAR_SPACING,
        minBarSpacing: 2,
      },
      handleScroll: { mouseWheel: true, pressedMouseMove: true, horzTouchDrag: true },
      handleScale: {
        axisPressedMouseMove: true,
        mouseWheel: true,
        pinch: true,
        axisDoubleClickReset: { time: true, price: true },
      },
      localization: {
        timeFormatter: crosshairTimeFormatter,
      },
      width: w,
      height: h,
    });
    lastAppliedSize = { w: size.w, h: size.h };

    candleSeries = chart.addCandlestickSeries({
      upColor: COLORS.up,
      downColor: COLORS.down,
      borderVisible: false,
      wickVisible: true,
      wickUpColor: COLORS.up,
      wickDownColor: COLORS.down,
      priceScaleId: "right",
      visible: true,
      lastValueVisible: true,
      priceLineVisible: true,
      priceFormat: lastPriceFormat,
    });

    lldEmaFastSeries = chart.addLineSeries({
      color: "#00ffff",
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: true,
      priceScaleId: "right",
      visible: false,
      priceFormat: lastPriceFormat,
      autoscaleInfoProvider: excludeOverlayFromAutoscale,
    });
    lldEmaSlowSeries = chart.addLineSeries({
      color: "#d40047",
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: true,
      priceScaleId: "right",
      visible: false,
      priceFormat: lastPriceFormat,
      autoscaleInfoProvider: excludeOverlayFromAutoscale,
    });

    chart.subscribeCrosshairMove(function (param) {
      if (param && param.point && candleSeries) {
        lastCursorXy = { x: param.point.x, y: param.point.y };
        const px = candleSeries.coordinateToPrice(param.point.y);
        if (px != null && !Number.isNaN(Number(px))) lastCursorPrice = Number(px);
        updateVolumeProfileHover(param.point.x, param.point.y);
        scheduleObCrosshairRedraw();
        if (tradeBubbles.size) {
          showPtbTooltipLocal(tradeBubbleAtPoint(param.point.x, param.point.y));
        }
      } else if (tradeBubbles.size) {
        showPtbTooltipLocal(null);
      }
      updateLegend(param);
      updateSelectedLine();
      updatePreviewFromParam(param);
      if (localXhairLock) {
        return;
      }
      if (suppressUntilTime != null) {
        const echoed = param && param.time === suppressUntilTime;
        suppressUntilTime = null;
        if (echoed) {
          lastCrosshairTime = param.time;
          return;
        }
      }
      if (!window.bridge) return;
      if (!param || param.time == null) {
        if (lastCrosshairTime != null) {
          lastCrosshairTime = null;
          if (window.OpiPane && OpiPane.clearSyncedCrosshair) {
            OpiPane.clearSyncedCrosshair();
          }
          if (typeof window.bridge.on_crosshair_leave === "function") {
            window.bridge.on_crosshair_leave();
          }
        }
        if (!param || !param.point) {
          lastCursorPrice = null;
          scheduleObCrosshairRedraw();
        }
        return;
      }
      if (param.time === lastCrosshairTime) {
        applyLocalOscCrosshair(Number(param.time));
        applyLocalOpiCrosshair(Number(param.time));
        applyLocalMarketActivityCrosshair(Number(param.time));
        return;
      }
      lastCrosshairTime = param.time;
      applyLocalOscCrosshair(Number(param.time));
      applyLocalOpiCrosshair(Number(param.time));
      applyLocalMarketActivityCrosshair(Number(param.time));
      if (typeof window.bridge.on_crosshair_move === "function") {
        window.bridge.on_crosshair_move(Number(param.time));
      }
    });

    if (typeof chart.subscribeDblClick === "function") {
      chart.subscribeDblClick(function (param) {
        const pt = pointFromParam(param);
        const hit = pt.x != null && pt.y != null ? hitTestXY(pt.x, pt.y) : null;
        if (hit) {
          emitDrawing({ type: "edit", overlay_id: hit });
          return;
        }
        noteScaleInteraction(180);
        layoutOverlays();
        updateSelectedLine();
      });
    }

    chart.subscribeClick(function (param) {
      if (suppressNextClick) {
        suppressNextClick = false;
        return;
      }
      if (clearShiftMeasureIfIdle()) {
        return;
      }
      if (!window.bridge) return;
      const pt = pointFromParam(param);
      if (interactionMode === "wall_bp") {
        if (pt.price != null && typeof window.__mpOnWallBpClick === "function") {
          window.__mpOnWallBpClick({ price: Number(pt.price), time: pt.time });
        }
        return;
      }
      if (interactionMode === "wall_target") {
        let pickPrice = pt.price != null ? Number(pt.price) : null;
        let pickId = null;
        if (pt.x != null && pt.y != null) {
          const idx = obpBarAt(pt.x, pt.y);
          if (idx >= 0 && obpPayload && obpPayload.bars && obpPayload.bars[idx]) {
            const bar = obpPayload.bars[idx];
            if (bar.price != null) pickPrice = Number(bar.price);
            if (bar.id != null) pickId = String(bar.id);
          }
        }
        if (pickPrice != null && typeof window.__mpOnWallTargetClick === "function") {
          window.__mpOnWallTargetClick({ price: pickPrice, id: pickId, time: pt.time });
        }
        return;
      }
      if (interactionMode === "wall_xray") {
        let pickPrice = pt.price != null ? Number(pt.price) : null;
        let pickId = null;
        if (pt.x != null && pt.y != null) {
          const idx = obpBarAt(pt.x, pt.y);
          if (idx >= 0 && obpPayload && obpPayload.bars && obpPayload.bars[idx]) {
            const bar = obpPayload.bars[idx];
            if (bar.price != null) pickPrice = Number(bar.price);
            if (bar.id != null) pickId = String(bar.id);
          }
        }
        if (pickPrice != null && typeof window.__mpOnWallXrayClick === "function") {
          window.__mpOnWallXrayClick({
            price: pickPrice,
            id: pickId,
            time: pt.time,
            source: "chart",
          });
        }
        return;
      }
      if (interactionMode && interactionMode !== "select") {
        const mode = interactionMode;
        emitDrawing({ type: "point", time: pt.time, price: pt.price });
        toolClickCount += 1;
        if (ONE_POINT_TOOLS[mode] || (TWO_POINT_TOOLS[mode] && toolClickCount >= 2)) {
          finishToolToSelect();
        }
        return;
      }
      const hit = pt.x != null && pt.y != null ? hitTestXY(pt.x, pt.y) : null;
      if (hit) {
        emitDrawing({ type: "hit", overlay_id: hit });
        return;
      }
      if (interactionMode === "select") {
        emitDrawing({ type: "deselect" });
      }
      if (pt.time == null) return;
      if (typeof window.bridge.on_chart_click === "function") {
        window.bridge.on_chart_click(Number(pt.time));
      }
    });

    let rangeTimer = null;
    let overlayRangeTimer = null;
    chart.timeScale().subscribeVisibleTimeRangeChange(function (range) {
      updateSelectedLine();
      // During horizontal pan: refresh research markers lightly; defer heavy VP/OBP.
      scheduleResearchMarkersPaint();
      scheduleTradeBubblesPaint();
      if (overlayRangeTimer) clearTimeout(overlayRangeTimer);
      const ovN = overlayRegistry.size;
      const debounceMs = ovN > 1200 ? 220 : (ovN > 500 ? 160 : (researchMarkers.size > 200 ? 140 : 90));
      overlayRangeTimer = setTimeout(function () {
        overlayRangeTimer = null;
        layoutOverlays();
      }, debounceMs);
      if (!range || range.from == null || range.to == null) {
        return;
      }
      const from = Number(range.from);
      const to = Number(range.to);
      if (rangeTimer) clearTimeout(rangeTimer);
      rangeTimer = setTimeout(function () {
        if (window.bridge) {
          window.bridge.on_visible_range(from, to);
        }
      }, 180);
    });

    chart.timeScale().subscribeVisibleLogicalRangeChange(function (range) {
      if (programmaticNavDepth > 0) return;
      syncOscLogicalFromMain(range);
      if (window.OpiPane && OpiPane.sync) OpiPane.sync(range, true);
      if (window.MarketActivityPane && MarketActivityPane.sync) MarketActivityPane.sync(range, true);
      // Any user-driven range change locks the view — no auto re-center.
      markViewManual();
    });

    const ro = new ResizeObserver(function () {
      resize();
    });
    ro.observe(el);
    bindShiftMeasureHandlers();
    el.addEventListener("contextmenu", onChartContextMenu);
    const pricePane = $("price-pane");
    if (pricePane) pricePane.addEventListener("contextmenu", onChartContextMenu);
    el.addEventListener("pointerdown", onScalePointerDown, true);
    el.addEventListener("pointerdown", onPointerDown, true);
    el.addEventListener("wheel", onScaleWheel, { passive: true });
    window.addEventListener("pointermove", onPointerMove);
    window.addEventListener("pointerup", onScalePointerUp, true);
    window.addEventListener("pointerup", onPointerUp);
    window.addEventListener("pointercancel", onPointerUp);
    window.addEventListener("pointercancel", onScalePointerUp, true);
    document.addEventListener("keydown", onChartKey);

    const rmCanvas = researchMarkersCanvas();
    if (rmCanvas) rmCanvas.style.pointerEvents = "none";
    const ptbCanvas = ptbOverlayCanvas();
    if (ptbCanvas) ptbCanvas.style.pointerEvents = "none";

    $("ob-levels-toggle").addEventListener("click", function () {
      oblCollapsed = !oblCollapsed;
      applyObLevelsPanelLayout();
      drawOrderbookLevels();
    });

    initLowerSplit();
    if (window.OpiPane && OpiPane.attach) OpiPane.attach(chart);
    if (window.MarketActivityPane && MarketActivityPane.attach) {
      MarketActivityPane.attach(chart);
      if (MarketActivityPane.setCrosshairBridge) {
        MarketActivityPane.setCrosshairBridge({
          on_move: function (unix) {
            if (localXhairLock) return;
            unix = Number(unix);
            applyLocalPriceCrosshair(unix);
            applyLocalOpiCrosshair(unix);
            if (unix === lastCrosshairTime) return;
            lastCrosshairTime = unix;
            if (window.bridge && typeof window.bridge.on_crosshair_move === "function") {
              window.bridge.on_crosshair_move(unix);
            }
          },
        });
      }
    }
    if (window.OpiPane && OpiPane.setCrosshairBridge) {
      OpiPane.setCrosshairBridge({
        on_move: function (unix) {
          if (localXhairLock) return;
          unix = Number(unix);
          applyLocalPriceCrosshair(unix);
          if (unix === lastCrosshairTime) return;
          lastCrosshairTime = unix;
          if (window.bridge && typeof window.bridge.on_crosshair_move === "function") {
            window.bridge.on_crosshair_move(unix);
          }
        },
        on_leave: function () {
          lastCrosshairTime = null;
          suppressUntilTime = null;
          if (chart) chart.clearCrosshairPosition();
          if (window.bridge && typeof window.bridge.on_crosshair_leave === "function") {
            window.bridge.on_crosshair_leave();
          }
        },
      });
    }
    const oscEl = $("oscillator");
    if (oscEl && typeof ResizeObserver !== "undefined") {
      const oscRo = new ResizeObserver(function () {
        resizeOsc();
      });
      oscRo.observe(oscEl);
    }

    // Payload may have arrived before the series existed.
    if (lastPayload) {
      setData(lastPayload);
    }
    if (lastStochPayload || lastOiPayload || lastLowerPayload) {
      rebuildLowerPane();
    }
    if (lastEmaOverlays && lastEmaOverlays.series && lastEmaOverlays.series.length) {
      setEmaOverlays(lastEmaOverlays);
    }
  }

  function resize() {
    if (!chart) return;
    const size = chartSize();
    if (size.w < 16 || size.h < 16) return;
    const wasInvalid = lastAppliedSize.w < 16 || lastAppliedSize.h < 16;
    const grewEnough =
      size.w >= 48 &&
      size.h >= 48 &&
      (size.w > lastAppliedSize.w + 24 || size.h > lastAppliedSize.h + 24);
    chart.applyOptions({ width: size.w, height: size.h });
    lastAppliedSize = size;
    // Candlestick series set at 0×0 often never paints; line series still does.
    // Re-apply once the pane has a real size. Do not do this on every resize
    // (that would reset the user's zoom via applyDefaultView).
    const needsCandleRepaint =
      candlePaintPending ||
      wasInvalid ||
      (grewEnough && lastCandleSetCount > 0 && lastPayload && lastPayload.candles && lastPayload.candles.length);
    if (needsCandleRepaint && lastPayload && lastPayload.candles && lastPayload.candles.length) {
      applySeriesData(lastPayload);
      if (!(replayViewLock && replayViewLock.soft) && (wasInvalid || candlePaintPending)) {
        applyDefaultView();
      }
      candlePaintPending = false;
    }
    if (wasInvalid) {
      recreateNativeOverlays();
      if (lastStochPayload || lastOiPayload || lastLowerPayload) {
        rebuildLowerPane();
      }
      if (lastEmaOverlays) {
        setEmaOverlays(lastEmaOverlays);
      }
    }
    clipOverlayLayerToPlot();
    layoutOverlays();
    drawVolumeProfile();
    scheduleResearchMarkersPaint(true);
    scheduleTradeBubblesPaint(true);
    updateSelectedLine();
    resizeOsc();
    if (window.OpiPane && OpiPane.resize) OpiPane.resize("chart.resize");
    if (window.MarketActivityPane && MarketActivityPane.resize) MarketActivityPane.resize();
  }

  function fmt(n) {
    if (n == null || Number.isNaN(n)) return "—";
    const abs = Math.abs(n);
    const digits = abs >= 100 ? 2 : abs >= 1 ? 4 : 6;
    return Number(n).toFixed(digits);
  }

  function legendInResearchShell() {
    return !!(window.bridge && typeof window.bridge.on_crosshair_move === "function");
  }

  function updateLegend(param) {
    const legend = $("legend");
    if (!lastPayload) {
      legend.textContent = "";
      return;
    }
    const meta = lastPayload.symbol + "  " + lastPayload.timeframe;
    const hideMeta = legendInResearchShell();
    let candle = null;
    if (param && param.seriesData && candleSeries) {
      candle = param.seriesData.get(candleSeries);
    }
    if (!candle && lastPayload.candles && lastPayload.candles.length) {
      // Prefer a candle in the visible window — live tip misleads after history pan.
      try {
        const range = chart ? chart.timeScale().getVisibleLogicalRange() : null;
        const bounds = visibleCandlePriceBounds(range);
        if (bounds && lastPayload.candles[bounds.toIdx]) {
          candle = lastPayload.candles[bounds.toIdx];
        }
      } catch (err) {
        candle = null;
      }
      if (!candle) candle = lastPayload.candles[lastPayload.candles.length - 1];
    }
    if (!candle) {
      legend.innerHTML = hideMeta ? "" : '<span class="sym">' + meta + "</span>";
      return;
    }
    const cls = candle.close >= candle.open ? "up" : "dn";
    let emaBits = "";
    if (param && param.seriesData) {
      emaOverlaySeries.forEach(function (series, id) {
        const point = param.seriesData.get(series);
        if (!point) return;
        const spec = emaOverlaySpec(id);
        const label = spec && spec.title ? spec.title : id;
        const color = spec && spec.color ? spec.color : COLORS.ema20;
        emaBits +=
          '  <span style="color:' + color + '">' + label + " " + fmt(point.value) + "</span>";
      });
    }
    legend.innerHTML =
      (hideMeta ? "" : '<span class="sym">' + meta + "</span>") +
      '<span class="' +
      cls +
      '">O ' +
      fmt(candle.open) +
      "  H " +
      fmt(candle.high) +
      "  L " +
      fmt(candle.low) +
      "  C " +
      fmt(candle.close) +
      "</span>" +
      emaBits;
  }

  function emaOverlaySpec(id) {
    const list = (lastEmaOverlays && lastEmaOverlays.series) || [];
    for (let i = 0; i < list.length; i++) {
      if (list[i] && list[i].id === id) return list[i];
    }
    return null;
  }

  function rebuildIndex(candles) {
    candleByTime = new Map();
    for (let i = 0; i < candles.length; i++) {
      candleByTime.set(candles[i].time, candles[i]);
    }
  }

  function ensureLivePriceLine(price) {
    if (!candleSeries || !Number.isFinite(price)) return;
    try {
      if (!livePriceLine) {
        livePriceLine = candleSeries.createPriceLine({
          price: price,
          color: "#f0b429",
          lineWidth: 1,
          lineStyle: LightweightCharts.LineStyle.SparseDotted,
          axisLabelVisible: true,
          title: "live",
        });
      } else {
        livePriceLine.applyOptions({ price: price });
      }
    } catch (err) {
      /* price line is best-effort */
    }
  }

  function clearLivePriceLine() {
    if (!candleSeries || !livePriceLine) {
      livePriceLine = null;
      return;
    }
    try {
      candleSeries.removePriceLine(livePriceLine);
    } catch (err) {
      /* ignore */
    }
    livePriceLine = null;
  }

  function clearWallBreakpoint() {
    wallBpDrag = null;
    if (!candleSeries || !wallBreakpointLine) {
      wallBreakpointLine = null;
      return;
    }
    try {
      candleSeries.removePriceLine(wallBreakpointLine);
    } catch (err) {
      /* ignore */
    }
    wallBreakpointLine = null;
  }

  function clearWallTargetGuides() {
    if (!candleSeries) {
      wallTargetGuideLines = [];
      return;
    }
    for (let i = 0; i < wallTargetGuideLines.length; i++) {
      try {
        candleSeries.removePriceLine(wallTargetGuideLines[i]);
      } catch (err) {
        /* ignore */
      }
    }
    wallTargetGuideLines = [];
  }

  function setWallTargetGuides(opts) {
    opts = opts || {};
    clearWallTargetGuides();
    if (!candleSeries) return;
    const candidates = Array.isArray(opts.candidates) ? opts.candidates : [];
    const lockedId = opts.lockedId != null ? String(opts.lockedId) : null;
    const maxGuides = 12;
    for (let i = 0; i < candidates.length && i < maxGuides; i++) {
      const c = candidates[i];
      if (!c || c.price == null || !Number.isFinite(Number(c.price))) continue;
      const isLocked = lockedId && c.id != null && String(c.id) === lockedId;
      try {
        const line = candleSeries.createPriceLine({
          price: Number(c.price),
          color: isLocked ? "#22d3ee" : "rgba(250, 204, 21, 0.55)",
          lineWidth: isLocked ? 2 : 1,
          lineStyle: isLocked
            ? LightweightCharts.LineStyle.Solid
            : LightweightCharts.LineStyle.Dashed,
          axisLabelVisible: isLocked,
          title: isLocked ? "TARGET" : "",
        });
        wallTargetGuideLines.push(line);
      } catch (err) {
        /* best-effort */
      }
    }
  }

  function setWallTargetHighlight(opts) {
    opts = opts || {};
    wallTargetHighlightIds = new Set(
      (Array.isArray(opts.ids) ? opts.ids : []).map(function (id) {
        return String(id);
      })
    );
    wallTargetLockedId = opts.lockedId != null ? String(opts.lockedId) : null;
    drawOrderbookProfile();
  }

  function clearWallTargetHighlight() {
    wallTargetHighlightIds = new Set();
    wallTargetLockedId = null;
    drawOrderbookProfile();
  }

  function clearXrayZone() {
    if (!candleSeries) {
      wallXrayZoneLines = [];
      wallXrayZone = null;
      return;
    }
    for (let i = 0; i < wallXrayZoneLines.length; i++) {
      try {
        candleSeries.removePriceLine(wallXrayZoneLines[i]);
      } catch (err) {
        /* ignore */
      }
    }
    wallXrayZoneLines = [];
    wallXrayZone = null;
  }

  function setXrayZone(opts) {
    opts = opts || {};
    clearXrayZone();
    if (!candleSeries) return;
    const lo = Number(opts.zone_lo);
    const hi = Number(opts.zone_hi);
    if (!Number.isFinite(lo) || !Number.isFinite(hi)) return;
    const side = String(opts.side || "").toUpperCase();
    const title = opts.title != null ? String(opts.title) : "XRAY";
    const color = side === "BID" ? "rgba(34, 211, 238, 0.95)" : "rgba(250, 204, 21, 0.95)";
    wallXrayZone = { zone_lo: Math.min(lo, hi), zone_hi: Math.max(lo, hi), side: side };
    try {
      wallXrayZoneLines.push(
        candleSeries.createPriceLine({
          price: wallXrayZone.zone_lo,
          color: color,
          lineWidth: 2,
          lineStyle: LightweightCharts.LineStyle.Solid,
          axisLabelVisible: true,
          title: title + " LO",
        })
      );
      wallXrayZoneLines.push(
        candleSeries.createPriceLine({
          price: wallXrayZone.zone_hi,
          color: color,
          lineWidth: 2,
          lineStyle: LightweightCharts.LineStyle.Solid,
          axisLabelVisible: true,
          title: title + " HI",
        })
      );
    } catch (err) {
      /* best-effort */
    }
  }

  function setWallBreakpoint(opts) {
    opts = opts || {};
    const price = Number(opts.price);
    if (!candleSeries || !Number.isFinite(price)) {
      clearWallBreakpoint();
      return;
    }
    const title = opts.title != null ? String(opts.title) : "BP";
    const color = opts.color || "#f59e0b";
    try {
      if (!wallBreakpointLine) {
        wallBreakpointLine = candleSeries.createPriceLine({
          price: price,
          color: color,
          lineWidth: 2,
          lineStyle: LightweightCharts.LineStyle.Solid,
          axisLabelVisible: true,
          title: title,
        });
      } else {
        wallBreakpointLine.applyOptions({
          price: price,
          color: color,
          title: title,
        });
      }
    } catch (err) {
      /* best-effort */
    }
  }

  function debugOrderbookProfile() {
    if (!obpPayload) return { bars: [], warning: "no_payload" };
    return {
      bars: Array.isArray(obpPayload.bars) ? obpPayload.bars.slice() : [],
      label: obpPayload.label || null,
      warning: obpPayload.warning || null,
      updated_at: obpPayload.updated_at || null,
    };
  }

  function lockManualPriceScale() {
    if (!chart) return;
    try {
      chart.priceScale("right").applyOptions({ autoScale: false });
    } catch (err) {
      /* ignore */
    }
  }

  function markViewManual() {
    viewManual = true;
    followLive = false;
    lockManualPriceScale();
  }

  function stickToLiveEdge() {
    // Live-stick is opt-in via followLive and disabled once the user pans
    // (viewManual). Zentrieren/resetView clears viewManual briefly to center.
    if (!chart || viewManual || !followLive || replayViewLock) return;
    if (pointerScaleWatch || performance.now() < scaleWatchUntil) return;
    var scrolled = false;
    try {
      programmaticNavDepth += 1;
      chart.timeScale().scrollToRealTime();
      scrolled = true;
    } catch (err) {
      /* older builds / empty series */
    } finally {
      programmaticNavDepth = Math.max(0, programmaticNavDepth - 1);
    }
    if (scrolled && programmaticNavDepth === 0) {
      try {
        const lr = chart.timeScale().getVisibleLogicalRange();
        syncOscLogicalFromMain(lr);
        syncOpiFromMain(true, "stickToLiveEdge");
      } catch (errSync) {
        /* ignore */
      }
    }
  }

  function isNearLiveLogicalRange(range, barCount) {
    const candles = (lastPayload && lastPayload.candles) || [];
    if (!candles.length || !chart) return false;
    // Time-based: logical indices break when overlays expand the timescale
    // (followLive stayed true → forming ticks yanked horizontal pans back).
    try {
      const vr = chart.timeScale().getVisibleRange();
      if (vr && vr.to != null) {
        const lastT = Number(candles[candles.length - 1].time);
        if (!Number.isFinite(lastT)) return false;
        const barSec = estimateBarSec(candles);
        return Number(vr.to) >= lastT - barSec * 0.25;
      }
    } catch (err) {
      /* fall through */
    }
    const n = Number(barCount) || candles.length;
    if (!range || n < 1 || range.to == null) return false;
    const liveTo = (n - 1) + DEFAULT_RIGHT_OFFSET;
    return Number(range.to) >= liveTo - 0.75;
  }

  // Always apply series.update when OHLC changed — never trust shared lastPayload
  // mutations from the host (pendingData === lastPayload).
  function updateFormingBar(bar) {
    if (!candleSeries || !bar || bar.time == null) return false;
    const point = {
      time: Number(bar.time),
      open: Number(bar.open),
      high: Number(bar.high),
      low: Number(bar.low),
      close: Number(bar.close),
    };
    if (!Number.isFinite(point.time) || !Number.isFinite(point.close)) return false;
    if (!Number.isFinite(point.high) || point.high < point.close) point.high = Math.max(point.open, point.close);
    if (!Number.isFinite(point.low) || point.low > point.close) point.low = Math.min(point.open, point.close);
    if (point.high < point.low) {
      const mid = point.close;
      point.high = Math.max(point.high, mid);
      point.low = Math.min(point.low, mid);
    }
    const candles = (lastPayload && lastPayload.candles) || [];
    if (!candles.length) return false;
    const last = candles[candles.length - 1];
    const lastT = Number(last.time);
    if (!Number.isFinite(lastT)) return false;
    // If host tip is behind chart tip, paint live price onto the chart tip.
    if (point.time < lastT) {
      point.time = lastT;
      point.open = Number(last.open);
      point.high = Math.max(Number(last.high), point.high, point.close);
      point.low = Math.min(Number(last.low), point.low, point.close);
    }
    try {
      // Always push to the series so the candle body tracks live price even when
      // lastPayload was already mutated to match (shared object with host).
      candleSeries.update(point);
    } catch (err) {
      ensureLivePriceLine(point.close);
      return false;
    }
    if (Number(candles[candles.length - 1].time) === point.time) {
      candles[candles.length - 1] = Object.assign({}, candles[candles.length - 1], point);
    } else {
      candles.push(Object.assign({}, point));
    }
    lastPayload.candles = candles;
    candleByTime.set(point.time, candles[candles.length - 1]);
    ensureLivePriceLine(point.close);
    // Keep the live tip in view when the user has not panned away — throttled so
    // we do not yank mid-gesture pans on every 250ms tick.
    if (followLive && !replayViewLock) {
      const nowStick = performance.now();
      if (nowStick - (updateFormingBar._stickAt || 0) > 900) {
        updateFormingBar._stickAt = nowStick;
        stickToLiveEdge();
      }
    }
    const now = performance.now();
    if (now - (updateFormingBar._legendAt || 0) > 250) {
      updateFormingBar._legendAt = now;
      updateLegend(null);
    }
    return true;
  }

  function readViewportState() {
    if (!chart) return null;
    const candles = (lastPayload && lastPayload.candles) || [];
    const n = candles.length;
    const out = { barCount: n, barsAfter: null };
    try {
      out.logical = chart.timeScale().getVisibleLogicalRange();
    } catch (err) {
      out.logical = null;
    }
    try {
      out.time = chart.timeScale().getVisibleRange();
    } catch (err2) {
      out.time = null;
    }
    out.barSpacing = timeScaleOption("barSpacing");
    out.rightOffset = timeScaleOption("rightOffset");
    if (out.logical && out.logical.to != null && n > 0) {
      out.barsAfter = Number(out.logical.to) - (n - 1);
    }
    return out;
  }

  function emitViewportMutation(reason, before, after, meta) {
    const payload = {
      reason: reason || "unknown",
      before: before || null,
      after: after || null,
      meta: meta || null,
    };
    try {
      if (window.bridge && typeof window.bridge.on_viewport_mutation === "function") {
        window.bridge.on_viewport_mutation(payload);
      }
    } catch (err) { /* ignore */ }
  }

  function captureViewportForRestore(snap) {
    const fromSnap = snap || null;
    const live = readViewportState();
    if (!fromSnap && !live) return null;
    const logical = (fromSnap && fromSnap.logical && fromSnap.logical.from != null && fromSnap.logical.to != null)
      ? { from: Number(fromSnap.logical.from), to: Number(fromSnap.logical.to) }
      : (live && live.logical ? { from: Number(live.logical.from), to: Number(live.logical.to) } : null);
    const time = (fromSnap && fromSnap.visibleTime && fromSnap.visibleTime.from != null)
      ? { from: Number(fromSnap.visibleTime.from), to: Number(fromSnap.visibleTime.to) }
      : (live && live.time ? { from: Number(live.time.from), to: Number(live.time.to) } : null);
    const barSpacing = fromSnap && fromSnap.barSpacing != null ? Number(fromSnap.barSpacing)
      : (live && live.barSpacing != null ? live.barSpacing : null);
    return { logical: logical, time: time, barSpacing: barSpacing };
  }

  /** Preserve kerzenfreies rightOffset: logical restore beats time-only setVisibleRange. */
  function restoreViewportAfterDataChange(saved, barCount, reason) {
    if (!chart || !saved) return false;
    const before = readViewportState();
    const lastIdx = Math.max(0, Number(barCount) - 1);
    const preferLogical = saved.logical && saved.logical.to != null
      && Number(saved.logical.to) > lastIdx + 0.01;
    let mode = "none";
    let ok = false;
    runProgrammaticNav(function () {
      try {
        if (preferLogical) {
          chart.timeScale().setVisibleLogicalRange({
            from: Number(saved.logical.from),
            to: Number(saved.logical.to),
          });
          if (saved.barSpacing != null && Number.isFinite(Number(saved.barSpacing))) {
            chart.timeScale().applyOptions({ barSpacing: Number(saved.barSpacing) });
          }
          mode = "logical";
          ok = true;
        } else if (saved.time && saved.time.from != null && saved.time.to != null) {
          chart.timeScale().setVisibleRange({
            from: Number(saved.time.from),
            to: Number(saved.time.to),
          });
          if (saved.barSpacing != null && Number.isFinite(Number(saved.barSpacing))) {
            chart.timeScale().applyOptions({ barSpacing: Number(saved.barSpacing) });
          }
          mode = "time";
          ok = true;
        } else if (saved.logical) {
          chart.timeScale().setVisibleLogicalRange({
            from: Number(saved.logical.from),
            to: Number(saved.logical.to),
          });
          if (saved.barSpacing != null && Number.isFinite(Number(saved.barSpacing))) {
            chart.timeScale().applyOptions({ barSpacing: Number(saved.barSpacing) });
          }
          mode = "logical_fallback";
          ok = true;
        }
      } catch (err) {
        ok = false;
      }
      try {
        syncOscLogicalFromMain(chart.timeScale().getVisibleLogicalRange());
      } catch (err2) { /* ignore */ }
      syncOpiFromMain(true, reason || "restoreViewport");
    });
    const after = readViewportState();
    emitViewportMutation(reason || "restoreViewport", before, after, { mode: mode, preferLogical: preferLogical });
    return ok;
  }

  function setData(payload, opts) {
    const preserveView = !!(opts && opts.preserveView);
    const preserveViewTime = !!(opts && opts.preserveViewTime);
    const skipDefaultView = !!(opts && opts.skipDefaultView);
    const snap = opts && opts.viewportSnapshot;
    const savedViewport = preserveView && chart ? captureViewportForRestore(snap) : null;
    // TF / reload: drop measure so pan is never stuck disabled. Re-bind is
    // idempotent and covers destroy→recreate races.
    clearShiftMeasure();
    bindShiftMeasureHandlers();
    lastPayload = payload || { candles: [] };
    const candles = lastPayload.candles || [];
    const empty = $("empty");
    const badge = $("demo-badge");

    if (lastPayload.is_demo) {
      badge.classList.add("visible");
      badge.textContent = lastPayload.demo_note || "DEMO · synthetic data";
    } else {
      badge.classList.remove("visible");
    }

    rebuildIndex(candles);

    if (!candles.length) {
      empty.classList.add("visible");
      if (candleSeries) {
        applySeriesData(lastPayload);
      }
      clearLivePriceLine();
      $("legend").textContent = "";
      hideSelectedLine();
      return;
    }

    empty.classList.remove("visible");
    if (!candleSeries) {
      return;
    }
    applySeriesData(lastPayload);
    const szAfterSet = chartSize();
    if (szAfterSet.w < 48 || szAfterSet.h < 48) {
      candlePaintPending = true;
    }
    applyTimeScaleForTimeframe(lastPayload);
    const tip = candles[candles.length - 1];
    if (tip && tip.close != null) ensureLivePriceLine(Number(tip.close));
    updateOscTimeBase();
    if (!preserveView && !skipDefaultView) {
      // Fresh load: center once. If the user already panned this session on
      // this chart instance, keep their view (Laden with preserveView handles overlays).
      if (!viewManual) {
        applyDefaultView();
      }
      resize();
    } else if (preserveView && savedViewport) {
      restoreViewportAfterDataChange(
        savedViewport,
        candles.length,
        preserveViewTime ? "setData_preserveViewTime" : "setData_preserveView"
      );
      resize();
    } else {
      if (replayViewLock && !replayViewLock.soft) enforceReplayViewLock();
      resize();
    }
    if (lastSelectedUnix != null) {
      applySelectedMarker(lastSelectedUnix);
    }
    updateLegend(null);
  }

  function hideSelectedLine() {
    const el = $("selected-line");
    if (el) el.style.display = "none";
  }

  function updateSelectedLine() {
    const el = $("selected-line");
    const host = $("chart");
    if (!el || !chart || lastSelectedUnix == null) {
      hideSelectedLine();
      return;
    }
    if (!candleByTime.has(lastSelectedUnix)) {
      hideSelectedLine();
      return;
    }
    const x = chart.timeScale().timeToCoordinate(lastSelectedUnix);
    if (x == null) {
      hideSelectedLine();
      return;
    }
    el.style.display = "block";
    el.style.left = host.offsetLeft + x + "px";
  }

  function applySelectedMarker(unixTime) {
    if (!candleByTime.has(unixTime)) {
      candleSeries.setMarkers([]);
      hideSelectedLine();
      return;
    }
    candleSeries.setMarkers([
      {
        time: unixTime,
        position: "inBar",
        color: COLORS.selected,
        shape: "circle",
      },
    ]);
    updateSelectedLine();
  }

  function setSelectedMarker(unixTime) {
    if (unixTime == null) {
      lastSelectedUnix = null;
      if (candleSeries) candleSeries.setMarkers([]);
      hideSelectedLine();
      return;
    }
    lastSelectedUnix = Number(unixTime);
    applySelectedMarker(lastSelectedUnix);
  }

  function setSyncedCrosshair(unixTime, _generation) {
    unixTime = Number(unixTime);
    const candle = candleByTime.get(unixTime);
    if (!candle) {
      if (chart) chart.clearCrosshairPosition();
      if (oscChart) oscChart.clearCrosshairPosition();
      return;
    }
    suppressUntilTime = unixTime;
    lastCrosshairTime = unixTime;
    localXhairLock = true;
    try {
      chart.setCrosshairPosition(candle.close, unixTime, candleSeries);
      applyLocalOscCrosshairUnlocked(unixTime);
      applyLocalOpiCrosshairUnlocked(unixTime);
    } finally {
      localXhairLock = false;
    }
  }

  function clearSyncedCrosshair() {
    suppressUntilTime = null;
    lastCrosshairTime = null;
    if (chart) chart.clearCrosshairPosition();
    if (oscChart) oscChart.clearCrosshairPosition();
    if (window.OpiPane && OpiPane.clearSyncedCrosshair) {
      OpiPane.clearSyncedCrosshair();
    }
  }

  function setIndicatorVisible(name, visible) {
    const series = emaOverlaySeries.get(name);
    if (!series) return;
    series.applyOptions({ visible: !!visible });
  }

  function setEmaOverlays(payload, opts) {
    lastEmaOverlays = payload || { series: [] };
    if (!chart) return;
    lastClipOverlayStats = { in: 0, out: 0, droppedExtent: 0, droppedGrid: 0 };
    const skipRangeRestore = !!(opts && opts.skipRangeRestore);
    const savedViewport = !skipRangeRestore ? captureViewportForRestore(null) : null;
    const wanted = {};
    const list = lastEmaOverlays.series || [];
    for (let i = 0; i < list.length; i++) {
      const spec = list[i];
      if (spec && spec.id) wanted[spec.id] = spec;
    }
    emaOverlaySeries.forEach(function (series, id) {
      if (!wanted[id]) {
        try {
          chart.removeSeries(series);
        } catch (err) {
          /* ignore */
        }
        emaOverlaySeries.delete(id);
      }
    });
    Object.keys(wanted).forEach(function (id) {
      const spec = wanted[id];
      let series = emaOverlaySeries.get(id);
      const seriesOpts = applyOverlaySeriesScaleOpts({
        color: spec.color || COLORS.ema20,
        lineWidth: spec.line_width || 2,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: true,
        visible: spec.visible !== false,
        priceScaleId: "right",
        priceFormat: lastPriceFormat,
      });
      if (spec.line_style) {
        seriesOpts.lineStyle = lineStyleEnum(spec.line_style);
      }
      if (!series) {
        series = chart.addLineSeries(seriesOpts);
        emaOverlaySeries.set(id, series);
      } else {
        series.applyOptions(seriesOpts);
      }
      // Clip to candle extent and exact candle UTC grid (no off-grid union slots).
      series.setData(clipPointsToCandleExtent(spec.data || []));
    });
    const candles = (lastPayload && lastPayload.candles) || [];
    if (replayViewLock) {
      // Soft: keep followLive off without yanking the visible range back.
      if (!replayViewLock.soft) enforceReplayViewLock();
    } else if (followLive && !viewManual && !skipRangeRestore) {
      let lr = null;
      try { lr = chart.timeScale().getVisibleLogicalRange(); } catch (errLr) { lr = null; }
      if (!isNearLiveLogicalRange(lr, candles.length)) {
        applyDefaultView();
        emitViewportMutation("setEmaOverlays_applyDefaultView", savedViewport, readViewportState(), null);
      }
    } else if (savedViewport) {
      restoreViewportAfterDataChange(savedViewport, candles.length, "setEmaOverlays");
    }
    // EMA refresh must never re-fit price / recenter.
  }

  function setLldEma(payload) {
    lastClipOverlayStats = { in: 0, out: 0, droppedExtent: 0, droppedGrid: 0 };
    const data = payload || {};
    if (lldEmaFastSeries) {
      lldEmaFastSeries.applyOptions({
        color: data.fast_color || "#00ffff",
        visible: !!data.fast_visible,
        autoscaleInfoProvider: excludeOverlayFromAutoscale,
      });
      lldEmaFastSeries.setData(clipPointsToCandleExtent(data.fast || []));
    }
    if (lldEmaSlowSeries) {
      lldEmaSlowSeries.applyOptions({
        color: data.slow_color || "#d40047",
        visible: !!data.slow_visible,
        autoscaleInfoProvider: excludeOverlayFromAutoscale,
      });
      lldEmaSlowSeries.setData(clipPointsToCandleExtent(data.slow || []));
    }
  }

  function clear() {
    lastSelectedUnix = null;
    setData({ candles: [], ema20: [], ema35: [], is_demo: false });
  }

  function lineStyleEnum(name) {
    const LS = LightweightCharts.LineStyle || {};
    if (name === "dotted") return LS.Dotted != null ? LS.Dotted : 1;
    if (name === "dashed") return LS.Dashed != null ? LS.Dashed : 2;
    return LS.Solid != null ? LS.Solid : 0;
  }

  function overlayLayer() {
    return $("overlay-layer");
  }

  function researchMarkersCanvas() {
    return $("research-markers");
  }

  function clipResearchMarkersToPlot() {
    const canvas = researchMarkersCanvas();
    if (!canvas) return;
    canvas.style.right = Math.max(0, priceAxisWidth()) + "px";
    canvas.style.bottom = Math.max(0, timeAxisHeight()) + "px";
  }

  function isCanvasResearchMarker(payload) {
    if (!payload || payload.type !== "marker") return false;
    if (payload.metadata && payload.metadata.drawing_id) return false;
    const id = String(payload.id || "");
    if (id.indexOf("__preview") === 0) return false;
    // APS uses DOM markers (overlay-layer) — canvas path was easy to miss behind
    // live-tip view / sizing; 29 arrows are fine as DOM.
    if (/^aps-/.test(id)) return false;
    if (/^(ezm-|edc-|csw-|stoch-)/.test(id)) return true;
    const meta = payload.metadata || {};
    const origin = String(meta.origin || meta.source || "");
    if (origin === "a_plus_pool_signal_scanner_v1" || String(meta.strategy_id || "").indexOf("a_plus") === 0) {
      return false;
    }
    if (
      origin === "ezm_candidate_discovery" ||
      origin.indexOf("backtester") >= 0 ||
      origin.indexOf("candidate") >= 0
    ) {
      return true;
    }
    const kind = String(meta.kind || "");
    if (kind.indexOf("APS") === 0) return false;
    return kind.indexOf("EZM") === 0 || kind.indexOf("EDC") === 0 || kind.indexOf("CSW") === 0;
  }

  function scheduleResearchMarkersPaint(immediate) {
    if (immediate) {
      if (researchPaintTimer != null) {
        clearTimeout(researchPaintTimer);
        researchPaintTimer = null;
      }
      researchPaintQueued = false;
      paintResearchMarkers();
      return;
    }
    if (researchPaintQueued) return;
    researchPaintQueued = true;
    researchPaintTimer = setTimeout(function () {
      researchPaintTimer = null;
      researchPaintQueued = false;
      if (researchPaintRaf != null) cancelAnimationFrame(researchPaintRaf);
      researchPaintRaf = requestAnimationFrame(function () {
        researchPaintRaf = null;
        paintResearchMarkers();
      });
    }, researchMarkers.size > 400 ? 48 : 16);
  }

  function ptbOverlayCanvas() {
    return $("ptb-overlay") || researchMarkersCanvas();
  }

  function clipPtbOverlayToPlot() {
    const canvas = ptbOverlayCanvas();
    if (!canvas) return;
    // Match VP overlay: explicit CSS box so canvas is never stuck at default 300×150.
    const size = chartSize();
    const dpr = window.devicePixelRatio || 1;
    const w = Math.max(1, size.w || 0);
    const h = Math.max(1, size.h || 0);
    canvas.style.position = "absolute";
    canvas.style.left = "0";
    canvas.style.top = "0";
    canvas.style.right = "auto";
    canvas.style.bottom = "auto";
    canvas.style.width = w + "px";
    canvas.style.height = h + "px";
    canvas.style.pointerEvents = "none";
    canvas.style.zIndex = "5";
    const wantW = Math.max(1, Math.floor(w * dpr));
    const wantH = Math.max(1, Math.floor(h * dpr));
    if (canvas.width !== wantW || canvas.height !== wantH) {
      canvas.width = wantW;
      canvas.height = wantH;
    }
  }

  function bubbleRadiusPx(sizeClass, totalNotional) {
    const cls = String(sizeClass || "UNCALIBRATED");
    // Large enough to read on 1m charts; hard-cap so extremes don't cover the pane
    if (cls === "EXTREME") return 36;
    if (cls === "LARGE") return 26;
    if (cls === "MEDIUM") return 18;
    if (cls === "SMALL") return 10;
    const n = Math.max(0, Number(totalNotional) || 0);
    return Math.min(14, 6 + Math.sqrt(n) / 60);
  }

  function bubbleFill(side, forming) {
    const buy = side === "BUY";
    const base = buy ? COLORS.up : (side === "SELL" ? COLORS.down : COLORS.muted);
    return hexAlpha(base, forming ? tradeBubbleAlpha * 0.5 : tradeBubbleAlpha);
  }

  function bubbleStroke(side) {
    const buy = side === "BUY";
    return buy ? COLORS.up : (side === "SELL" ? COLORS.down : COLORS.muted);
  }

  /** Place bubble within the 1m (or TF) bar using sub-bar time fraction. */
  function xOfBubble(unix) {
    if (!chart || unix == null) return null;
    const t = Number(unix);
    if (!Number.isFinite(t)) return null;
    const direct = chart.timeScale().timeToCoordinate(t);
    if (direct != null) return direct;
    const bar = snapUnixToBar(t);
    if (bar == null) return null;
    const x0 = chart.timeScale().timeToCoordinate(bar);
    if (x0 == null) return null;
    const candles = (lastPayload && lastPayload.candles) || [];
    let barSec = 60;
    const idx = candleByTime.has(bar)
      ? (function () {
          for (let i = 0; i < candles.length; i++) {
            if (Number(candles[i].time) === Number(bar)) return i;
          }
          return -1;
        })()
      : -1;
    if (idx >= 0 && idx + 1 < candles.length) {
      barSec = Math.max(1, Number(candles[idx + 1].time) - Number(bar));
    }
    const x1 = chart.timeScale().timeToCoordinate(Number(bar) + barSec);
    if (x1 == null || x1 === x0) return x0;
    const frac = Math.max(0, Math.min(0.95, (t - Number(bar)) / barSec));
    return x0 + frac * (x1 - x0);
  }

  function scheduleTradeBubblesPaint(immediate) {
    if (immediate) {
      if (tradeBubblePaintTimer != null) {
        clearTimeout(tradeBubblePaintTimer);
        tradeBubblePaintTimer = null;
      }
      tradeBubblePaintQueued = false;
      paintTradeBubblesLayer();
      return;
    }
    if (tradeBubblePaintQueued) return;
    tradeBubblePaintQueued = true;
    tradeBubblePaintTimer = setTimeout(function () {
      tradeBubblePaintTimer = null;
      tradeBubblePaintQueued = false;
      if (tradeBubblePaintRaf != null) cancelAnimationFrame(tradeBubblePaintRaf);
      tradeBubblePaintRaf = requestAnimationFrame(function () {
        tradeBubblePaintRaf = null;
        paintTradeBubblesLayer();
      });
    }, tradeBubbles.size > 800 ? 48 : 16);
  }

  function paintTradeBubblesLayer() {
    const canvas = ptbOverlayCanvas();
    if (!canvas) return;
    clipPtbOverlayToPlot();
    if (!tradeBubbles.size) {
      const ctxEmpty = canvas.getContext("2d");
      if (ctxEmpty) {
        ctxEmpty.setTransform(1, 0, 0, 1, 0, 0);
        ctxEmpty.clearRect(0, 0, canvas.width || 1, canvas.height || 1);
      }
      canvas.style.display = "none";
      return;
    }
    canvas.style.display = "block";
    const size = chartSize();
    const dpr = window.devicePixelRatio || 1;
    const boxW = Math.max(1, size.w);
    const boxH = Math.max(1, size.h);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, boxW, boxH);
    if (!chart || boxW < 16 || boxH < 16) return;

    const pad = 24;
    const maxDraw = 2500;
    let n = 0;
    tradeBubbles.forEach(function (b) {
      if (n >= maxDraw) return;
      const x = xOfBubble(b.timestamp);
      if (x == null || x < -pad || x > boxW + pad) return;
      const y = yOf(b.price);
      if (y == null || y < -pad || y > boxH + pad) return;
      const r = Math.min(44, bubbleRadiusPx(b.size_class, b.total_notional));
      b._x = x;
      b._y = y;
      b._r = r;
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fillStyle = bubbleFill(b.dominant_side, !!b.forming);
      ctx.fill();
      ctx.strokeStyle = bubbleStroke(b.dominant_side);
      ctx.lineWidth = b.bubble_id === tradeBubbleHoverId ? 2.5 : (b.forming ? 1.5 : 1.25);
      if (b.forming) ctx.setLineDash([4, 3]);
      ctx.stroke();
      ctx.setLineDash([]);
      n += 1;
    });
  }

  function setTradeBubbles(items, opts) {
    tradeBubbles.clear();
    tradeBubbleHoverId = null;
    if (opts && opts.alpha != null) {
      const a = Number(opts.alpha);
      if (Number.isFinite(a)) tradeBubbleAlpha = Math.min(0.85, Math.max(0.2, a));
    }
    const seen = Object.create(null);
    (items || []).forEach(function (raw) {
      if (!raw || raw.bubble_id == null) return;
      const id = String(raw.bubble_id);
      if (seen[id]) return;
      seen[id] = true;
      const ts = Number(raw.timestamp);
      const price = Number(raw.price);
      if (!Number.isFinite(ts) || !Number.isFinite(price)) return;
      tradeBubbles.set(id, {
        bubble_id: id,
        timestamp: ts,
        price: price,
        buy_notional: Number(raw.buy_notional) || 0,
        sell_notional: Number(raw.sell_notional) || 0,
        total_notional: Number(raw.total_notional) || 0,
        delta_notional: Number(raw.delta_notional) || 0,
        trade_count: Number(raw.trade_count) || 0,
        max_single_trade_notional: Number(raw.max_single_trade_notional) || 0,
        dominant_side: String(raw.dominant_side || "FLAT"),
        size_class: String(raw.size_class || "UNCALIBRATED"),
        known_at: raw.known_at || "",
        forming: !!raw.forming,
        source_quality: raw.source_quality || "ok",
        research_only: true,
      });
    });
    scheduleTradeBubblesPaint(true);
    return true;
  }

  function clearTradeBubbles() {
    tradeBubbles.clear();
    tradeBubbleHoverId = null;
    const tip = $("ptb-tooltip");
    if (tip) {
      tip.hidden = true;
      tip.textContent = "";
    }
    scheduleTradeBubblesPaint(true);
    return true;
  }

  function tradeBubbleAtPoint(x, y) {
    if (x == null || y == null || !tradeBubbles.size) return null;
    let best = null;
    let bestD = Infinity;
    tradeBubbles.forEach(function (b) {
      if (b._x == null || b._y == null) return;
      const dx = b._x - x;
      const dy = b._y - y;
      const hitR = Math.max(10, (b._r || 8) + 4);
      const d2 = dx * dx + dy * dy;
      if (d2 <= hitR * hitR && d2 < bestD) {
        bestD = d2;
        best = b;
      }
    });
    return best;
  }

  /** Legacy host API: only exact-second match (no ±90s candle spam). */
  function tradeBubbleAtUnix(unix) {
    if (unix == null || !tradeBubbles.size) return null;
    const t = Number(unix);
    if (!Number.isFinite(t)) return null;
    let best = null;
    let bestDt = Infinity;
    tradeBubbles.forEach(function (b) {
      const dt = Math.abs(b.timestamp - t);
      if (dt < bestDt) {
        bestDt = dt;
        best = b;
      }
    });
    if (!best || bestDt > 1.5) return null;
    return best;
  }

  function showPtbTooltipLocal(bubble) {
    const tip = $("ptb-tooltip");
    if (!tip) return;
    if (!bubble) {
      tip.hidden = true;
      tip.textContent = "";
      tradeBubbleHoverId = null;
      scheduleTradeBubblesPaint(true);
      return;
    }
    const fmt = function (n) {
      const v = Number(n);
      if (!Number.isFinite(v)) return "—";
      if (Math.abs(v) >= 1000) return v.toFixed(0);
      if (Math.abs(v) >= 1) return v.toFixed(2);
      return v.toPrecision(4);
    };
    const utc = new Date(bubble.timestamp * 1000).toISOString().replace(".000Z", "Z");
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
    const left = Math.max(8, Math.min((bubble._x || 12) + 14, (chartSize().w || 400) - 220));
    const top = Math.max(8, (bubble._y || 24) - 10);
    tip.style.left = left + "px";
    tip.style.top = top + "px";
    if (tradeBubbleHoverId !== bubble.bubble_id) {
      tradeBubbleHoverId = bubble.bubble_id;
      scheduleTradeBubblesPaint(true);
    }
  }

  function paintResearchMarkers() {
    const canvas = researchMarkersCanvas();
    if (!canvas) return;
    // Must never steal chart drag / pan — even if CSS cache is stale.
    canvas.style.pointerEvents = "none";
    clipResearchMarkersToPlot();
    if (!researchMarkers.size) {
      const ctxEmpty = canvas.getContext("2d");
      if (ctxEmpty) {
        ctxEmpty.setTransform(1, 0, 0, 1, 0, 0);
        ctxEmpty.clearRect(0, 0, canvas.width || 1, canvas.height || 1);
      }
      canvas.style.display = "none";
      return;
    }
    canvas.style.display = "block";
    const size = chartSize();
    const dpr = window.devicePixelRatio || 1;
    const cssW = Math.max(1, size.w - Math.max(0, priceAxisWidth()));
    const cssH = Math.max(1, size.h - Math.max(0, timeAxisHeight()));
    // Prefer CSS inset box; do not fight absolute layout with fixed px width/height
    // (that previously let the canvas cover the plot and block pan if events leaked).
    const boxW = canvas.clientWidth > 0 ? canvas.clientWidth : cssW;
    const boxH = canvas.clientHeight > 0 ? canvas.clientHeight : cssH;
    const wantW = Math.max(1, Math.floor(boxW * dpr));
    const wantH = Math.max(1, Math.floor(boxH * dpr));
    if (canvas.width !== wantW || canvas.height !== wantH) {
      canvas.width = wantW;
      canvas.height = wantH;
    }
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, boxW, boxH);
    if (!chart || boxW < 16 || boxH < 16) return;

    const pad = 24;
    const drawn = [];
    researchMarkers.forEach(function (rec) {
      const p = rec.payload;
      if (!p || p.visible === false) return;
      const x = xOf(p.timestamp);
      if (x == null || x < -pad || x > boxW + pad) return;
      let y = p.price != null ? yOf(p.price) : null;
      if (y == null) y = 24;
      if (p.position === "above") y -= 12;
      if (p.position === "below") y += 12;
      if (y < -pad || y > boxH + pad) return;
      drawn.push({
        x: x,
        y: y,
        shape: p.shape || "circle",
        color: (p.style && p.style.color) || "#888",
        sizePx: Math.max(4, Number(p.size) || 8),
        text: p.text || "",
      });
    });

    const showText = drawn.length <= 280;
    for (let i = 0; i < drawn.length; i++) {
      const m = drawn[i];
      ctx.save();
      ctx.translate(m.x, m.y);
      ctx.fillStyle = m.color;
      ctx.strokeStyle = m.color;
      if (m.shape === "diamond") {
        const r = m.sizePx * 0.55;
        ctx.beginPath();
        ctx.moveTo(0, -r);
        ctx.lineTo(r, 0);
        ctx.lineTo(0, r);
        ctx.lineTo(-r, 0);
        ctx.closePath();
        ctx.fill();
      } else if (m.shape === "arrow_up") {
        const hw = m.sizePx;
        const hh = m.sizePx * 1.4;
        ctx.beginPath();
        ctx.moveTo(0, -hh * 0.55);
        ctx.lineTo(hw, hh * 0.45);
        ctx.lineTo(-hw, hh * 0.45);
        ctx.closePath();
        ctx.fill();
      } else if (m.shape === "arrow_down") {
        const hw = m.sizePx;
        const hh = m.sizePx * 1.4;
        ctx.beginPath();
        ctx.moveTo(0, hh * 0.55);
        ctx.lineTo(hw, -hh * 0.45);
        ctx.lineTo(-hw, -hh * 0.45);
        ctx.closePath();
        ctx.fill();
      } else {
        ctx.beginPath();
        ctx.arc(0, 0, m.sizePx * 0.5, 0, Math.PI * 2);
        ctx.fill();
      }
      if (showText && m.text) {
        ctx.font = "10px sans-serif";
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        const tw = ctx.measureText(m.text).width;
        const padX = 3;
        const bx = m.sizePx * 0.7;
        const by = -7;
        ctx.fillStyle = hexAlpha(m.color, 0.18);
        ctx.fillRect(bx, by, tw + padX * 2, 14);
        ctx.fillStyle = m.color;
        ctx.fillText(m.text, bx + padX, by + 7);
      }
      ctx.restore();
    }
  }

  function snapUnixToBar(unix) {
    const t = Number(unix);
    if (!Number.isFinite(t)) return unix;
    if (candleByTime.has(t)) return t;
    const candles = lastPayload && lastPayload.candles;
    if (!candles || !candles.length) return unix;
    if (t <= candles[0].time) return candles[0].time;
    const last = candles[candles.length - 1];
    if (t >= last.time) return last.time;
    let lo = 0;
    let hi = candles.length - 1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      const mt = Number(candles[mid].time);
      if (mt === t) return t;
      if (mt < t) lo = mid + 1;
      else hi = mid - 1;
    }
    return candles[Math.max(0, hi)].time;
  }

  function xOf(unix) {
    if (!chart || unix == null) return null;
    const t = Number(unix);
    if (!Number.isFinite(t)) return null;
    let coord = chart.timeScale().timeToCoordinate(t);
    if (coord != null) return coord;
    const logical = logicalFromUnix(t);
    if (logical != null) {
      try {
        if (chart.timeScale().logicalToCoordinate) {
          const lower = Math.floor(logical);
          const upper = Math.ceil(logical);
          const lowerX = chart.timeScale().logicalToCoordinate(lower);
          const upperX = chart.timeScale().logicalToCoordinate(upper);
          if (lowerX != null && upperX != null) {
            return lowerX + (upperX - lowerX) * (logical - lower);
          }
        }
      } catch (err) {
        /* ignore */
      }
    }
    const snapped = snapUnixToBar(t);
    if (snapped == null) return null;
    coord = chart.timeScale().timeToCoordinate(Number(snapped));
    return coord != null ? coord : null;
  }

  function yOf(price) {
    if (!candleSeries || price == null) return null;
    return candleSeries.priceToCoordinate(price);
  }

  function sentinelPrice() {
    if (lastPayload && lastPayload.candles && lastPayload.candles.length) {
      return lastPayload.candles[lastPayload.candles.length - 1].close;
    }
    return null;
  }

  function samplePriceY() {
    const price = sentinelPrice();
    if (price == null) return null;
    const y = yOf(price);
    if (y == null || Number.isNaN(y)) return null;
    return { price: price, y: y };
  }

  function priceMapChanged() {
    const sample = samplePriceY();
    if (!sample) return false;
    if (lastPriceYSample == null || lastPriceYPrice !== sample.price) {
      lastPriceYSample = sample.y;
      lastPriceYPrice = sample.price;
      return false;
    }
    if (sample.y !== lastPriceYSample) {
      lastPriceYSample = sample.y;
      return true;
    }
    return false;
  }

  function noteScaleInteraction(holdMs) {
    const extra = holdMs == null ? 80 : holdMs;
    const until = performance.now() + extra;
    if (until > scaleWatchUntil) scaleWatchUntil = until;
    if (scaleWatchRaf == null) {
      const sample = samplePriceY();
      if (sample) {
        lastPriceYSample = sample.y;
        lastPriceYPrice = sample.price;
      }
      scaleWatchRaf = requestAnimationFrame(scaleWatchTick);
    }
  }

  function scaleWatchTick() {
    if (priceMapChanged()) {
      updateSelectedLine();
      // Coalesce heavy overlay paints while the price scale is moving.
      if (scaleWatchTick._layoutTimer == null) {
        scaleWatchTick._layoutTimer = setTimeout(function () {
          scaleWatchTick._layoutTimer = null;
          layoutOverlays();
        }, researchMarkers.size > 200 ? 90 : 50);
      }
    }
    const keep = pointerScaleWatch || performance.now() < scaleWatchUntil;
    if (keep) {
      scaleWatchRaf = requestAnimationFrame(scaleWatchTick);
      return;
    }
    scaleWatchRaf = null;
    if (scaleWatchTick._layoutTimer != null) {
      clearTimeout(scaleWatchTick._layoutTimer);
      scaleWatchTick._layoutTimer = null;
    }
    layoutOverlays();
    updateSelectedLine();
  }

  function onScalePointerDown() {
    pointerScaleWatch = true;
    noteScaleInteraction(80);
    markViewManual();
  }

  function onScalePointerUp() {
    if (!pointerScaleWatch) return;
    pointerScaleWatch = false;
    noteScaleInteraction(120);
    // Do not scheduleFit here: a vertical price-axis drag sets autoScale=false
    // and must stick. Horizontal time pan recovers via visibleLogicalRangeChange
    // only while autoScale remains on.
  }

  function onScaleWheel() {
    noteScaleInteraction(180);
    markViewManual();
  }

  function applyPriceScaleMargins(top, bottom) {
    if (!chart) return false;
    try {
      chart.priceScale("right").applyOptions({
        autoScale: false,
        scaleMargins: { top: top, bottom: bottom },
      });
    } catch (e) {
      return false;
    }
    noteScaleInteraction(250);
    return true;
  }

  function scrollTimeScale(bars) {
    if (!chart) return false;
    const range = chart.timeScale().getVisibleLogicalRange();
    if (!range || range.from == null || range.to == null) return false;
    const delta = Number(bars) || 2;
    chart.timeScale().setVisibleLogicalRange({
      from: range.from + delta,
      to: range.to + delta,
    });
    syncOscLogicalFromMain(chart.timeScale().getVisibleLogicalRange());
    syncOpiFromMain(true);
    return true;
  }

  function hexAlpha(hex, alpha) {
    const h = (hex || "#c9a227").replace("#", "");
    const r = parseInt(h.slice(0, 2), 16);
    const g = parseInt(h.slice(2, 4), 16);
    const b = parseInt(h.slice(4, 6), 16);
    return "rgba(" + r + "," + g + "," + b + "," + alpha + ")";
  }

  function defaultVisibleBarsForPayload(payload) {
    const tf = payload && payload.timeframe ? String(payload.timeframe).toLowerCase() : "";
    return tf === "1d" ? DEFAULT_VISIBLE_BARS_1D : DEFAULT_VISIBLE_BARS;
  }

  function applyTimeScaleForTimeframe(payload) {
    if (!chart) return;
    const tf = payload && payload.timeframe ? String(payload.timeframe).toLowerCase() : "";
    const daily = tf === "1d";
    try {
      chart.timeScale().applyOptions({
        timeVisible: !daily,
        secondsVisible: false,
      });
      applyCrosshairTimeLocalization(chart);
    } catch (e) {
      /* ignore */
    }
  }

  function computeDefaultLogicalRange(barCount, payload) {
    const n = Number(barCount) || 0;
    if (n < 1) return null;
    const last = n - 1;
    const visible = Math.min(defaultVisibleBarsForPayload(payload), n);
    return {
      from: Math.max(0, last - visible + 1),
      to: last + DEFAULT_RIGHT_OFFSET,
    };
  }

  function excludeOverlayFromAutoscale() {
    // Overlay lines stay on the right scale for alignment, but must not drive
    // autoscaling — wrong/stale EMA or LLD points hide candlesticks (esp. HTF).
    return null;
  }

  /** When HLM exit lines exist, widen autoscale so sim BE/TP/SL stay on-screen with candles. */
  function hlmAwareCandleAutoscale() {
    let lo = Infinity;
    let hi = -Infinity;
    let hasHlm = false;
    overlayRegistry.forEach(function (rec) {
      const p = rec && rec.payload;
      if (!p || !isHlmExitOverlay(p)) return;
      const pr = Number(p.price);
      if (!Number.isFinite(pr)) return;
      hasHlm = true;
      lo = Math.min(lo, pr);
      hi = Math.max(hi, pr);
    });
    if (!hasHlm) return null;
    let range = null;
    try {
      range = chart ? chart.timeScale().getVisibleLogicalRange() : null;
    } catch (e) {
      range = null;
    }
    const bounds = visibleCandlePriceBounds(range);
    if (bounds) {
      lo = Math.min(lo, bounds.lo);
      hi = Math.max(hi, bounds.hi);
    }
    if (!Number.isFinite(lo) || !Number.isFinite(hi) || hi <= lo) return null;
    const pad = Math.max((hi - lo) * 0.1, (lo + hi) * 5e-5);
    return {
      priceRange: {
        minValue: lo - pad,
        maxValue: hi + pad,
      },
    };
  }

  function applyOverlaySeriesScaleOpts(opts) {
    const out = opts || {};
    out.autoscaleInfoProvider = excludeOverlayFromAutoscale;
    return out;
  }

  function resetPriceScales() {
    if (chart) {
      try {
        chart.applyOptions({
          rightPriceScale: {
            autoScale: true,
            scaleMargins: PRICE_SCALE_MARGINS,
          },
        });
      } catch (err) {
        /* public applyOptions only */
      }
    }
    if (oscChart && lowerVisible) {
      try {
        applyOscScaleMode(lastLowerPayload);
        oscSeriesById.forEach(function (series, id) {
          const meta = oscSeriesMeta.get(id);
          if (!meta || meta.auto_scale) return;
          series.applyOptions({ autoscaleInfoProvider: lockedScaleProvider() });
        });
        fitAutoOscToVisibleRange(
          chart ? chart.timeScale().getVisibleLogicalRange() : null
        );
      } catch (err) {
        /* public applyOptions only */
      }
    }
  }

  function visibleCandlePriceBounds(range) {
    const candles = (lastPayload && lastPayload.candles) || [];
    if (!candles.length) return null;
    let fromIdx = 0;
    let toIdx = candles.length - 1;
    if (range && range.from != null && range.to != null) {
      const n = candles.length;
      let rawFrom = Math.floor(Number(range.from));
      let rawTo = Math.ceil(Number(range.to));
      // After TF switches, a stale logical range from a denser TF can sit far
      // outside the new series — treat that as "use full series".
      if (rawFrom > n - 1 || rawTo < 0) {
        rawFrom = 0;
        rawTo = n - 1;
      }
      fromIdx = Math.max(0, rawFrom);
      toIdx = Math.min(n - 1, rawTo);
      if (toIdx < fromIdx) {
        fromIdx = 0;
        toIdx = n - 1;
      }
    }
    let lo = Infinity;
    let hi = -Infinity;
    let count = 0;
    for (let i = fromIdx; i <= toIdx; i++) {
      const c = candles[i];
      if (!c) continue;
      const low = Number(c.low);
      const high = Number(c.high);
      const close = Number(c.close);
      if (Number.isFinite(low)) lo = Math.min(lo, low);
      if (Number.isFinite(high)) hi = Math.max(hi, high);
      if (Number.isFinite(close)) {
        lo = Math.min(lo, close);
        hi = Math.max(hi, close);
        count += 1;
      }
    }
    if (!count || !(hi >= lo) || !Number.isFinite(lo) || !Number.isFinite(hi)) return null;
    return { lo: lo, hi: hi, n: count, fromIdx: fromIdx, toIdx: toIdx };
  }

  function candlesOutOfPriceView(range) {
    if (!candleSeries) return false;
    const bounds = visibleCandlePriceBounds(range);
    if (!bounds) return false;
    const samples = [bounds.lo, bounds.hi, (bounds.lo + bounds.hi) / 2];
    const plotH = plotBottomY();
    let outside = 0;
    for (let i = 0; i < samples.length; i++) {
      const y = yOf(samples[i]);
      if (y == null || Number.isNaN(y) || y < -8 || y > plotH + 8) outside += 1;
    }
    return outside >= 2;
  }

  function ensureCandleSeriesVisible() {
    if (!candleSeries) return;
    try {
      candleSeries.applyOptions({ visible: true });
    } catch (err) {
      /* ignore */
    }
    const candles = (lastPayload && lastPayload.candles) || [];
    if (candles.length && lastCandleSetCount !== candles.length) {
      applySeriesData(lastPayload);
    }
  }

  function fitPriceScaleToVisibleCandles(force) {
    if (dragState) return false;
    if (!chart || !candleSeries) return false;
    ensureCandleSeriesVisible();
    let range = null;
    try {
      range = chart.timeScale().getVisibleLogicalRange();
    } catch (err) {
      range = null;
    }
    let autoScaleOn = true;
    try {
      const opts = chart.priceScale("right").options();
      autoScaleOn = !opts || opts.autoScale !== false;
    } catch (err) {
      autoScaleOn = true;
    }
    // Vertical price-axis drag turns autoScale off — never yank it back unless
    // force (reset / TF change / fresh setData / applyDefaultView).
    if (!force && !autoScaleOn) return false;
    const outOfView = candlesOutOfPriceView(range);
    if (!force && !outOfView) return false;
    resetPriceScales();
    return true;
  }

  let fitPriceTimer = null;
  function scheduleFitPriceScaleToCandles(force) {
    if (dragState) return;
    if (fitPriceTimer != null) clearTimeout(fitPriceTimer);
    fitPriceTimer = setTimeout(function () {
      fitPriceTimer = null;
      if (dragState) return;
      if (pointerScaleWatch && !force) return;
      fitPriceScaleToVisibleCandles(!!force);
    }, force ? 30 : 60);
  }

  function candleTimeExtent() {
    const candles = (lastPayload && lastPayload.candles) || [];
    if (!candles.length) return null;
    const from = Number(candles[0].time);
    const to = Number(candles[candles.length - 1].time);
    if (!Number.isFinite(from) || !Number.isFinite(to) || to < from) return null;
    return { from: from, to: to };
  }

  function candleTimeSet() {
    const candles = (lastPayload && lastPayload.candles) || [];
    if (!candles.length) return null;
    if (cachedCandleTimeSet && cachedCandleTimeSetSource === candles) {
      return cachedCandleTimeSet;
    }
    const set = new Set();
    for (let i = 0; i < candles.length; i++) {
      const t = Number(candles[i].time);
      if (Number.isFinite(t)) set.add(t);
    }
    cachedCandleTimeSet = set;
    cachedCandleTimeSetSource = candles;
    return set;
  }

  function clipPointsToCandleExtent(points) {
    const ext = candleTimeExtent();
    const list = points || [];
    if (!list.length) return list;
    if (!ext) return list;
    const times = candleTimeSet();
    if (!times || !times.size) return [];
    const pad = estimateBarSec((lastPayload && lastPayload.candles) || []) || 60;
    const lo = ext.from - pad;
    const hi = ext.to + pad;
    const out = [];
    let droppedExtent = 0;
    let droppedGrid = 0;
    for (let i = 0; i < list.length; i++) {
      const p = list[i];
      const t = Number(p && p.time);
      if (!Number.isFinite(t)) continue;
      if (t < lo || t > hi) {
        droppedExtent += 1;
        continue;
      }
      if (!times.has(t)) {
        droppedGrid += 1;
        continue;
      }
      out.push(p);
    }
    if (lastClipOverlayStats) {
      lastClipOverlayStats.in += list.length;
      lastClipOverlayStats.out += out.length;
      lastClipOverlayStats.droppedExtent += droppedExtent;
      lastClipOverlayStats.droppedGrid += droppedGrid;
    }
    return out;
  }

  function enforceReplayViewLock() {
    if (!replayViewLock || !chart) return false;
    return applyVisibleTimeRange(replayViewLock.from, replayViewLock.to);
  }

  function setReplayViewLock(lock) {
    if (lock && lock.from != null && lock.to != null) {
      replayViewLock = {
        from: Number(lock.from),
        to: Number(lock.to),
        center: lock.center != null ? Number(lock.center) : null,
        soft: !!lock.soft,
      };
      followLive = false;
      // Soft lock only blocks live follow / default-view; range is applied once by GO TO jump.
      if (replayViewLock.soft) return true;
      return enforceReplayViewLock();
    }
    replayViewLock = null;
    return true;
  }

  function clearReplayViewLock() {
    replayViewLock = null;
    return true;
  }

  function applyDefaultView() {
    if (!chart) return false;
    if (replayViewLock) {
      // Soft lock: never move the camera (GO TO owns focus). Hard lock: pin range.
      if (replayViewLock.soft) return false;
      return enforceReplayViewLock();
    }
    // Center once; do not keep chasing the live tip afterwards.
    viewManual = false;
    followLive = false;
    resetPriceScales();
    const candles = (lastPayload && lastPayload.candles) || [];
    if (!candles.length) return false;
    const barSec = estimateBarSec(candles);
    const lastT = Number(candles[candles.length - 1].time);
    const fromIdx = Math.max(0, candles.length - DEFAULT_VISIBLE_BARS);
    const fromT = Number(candles[fromIdx].time);
    let ok = false;
    try {
      programmaticNavDepth += 1;
      chart.timeScale().setVisibleRange({
        from: fromT,
        to: lastT + barSec * DEFAULT_RIGHT_OFFSET,
      });
      ok = true;
    } catch (err) {
      const range = computeDefaultLogicalRange(candles.length, lastPayload);
      if (range) {
        try {
          programmaticNavDepth += 1;
          chart.timeScale().setVisibleLogicalRange(range);
          ok = true;
        } catch (err2) {
          try {
            programmaticNavDepth += 1;
            chart.timeScale().scrollToRealTime();
            ok = true;
          } catch (err3) {
            return false;
          }
        }
      }
    } finally {
      programmaticNavDepth = Math.max(0, programmaticNavDepth - 1);
    }
    syncOscLogicalFromMain(chart.timeScale().getVisibleLogicalRange());
    syncOpiFromMain(true);
    layoutOverlays();
    updateSelectedLine();
    scheduleFitPriceScaleToCandles(true);
    // After fit, freeze price scale so forming ticks cannot yank vertically.
    setTimeout(function () {
      lockManualPriceScale();
      viewManual = true;
    }, 80);
    setTimeout(lockManualPriceScale, 250);
    return ok;
  }

  function resetView() {
    clearShiftMeasure();
    resetViewCount += 1;
    const candles = (lastPayload && lastPayload.candles) || [];
    const range = computeDefaultLogicalRange(candles.length, lastPayload);
    const ok = applyDefaultView();
    let applied = null;
    try {
      applied = chart ? chart.timeScale().getVisibleLogicalRange() : null;
    } catch (err) {
      applied = null;
    }
    lastResetResult = {
      ok: ok,
      barCount: candles.length,
      range: range,
      applied: applied,
      count: resetViewCount,
    };
    return lastResetResult;
  }

  function clearHandles(rec) {
    if (!rec || !rec.handles) return;
    rec.handles.forEach(function (h) {
      if (h && h.parentNode) h.parentNode.removeChild(h);
    });
    rec.handles = [];
  }

  function syncHandles(rec, points) {
    const layer = overlayLayer();
    if (!layer) return;
    if (!rec.handles) rec.handles = [];
    while (rec.handles.length > points.length) {
      const extra = rec.handles.pop();
      if (extra && extra.parentNode) extra.parentNode.removeChild(extra);
    }
    while (rec.handles.length < points.length) {
      const h = document.createElement("div");
      h.className = "ov-handle";
      layer.appendChild(h);
      rec.handles.push(h);
    }
    points.forEach(function (pt, i) {
      rec.handles[i].style.left = pt.x + "px";
      rec.handles[i].style.top = pt.y + "px";
      rec.handles[i].style.display = "block";
    });
  }

  /* P283_BEGIN */
  function p283IframeTrace(stage, p, rec) {
    try {
      if (!p) return;

      const m = p.metadata || {};
      const oid = String(p.id || p.overlay_id || "");

      if (m.hedge_action !== "hedge_close_25" &&
          m.hlm_exit_kind !== "hedge_close_25_real" &&
          oid.indexOf("hedge_close_25_real") < 0) return;

      hlmIframePointerTrace("hlm_overlay_sync_operation", {
        diagnostic: "P28.3",
        p283_stage: stage,
        overlay_id: oid,
        symbol: p.symbol || null,
        drawing_id: m.drawing_id || m.sim_drawing_id || null,
        order_id: m.order_id || m.exchange_order_id ||
                  m.hlm_exchange_order_id || null,
        live_line_ref: m.live_line_ref || null,
        hedge_setup_id: m.hedge_setup_id || null,
        owner: m.owner || null,
        hedge_action: m.hedge_action || null,
        hlm_exit_kind: m.hlm_exit_kind || null,
        execution_status: m.execution_status || null,
        price: p.price,
        native_price_line_present: !!(rec && rec.priceLine),
        registry_contains_overlay: overlayRegistry.has(oid),
        observed_at_ms: Date.now()
      });
    } catch (_) {
      /* Passive diagnostics only. */
    }
  }
  /* P283_END */
  function destroyOverlayVisual(rec) {
    if (rec.priceLine && candleSeries) {
      try {
        candleSeries.removePriceLine(rec.priceLine);
        /* P283_BEGIN */
        p283IframeTrace("iframe_native_remove_returned", rec.payload, rec);
        /* P283_END */
      } catch (e) {
        /* series may already be gone */
      }
      rec.priceLine = null;
    }
    clearHandles(rec);
    if (rec.el && rec.el.parentNode) {
      rec.el.parentNode.removeChild(rec.el);
    }
    rec.el = null;
    if (rec.vlineAxisLabel && rec.vlineAxisLabel.parentNode) {
      rec.vlineAxisLabel.parentNode.removeChild(rec.vlineAxisLabel);
    }
    rec.vlineAxisLabel = null;
    rec.vlineTopLabel = null;
    rec.hlineHedgeLabel = null;
    rec.hlineExitLabel = null;
  }

  function ensureDom(rec, className) {
    const layer = overlayLayer();
    if (!layer) return null;
    if (rec.el && rec.el.tagName !== "DIV") {
      if (rec.el.parentNode) rec.el.parentNode.removeChild(rec.el);
      rec.el = null;
    }
    if (!rec.el) {
      rec.el = document.createElement("div");
      rec.el.className = className;
      rec.el.setAttribute("data-overlay-id", rec.payload.id);
      layer.appendChild(rec.el);
    } else if (rec.el.className.indexOf(className) === -1) {
      rec.el.className = className;
    }
    return rec.el;
  }

  function hideEl(el) {
    if (el) el.style.display = "none";
  }

  var HLM_ACTION_LABELS = {
    hedge_open_50: "HEDGE OPEN 50%",
    hedge_close_25: "HEDGE CLOSE 25%",
    hedge_close_rest: "HEDGE CLOSE REST",
    re_hedge_50: "RE-HEDGE 50%",
    combined_tp: "COMBINED TP",
    emergency_exit: "EMERGENCY EXIT",
  };

  function isHedgeHlinePayload(p) {
    const meta = (p && p.metadata) || {};
    const action = meta.hedge_action;
    return !!(action && HLM_ACTION_LABELS[action]);
  }

  function isHlmExitOverlay(p) {
    return !!(p && p.metadata && p.metadata.hlm_exit_kind);
  }

  function hlmExitKind(p) {
    return String((p && p.metadata && p.metadata.hlm_exit_kind) || "");
  }

  function hlmIframePointerTrace(eventType, payload) {
    try {
      const top = window.parent;
      if (!top || !top.HlmExecutionTrace || !top.HlmExecutionTrace.isActive || !top.HlmExecutionTrace.isActive()) {
        return;
      }
      top.HlmExecutionTrace.emit("chart", eventType, payload || {});
    } catch (err) {
      /* passive */
    }
  }

  function hlmPointerMeta(p, hit, xy, extra) {
    const m = (p && p.metadata) || {};
    return Object.assign(
      {
        overlay_id: hit,
        drawing_id: m.drawing_id || m.sim_drawing_id,
        action: m.hedge_action || hlmExitKind(p),
        owner: m.hedge_setup_id || m.owner_setup || null,
        representation: (p && p.type) + ":" + ((p && p.kind) || ""),
        visible_price: p && p.price != null ? p.price : p && p.end_price,
        exchange_order_id: m.exchange_order_id || m.order_id || null,
        is_user_drawing: isUserDrawing(p),
        is_hlm_exit_overlay: isHlmExitOverlay(p),
        pointer_x: xy && xy.x,
        pointer_y: xy && xy.y,
        operator_lane: window.__HLM_OPERATOR_UI_MODE || null,
      },
      extra || {}
    );
  }

  /* HLM_TP_DIAG_BEGIN CHART_HELPERS */
  function hlmTpDiagTraceActive() {
    try {
      const top = window.parent;
      return !!(
        top &&
        top.HlmExecutionTrace &&
        top.HlmExecutionTrace.isActive &&
        top.HlmExecutionTrace.isActive()
      );
    } catch (_) {
      return false;
    }
  }

  function hlmTpDiagAction(p) {
    const action = String(
      (p && p.metadata && p.metadata.hedge_action) || ""
    );
    return action === "initial_long_tp" ||
           action === "initial_short_tp" ? action : "";
  }

  function hlmTpDiagOverlay(p, id) {
    if (!p) return null;

    const m = p.metadata || {};

    return {
      overlay_id: id || p.id || null,
      drawing_id: m.drawing_id || m.sim_drawing_id || null,
      hedge_action: m.hedge_action || null,
      hlm_exit_kind: m.hlm_exit_kind || null,
      visible_price: p.price,
      owner: m.owner || null,
      ownership: m.ownership || null,
      locked: m.locked == null ? null : m.locked,
      draggable: m.draggable == null ? null : m.draggable,
      execution_status: m.execution_status || null,
      is_user_drawing: isUserDrawing(p),
      is_hlm_exit_overlay: isHlmExitOverlay(p)
    };
  }

  function hlmTpDiagPointerDecision(xy, hit) {
    try {
      if (!hlmTpDiagTraceActive()) return;

      const candidates = [];

      overlayRegistry.forEach(function (rec, id) {
        const p = rec && rec.payload;

        if (!hlmTpDiagAction(p)) return;

        const row = hlmTpDiagOverlay(p, id);
        const py = yOf(p.price);

        row.line_y = py;
        row.pointer_distance_y = py == null
          ? null
          : Math.abs(py - xy.y);

        candidates.push(row);
      });

      if (!candidates.length) return;

      const selected = hit ? overlayRegistry.get(hit) : null;

      hlmIframePointerTrace(
        "hlm_initial_tp_pointer_decision",
        {
          pointer_x: xy.x,
          pointer_y: xy.y,
          interaction_mode: interactionMode,
          selected_overlay_id: hit || null,
          selected_overlay: selected
            ? hlmTpDiagOverlay(selected.payload, hit)
            : null,
          initial_tp_candidates: candidates
        }
      );
    } catch (_) {
      /* Passive diagnostics only. */
    }
  }

  function hlmTpDiagDragStart(p, hit, xy, role, mode) {
    try {
      if (!hlmTpDiagTraceActive() || !hlmTpDiagAction(p)) return;

      hlmIframePointerTrace(
        "hlm_initial_tp_drag_started",
        {
          overlay: hlmTpDiagOverlay(p, hit),
          pointer_x: xy.x,
          pointer_y: xy.y,
          drag_role: role || null,
          drag_mode: mode || null,
          active_drag_overlay: dragState
            ? dragState.overlayId
            : null
        }
      );
    } catch (_) {
      /* Passive diagnostics only. */
    }
  }

  function hlmTpDiagDragRelease(data) {
    try {
      if (!hlmTpDiagTraceActive() ||
          !data ||
          data.type !== "drag") return;

      const meta = data.metadata || {};
      /* P283_BEGIN */
      p283IframeTrace(
        "iframe_drag_release", data,
        overlayRegistry.get(String(data.overlay_id || ""))
      );
      /* P283_END */
      const id = String(data.overlay_id || "");

      const rec = id ? overlayRegistry.get(id) : null;

      const action = hlmTpDiagAction(data) ||
        hlmTpDiagAction(rec && rec.payload);

      if (!action) return;

      hlmIframePointerTrace(
        "hlm_initial_tp_drag_emitted",
        {
          overlay_id: id,
          drawing_id: meta.drawing_id ||
            meta.sim_drawing_id || null,
          hedge_action: action,
          emitted_hedge_action: meta.hedge_action || null,
          requested_price: data.price,
          symbol: data.symbol || null,
          ownership: meta.ownership || null,
          locked: meta.locked == null ? null : meta.locked,
          draggable: meta.draggable == null
            ? null : meta.draggable
        }
      );
    } catch (_) {
      /* Passive diagnostics only. */
    }
  }
  /* HLM_TP_DIAG_END CHART_HELPERS */
  function hlmPointerRelevantPayload(p) {
    if (!p) return false;
    if (isHlmExitOverlay(p)) return true;
    const m = (p.metadata || {}).hedge_action;
    return !!(
      m &&
      (m === "hedge_open_50" ||
        /* HLM_TP_DIAG_BEGIN TRACE_RELEVANCE */
        m === "initial_long_tp" ||
        m === "initial_short_tp" ||
        /* HLM_TP_DIAG_END TRACE_RELEVANCE */
        m === "hedge_close_25" ||
        m === "hedge_close_rest" ||
        m === "re_hedge_50")
    );
  }

  function hlmTradingDragRoleFromPayload(p) {
    if (!p) return null;
    const hk = hlmExitKind(p);
    if (hk === "long_limit_prepared" || hk === "long_limit_real") return "long_limit";
    if (hk === "hedge_open_real") return "hedge_open_50";
    if (hk === "hedge_close_25_real") return "hedge_close_25";
    if (hk === "hedge_close_rest_real") return "hedge_close_rest";
    if (hk === "long_tp") return "long_tp";
    if (hk === "short_sl") return "short_sl";
    if (hk === "short_tp") return "short_tp";
    if (hk === "long_sl") return "long_sl";
    const dragHandler = String((p.metadata && p.metadata.drag_handler) || "");
    if (dragHandler === "long_tp") return "long_tp";
    if (dragHandler === "short_sl") return "short_sl";
    if (dragHandler === "short_tp") return "short_tp";
    if (dragHandler === "long_sl") return "long_sl";
    const action = String((p.metadata && p.metadata.hedge_action) || "");
    if (action === "hedge_open_50") return "hedge_open_50";
    if (action === "re_hedge_50") return "re_hedge_50";
    if (action === "hedge_close_25") return "hedge_close_25";
    if (action === "hedge_close_rest") return "hedge_close_rest";
    return null;
  }

  function hlmDragSymbolFromPayload(p) {
    return String(
      (p && p.symbol) || (window.__researchHlmFocusSymbol && window.__researchHlmFocusSymbol()) || ""
    ).toUpperCase();
  }

  function emitHlmTradingDragMove(rec) {
    if (!rec || !rec.payload || !dragState) return;
    const p = rec.payload;
    const role = hlmTradingDragRoleFromPayload(p);
    if (!role) return;
    const sym = hlmDragSymbolFromPayload(p);
    if (p.price == null || Number.isNaN(Number(p.price))) return;
    emitDrawing({
      type: "drag_move",
      overlay_id: dragState.overlayId,
      price: p.price,
      symbol: sym,
      metadata: Object.assign({}, p.metadata || {}, {
        hlm_trading_drag_role: role,
        hlm_exit_kind: hlmExitKind(p) || undefined,
      }),
    });
  }

  function hlmExitHandlePlotXY(p) {
    if (!p) return null;
    const py = yOf(p.price);
    if (py == null) return null;
    const frac =
      p.metadata && p.metadata.label_x_frac != null ? Number(p.metadata.label_x_frac) : 0.4;
    const midX = Math.max(20, plotInteractionMaxX() * frac);
    return { x: midX, y: py };
  }

  function hitTestHlmExitXY(x, y) {
    const HANDLE = 14;
    const band = 72;
    const grips = [];
    const near = [];
    overlayRegistry.forEach(function (rec) {
      const p = rec.payload;
      if (!isHlmExitOverlay(p)) return;
      const kind = hlmExitKind(p);
      const py = yOf(p.price);
      if (py == null) return;
      const thresh = hlmTradingLineHitThreshold(p);
      if (Math.abs(py - y) > thresh) return;
      const frac =
        p.metadata && p.metadata.label_x_frac != null ? Number(p.metadata.label_x_frac) : 0.4;
      const plotW = plotRightX();
      const bandX = plotW > 0 ? plotW * frac : 0;
      const handle = hlmExitHandlePlotXY(p);
      const onHandle = !!(handle && Math.hypot(x - handle.x, y - handle.y) <= HANDLE);
      const onBand = Math.abs(x - bandX) <= band;
      const id = rec.id || p.id;
      const row = { id: id, kind: kind, dx: Math.abs(x - bandX), dy: Math.abs(py - y) };
      near.push(row);
      if (onHandle || onBand) grips.push(row);
    });
    const movableGrips = grips.filter(function (row) {
      return (
        row.kind === "long_tp" ||
        row.kind === "short_sl" ||
        row.kind === "short_tp" ||
        row.kind === "long_sl" ||
        row.kind === "long_limit_real" ||
        row.kind === "long_limit_prepared" ||
        row.kind === "hedge_open_real" ||
        row.kind === "hedge_close_25_real" ||
        row.kind === "re_hedge_real" ||
        row.kind === "hedge_close_rest_real"
      );
    });
    if (movableGrips.length) {
      movableGrips.sort(function (a, b) {
        return a.dx - b.dx || a.dy - b.dy;
      });
      return movableGrips[0].id;
    }
    const beGrip = grips.filter(function (row) {
      return row.kind === "combined_be";
    });
    if (beGrip.length) return beGrip[0].id;
    const movable = near.filter(function (row) {
      return (
        row.kind === "long_tp" ||
        row.kind === "short_sl" ||
        row.kind === "short_tp" ||
        row.kind === "long_sl" ||
        row.kind === "long_limit_real" ||
        row.kind === "long_limit_prepared" ||
        row.kind === "hedge_open_real" ||
        row.kind === "hedge_close_25_real" ||
        row.kind === "re_hedge_real" ||
        row.kind === "hedge_close_rest_real"
      );
    });
    if (movable.length === 1 && isPlotInteractionX(x)) return movable[0].id;
    return null;
  }

  function hedgeColorFromPayload(p) {
    const meta = (p && p.metadata) || {};
    const action = meta.hedge_action;
    if (action && HLM_CTX_COLORS[action]) return HLM_CTX_COLORS[action];
    const sc = p && p.style && p.style.color;
    if (sc && String(sc).indexOf("#") === 0) return sc;
    return null;
  }

  function hedgeTagTextFromPayload(p) {
    if (p && p.hlm_tag_text) return String(p.hlm_tag_text);
    const meta = (p && p.metadata) || {};
    const action = meta.hedge_action;
    if (!action || !HLM_ACTION_LABELS[action]) return "";
    const arrow = meta.trigger_direction === "up" ? "↑" : "↓";
    return HLM_ACTION_LABELS[action] + " " + arrow;
  }

  function resolveHorizontalLineColor(p, hedge) {
    if (hedge) {
      const hc = hedgeColorFromPayload(p);
      if (hc) return hc;
    }
    const token = p && p.style && p.style.color;
    if (token && String(token).indexOf("#") === 0) return token;
    if (token === "up" || token === "down") return token;
    return "#d4dce8";
  }

  function horizontalAxisTitle(p, hedge) {
    if (hedge) {
      if (p.axis_price_label) return String(p.axis_price_label);
      if (p.price != null) return String(p.price);
      return "";
    }
    return p.label_text || "";
  }

  function renderHorizontal(rec) {
    const p = rec.payload;
    if (!candleSeries || p.price == null) return;
    const hlmExit = isHlmExitOverlay(p);
    const hedge = !hlmExit && isHedgeHlinePayload(p);
    let color = resolveHorizontalLineColor(p, hedge);
    let lineStyle = (p.style && p.style.line_style) || "solid";
    let title = horizontalAxisTitle(p, hedge);
    if (hlmExit) {
      const kind = hlmExitKind(p);
      if (kind === "combined_be") {
        color = "#60a5fa";
        lineStyle = "dashed";
        title = p.label_text || "COMBINED BREAK-EVEN";
      } else if (kind === "long_tp") {
        color = "#43a047";
        title = p.label_text || "LONG TP";
      } else if (kind === "short_sl") {
        color = "#e53935";
        title = p.label_text || "SHORT SL";
      } else if (kind === "short_tp") {
        color = "#43a047";
        title = p.label_text || "SHORT TP";
      } else if (kind === "long_sl") {
        color = "#e53935";
        title = p.label_text || "LONG SL";
      }
    }
    const lineWidth = hedge || hlmExit
      ? Math.max(2, Math.round((p.style && p.style.width) || 2))
      : Math.max(1, Math.round((p.style && p.style.width) || 1));
    const opts = {
      price: p.price,
      color: color,
      lineWidth: lineWidth,
      lineStyle: lineStyleEnum(lineStyle),
      axisLabelVisible: true,
      title: title,
    };
    if (!rec.priceLine) {
      rec.priceLine = candleSeries.createPriceLine(opts);
      /* P283_BEGIN */
      p283IframeTrace("iframe_native_price_line_created", rec.payload, rec);
      /* P283_END */
    } else {
      rec.priceLine.applyOptions(opts);
    }
    if (hedge) {
      const el = ensureDom(rec, "ov-hline-hedge");
      const py = yOf(p.price);
      if (py == null || !el) {
        hideEl(el);
        return;
      }
      const tagText = hedgeTagTextFromPayload(p);
      el.style.display = "block";
      el.style.left = "10px";
      el.style.top = Math.max(2, py - 16) + "px";
      el.style.pointerEvents = "none";
      let tag = rec.hlineHedgeLabel;
      if (!tag) {
        tag = document.createElement("span");
        tag.className = "ov-hline-hedge-label";
        el.appendChild(tag);
        rec.hlineHedgeLabel = tag;
      }
      tag.textContent = tagText;
      tag.style.color = color;
    } else if (hlmExit) {
      const el = ensureDom(rec, "ov-hline-exit");
      const py = yOf(p.price);
      const plotW = plotRightX();
      const plotBottom = plotBottomY();
      const frac = (p.metadata && p.metadata.label_x_frac != null) ? Number(p.metadata.label_x_frac) : 0.4;
      const onPlot = py != null && py >= -2 && py <= plotBottom + 2;
      if (!onPlot || !el) {
        hideEl(el);
        clearHandles(rec);
        return;
      }
      const kind = hlmExitKind(p);
      const lx = Math.max(8, Math.round(plotW * frac));
      el.style.display = "block";
      el.style.left = lx + "px";
      el.style.top = py + "px";
      el.style.pointerEvents = "none";
      let tag = rec.hlineExitLabel;
      if (!tag) {
        tag = document.createElement("span");
        tag.className = "ov-hline-exit-label";
        el.appendChild(tag);
        rec.hlineExitLabel = tag;
      }
      tag.textContent = p.label_text || title;
      tag.style.color = color;
      if (p.metadata && p.metadata.selected) tag.classList.add("ov-exit-selected");
      else if (tag.classList) tag.classList.remove("ov-exit-selected");
      if (kind === "long_tp" || kind === "short_sl" || kind === "short_tp" || kind === "long_sl") {
        syncHandles(rec, [{ x: lx, y: py }]);
      } else {
        clearHandles(rec);
      }
    } else if (rec.el) {
      hideEl(rec.el);
    }
  }

  function shouldShowVlineTimestamp(p) {
    if (!p || p.type !== "line" || p.kind !== "vertical" || p.timestamp == null) return false;
    if (!isUserDrawing(p)) return false;
    const dt = userDrawingType(p);
    return !dt || dt === "vline";
  }

  function renderVertical(rec) {
    const el = ensureDom(rec, "ov-vline");
    if (!el) return;
    const p = rec.payload;
    const x = xOf(p.timestamp);
    if (x == null) {
      hideEl(el);
      syncVlineAxisTimestampLabel(rec, null, "");
      return;
    }
    const color = p.style.color;
    el.style.display = "block";
    el.style.left = x + "px";
    el.style.background = color;
    el.style.opacity = String(p.style.opacity);
    el.style.width = Math.max(1, p.style.width || 1) + "px";

    if (shouldShowVlineTimestamp(p)) {
      syncVlineAxisTimestampLabel(rec, x, formatVlineTimestampUtc(p.timestamp));
      el.textContent = "";
    } else {
      syncVlineAxisTimestampLabel(rec, null, "");
      const label = p.label_text;
      if (label) {
        el.textContent = "";
        let tag = rec.vlineTopLabel;
        if (!tag) {
          tag = document.createElement("div");
          tag.className = "ov-vline-label";
          el.appendChild(tag);
          rec.vlineTopLabel = tag;
        }
        tag.textContent = label;
        tag.style.color = color;
        tag.style.background = hexAlpha(color, 0.15);
        tag.style.left = "4px";
        tag.style.top = "8px";
        tag.style.display = "block";
      } else {
        if (rec.vlineTopLabel) rec.vlineTopLabel.style.display = "none";
        el.textContent = "";
      }
    }
  }

  function renderSegment(rec) {
    const el = ensureDom(rec, "ov-vline");
    if (!el) return;
    const p = rec.payload;
    const x1 = xOf(p.start_timestamp);
    const y1 = yOf(p.start_price);
    const x2 = xOf(p.end_timestamp);
    const y2 = yOf(p.end_price);
    if (x1 == null || y1 == null || x2 == null || y2 == null) {
      hideEl(el);
      return;
    }
    let ex = x2;
    let ey = y2;
    if (drawingExtendRight(p)) {
      const ext = segmentExtendedEnd(x1, y1, x2, y2);
      ex = ext.x;
      ey = ext.y;
    }
    const dx = ex - x1;
    const dy = ey - y1;
    const len = Math.sqrt(dx * dx + dy * dy);
    el.style.display = "block";
    el.style.left = x1 + "px";
    el.style.top = y1 + "px";
    el.style.width = len + "px";
    el.style.height = Math.max(1, p.style.width || 1) + "px";
    el.style.bottom = "auto";
    el.style.background = p.style.color;
    el.style.opacity = String(p.style.opacity);
    el.style.transformOrigin = "0 50%";
    el.style.transform = "rotate(" + Math.atan2(dy, dx) + "rad)";
    el.textContent = "";
  }

  function renderZone(rec) {
    const el = ensureDom(rec, "ov-zone");
    if (!el) return;
    const p = rec.payload;
    const plotRight = plotRightX();
    let x1 = xOf(p.start_timestamp);
    let x2 = p.end_timestamp != null ? xOf(p.end_timestamp) : null;
    if (p.extend_right) {
      x2 = plotRight;
    }
    if (x1 == null && x2 == null) {
      hideEl(el);
      return;
    }
    if (x1 == null) x1 = 0;
    if (x2 == null) x2 = p.extend_right ? plotRight : x1;
    const yTop = yOf(p.top_price);
    const yBot = yOf(p.bottom_price);
    if (yTop == null || yBot == null) {
      hideEl(el);
      return;
    }
    const left = Math.min(x1, x2);
    const plotBottom = plotBottomY();
    if (left >= plotRight) {
      hideEl(el);
      return;
    }
    const minSize = p.shape === "ellipse" ? 4 : 1;
    const width = Math.max(minSize, Math.min(Math.abs(x2 - x1), plotRight - left));
    const top = Math.min(yTop, yBot);
    if (top >= plotBottom) {
      hideEl(el);
      return;
    }
    const height = Math.max(minSize, Math.min(Math.abs(yBot - yTop), plotBottom - top));
    const color = p.style.color;
    el.style.display = "block";
    el.style.left = left + "px";
    el.style.top = top + "px";
    el.style.width = width + "px";
    el.style.height = height + "px";
    el.style.borderRadius = p.shape === "ellipse" ? "50%" : "";
    el.style.background = hexAlpha(color, p.opacity != null ? p.opacity : 0.16);
    const bw =
      p.border_width != null
        ? Number(p.border_width)
        : Number((p.style && p.style.width) || 1);
    const bc = p.border_color || color;
    const bAlpha =
      p.metadata && p.metadata.border_alpha != null
        ? Number(p.metadata.border_alpha)
        : 0.7;
    if (p.metadata && p.metadata.projected_after_as_of) {
      el.style.border =
        bw + "px dashed " + hexAlpha(bc, bAlpha);
    } else if (bw <= 0) {
      el.style.border = "none";
    } else {
      el.style.border =
        bw + "px " + (p.border_style || "solid") + " " + hexAlpha(bc, bAlpha);
    }
    if (p.label_text) {
      let tag = el.querySelector(".ov-zone-label");
      if (!tag) {
        tag = document.createElement("div");
        tag.className = "ov-zone-label";
        el.appendChild(tag);
      }
      if (tag.textContent !== p.label_text) tag.textContent = p.label_text;
      tag.style.color = color;
      tag.style.background = hexAlpha(color, 0.18);
      tag.style.left = "4px";
      tag.style.top = "2px";
    } else {
      const oldTag = el.querySelector(".ov-zone-label");
      if (oldTag) oldTag.remove();
    }
    // LLD causality tooltip once — rebuilding ISO strings every pan frame is costly.
    const meta = p.metadata || {};
    if ((meta.source === "lld" || meta.source === "lld-cluster") && el.dataset.lldTitle !== "1") {
      const known = meta.available_at != null ? meta.available_at : (meta.known_at != null ? meta.known_at : p.start_timestamp);
      const src = meta.source_timestamp != null ? meta.source_timestamp : null;
      const lines = [];
      if (meta.pool_id) lines.push("pool: " + meta.pool_id);
      if (meta.cluster_id) lines.push("cluster: " + meta.cluster_id);
      if (known != null) lines.push("available_at: " + new Date(Number(known) * 1000).toISOString());
      if (src != null) lines.push("source_timestamp: " + new Date(Number(src) * 1000).toISOString());
      if (meta.side) lines.push("side: " + meta.side);
      if (meta.strength != null) lines.push("strength: " + meta.strength);
      if (meta.pool_status) lines.push("status: " + meta.pool_status);
      el.title = lines.join("\n");
      el.dataset.lldTitle = "1";
    } else if (meta.source !== "lld" && meta.source !== "lld-cluster") {
      el.removeAttribute("title");
    }
  }

  function dasharray(name) {
    if (name === "dashed") return "8 5";
    if (name === "dotted") return "2 4";
    return "";
  }

  function renderArrow(rec) {
    const layer = overlayLayer();
    if (!layer) return;
    const p = rec.payload;
    const x1 = xOf(p.start_timestamp);
    const y1 = yOf(p.start_price);
    const x2 = xOf(p.end_timestamp);
    const y2 = yOf(p.end_price);
    if (x1 == null || y1 == null || x2 == null || y2 == null) {
      if (rec.el) hideEl(rec.el);
      return;
    }
    let el = rec.el;
    if (!el || el.tagName !== "svg") {
      if (el && el.parentNode) el.parentNode.removeChild(el);
      el = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      el.setAttribute("class", "ov-arrow");
      el.style.position = "absolute";
      el.style.left = "0";
      el.style.top = "0";
      el.style.overflow = "visible";
      el.style.pointerEvents = "none";
      el.setAttribute("data-overlay-id", p.id);
      layer.appendChild(el);
      rec.el = el;
    }
    const size = chartSize();
    el.setAttribute("width", String(size.w));
    el.setAttribute("height", String(size.h));
    const color = p.style.color;
    const width = Math.max(1, Number(p.style.width) || 1);
    const opacity = p.style.opacity == null ? 1 : p.style.opacity;
    const dx = x2 - x1;
    const dy = y2 - y1;
    const len = Math.hypot(dx, dy) || 1;
    const head = Math.min(Math.max(8, width * 4), Math.max(4, len * 0.55));
    const ux = dx / len;
    const uy = dy / len;
    const bx = x2 - ux * head;
    const by = y2 - uy * head;
    const px = -uy;
    const py = ux;
    const spread = head * 0.45;
    const p1x = bx + px * spread;
    const p1y = by + py * spread;
    const p2x = bx - px * spread;
    const p2y = by - py * spread;
    el.innerHTML = "";
    const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
    line.setAttribute("x1", String(x1));
    line.setAttribute("y1", String(y1));
    line.setAttribute("x2", String(bx));
    line.setAttribute("y2", String(by));
    line.setAttribute("stroke", color);
    line.setAttribute("stroke-width", String(width));
    line.setAttribute("stroke-linecap", "round");
    line.setAttribute("opacity", String(opacity));
    const dash = dasharray(p.style.line_style);
    if (dash) line.setAttribute("stroke-dasharray", dash);
    const poly = document.createElementNS("http://www.w3.org/2000/svg", "polygon");
    poly.setAttribute("points", x2 + "," + y2 + " " + p1x + "," + p1y + " " + p2x + "," + p2y);
    poly.setAttribute("fill", color);
    poly.setAttribute("opacity", String(opacity));
    el.appendChild(line);
    el.appendChild(poly);
    el.style.display = "block";
  }

  function markerShapeEl(shape, color, size) {
    const s = document.createElement("div");
    s.className = "ov-marker-shape " + shape;
    if (shape === "arrow_up") {
      s.style.borderLeft = size + "px solid transparent";
      s.style.borderRight = size + "px solid transparent";
      s.style.borderBottom = size * 1.4 + "px solid " + color;
      s.style.width = "0";
      s.style.height = "0";
    } else if (shape === "arrow_down") {
      s.style.borderLeft = size + "px solid transparent";
      s.style.borderRight = size + "px solid transparent";
      s.style.borderTop = size * 1.4 + "px solid " + color;
      s.style.width = "0";
      s.style.height = "0";
    } else {
      s.style.width = size + "px";
      s.style.height = size + "px";
      s.style.background = color;
    }
    return s;
  }

  function renderMarker(rec) {
    const el = ensureDom(rec, "ov-marker");
    if (!el) return;
    const p = rec.payload;
    const x = xOf(p.timestamp);
    let y = p.price != null ? yOf(p.price) : null;
    if (x == null) {
      hideEl(el);
      return;
    }
    if (y == null) {
      y = 24;
    }
    if (p.position === "above") y -= 12;
    if (p.position === "below") y += 12;
    // Fast path: EZM / research markers can be thousands — avoid rebuilding DOM
    // on every layoutOverlays() tick (forming price / scale watch).
    const shape = p.shape || "circle";
    const color = (p.style && p.style.color) || "#888";
    const size = p.size || 8;
    const text = p.text || "";
    const sig = shape + "|" + color + "|" + size + "|" + text;
    if (rec._mx === x && rec._my === y && rec._msig === sig && el.childNodes.length) {
      el.style.display = "flex";
      return;
    }
    rec._mx = x;
    rec._my = y;
    el.style.display = "flex";
    el.style.left = x + "px";
    el.style.top = y + "px";
    if (rec._msig !== sig || !el.childNodes.length) {
      rec._msig = sig;
      el.textContent = "";
      el.appendChild(markerShapeEl(shape, color, size));
      if (text) {
        const t = document.createElement("div");
        t.className = "ov-marker-text";
        t.textContent = text;
        t.style.color = color;
        t.style.background = hexAlpha(color, 0.18);
        el.appendChild(t);
      }
    }
  }

  function renderLabel(rec) {
    const el = ensureDom(rec, "ov-label");
    if (!el) return;
    const p = rec.payload;
    const x = xOf(p.timestamp);
    const y = yOf(p.price);
    if (x == null || y == null) {
      hideEl(el);
      return;
    }
    el.style.display = "block";
    el.style.top = y + "px";
    el.textContent = p.text;
    el.style.color = "#e6eaf2";
    el.style.background = hexAlpha(p.style.color, p.background_opacity != null ? p.background_opacity : 0.7);
    el.style.fontSize = (p.text_size || 11) + "px";
    const align = p.alignment || "left";
    if (align === "center") {
      el.style.left = x + "px";
      el.style.transform = "translate(-50%, -50%)";
    } else if (align === "right") {
      el.style.left = x + "px";
      el.style.transform = "translate(-100%, -50%)";
    } else {
      el.style.left = x + "px";
      el.style.transform = "translate(6px, -50%)";
    }
  }

  var DEFAULT_POS_RR = 2.0;
  var DEFAULT_POS_STOP_PCT = 0.005;
  var DEFAULT_POS_NOTIONAL = 100.0;

  function posFinitePositive(n) {
    return typeof n === "number" && isFinite(n) && n > 0;
  }

  function normalizePositionPrices(side, entry, stop, target) {
    if (!posFinitePositive(entry)) return null;
    if (!posFinitePositive(stop) || !posFinitePositive(target)) return null;
    if (side === "long") {
      if (stop >= entry) stop = entry * (1 - DEFAULT_POS_STOP_PCT);
      if (target <= entry) {
        var riskL = entry - stop;
        target = entry + Math.max(riskL, entry * DEFAULT_POS_STOP_PCT) * DEFAULT_POS_RR;
      }
    } else {
      if (stop <= entry) stop = entry * (1 + DEFAULT_POS_STOP_PCT);
      if (target >= entry) {
        var riskS = stop - entry;
        target = entry - Math.max(riskS, entry * DEFAULT_POS_STOP_PCT) * DEFAULT_POS_RR;
      }
    }
    if (!posFinitePositive(stop) || !posFinitePositive(target)) return null;
    return { entry: entry, stop: stop, target: target };
  }

  function pricesFromTwoPoints(side, entry, other, rr, stopPct) {
    rr = rr != null ? rr : DEFAULT_POS_RR;
    stopPct = stopPct != null ? stopPct : DEFAULT_POS_STOP_PCT;
    if (!posFinitePositive(entry) || other == null || !isFinite(other)) return null;
    var stop;
    var target;
    if (Math.abs(other - entry) < 1e-12) {
      var risk = entry * stopPct;
      if (side === "long") {
        stop = entry - risk;
        target = entry + risk * rr;
      } else {
        stop = entry + risk;
        target = entry - risk * rr;
      }
      return normalizePositionPrices(side, entry, stop, target);
    }
    if (side === "long") {
      if (other > entry) {
        target = other;
        stop = entry - (target - entry) / rr;
      } else {
        stop = other;
        target = entry + (entry - stop) * rr;
      }
    } else if (other < entry) {
      target = other;
      stop = entry + (entry - target) / rr;
    } else {
      stop = other;
      target = entry - (stop - entry) * rr;
    }
    return normalizePositionPrices(side, entry, stop, target);
  }

  function computePositionStats(side, entry, stop, target, notional) {
    var norm = normalizePositionPrices(side, entry, stop, target);
    if (!norm) return null;
    entry = norm.entry;
    stop = norm.stop;
    target = norm.target;
    notional = posFinitePositive(notional) ? notional : DEFAULT_POS_NOTIONAL;
    var risk = side === "long" ? entry - stop : stop - entry;
    var reward = side === "long" ? target - entry : entry - target;
    var rr = Math.abs(risk) < 1e-12 ? null : reward / risk;
    var qty = Math.abs(entry) < 1e-12 ? null : notional / entry;
    var stopPct = Math.abs(entry) < 1e-12 ? null : (Math.abs(stop - entry) / entry) * 100;
    var targetPct = Math.abs(entry) < 1e-12 ? null : (Math.abs(target - entry) / entry) * 100;
    var profit = qty == null ? null : side === "long" ? qty * (target - entry) : qty * (entry - target);
    var loss = qty == null ? null : side === "long" ? qty * (entry - stop) : qty * (stop - entry);
    return {
      side: side,
      entry: entry,
      stop: stop,
      target: target,
      notional: notional,
      quantity: qty,
      risk: risk,
      reward: reward,
      riskReward: rr,
      stopPercent: stopPct,
      targetPercent: targetPct,
      stopChange: stop - entry,
      targetChange: target - entry,
      profitAtTarget: profit,
      lossAtStop: loss,
    };
  }

  function fmtSignedFixed(value, digits) {
    if (!isFinite(value)) return "—";
    if (Math.abs(value) < 1e-12) return (0).toFixed(digits);
    return (value > 0 ? "+" : "\u2212") + Math.abs(value).toFixed(digits);
  }

  function formatPositionLabels(stats, options) {
    options = options || {};
    if (!stats) return { entry: "", stop: "", target: "" };
    var tpPct = fmtSignedFixed(((stats.target - stats.entry) / stats.entry) * 100, 2) + "%";
    var slPct = fmtSignedFixed(((stats.stop - stats.entry) / stats.entry) * 100, 2) + "%";
    var rr = stats.riskReward == null ? "—" : stats.riskReward.toFixed(2);
    if (options.planOnly) {
      var status = options.statusLabel || "PLANNED SHORT / UNFILLED";
      return {
        target: "TP: " + fmt(stats.target) + " \u00b7 " + tpPct + " \u00b7 R:R " + rr,
        entry: status + " \u00b7 Entry: " + fmt(stats.entry) + " \u00b7 R:R " + rr,
        stop: "SL: " + fmt(stats.stop) + " \u00b7 " + slPct,
      };
    }
    var pnl = stats.profitAtTarget != null ? fmtSignedFixed(stats.profitAtTarget, 2) + " USDT" : "";
    var loss = stats.lossAtStop != null ? fmtSignedFixed(-stats.lossAtStop, 2) + " USDT" : "";
    var entryPrefix = options.statusLabel ? options.statusLabel + " \u00b7 " : "";
    if (options.realizedPnlUsdt != null && isFinite(Number(options.realizedPnlUsdt))) {
      entryPrefix +=
        "Netto " + fmtSignedFixed(Number(options.realizedPnlUsdt), 2) + " USDT \u00b7 ";
    }
    return {
      target: ["Ziel: " + fmt(stats.target), tpPct, pnl].filter(Boolean).join(" \u00b7 "),
      entry:
        entryPrefix +
        "Entry: " +
        fmt(stats.entry) +
        " \u00b7 Größe: " +
        fmt(stats.notional) +
        " USDT \u00b7 R:R " +
        rr,
      stop: ["Stop: " + fmt(stats.stop), slPct, loss].filter(Boolean).join(" \u00b7 "),
    };
  }

  function refreshPositionLabels(p) {
    var stats = computePositionStats(
      p.side,
      Number(p.entry_price),
      Number(p.stop_price),
      Number(p.target_price),
      Number(p.position_notional)
    );
    if (!stats) return;
    var meta = p.metadata || {};
    var planOnly = !!(meta.plan_only || meta.preview_only);
    var labels = formatPositionLabels(stats, {
      planOnly: planOnly,
      statusLabel: meta.status_label || null,
      realizedPnlUsdt: meta.realized_net_pnl_usdt,
    });
    p.entry_label = labels.entry;
    p.stop_label = labels.stop;
    p.target_label = labels.target;
  }

  function ensurePositionDom(rec) {
    var el = ensureDom(rec, "ov-position");
    if (!el) return null;
    if (!el.querySelector(".pos-profit")) {
      el.innerHTML =
        '<div class="pos-zone pos-profit"></div>' +
        '<div class="pos-zone pos-loss"></div>' +
        '<div class="pos-entry"></div>' +
        '<div class="pos-box pos-box-tp"></div>' +
        '<div class="pos-box pos-box-entry"></div>' +
        '<div class="pos-box pos-box-sl"></div>';
    }
    return el;
  }

  function renderPosition(rec) {
    var el = ensurePositionDom(rec);
    if (!el) return;
    var p = rec.payload;
    var x1 = xOf(p.start_timestamp);
    var x2 = xOf(p.end_timestamp);
    var yEntry = yOf(p.entry_price);
    var yStop = yOf(p.stop_price);
    var yTarget = yOf(p.target_price);
    if (x1 == null || x2 == null || yEntry == null || yStop == null || yTarget == null) {
      hideEl(el);
      return;
    }
    refreshPositionLabels(p);
    var left = Math.min(x1, x2);
    var width = Math.max(4, Math.abs(x2 - x1));
    var top = Math.min(yStop, yTarget, yEntry);
    var bot = Math.max(yStop, yTarget, yEntry);
    el.style.display = "block";
    el.style.left = left + "px";
    el.style.top = top + "px";
    el.style.width = width + "px";
    el.style.height = Math.max(4, bot - top) + "px";
    var profit = p.profit_color || COLORS.up;
    var loss = p.loss_color || COLORS.down;
    var fill = p.fill_opacity != null ? p.fill_opacity : 0.18;
    var yTpLocal = yTarget - top;
    var ySlLocal = yStop - top;
    var yEnLocal = yEntry - top;
    var profitEl = el.querySelector(".pos-profit");
    var lossEl = el.querySelector(".pos-loss");
    var entryEl = el.querySelector(".pos-entry");
    function placeZone(node, ya, yb, color) {
      var zt = Math.min(ya, yb);
      var zh = Math.max(2, Math.abs(yb - ya));
      node.style.left = "0";
      node.style.width = "100%";
      node.style.top = zt + "px";
      node.style.height = zh + "px";
      node.style.background = hexAlpha(color, fill);
      node.style.border = "1px solid " + hexAlpha(color, 0.55);
    }
    placeZone(profitEl, yEnLocal, yTpLocal, profit);
    placeZone(lossEl, yEnLocal, ySlLocal, loss);
    var lw = Math.max(1, (p.style && p.style.width) || 2);
    entryEl.style.left = "0";
    entryEl.style.width = "100%";
    entryEl.style.top = yEnLocal + "px";
    entryEl.style.height = lw + "px";
    entryEl.style.marginTop = -lw / 2 + "px";
    entryEl.style.background = (p.style && p.style.color) || COLORS.ema20;
    function placeBox(node, text, yLocal, color) {
      node.textContent = text || "";
      node.style.color = "#e6eaf2";
      node.style.background = hexAlpha(color, 0.88);
      node.style.border = "1px solid " + hexAlpha(color, 0.7);
      var bw = Math.min(width - 6, 220);
      node.style.maxWidth = Math.max(64, bw) + "px";
      var nx = 4;
      var ny = yLocal - 8;
      if (ny < 2) ny = yLocal + 4;
      if (ny + 16 > bot - top) ny = Math.max(2, yLocal - 18);
      node.style.left = nx + "px";
      node.style.top = ny + "px";
    }
    placeBox(el.querySelector(".pos-box-tp"), p.target_label, yTpLocal, profit);
    placeBox(el.querySelector(".pos-box-entry"), p.entry_label, yEnLocal, (p.style && p.style.color) || COLORS.ema20);
    placeBox(el.querySelector(".pos-box-sl"), p.stop_label, ySlLocal, loss);
  }

  function positionHandlePoints(p) {
    var x1 = xOf(p.start_timestamp);
    var x2 = xOf(p.end_timestamp);
    var yE = yOf(p.entry_price);
    var yT = yOf(p.target_price);
    var yS = yOf(p.stop_price);
    if (x1 == null || x2 == null || yE == null || yT == null || yS == null) return null;
    var left = Math.min(x1, x2);
    var right = Math.max(x1, x2);
    var midX = (left + right) / 2;
    return [
      { mode: "resize-left", x: left, y: yE },
      { mode: "resize-right", x: right, y: yE },
      { mode: "resize-entry", x: midX, y: yE },
      { mode: "resize-tp", x: midX, y: yT },
      { mode: "resize-sl", x: midX, y: yS },
    ];
  }

  function renderOneOverlay(rec) {
    if (!rec || !rec.payload || rec.payload.visible === false) {
      destroyOverlayVisual(rec);
      return;
    }
    const size = chartSize();
    if (size.w < 16 || size.h < 16 || !chart) {
      return;
    }
    const type = rec.payload.type;
    if (type === "line" && rec.payload.kind === "horizontal") {
      renderHorizontal(rec);
    } else if (type === "line" && rec.payload.kind === "vertical") {
      renderVertical(rec);
    } else if (type === "line" && rec.payload.kind === "arrow") {
      renderArrow(rec);
    } else if (type === "line" && rec.payload.kind === "segment") {
      renderSegment(rec);
    } else if (type === "zone") {
      renderZone(rec);
    } else if (type === "marker") {
      renderMarker(rec);
    } else if (type === "label") {
      renderLabel(rec);
    } else if (type === "position") {
      renderPosition(rec);
    }
    if (rec.el) {
      if (rec.payload.metadata && rec.payload.metadata.selected) {
        rec.el.classList.add("ov-selected");
        if (isEditableTrendSegment(rec.payload)) {
          rec.el.style.zIndex = "36";
        }
      } else {
        rec.el.classList.remove("ov-selected");
        if (rec.el.style.zIndex === "36") rec.el.style.zIndex = "";
      }
    }
    const selected = rec.payload.metadata && rec.payload.metadata.selected;
    const p = rec.payload;
    if (selected && (p.kind === "arrow" || isEditableUserSegment(p))) {
      const ax1 = xOf(p.start_timestamp);
      const ay1 = yOf(p.start_price);
      const ax2 = xOf(p.end_timestamp);
      const ay2 = yOf(p.end_price);
      if (ax1 != null && ay1 != null && ax2 != null && ay2 != null) {
        syncHandles(rec, [
          { x: ax1, y: ay1 },
          { x: ax2, y: ay2 },
        ]);
      } else {
        clearHandles(rec);
      }
    } else if (
      selected &&
      p.type === "line" &&
      p.kind === "horizontal" &&
      (isUserDrawing(p) ||
        hlmExitKind(p) === "long_tp" ||
        hlmExitKind(p) === "short_sl" ||
        hlmExitKind(p) === "short_tp" ||
        hlmExitKind(p) === "long_sl")
    ) {
      const py = yOf(p.price);
      const frac = (p.metadata && p.metadata.label_x_frac != null) ? Number(p.metadata.label_x_frac) : 0.5;
      const midX = Math.max(20, plotInteractionMaxX() * frac);
      if (py != null) syncHandles(rec, [{ x: midX, y: py }]);
      else clearHandles(rec);
    } else if (selected && p.type === "line" && p.kind === "vertical" && isUserDrawing(p)) {
      const px = xOf(p.timestamp);
      const midY = Math.max(20, plotBottomY() * 0.5);
      if (px != null) syncHandles(rec, [{ x: px, y: midY }]);
      else clearHandles(rec);
    } else if (selected && isEditableUserZone(p)) {
      const zx1 = xOf(p.start_timestamp);
      const zx2 = p.end_timestamp != null ? xOf(p.end_timestamp) : null;
      const zy1 = yOf(p.top_price);
      const zy2 = yOf(p.bottom_price);
      if (zx1 != null && zx2 != null && zy1 != null && zy2 != null) {
        const left = Math.min(zx1, zx2);
        const right = Math.max(zx1, zx2);
        const top = Math.min(zy1, zy2);
        const bot = Math.max(zy1, zy2);
        syncHandles(rec, [
          { x: left, y: top },
          { x: right, y: top },
          { x: left, y: bot },
          { x: right, y: bot },
        ]);
      } else clearHandles(rec);
    } else if (selected && p.type === "position") {
      const pts = positionHandlePoints(p);
      if (pts) {
        syncHandles(
          rec,
          pts.map(function (h) {
            return { x: h.x, y: h.y };
          })
        );
      } else {
        clearHandles(rec);
      }
    } else if (selected && p.shape === "ellipse") {
      const zx1 = xOf(p.start_timestamp);
      const zx2 = p.end_timestamp != null ? xOf(p.end_timestamp) : null;
      const zy1 = yOf(p.top_price);
      const zy2 = yOf(p.bottom_price);
      if (zx1 != null && zx2 != null && zy1 != null && zy2 != null) {
        const left = Math.min(zx1, zx2);
        const right = Math.max(zx1, zx2);
        const top = Math.min(zy1, zy2);
        const bot = Math.max(zy1, zy2);
        syncHandles(rec, [
          { x: left, y: top },
          { x: right, y: top },
          { x: left, y: bot },
          { x: right, y: bot },
        ]);
      } else {
        clearHandles(rec);
      }
    } else {
      clearHandles(rec);
    }
  }

  function vpWidthFrac() {
    if (vpSettings.width === "compact") return 0.18;
    if (vpSettings.width === "wide") return 0.32;
    return 0.25;
  }

  function vpRegion() {
    const size = chartSize();
    const right = plotRightX();
    const w = Math.max(48, Math.min(right * vpWidthFrac(), right * 0.4));
    return { x0: right - w, x1: right, w: w, h: size.h };
  }

  function setVolumeProfile(payload, settings) {
    vpPayload = payload || null;
    if (settings) {
      vpSettings = Object.assign({}, vpSettings, settings);
    }
    drawVolumeProfile();
    return true;
  }

  function clearVolumeProfile() {
    vpPayload = null;
    vpHoverIndex = -1;
    drawVolumeProfile();
    const tip = $("vp-tooltip");
    if (tip) {
      tip.hidden = true;
      tip.textContent = "";
    }
    const badge = $("vp-badge");
    if (badge) {
      badge.hidden = true;
      badge.textContent = "";
    }
    return true;
  }

  function obpWidthFrac() {
    if (obpSettings.width === "compact") return 0.14;
    if (obpSettings.width === "wide") return 0.26;
    return 0.2;
  }

  function obpRegion() {
    const size = chartSize();
    const right = plotRightX();
    const w = Math.max(40, Math.min(right * obpWidthFrac(), right * 0.35));
    // Sit just left of Volume Profile when both are on, else flush right.
    let x1 = right;
    if (vpSettings.enabled && vpPayload && vpPayload.bins && vpPayload.bins.length) {
      const vp = vpRegion();
      x1 = Math.max(w + 8, vp.x0 - 4);
    }
    return { x0: x1 - w, x1: x1, w: w, h: size.h };
  }

  function setOrderbookProfile(payload, settings) {
    obpPayload = payload || null;
    if (settings) {
      obpSettings = Object.assign({}, obpSettings, settings);
    }
    drawOrderbookProfile();
    return true;
  }

  function clearOrderbookProfile() {
    obpPayload = null;
    obpHoverIndex = -1;
    drawOrderbookProfile();
    const tip = $("obp-tooltip");
    if (tip) {
      tip.hidden = true;
      tip.textContent = "";
    }
    const badge = $("obp-badge");
    if (badge) {
      badge.hidden = true;
      badge.textContent = "";
    }
    return true;
  }

  function oblBarLength(notional, maxNotional, scale, panelWidth) {
    if (!(notional > 0) || !(maxNotional > 0) || !(panelWidth > 0)) return 0;
    const ratio = notional / maxNotional;
    let frac;
    const mode = String(scale || "sqrt").toLowerCase();
    if (mode === "linear") frac = ratio;
    else if (mode === "log") frac = Math.log1p(ratio * 9) / Math.log1p(9);
    else frac = Math.sqrt(ratio);
    if (!Number.isFinite(frac) || frac < 0) frac = 0;
    if (frac > 1) frac = 1;
    return frac * panelWidth * 0.95;
  }

  function oblAggregate(levels, bucketSize, side) {
    const sideL = String(side || "").toLowerCase();
    if (!(bucketSize > 0) || !Number.isFinite(bucketSize)) {
      return (levels || []).filter(function (l) { return l && l.side === sideL; }).map(function (l) {
        return Object.assign({}, l);
      });
    }
    const buckets = {};
    (levels || []).forEach(function (lvl) {
      if (!lvl || lvl.side !== sideL) return;
      const p = Number(lvl.price);
      const s = Number(lvl.size);
      if (!Number.isFinite(p) || !Number.isFinite(s) || s < 0) return;
      const idx = Math.floor(p / bucketSize + 1e-12);
      const low = idx * bucketSize;
      const high = low + bucketSize;
      if (!buckets[idx]) {
        buckets[idx] = {
          price: p,
          size: s,
          side: sideL,
          bucket_low: low,
          bucket_high: high,
          raw_level_count: 1,
          _notional: p * s,
        };
      } else {
        buckets[idx].size += s;
        buckets[idx].raw_level_count += 1;
        buckets[idx]._notional += p * s;
        buckets[idx].price = buckets[idx].size > 0 ? buckets[idx]._notional / buckets[idx].size : p;
      }
    });
    const out = Object.keys(buckets).map(function (k) {
      const b = buckets[k];
      delete b._notional;
      return b;
    });
    out.sort(function (a, b) {
      return sideL === "bid" ? b.price - a.price : a.price - b.price;
    });
    return out;
  }

  function oblAutoBucket(tick, low, high) {
    const t = tick > 0 && Number.isFinite(tick) ? tick : 1e-4;
    if (!(high > low) || !Number.isFinite(low) || !Number.isFinite(high)) return t * 10;
    const span = high - low;
    const raw = span / 80;
    const n = Math.max(1, Math.ceil(raw / t));
    return n * t;
  }

  function oblFilterVisible(levels, visLow, visHigh) {
    if (!(visHigh > visLow) || !Number.isFinite(visLow) || !Number.isFinite(visHigh)) {
      return { visible: levels.slice(), above: 0, below: 0 };
    }
    const visible = [];
    let above = 0;
    let below = 0;
    (levels || []).forEach(function (lvl) {
      const p = Number(lvl.price);
      if (!Number.isFinite(p)) return;
      if (p > visHigh) above += 1;
      else if (p < visLow) below += 1;
      else visible.push(lvl);
    });
    return { visible: visible, above: above, below: below };
  }

  function getChartLivePrice() {
    if (lastPayload && lastPayload.candles && lastPayload.candles.length) {
      const c = Number(lastPayload.candles[lastPayload.candles.length - 1].close);
      if (Number.isFinite(c)) return c;
    }
    return null;
  }

  function oblSyncTolerance(tick, bestBid, bestAsk, mid) {
    const t = tick > 0 && Number.isFinite(tick) ? tick : 0.1;
    let spread = 0;
    if (Number.isFinite(bestBid) && Number.isFinite(bestAsk) && bestAsk > bestBid) {
      spread = bestAsk - bestBid;
    }
    const midEps = mid > 0 && Number.isFinite(mid) ? mid * 1e-5 : 0;
    return Math.max(2 * t, 0.5 * spread, midEps);
  }

  function oblBookChartSyncStatus(chartPrice, bestBid, bestAsk, mid, tick, freshnessMs) {
    const bookMid = mid != null && Number.isFinite(mid)
      ? mid
      : (Number.isFinite(bestBid) && Number.isFinite(bestAsk) ? (bestBid + bestAsk) / 2 : null);
    const tol = oblSyncTolerance(tick, bestBid, bestAsk, bookMid);
    let delta = null;
    let deltaPct = null;
    if (chartPrice != null && bookMid != null && Number.isFinite(chartPrice) && Number.isFinite(bookMid)) {
      delta = chartPrice - bookMid;
      if (bookMid !== 0) deltaPct = (delta / bookMid) * 100;
    }
    let fresh = "unknown";
    if (freshnessMs == null || freshnessMs < 0) fresh = "unknown";
    else if (freshnessMs <= 15000) fresh = "fresh";
    else if (freshnessMs <= 180000) fresh = "delayed";
    else fresh = "stale";

    let state = "UNKNOWN";
    if (fresh === "stale") state = "STALE";
    else if (chartPrice == null || !Number.isFinite(chartPrice)) state = "UNKNOWN";
    else if (!Number.isFinite(bestBid) || !Number.isFinite(bestAsk)) state = "UNKNOWN";
    else if (chartPrice > bestAsk + tol) state = "DESYNC_UP";
    else if (chartPrice < bestBid - tol) state = "DESYNC_DOWN";
    else if (fresh === "delayed") state = "DELAYED";
    else if (fresh === "unknown") state = "UNKNOWN";
    else state = "SYNC";

    return {
      sync_state: state,
      chart_price: chartPrice,
      book_mid: bookMid,
      best_bid: bestBid,
      best_ask: bestAsk,
      tolerance: tol,
      delta: delta,
      delta_pct: deltaPct,
      freshness_ms: freshnessMs,
      misleading_as_live: state === "DESYNC_UP" || state === "DESYNC_DOWN" || state === "STALE",
    };
  }

  function oblAuditLevels(bids, asks) {
    const bidPrices = (bids || []).map(function (b) { return Number(b.price); }).filter(Number.isFinite);
    const askPrices = (asks || []).map(function (a) { return Number(a.price); }).filter(Number.isFinite);
    let sortedBids = true;
    for (let i = 0; i < bidPrices.length - 1; i++) {
      if (bidPrices[i] < bidPrices[i + 1]) { sortedBids = false; break; }
    }
    let sortedAsks = true;
    for (let i = 0; i < askPrices.length - 1; i++) {
      if (askPrices[i] > askPrices[i + 1]) { sortedAsks = false; break; }
    }
    const bestBid = bidPrices.length ? bidPrices[0] : null;
    const bestAsk = askPrices.length ? askPrices[0] : null;
    const mid = bestBid != null && bestAsk != null ? (bestBid + bestAsk) / 2 : null;
    const uncrossed = bestBid != null && bestAsk != null && bestBid < bestAsk
      && bidPrices.every(function (p) { return p <= bestBid + 1e-12; })
      && askPrices.every(function (p) { return p >= bestAsk - 1e-12; });
    return {
      ok: sortedBids && sortedAsks && uncrossed,
      sorted_bids: sortedBids,
      sorted_asks: sortedAsks,
      uncrossed: uncrossed,
      best_bid: bestBid,
      best_ask: bestAsk,
      mid: mid,
      bid_count: bidPrices.length,
      ask_count: askPrices.length,
      lowest_bid: bidPrices.length ? bidPrices[bidPrices.length - 1] : null,
      highest_ask: askPrices.length ? askPrices[askPrices.length - 1] : null,
    };
  }

  function applyObLevelsPanelLayout() {
    const panel = $("ob-levels-panel");
    const priceMain = $("price-main");
    if (!panel) return;
    const configured = !!(oblSettings && oblSettings.enabled);
    const enabled = configured && !oblCollapsed;
    panel.hidden = !enabled;

    const toggle = $("ob-levels-toggle");
    toggle.hidden = !configured;
    toggle.textContent = oblCollapsed ? "\u2039" : "\u203a";
    toggle.setAttribute("aria-expanded", String(enabled));
    const toggleLabel = oblCollapsed
      ? "Expand orderbook"
      : "Collapse orderbook";
    toggle.setAttribute("aria-label", toggleLabel);
    toggle.title = toggleLabel;
    const tileSplit = oblSettings && oblSettings.tileSplit != null ? Number(oblSettings.tileSplit) : null;
    if (enabled && tileSplit != null && Number.isFinite(tileSplit)) {
      const frac = Math.max(0.15, Math.min(0.45, tileSplit));
      const chartPct = (1 - frac) * 100;
      const obPct = frac * 100;
      if (priceMain) {
        priceMain.style.flex = "1 1 " + chartPct + "%";
        priceMain.style.maxWidth = chartPct + "%";
        priceMain.style.minWidth = "0";
      }
      panel.style.flex = "0 0 " + obPct + "%";
      panel.style.width = obPct + "%";
      panel.style.maxWidth = obPct + "%";
      panel.style.minWidth = "0";
    } else {
      if (priceMain) {
        priceMain.style.flex = "";
        priceMain.style.maxWidth = "";
        priceMain.style.minWidth = "";
      }
      const w = Math.max(100, Math.min(220, Number(oblSettings.width_px) || 140));
      panel.style.flexBasis = w + "px";
      panel.style.width = w + "px";
      panel.style.maxWidth = "";
      panel.style.minWidth = "";
    }
    // Chart ResizeObserver on #chart will fire after layout.
    if (typeof resize === "function") {
      try { resize(); } catch (e) {}
    }
  }

  function setOrderbookLevels(payload, settings) {
    if (settings) {
      oblSettings = Object.assign({}, oblSettings, settings);
    }
    oblPayload = payload || null;
    applyObLevelsPanelLayout();
    drawOrderbookLevels();
    return true;
  }

  function clearOrderbookLevels() {
    oblPayload = null;
    oblHitBars = [];
    oblHover = null;
    const tip = $("ob-levels-tooltip");
    if (tip) {
      tip.hidden = true;
      tip.textContent = "";
    }
    drawOrderbookLevels();
    return true;
  }

  function ensureObLevelsListeners() {
    if (oblListenersBound) return;
    const canvas = $("ob-levels-canvas");
    if (!canvas) return;
    oblListenersBound = true;
    canvas.addEventListener("mousemove", function (ev) {
      const rect = canvas.getBoundingClientRect();
      const y = ev.clientY - rect.top;
      let hit = null;
      for (let i = 0; i < oblHitBars.length; i++) {
        const b = oblHitBars[i];
        if (Math.abs(y - b.y) <= Math.max(3, b.h * 0.5 + 1)) {
          hit = b;
          break;
        }
      }
      oblHover = hit;
      const tip = $("ob-levels-tooltip");
      if (!tip) return;
      if (!hit) {
        tip.hidden = true;
        tip.textContent = "";
        return;
      }
      const mid = oblPayload && oblPayload.mid != null ? Number(oblPayload.mid) : null;
      const distBps = mid && mid > 0 ? ((hit.price - mid) / mid) * 10000 : null;
      let text =
        "Side " + String(hit.side).toUpperCase() +
        "\nPrice " + hit.price +
        "\nSize " + hit.size +
        "\nNotional " + hit.notional.toFixed(2) +
        (distBps != null && Number.isFinite(distBps) ? ("\nDist mid " + distBps.toFixed(2) + " bps") : "") +
        (oblPayload && oblPayload.timestamp_utc ? ("\nBook " + oblPayload.timestamp_utc) : "");
      if (hit.raw_level_count != null) {
        text +=
          "\nBucket " + hit.bucket_low + " – " + hit.bucket_high +
          "\nRaw levels " + hit.raw_level_count;
      }
      tip.textContent = text;
      tip.hidden = false;
      const tx = Math.min(rect.width - 8, Math.max(4, ev.clientX - rect.left + 10));
      const ty = Math.min(rect.height - 8, Math.max(4, y + 12));
      tip.style.left = tx + "px";
      tip.style.top = ty + "px";
    });
    canvas.addEventListener("mouseleave", function () {
      oblHover = null;
      const tip = $("ob-levels-tooltip");
      if (tip) {
        tip.hidden = true;
        tip.textContent = "";
      }
    });
    canvas.addEventListener("click", function (ev) {
      if (interactionMode !== "wall_xray") return;
      const rect = canvas.getBoundingClientRect();
      const y = ev.clientY - rect.top;
      let hit = null;
      for (let i = 0; i < oblHitBars.length; i++) {
        const b = oblHitBars[i];
        if (Math.abs(y - b.y) <= Math.max(3, b.h * 0.5 + 1)) {
          hit = b;
          break;
        }
      }
      if (!hit || hit.price == null) {
        if (typeof window.__mpOnWallXrayClick === "function") {
          window.__mpOnWallXrayClick({
            price: null,
            source: "full_ob",
            miss: true,
          });
        }
        return;
      }
      if (typeof window.__mpOnWallXrayClick === "function") {
        window.__mpOnWallXrayClick({
          price: Number(hit.price),
          side: hit.side,
          source: "full_ob",
        });
      }
    });
  }

  function drawOrderbookLevels() {
    ensureObLevelsListeners();
    const panel = $("ob-levels-panel");
    const canvas = $("ob-levels-canvas");
    const headerMeta = $("ob-levels-meta");
    const headerFresh = $("ob-levels-fresh");
    const headerTitle = $("ob-levels-title");
    if (!panel || !canvas) return;
    if (panel.hidden) {
      oblHitBars = [];
      return;
    }
    const chartEl = $("chart");
    // Prefer panel size — never lock canvas via style.height px (that froze the
    // first undersized layout and left empty space below the OB diagram).
    canvas.style.width = "100%";
    canvas.style.height = "100%";
    const panelRect = panel.getBoundingClientRect();
    const chartRect = chartEl ? chartEl.getBoundingClientRect() : null;
    const w = Math.max(1, Math.floor(panel.clientWidth || panelRect.width || 1));
    const h = Math.max(1, Math.floor(panel.clientHeight || panelRect.height || 1));
    const dpr = window.devicePixelRatio || 1;
    // Only reset backing store when size changes — assigning canvas.width clears
    // the bitmap and causes visible flicker on every forming/layout tick.
    if (w !== oblCanvasCssW || h !== oblCanvasCssH || dpr !== oblCanvasDpr) {
      canvas.width = Math.max(1, Math.floor(w * dpr));
      canvas.height = Math.max(1, Math.floor(h * dpr));
      oblCanvasCssW = w;
      oblCanvasCssH = h;
      oblCanvasDpr = dpr;
    }
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    // Canvas fills the full panel (header hidden). Chart and panel share height,
    // so priceToCoordinate maps 1:1 without a synthetic pixel offset.
    const headerOffsetPx = chartRect ? Math.round(panelRect.top - chartRect.top) : 0;
    const heightDeltaPx = chartRect ? Math.round(h - chartRect.height) : 0;

    if (!oblPayload || !candleSeries) {
      oblHitBars = [];
      panel.classList.remove("stale-book", "desync-book");
      return;
    }

    const depth = oblPayload.depth != null ? Number(oblPayload.depth) : 200;
    const depthLabel = depth === 0 ? "FULL" : (depth === 1000 ? "OB1000" : "OB200");
    const onDemandBook = depth === 0 || depth === 1000;
    if (headerTitle) headerTitle.textContent = depthLabel;

    const rawBids = (oblPayload.bids || []).slice();
    const rawAsks = (oblPayload.asks || []).slice();
    const audit = oblAuditLevels(rawBids, rawAsks);
    const bestBid = audit.best_bid != null ? audit.best_bid : (oblPayload.best_bid != null ? Number(oblPayload.best_bid) : null);
    const bestAsk = audit.best_ask != null ? audit.best_ask : (oblPayload.best_ask != null ? Number(oblPayload.best_ask) : null);
    const bookMid = audit.mid != null ? audit.mid : (oblPayload.mid != null ? Number(oblPayload.mid) : null);
    const tick = Number(oblPayload.tick_size) || 0.0001;
    const chartPrice = getChartLivePrice();
    const sync = oblBookChartSyncStatus(
      chartPrice,
      bestBid,
      bestAsk,
      bookMid,
      tick,
      oblPayload.freshness_ms != null ? Number(oblPayload.freshness_ms) : null
    );
    oblPayload._audit = audit;
    oblPayload._sync = sync;
    oblPayload._geometry = {
      canvas_css_h: h,
      canvas_css_w: w,
      canvas_pixel_h: canvas.height,
      canvas_pixel_w: canvas.width,
      dpr: dpr,
      header_offset_px: headerOffsetPx,
      height_delta_px: heightDeltaPx,
      chart_h: chartRect ? Math.round(chartRect.height) : null,
    };

    const desync = !!sync.misleading_as_live;
    const priceDesync = sync.sync_state === "DESYNC_UP" || sync.sync_state === "DESYNC_DOWN";
    const staleBook = sync.sync_state === "STALE";
    // On-demand live (OB1000 / FULL): candle close vs book top-of-book flickers across
    // the spread every forming tick. Keep painting bars on mild price-desync; only blank on STALE.
    const blankBars = staleBook || (desync && !onDemandBook);
    panel.classList.toggle("stale-book", staleBook);
    panel.classList.toggle("desync-book", priceDesync && !staleBook);

    let visLow = null;
    let visHigh = null;
    try {
      const visible = candleSeries.priceScale && candleSeries.priceScale().getVisibleRange
        ? candleSeries.priceScale().getVisibleRange()
        : (chart && chart.priceScale("right").getVisibleRange && chart.priceScale("right").getVisibleRange());
      if (visible && visible.from != null && visible.to != null) {
        visLow = Math.min(Number(visible.from), Number(visible.to));
        visHigh = Math.max(Number(visible.from), Number(visible.to));
      }
    } catch (e) {}

    // FULL responses are already the original 600-bar / ±50% aggregation.
    // Paint those bars as delivered. Client bucketing stays for OB1000/OB200.
    let bids = rawBids;
    let asks = rawAsks;
    let bucketSize = null;
    const serverFull = depth === 0 || String(oblPayload.book_mode || "") === "full" || oblPayload.aggregated === true;
    if (!serverFull && String(oblSettings.mode) === "aggregated") {
      bucketSize = oblAutoBucket(tick, visLow, visHigh);
      bids = oblAggregate(bids, bucketSize, "bid");
      asks = oblAggregate(asks, bucketSize, "ask");
    } else if (serverFull && oblPayload.bucket_size != null) {
      bucketSize = Number(oblPayload.bucket_size);
    }
    const bidVis = oblFilterVisible(bids, visLow, visHigh);
    const askVis = oblFilterVisible(asks, visLow, visHigh);
    bids = bidVis.visible;
    asks = askVis.visible;

    const ageSec = oblPayload.freshness_ms != null ? Math.round(Number(oblPayload.freshness_ms) / 1000) : null;
    const covLow = audit.lowest_bid;
    const covHigh = audit.highest_ask;
    let covBelowPct = null;
    let covAbovePct = null;
    if (bookMid && bookMid > 0 && covLow != null) covBelowPct = ((bookMid - covLow) / bookMid) * 100;
    if (bookMid && bookMid > 0 && covHigh != null) covAbovePct = ((covHigh - bookMid) / bookMid) * 100;

    if (headerMeta) {
      const mode = String(oblSettings.mode || "aggregated");
      const parts = [
        depthLabel,
        mode === "raw" ? "Raw" : "Agg",
        "B " + bidVis.visible.length + "/" + (bidVis.visible.length + bidVis.above + bidVis.below),
        "A " + askVis.visible.length + "/" + (askVis.visible.length + askVis.above + askVis.below),
      ];
      if (covLow != null && covHigh != null) {
        parts.push("cov " + covLow.toFixed(1) + "…" + covHigh.toFixed(1));
      }
      if (covBelowPct != null && covAbovePct != null) {
        parts.push((-covBelowPct).toFixed(2) + "% / +" + covAbovePct.toFixed(2) + "%");
      }
      if (oblPayload.raw_bid_count != null || oblPayload.raw_ask_count != null) {
        parts.push("raw " + String(oblPayload.raw_bid_count || 0) + "/" + String(oblPayload.raw_ask_count || 0));
      }
      if (bookMid != null) parts.push("mid " + bookMid.toFixed(2));
      if (sync.delta != null) parts.push("Δ " + (sync.delta >= 0 ? "+" : "") + sync.delta.toFixed(2));
      if (bucketSize != null) parts.push("Δpx " + bucketSize);
      headerMeta.textContent = parts.join(" · ");
      // Header is hidden; keep a compact title for hover / a11y.
      canvas.title = headerMeta.textContent;
    }
    if (headerFresh) {
      if (oblPayload.ui_state && onDemandBook && !staleBook) {
        const labels = {
          DISABLED: depthLabel + " DISABLED",
          STARTING: depthLabel + " STARTING",
          LIVE: depthLabel + " LIVE",
          DELAYED: depthLabel + " DELAYED",
          STALE: depthLabel + " STALE",
          CAPACITY: depthLabel + " CAPACITY",
          OFFLINE: depthLabel + " COLLECTOR OFFLINE",
          NO_DATA: depthLabel + " NO DATA",
          NOT_PILOT: depthLabel + " ungültiges Symbol",
        };
        headerFresh.className = "ob-levels-fresh " + String(oblPayload.ui_state).toLowerCase();
        if (priceDesync) {
          headerFresh.textContent = (labels[oblPayload.ui_state] || String(oblPayload.ui_state)) +
            (sync.sync_state === "DESYNC_UP" ? " · Δ↑" : " · Δ↓");
        } else {
          headerFresh.textContent = labels[oblPayload.ui_state] || String(oblPayload.ui_state);
        }
      } else {
        const st = sync.sync_state;
        headerFresh.className = "ob-levels-fresh " + String(st).toLowerCase();
        if (st === "DESYNC_UP") {
          headerFresh.textContent = "DESYNC ↑" + (ageSec != null ? (" " + ageSec + "s") : "");
        } else if (st === "DESYNC_DOWN") {
          headerFresh.textContent = "DESYNC ↓" + (ageSec != null ? (" " + ageSec + "s") : "");
        } else if (st === "STALE") {
          headerFresh.textContent = "STALE" + (ageSec != null ? (" " + ageSec + "s") : "");
        } else if (st === "DELAYED") {
          headerFresh.textContent = "delayed " + (ageSec != null ? ageSec + "s" : "");
        } else if (st === "SYNC") {
          headerFresh.textContent = ageSec != null ? (ageSec + "s") : "sync";
        } else {
          headerFresh.textContent = "no data";
        }
      }
    }

    // Stale (or OB200 hard-desync): coverage chevrons only — no live bars.
    if (blankBars) {
      oblHitBars = [];
      if (bidVis.above + askVis.above > 0) {
        ctx.fillStyle = "rgba(240, 97, 109, 0.55)";
        ctx.beginPath();
        ctx.moveTo(w * 0.5, 4);
        ctx.lineTo(w * 0.5 - 6, 14);
        ctx.lineTo(w * 0.5 + 6, 14);
        ctx.closePath();
        ctx.fill();
      }
      if (bidVis.below + askVis.below > 0) {
        ctx.fillStyle = "rgba(61, 204, 145, 0.55)";
        ctx.beginPath();
        ctx.moveTo(w * 0.5, h - 4);
        ctx.lineTo(w * 0.5 - 6, h - 14);
        ctx.lineTo(w * 0.5 + 6, h - 14);
        ctx.closePath();
        ctx.fill();
      }
      return;
    }

    const levels = bids.concat(asks);
    const notionals = [];
    levels.forEach(function (lvl) {
      const n = Number(lvl.price) * Number(lvl.size);
      if (Number.isFinite(n) && n > 0) notionals.push(n);
    });
    let maxN = 0;
    notionals.forEach(function (n) { if (n > maxN) maxN = n; });

    oblHitBars = [];
    const barH = Math.max(1.5, Math.min(4, h / 220));
    function paintSide(sideLevels, color, bestPrice) {
      sideLevels.forEach(function (lvl) {
        const y = yOf(lvl.price);
        if (y == null || !Number.isFinite(y) || y < 0 || y > h) return;
        const notional = Number(lvl.price) * Number(lvl.size);
        const len = oblBarLength(notional, maxN, oblSettings.scale, w);
        const isBest = bestPrice != null && Math.abs(Number(lvl.price) - Number(bestPrice)) < tick * 0.51;
        ctx.fillStyle = color;
        ctx.globalAlpha = isBest ? 0.95 : 0.55;
        ctx.fillRect(0, y - barH / 2, len, barH);
        if (isBest) {
          ctx.globalAlpha = 1;
          ctx.fillRect(0, y - 0.5, Math.max(len, 8), 1.5);
        }
        oblHitBars.push({
          y: y,
          h: barH,
          price: lvl.price,
          size: lvl.size,
          side: lvl.side,
          notional: notional,
          bucket_low: lvl.bucket_low,
          bucket_high: lvl.bucket_high,
          raw_level_count: lvl.raw_level_count,
        });
      });
      ctx.globalAlpha = 1;
    }

    // Ask = red/pink above mid; Bid = green/teal below mid. Never recolor by chart price.
    paintSide(asks, "rgba(240, 97, 109, 0.9)", bestAsk);
    paintSide(bids, "rgba(61, 204, 145, 0.9)", bestBid);

    if (bookMid != null) {
      const ym = yOf(bookMid);
      if (ym != null && ym >= 0 && ym <= h) {
        ctx.strokeStyle = "rgba(139, 147, 167, 0.55)";
        ctx.setLineDash([3, 3]);
        ctx.beginPath();
        ctx.moveTo(0, ym);
        ctx.lineTo(w, ym);
        ctx.stroke();
        ctx.setLineDash([]);
      }
    }

    paintObCrosshairCursor(ctx, w, h);

    // Outside-viewport coverage indicators (no bars on wrong prices).
    if (askVis.above + bidVis.above > 0) {
      ctx.fillStyle = "rgba(240, 97, 109, 0.7)";
      ctx.beginPath();
      ctx.moveTo(w - 10, 6);
      ctx.lineTo(w - 4, 14);
      ctx.lineTo(w - 16, 14);
      ctx.closePath();
      ctx.fill();
    }
    if (askVis.below + bidVis.below > 0) {
      ctx.fillStyle = "rgba(61, 204, 145, 0.7)";
      ctx.beginPath();
      ctx.moveTo(w - 10, h - 6);
      ctx.lineTo(w - 4, h - 14);
      ctx.lineTo(w - 16, h - 14);
      ctx.closePath();
      ctx.fill();
    }
  }

  function debugOrderbookLevels() {
    return {
      payload: oblPayload,
      settings: oblSettings,
      geometry: oblPayload && oblPayload._geometry,
      audit: oblPayload && oblPayload._audit,
      sync: oblPayload && oblPayload._sync,
      chart_price: getChartLivePrice(),
    };
  }

  function drawOrderbookProfile() {
    const canvas = $("obp-overlay");
    if (!canvas) return;
    const size = chartSize();
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.max(1, Math.floor(size.w * dpr));
    canvas.height = Math.max(1, Math.floor(size.h * dpr));
    canvas.style.width = size.w + "px";
    canvas.style.height = size.h + "px";
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, size.w, size.h);
    const badge = $("obp-badge");
    if (!obpSettings.enabled || !obpPayload || !obpPayload.bars || !obpPayload.bars.length) {
      if (badge) {
        const warn = obpPayload && obpPayload.warning;
        if (obpSettings.enabled && warn) {
          badge.hidden = false;
          badge.textContent = "OB Profile · " + warn;
        } else {
          badge.hidden = true;
          badge.textContent = "";
        }
      }
      return;
    }
    const bars = obpPayload.bars;
    const region = obpRegion();
    let maxVal = 0;
    for (let i = 0; i < bars.length; i++) {
      const v = Number(bars[i].value) || 0;
      if (v > maxVal) maxVal = v;
    }
    if (maxVal <= 0) maxVal = 1;
    const barH = 5;
    ctx.save();
    ctx.beginPath();
    ctx.rect(0, 0, region.x1, size.h);
    ctx.clip();
    for (let i = 0; i < bars.length; i++) {
      const b = bars[i];
      const y = yOf(b.price);
      if (y == null) continue;
      const w = Math.max(2, (Number(b.value) / maxVal) * region.w);
      const y0 = y - barH / 2;
      const isBid = String(b.side).toUpperCase() === "BID";
      const barId = b.id != null ? String(b.id) : null;
      const isCandidate = barId && wallTargetHighlightIds.has(barId);
      const isLocked = barId && wallTargetLockedId && barId === wallTargetLockedId;
      const alpha = i === obpHoverIndex || isLocked ? 0.95 : isCandidate ? 0.88 : (b.carried_forward ? 0.45 : 0.72);
      ctx.fillStyle = isBid
        ? "rgba(61, 204, 145, " + alpha + ")"
        : "rgba(240, 97, 109, " + alpha + ")";
      ctx.fillRect(region.x1 - w, y0, w, barH);
      if (i === obpHoverIndex || isCandidate || isLocked) {
        ctx.strokeStyle = isLocked
          ? "rgba(34, 211, 238, 0.95)"
          : isCandidate
            ? "rgba(250, 204, 21, 0.9)"
            : "rgba(255,255,255,0.65)";
        ctx.lineWidth = isLocked ? 2 : 1;
        ctx.strokeRect(region.x1 - w, y0, w, barH);
        ctx.lineWidth = 1;
      }
    }
    // Legend ticks near top of region
    ctx.fillStyle = "rgba(61, 204, 145, 0.9)";
    ctx.fillRect(region.x0 + 2, 6, 10, 4);
    ctx.fillStyle = "rgba(240, 97, 109, 0.9)";
    ctx.fillRect(region.x0 + 2, 14, 10, 4);
    ctx.fillStyle = COLORS.muted;
    ctx.font = "10px Inter, Segoe UI, sans-serif";
    ctx.fillText("Bid Wall", region.x0 + 16, 11);
    ctx.fillText("Ask Wall", region.x0 + 16, 19);
    ctx.restore();
    if (badge) {
      badge.hidden = false;
      const label = (obpPayload && obpPayload.label) || "Orderbook Walls";
      const n = bars.length;
      badge.textContent = label + " · " + n;
    }
  }

  function obpBarAt(x, y) {
    if (!obpSettings.enabled || !obpPayload || !obpPayload.bars) return -1;
    const region = obpRegion();
    if (x < region.x0 - 2 || x > region.x1 + 2) return -1;
    const bars = obpPayload.bars;
    let best = -1;
    let bestDist = 8;
    for (let i = 0; i < bars.length; i++) {
      const py = yOf(bars[i].price);
      if (py == null) continue;
      const d = Math.abs(py - y);
      if (d < bestDist) {
        bestDist = d;
        best = i;
      }
    }
    return best;
  }

  function updateOrderbookProfileHover(x, y) {
    const tip = $("obp-tooltip");
    const idx = obpBarAt(x, y);
    if (idx !== obpHoverIndex) {
      obpHoverIndex = idx;
      drawOrderbookProfile();
    }
    if (!tip) return;
    if (idx < 0 || !obpPayload || !obpPayload.bars[idx]) {
      tip.hidden = true;
      return;
    }
    const b = obpPayload.bars[idx];
    const fmtN = function (n, dig) {
      const v = Number(n);
      if (!Number.isFinite(v)) return "—";
      const d = dig != null ? dig : (Math.abs(v) >= 1000 ? 1 : 6);
      return v.toFixed(d);
    };
    const ts = b.timestamp != null ? new Date(Number(b.timestamp) * 1000).toISOString().replace(".000Z", "Z") : "—";
    tip.hidden = false;
    tip.style.left = Math.max(8, x - 190) + "px";
    tip.style.top = Math.max(8, y - 8) + "px";
    tip.innerHTML =
      "<div><strong>Current Orderbook Walls</strong></div>" +
      "<div>" + String(b.side || "") + " Wall (latest snapshot)</div>" +
      "<div>Price " + fmtN(b.price) + "</div>" +
      "<div>Notional " + fmtN(b.value, 2) + " (" + (b.value_type || "notional_quote") + ")</div>" +
      "<div>Qty " + fmtN(b.qty, 2) + " (" + (b.qty_unit || "base") + ")</div>" +
      "<div>Mid " + fmtN(b.reference_price) + "</div>" +
      "<div>Dist " + fmtN(b.distance_abs) + " · " + fmtN(b.distance_bps, 2) + " bps</div>" +
      "<div>UTC " + ts + "</div>" +
      "<div>carried_forward: " + (b.carried_forward ? "true" : "false") + "</div>" +
      "<div>quality: " + (b.quality_flags || "—") + "</div>";
  }

  function applyFocusedPriceRange(lo, hi) {
    if (!chart || !candleSeries) return false;
    const a = Number(lo);
    const b = Number(hi);
    if (!Number.isFinite(a) || !Number.isFinite(b) || b <= a) return false;
    try {
      return runProgrammaticNav(function () {
        followLive = false;
        viewManual = true;
        chart.applyOptions({
          rightPriceScale: {
            autoScale: false,
            scaleMargins: { top: 0.06, bottom: 0.06 },
          },
        });
        chart.priceScale("right").setVisibleRange({ from: a, to: b });
        return true;
      });
    } catch (err) {
      return false;
    }
  }

  let hlmExitScaleAutofitBusy = false;
  function ensureHlmExitPricesInView() {
    if (hlmExitScaleAutofitBusy || dragState) return false;
    let lo = Infinity;
    let hi = -Infinity;
    let n = 0;
    overlayRegistry.forEach(function (rec) {
      const p = rec && rec.payload;
      if (!p || !isHlmExitOverlay(p)) return;
      const pr = Number(p.price);
      if (!Number.isFinite(pr)) return;
      n += 1;
      lo = Math.min(lo, pr);
      hi = Math.max(hi, pr);
    });
    if (!n || !Number.isFinite(lo) || !Number.isFinite(hi)) return false;
    const mid = (lo + hi) / 2;
    const yMid = yOf(mid);
    const plotBottom = plotBottomY();
    if (yMid != null && yMid >= -2 && yMid <= plotBottom + 2) return false;
    const span = Math.max(hi - lo, mid * 0.02, 1e-10);
    const pad = span * 4;
    hlmExitScaleAutofitBusy = true;
    let ok = false;
    try {
      ok = applyFocusedPriceRange(mid - pad, mid + pad);
      if (ok) {
        overlayRegistry.forEach(function (rec) {
          if (rec && rec.payload && isHlmExitOverlay(rec.payload)) renderOneOverlay(rec);
        });
      }
    } finally {
      hlmExitScaleAutofitBusy = false;
    }
    return ok;
  }

  function getVisiblePriceRange() {
    if (!chart || !candleSeries) return null;
    try {
      const visible = chart.priceScale("right").getVisibleRange
        ? chart.priceScale("right").getVisibleRange()
        : (candleSeries.priceScale && candleSeries.priceScale().getVisibleRange
          ? candleSeries.priceScale().getVisibleRange()
          : null);
      if (!visible || visible.from == null || visible.to == null) return null;
      const lo = Math.min(Number(visible.from), Number(visible.to));
      const hi = Math.max(Number(visible.from), Number(visible.to));
      if (!Number.isFinite(lo) || !Number.isFinite(hi)) return null;
      return { from: lo, to: hi };
    } catch (e) {
      return null;
    }
  }

  function getVisibleTimeRange() {
    if (!chart) return null;
    try {
      const range = chart.timeScale().getVisibleRange();
      if (!range || range.from == null || range.to == null) return null;
      const candles = (lastPayload && lastPayload.candles) || [];
      let first = null;
      let last = null;
      const from = Number(range.from);
      const to = Number(range.to);
      for (let i = 0; i < candles.length; i++) {
        const t = Number(candles[i].time);
        if (t >= from && t <= to) {
          if (first == null) first = t;
          last = t;
        }
      }
      if (first == null && candles.length) {
        first = Number(candles[0].time);
        last = Number(candles[candles.length - 1].time);
      }
      return {
        from: from,
        to: to,
        firstCandle: first,
        lastCandle: last,
      };
    } catch (e) {
      return null;
    }
  }

  function applyVisibleTimeRange(fromUnix, toUnix) {
    if (!chart) return false;
    const from = Number(fromUnix);
    const to = Number(toUnix);
    if (!(to > from)) return false;
    try {
      followLive = false;
      chart.timeScale().setVisibleRange({ from: from, to: to });
      syncOscLogicalFromMain(chart.timeScale().getVisibleLogicalRange());
      syncOpiFromMain(true);
      layoutOverlays();
      updateSelectedLine();
      scheduleResearchMarkersPaint(true);
      scheduleFitPriceScaleToCandles(true);
      return true;
    } catch (e) {
      return false;
    }
  }

  function setFollowLive(on) {
    followLive = !!on;
    return followLive;
  }

  function setVisibleTimeRange(fromUnix, toUnix) {
    if (programmaticNavDepth > 0) return applyVisibleTimeRange(fromUnix, toUnix);
    return runProgrammaticNav(function () {
      return applyVisibleTimeRange(fromUnix, toUnix);
    });
  }

  function estimateBarSec(candles) {
    const rows = candles || (lastPayload && lastPayload.candles) || [];
    if (rows.length < 2) return 60;
    const d = Number(rows[rows.length - 1].time) - Number(rows[rows.length - 2].time);
    return Number.isFinite(d) && d > 0 ? d : 60;
  }

  function timeframeBarSecFallback() {
    const tf = String((lastPayload && lastPayload.timeframe) || "").toLowerCase();
    const map = { "1m": 60, "3m": 180, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400, "1d": 86400 };
    return map[tf] || 300;
  }

  function seriesBarSec(candles) {
    const sec = estimateBarSec(candles);
    return sec > 0 ? sec : timeframeBarSecFallback();
  }

  /** Map UTC to continuous bar index (fractional); extends past last / before first candle. */
  function logicalFromUnix(unix) {
    const candles = (lastPayload && lastPayload.candles) || [];
    if (!candles.length || unix == null) return null;
    const t = Number(unix);
    if (!Number.isFinite(t)) return null;
    const lastIdx = candles.length - 1;
    const barSec = seriesBarSec(candles);
    const firstT = Number(candles[0].time);
    const lastT = Number(candles[lastIdx].time);
    if (t >= lastT) return lastIdx + (t - lastT) / barSec;
    if (t <= firstT) return (t - firstT) / barSec;
    const idx = candleIndexForTime(t, candles);
    if (idx == null) return null;
    const t0 = Number(candles[idx].time);
    const t1 =
      idx + 1 <= lastIdx ? Number(candles[idx + 1].time) : t0 + barSec;
    const span = t1 - t0;
    const frac = span > 0 ? (t - t0) / span : 0;
    return idx + Math.max(0, Math.min(1, frac));
  }

  /** Inverse of logicalFromUnix — future bars use uniform barSec (no fake candles). */
  function unixFromLogical(logical) {
    const candles = (lastPayload && lastPayload.candles) || [];
    if (!candles.length || logical == null) return null;
    const L = Number(logical);
    if (!Number.isFinite(L)) return null;
    const lastIdx = candles.length - 1;
    const barSec = seriesBarSec(candles);
    const firstT = Number(candles[0].time);
    const lastT = Number(candles[lastIdx].time);
    if (L >= lastIdx) return lastT + (L - lastIdx) * barSec;
    if (L <= 0) return firstT + L * barSec;
    const idx = Math.floor(L);
    const frac = L - idx;
    const i = Math.max(0, Math.min(lastIdx, idx));
    const t0 = Number(candles[i].time);
    const t1 = i + 1 <= lastIdx ? Number(candles[i + 1].time) : t0 + barSec;
    return t0 + frac * (t1 - t0);
  }

  /** Plot X → UTC; coordinateToTime is null in kerzenfreiem rightOffset — use logical extrapolation. */
  function unixFromPlotX(x) {
    if (!chart || x == null || !Number.isFinite(Number(x))) return null;
    let t = null;
    try {
      t = chart.timeScale().coordinateToTime(x);
    } catch (err) {
      t = null;
    }
    if (t != null && Number.isFinite(Number(t))) return Number(t);
    let logical = null;
    try {
      if (chart.timeScale().coordinateToLogical) {
        logical = chart.timeScale().coordinateToLogical(x);
      }
    } catch (err2) {
      logical = null;
    }
    if (logical != null && Number.isFinite(Number(logical))) {
      return unixFromLogical(logical);
    }
    return null;
  }

  function focusOnTime(centerUnix, padSec) {
    if (!chart) return false;
    const candles = (lastPayload && lastPayload.candles) || [];
    if (!candles.length) return false;
    return runProgrammaticNav(function () {
      const target = Math.floor(Number(centerUnix));
      const firstT = Number(candles[0].time);
      const lastT = Number(candles[candles.length - 1].time);
      const barSec = estimateBarSec(candles);
      const lastExclusive = lastT + barSec;
      if (!Number.isFinite(target) || target < firstT || target >= lastExclusive) return false;
      const center = snapUnixToBar(target);
      if (center < firstT || center > lastT) return false;
      const pad = Math.max(Number(padSec) || 3600, barSec * 10);
      // Logical range first — time-based setVisibleRange often no-ops / fits-all
      // when the series just grew from a short live window to multi-day history.
      let idx = 0;
      for (let i = 0; i < candles.length; i++) {
        if (Number(candles[i].time) <= center) idx = i;
        else break;
      }
      const padBars = Math.max(30, Math.ceil(pad / barSec));
      const fromIdx = Math.max(0, idx - padBars);
      const toIdx = Math.min(candles.length - 1, idx + padBars);
      try {
        followLive = false;
        viewManual = true;
        chart.timeScale().setVisibleLogicalRange({
          from: fromIdx,
          to: toIdx + DEFAULT_RIGHT_OFFSET,
        });
        syncOscLogicalFromMain(chart.timeScale().getVisibleLogicalRange());
        syncOpiFromMain(true);
        layoutOverlays();
        updateSelectedLine();
        scheduleFitPriceScaleToCandles(true);
        return true;
      } catch (e) {
        const wantFrom = Math.max(firstT, center - pad);
        const wantTo = Math.min(lastT, center + pad);
        if (wantTo <= wantFrom) return false;
        return applyVisibleTimeRange(wantFrom, wantTo);
      }
    });
  }

  function eodDensityCanvas() {
    return $("eod-density-overlay");
  }

  function clipEodDensityOverlayToPlot() {
    const canvas = eodDensityCanvas();
    if (!canvas) return;
    const size = chartSize();
    const dpr = window.devicePixelRatio || 1;
    const w = Math.max(1, size.w || 0);
    const h = Math.max(1, size.h || 0);
    canvas.style.position = "absolute";
    canvas.style.left = "0";
    canvas.style.top = "0";
    canvas.style.right = "auto";
    canvas.style.bottom = "auto";
    canvas.style.width = w + "px";
    canvas.style.height = h + "px";
    canvas.style.pointerEvents = "none";
    canvas.style.zIndex = "2";
    const wantW = Math.max(1, Math.floor(w * dpr));
    const wantH = Math.max(1, Math.floor(h * dpr));
    if (canvas.width !== wantW || canvas.height !== wantH) {
      canvas.width = wantW;
      canvas.height = wantH;
    }
  }

  function eodSegmentHitsViewport(seg, tLo, tHi, pLo, pHi) {
    if (!seg) return false;
    const zs = Number(seg.start_timestamp);
    const ze = Number(seg.end_timestamp != null ? seg.end_timestamp : zs);
    const zb = Number(seg.bottom_price);
    const zt = Number(seg.top_price);
    if (![zs, ze, zb, zt].every(Number.isFinite)) return false;
    const t0 = Math.min(zs, ze);
    const t1 = Math.max(zs, ze);
    const p0 = Math.min(zb, zt);
    const p1 = Math.max(zb, zt);
    return t1 >= tLo && t0 <= tHi && p1 >= pLo && p0 <= pHi;
  }

  function densityDrawUsesStrictViewportCull() {
    if (shiftMeasure) return false;
    if (interactionMode && interactionMode !== "select") return false;
    if (overlayRegistry.has("__preview__")) return false;
    if (dragState) return false;
    return true;
  }

  function drawEodDensity() {
    const canvas = eodDensityCanvas();
    if (!canvas) return;
    clipEodDensityOverlayToPlot();
    const size = chartSize();
    const dpr = window.devicePixelRatio || 1;
    const boxW = Math.max(1, size.w);
    const boxH = Math.max(1, size.h);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, boxW, boxH);
    eodDensityLastDraw = {
      ms: 0,
      segmentsDrawn: 0,
      segmentsTotal: 0,
      skipStrictCull: 0,
      skipCoordNull: 0,
      skipOffPlot: 0,
      skipCanvasNotReady: 0,
      skipNoPayload: 0,
    };
    if (!eodDensityPayload || !eodDensityPayload.segments || !eodDensityPayload.segments.length) {
      eodDensityLastDraw.skipNoPayload = 1;
      canvas.style.display = "none";
      return;
    }
    if (!chart || boxW < 16 || boxH < 16) {
      eodDensityLastDraw.skipCanvasNotReady = 1;
      canvas.style.display = "none";
      return;
    }
    canvas.style.display = "block";
    const plotW = plotRightX();
    const plotH = plotBottomY();
    let visFrom = null;
    let visTo = null;
    try {
      const vr = chart.timeScale().getVisibleRange();
      if (vr && vr.from != null && vr.to != null) {
        visFrom = Number(vr.from);
        visTo = Number(vr.to);
      }
    } catch (e) { /* ignore */ }
    const priceVis = getVisiblePriceRange();
    let tLo = visFrom;
    let tHi = visTo;
    let pLo = priceVis ? priceVis.from : null;
    let pHi = priceVis ? priceVis.to : null;
    if (tLo != null && tHi != null) {
      const tPad = Math.max(3600, (tHi - tLo) * 0.08);
      tLo -= tPad;
      tHi += tPad;
    }
    if (pLo != null && pHi != null) {
      const pPad = Math.max((pHi - pLo) * 0.12, Math.abs(pHi + pLo) * 0.0005);
      pLo -= pPad;
      pHi += pPad;
    }
    const strictCull = densityDrawUsesStrictViewportCull();
    const tDraw0 = typeof performance !== "undefined" ? performance.now() : 0;
    const segments = eodDensityPayload.segments;
    eodDensityLastDraw.segmentsTotal = segments.length;
    ctx.save();
    ctx.beginPath();
    ctx.rect(0, 0, plotW, plotH);
    ctx.clip();
    for (let i = 0; i < segments.length; i++) {
      const seg = segments[i];
      if (strictCull && tLo != null && tHi != null && pLo != null && pHi != null) {
        if (!eodSegmentHitsViewport(seg, tLo, tHi, pLo, pHi)) {
          eodDensityLastDraw.skipStrictCull += 1;
          continue;
        }
      }
      const x1 = xOf(seg.start_timestamp);
      const x2 = xOf(seg.end_timestamp != null ? seg.end_timestamp : seg.start_timestamp);
      const yTop = yOf(seg.top_price);
      const yBot = yOf(seg.bottom_price);
      if (x1 == null || x2 == null || yTop == null || yBot == null) {
        eodDensityLastDraw.skipCoordNull += 1;
        continue;
      }
      const left = Math.min(x1, x2);
      const right = Math.max(x1, x2);
      const top = Math.min(yTop, yBot);
      const bot = Math.max(yTop, yBot);
      if (right < -8 || left > plotW + 8 || bot < -8 || top > plotH + 8) {
        eodDensityLastDraw.skipOffPlot += 1;
        continue;
      }
      const w = Math.max(1, right - left);
      const h = Math.max(1, bot - top);
      const color = (seg.style && seg.style.color) || seg.color || "#7986cb";
      const alpha = seg.opacity != null ? Number(seg.opacity) : 0.55;
      ctx.fillStyle = hexAlpha(color, alpha);
      ctx.fillRect(left, top, w, h);
      eodDensityLastDraw.segmentsDrawn += 1;
    }
    ctx.restore();
    const tDraw1 = typeof performance !== "undefined" ? performance.now() : 0;
    eodDensityLastDraw.ms = Math.round(tDraw1 - tDraw0);
  }

  function setExactOriginDensity(payload) {
    if (!payload || !payload.segments || !payload.segments.length) {
      eodDensityPayload = null;
      drawEodDensity();
      return false;
    }
    eodDensityPayload = {
      segments: payload.segments,
      warning: payload.warning || null,
      metrics: payload.metrics || null,
    };
    drawEodDensity();
    return true;
  }

  function clearExactOriginDensity() {
    eodDensityPayload = null;
    drawEodDensity();
    return true;
  }

  function getExactOriginDensityDrawStats() {
    return {
      ms: eodDensityLastDraw.ms,
      segmentsDrawn: eodDensityLastDraw.segmentsDrawn,
      segmentsTotal: eodDensityLastDraw.segmentsTotal,
      skipStrictCull: eodDensityLastDraw.skipStrictCull,
      skipCoordNull: eodDensityLastDraw.skipCoordNull,
      skipOffPlot: eodDensityLastDraw.skipOffPlot,
      skipCanvasNotReady: eodDensityLastDraw.skipCanvasNotReady,
      skipNoPayload: eodDensityLastDraw.skipNoPayload,
    };
  }

  function drawVolumeProfile() {
    const canvas = $("vp-overlay");
    if (!canvas) return;
    const size = chartSize();
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.max(1, Math.floor(size.w * dpr));
    canvas.height = Math.max(1, Math.floor(size.h * dpr));
    canvas.style.width = size.w + "px";
    canvas.style.height = size.h + "px";
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, size.w, size.h);
    const badge = $("vp-badge");
    if (!vpSettings.enabled || !vpPayload || !vpPayload.bins || !vpPayload.bins.length) {
      if (badge) {
        const warn = vpPayload && vpPayload.warning;
        if (vpSettings.enabled && warn) {
          badge.hidden = false;
          badge.textContent = warn;
        } else {
          badge.hidden = true;
          badge.textContent = "";
        }
      }
      return;
    }
    const bins = vpPayload.bins;
    const region = vpRegion();
    const display = vpSettings.display || "buy_sell";
    let maxLen = 0;
    for (let i = 0; i < bins.length; i++) {
      const b = bins[i];
      let len = Number(b.total_volume) || 0;
      if (display === "delta") len = Math.abs(Number(b.delta) || 0);
      if (len > maxLen) maxLen = len;
    }
    if (maxLen <= 0) maxLen = 1;
    ctx.save();
    ctx.beginPath();
    ctx.rect(0, 0, region.x1, size.h);
    ctx.clip();
    for (let i = 0; i < bins.length; i++) {
      const b = bins[i];
      const yTop = yOf(b.price_high);
      const yBot = yOf(b.price_low);
      if (yTop == null || yBot == null) continue;
      const y0 = Math.min(yTop, yBot);
      const y1 = Math.max(yTop, yBot);
      const h = Math.max(1, y1 - y0);
      const va = !!b.in_value_area;
      const alpha = va ? 0.82 : 0.45;
      if (display === "delta") {
        const d = Number(b.delta) || 0;
        const w = (Math.abs(d) / maxLen) * region.w;
        ctx.fillStyle = d >= 0 ? "rgba(56, 189, 248, " + alpha + ")" : "rgba(245, 158, 11, " + alpha + ")";
        ctx.fillRect(region.x1 - w, y0, w, h);
      } else if (display === "total") {
        const w = (Number(b.total_volume) / maxLen) * region.w;
        ctx.fillStyle = va ? "rgba(148, 163, 184, " + alpha + ")" : "rgba(100, 116, 139, " + (alpha * 0.7) + ")";
        ctx.fillRect(region.x1 - w, y0, w, h);
      } else {
        const buy = Number(b.buy_volume) || 0;
        const sell = Number(b.sell_volume) || 0;
        const tot = buy + sell;
        const w = (tot / maxLen) * region.w;
        const sellW = tot > 0 ? (sell / tot) * w : 0;
        const buyW = tot > 0 ? (buy / tot) * w : 0;
        ctx.fillStyle = "rgba(245, 158, 11, " + alpha + ")";
        ctx.fillRect(region.x1 - sellW, y0, sellW, h);
        ctx.fillStyle = "rgba(34, 211, 238, " + alpha + ")";
        ctx.fillRect(region.x1 - sellW - buyW, y0, buyW, h);
      }
      if (i === vpHoverIndex) {
        ctx.strokeStyle = "rgba(255,255,255,0.55)";
        ctx.strokeRect(region.x0, y0, region.w, h);
      }
    }
    if (vpSettings.poc && vpPayload.poc && vpPayload.poc.price_mid != null) {
      const y = yOf(vpPayload.poc.price_mid);
      if (y != null) {
        ctx.strokeStyle = "#ef4444";
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(region.x1, y);
        ctx.stroke();
      }
    }
    if (vpSettings.value_area) {
      ctx.setLineDash([4, 3]);
      ctx.lineWidth = 1;
      if (vpPayload.vah != null) {
        const y = yOf(vpPayload.vah);
        if (y != null) {
          ctx.strokeStyle = "rgba(226, 232, 240, 0.7)";
          ctx.beginPath();
          ctx.moveTo(0, y);
          ctx.lineTo(region.x1, y);
          ctx.stroke();
        }
      }
      if (vpPayload.val != null) {
        const y = yOf(vpPayload.val);
        if (y != null) {
          ctx.strokeStyle = "rgba(148, 163, 184, 0.7)";
          ctx.beginPath();
          ctx.moveTo(0, y);
          ctx.lineTo(region.x1, y);
          ctx.stroke();
        }
      }
      ctx.setLineDash([]);
    }
    ctx.restore();
    if (badge) {
      const warn = vpPayload.warning || (vpPayload.coverage_complete ? "" : vpPayload.coverage_label);
      if (warn) {
        badge.hidden = false;
        badge.textContent = warn;
      } else {
        badge.hidden = true;
        badge.textContent = "";
      }
    }
    drawOrderbookProfile();
  }

  function vpBinAt(x, y) {
    if (!vpSettings.enabled || !vpPayload || !vpPayload.bins) return -1;
    const region = vpRegion();
    if (x < region.x0 || x > region.x1) return -1;
    const bins = vpPayload.bins;
    for (let i = 0; i < bins.length; i++) {
      const yTop = yOf(bins[i].price_high);
      const yBot = yOf(bins[i].price_low);
      if (yTop == null || yBot == null) continue;
      const y0 = Math.min(yTop, yBot);
      const y1 = Math.max(yTop, yBot);
      if (y >= y0 && y <= y1) return i;
    }
    return -1;
  }

  function updateVolumeProfileHover(x, y) {
    const tip = $("vp-tooltip");
    const idx = vpBinAt(x, y);
    if (idx !== vpHoverIndex) {
      vpHoverIndex = idx;
      drawVolumeProfile();
    }
    if (!tip) return;
    if (idx < 0 || !vpPayload || !vpPayload.bins[idx]) {
      tip.hidden = true;
      // Fall through to OBP tooltip when not on a VP bin.
      updateOrderbookProfileHover(x, y);
      return;
    }
    // Prefer VP tooltip when hovering VP region; hide OBP tip.
    const obpTip = $("obp-tooltip");
    if (obpTip) obpTip.hidden = true;
    const b = vpPayload.bins[idx];
    const fmtN = function (n) {
      const v = Number(n);
      if (!Number.isFinite(v)) return "—";
      const abs = Math.abs(v);
      if (abs >= 1000) return v.toFixed(1);
      if (abs >= 1) return v.toFixed(4);
      return v.toFixed(6);
    };
    tip.hidden = false;
    tip.style.left = Math.max(8, x - 170) + "px";
    tip.style.top = Math.max(8, y - 8) + "px";
    tip.innerHTML =
      "<div>" + fmtN(b.price_low) + " – " + fmtN(b.price_high) + "</div>" +
      "<div>Buy " + fmtN(b.buy_volume) + "</div>" +
      "<div>Sell " + fmtN(b.sell_volume) + "</div>" +
      "<div>Total " + fmtN(b.total_volume) + "</div>" +
      "<div>Delta " + fmtN(b.delta) + "</div>" +
      "<div>Trades " + (b.total_count || 0) + "</div>" +
      "<div>" + (b.is_poc ? "POC · " : "") + (b.in_value_area ? "Value Area" : "Outside VA") + "</div>";
  }

  function scheduleDrawOrderbookLevels() {
    oblLayoutDrawPending = true;
    if (oblLayoutDrawTimer != null) return;
    oblLayoutDrawTimer = setTimeout(function () {
      oblLayoutDrawTimer = null;
      if (!oblLayoutDrawPending) return;
      oblLayoutDrawPending = false;
      drawOrderbookLevels();
    }, 120);
  }

  /** Repaint OB panel cursor line in sync with LWC horz crosshair (no layout throttle). */
  function scheduleObCrosshairRedraw() {
    if (!oblSettings.enabled) return;
    if (oblCrosshairRaf) return;
    oblCrosshairRaf = requestAnimationFrame(function () {
      oblCrosshairRaf = 0;
      drawOrderbookLevels();
    });
  }

  function paintObCrosshairCursor(ctx, w, h) {
    if (lastCursorPrice == null) return;
    const y = yOf(lastCursorPrice);
    if (y == null || !Number.isFinite(y) || y < 0 || y > h) return;
    ctx.save();
    ctx.strokeStyle = "#5b6478";
    ctx.lineWidth = 1;
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(w, y);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.restore();
  }

  function overlayTimeBounds(p) {
    if (!p) return null;
    const start = p.start_timestamp != null ? Number(p.start_timestamp)
      : (p.timestamp != null ? Number(p.timestamp) : null);
    let end = p.end_timestamp != null ? Number(p.end_timestamp) : null;
    if (p.extend_right) end = null; // open-ended to the right
    if (start == null && end == null && p.timestamp != null) {
      return { start: Number(p.timestamp), end: Number(p.timestamp) };
    }
    if (start == null && end == null) return null;
    return { start: start, end: end };
  }

  function overlayOutsideVisibleRange(p, visFrom, visTo) {
    if (visFrom == null || visTo == null || !Number.isFinite(visFrom) || !Number.isFinite(visTo)) {
      return false;
    }
    const b = overlayTimeBounds(p);
    if (!b) return false;
    const pad = Math.max(3600, (visTo - visFrom) * 0.05);
    const lo = visFrom - pad;
    const hi = visTo + pad;
    const a = b.start != null ? b.start : b.end;
    const c = b.end != null ? b.end : b.start;
    if (a == null || c == null) return false;
    // extend_right: visible if start <= hi
    if (p && p.extend_right) return Number(a) > hi;
    return Number(c) < lo || Number(a) > hi;
  }

  function layoutOverlaysNow() {
    overlayLayoutCount += 1;
    clipOverlayLayerToPlot();
    clipResearchMarkersToPlot();
    let visFrom = null;
    let visTo = null;
    try {
      const vr = chart && chart.timeScale ? chart.timeScale().getVisibleRange() : null;
      if (vr && vr.from != null && vr.to != null) {
        visFrom = Number(vr.from);
        visTo = Number(vr.to);
      }
    } catch (e) { /* ignore */ }
    overlayRegistry.forEach(function (rec) {
      if (!rec || !rec.payload) return;
      // Cull off-screen LLD/DOM overlays — full style pass on 2k+ nodes lags pans.
      if (overlayOutsideVisibleRange(rec.payload, visFrom, visTo)) {
        if (rec.el) hideEl(rec.el);
        if (
          rec.payload.type === "line" &&
          rec.payload.kind === "vertical" &&
          isUserDrawing(rec.payload)
        ) {
          syncVlineAxisTimestampLabel(rec, null, "");
        }
        else if (rec.payload.type === "zone" || rec.payload.type === "label" || rec.payload.type === "marker") {
          // Avoid creating DOM for off-screen items until they enter the view.
          return;
        }
        return;
      }
      renderOneOverlay(rec);
    });
    scheduleResearchMarkersPaint();
    layoutShiftMeasure();
    drawEodDensity();
    drawVolumeProfile();
    drawOrderbookProfile();
    // Throttle OB level canvas wipe; coalesced layout already limits calls per frame.
    scheduleDrawOrderbookLevels();
  }

  function layoutOverlays() {
    if (_overlayLayoutCoalesce) {
      _overlayLayoutCoalesce.schedule(layoutOverlaysNow);
      return;
    }
    layoutOverlaysNow();
  }

  function overlayDebugSamples() {
    const samples = [];
    overlayRegistry.forEach(function (rec) {
      if (samples.length >= 12) return;
      const p = rec.payload;
      if (!p) return;
      const item = {
        id: p.id,
        type: p.type,
        kind: p.kind || null,
        start_timestamp: p.start_timestamp != null ? p.start_timestamp : null,
        end_timestamp: p.end_timestamp != null ? p.end_timestamp : null,
        top_price: p.top_price != null ? p.top_price : null,
        bottom_price: p.bottom_price != null ? p.bottom_price : null,
        price: p.price != null ? p.price : null,
        start_price: p.start_price != null ? p.start_price : null,
        end_price: p.end_price != null ? p.end_price : null,
        entry_price: p.entry_price != null ? p.entry_price : null,
        stop_price: p.stop_price != null ? p.stop_price : null,
        target_price: p.target_price != null ? p.target_price : null,
        side: p.side || null,
      };
      if (item.top_price != null) item.yTop = yOf(item.top_price);
      if (item.bottom_price != null) item.yBot = yOf(item.bottom_price);
      if (item.price != null) item.yPrice = yOf(item.price);
      if (item.start_price != null) item.yStart = yOf(item.start_price);
      if (item.end_price != null) item.yEnd = yOf(item.end_price);
      if (rec.el) {
        item.domTop = rec.el.style.top || "";
        item.domHeight = rec.el.style.height || "";
        item.domLeft = rec.el.style.left || "";
      }
      samples.push(item);
    });
    return samples;
  }

  function recreateNativeOverlays() {
    overlayRegistry.forEach(function (rec) {
      if (rec.priceLine && candleSeries) {
        try {
          candleSeries.removePriceLine(rec.priceLine);
        } catch (e) {
          /* ignore */
        }
        rec.priceLine = null;
      }
    });
    layoutOverlays();
  }

  function addOverlay(payload) {
    if (!payload || !payload.id) return;
    /* P283_BEGIN */
    p283IframeTrace(
      "iframe_add_received", payload, overlayRegistry.get(payload.id)
    );
    /* P283_END */
    if (dragState && dragState.overlayId === payload.id) {
      if (window.__HLM_EXIT_DRAG_DEBUG) {
        try {
          console.info("[hlm-exit-drag] skip overlay sync during drag", payload.id);
        } catch (dbgSkip) {
          /* ignore */
        }
      }
      return;
    }
    if (isCanvasResearchMarker(payload)) {
      // Leave DOM registry if this id was previously a drawing.
      if (overlayRegistry.has(payload.id)) {
        removeOverlay(payload.id);
      }
      let rec = researchMarkers.get(payload.id);
      if (!rec) {
        rec = { payload: payload };
        researchMarkers.set(payload.id, rec);
      } else {
        rec.payload = payload;
      }
      scheduleResearchMarkersPaint();
      return;
    }
    // Migrating off canvas → DOM (rare).
    if (researchMarkers.has(payload.id)) {
      researchMarkers.delete(payload.id);
      scheduleResearchMarkersPaint();
    }
    let rec = overlayRegistry.get(payload.id);
    if (!rec) {
      rec = { payload: payload, priceLine: null, el: null };
      overlayRegistry.set(payload.id, rec);
    } else {
      const prevType = rec.payload && rec.payload.type;
      const prevKind = rec.payload && rec.payload.kind;
      rec.payload = payload;
      if (prevType !== payload.type || prevKind !== payload.kind) {
        destroyOverlayVisual(rec);
      }
    }
    renderOneOverlay(rec);
    /* P283_BEGIN */
    p283IframeTrace("iframe_registry_after_render", payload, rec);
    /* P283_END */
    if (isHlmExitOverlay(payload) && !dragState) {
      scheduleFitPriceScaleToCandles(true);
    }
  }

  function updateOverlay(payload) {
    addOverlay(payload);
  }

  function patchOverlayPrice(id, price) {
    const rec = overlayRegistry.get(id);
    if (!rec || !rec.payload || price == null || Number.isNaN(Number(price))) return false;
    const p = rec.payload;
    p.price = Number(price);
    /* P283_BEGIN */
    p283IframeTrace("iframe_price_patch_applied", p, rec);
    /* P283_END */
    if (p.end_price != null) p.end_price = Number(price);
    layoutOverlays();
    scheduleOverlayPaint(true);
    return true;
  }

  function removeOverlay(id) {
    if (researchMarkers.has(id)) {
      researchMarkers.delete(id);
      scheduleResearchMarkersPaint(true);
    }
    const rec = overlayRegistry.get(id);
    if (!rec) return;
  if (dragState && dragState.overlayId === id) {
      dragState = null;
      setPanEnabled(interactionMode === "select");
    }
    destroyOverlayVisual(rec);
    overlayRegistry.delete(id);
    /* P283_BEGIN */
    p283IframeTrace("iframe_registry_removed", rec.payload, rec);
    /* P283_END */
  }

  function clearOverlays() {
    researchMarkers.clear();
    scheduleResearchMarkersPaint(true);
    overlayRegistry.forEach(function (rec) {
      destroyOverlayVisual(rec);
    });
    overlayRegistry.clear();
  }

  function pointFromParam(param) {
    const pt = { time: null, price: null, x: null, y: null };
    if (!param) return pt;
    if (param.point) {
      pt.x = param.point.x;
      pt.y = param.point.y;
      if (candleSeries) {
        const price = candleSeries.coordinateToPrice(param.point.y);
        if (price != null && !Number.isNaN(price)) pt.price = price;
      }
    }
    if (param.time != null) {
      pt.time = Number(param.time);
    } else if (pt.x != null && chart) {
      const t = unixFromPlotX(pt.x);
      if (t != null) pt.time = Number(t);
    }
    return pt;
  }

  function emitDrawing(obj) {
    /* HLM_TP_DIAG_BEGIN DRAG_RELEASE */
    hlmTpDiagDragRelease(obj);
    /* HLM_TP_DIAG_END DRAG_RELEASE */
    if (!window.bridge || !window.bridge.on_drawing_event) return;
    window.bridge.on_drawing_event(JSON.stringify(obj));
  }

  function distToSeg(px, py, x1, y1, x2, y2) {
    const dx = x2 - x1;
    const dy = y2 - y1;
    const len2 = dx * dx + dy * dy;
    if (len2 <= 0) return Math.hypot(px - x1, py - y1);
    let t = ((px - x1) * dx + (py - y1) * dy) / len2;
    t = Math.max(0, Math.min(1, t));
    return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
  }

  function hitThreshold(payload) {
    const w = Number(
      (payload && payload.style && payload.style.width) ||
        payload.border_width ||
        1
    );
    return Math.max(6, w + 4);
  }

  function hlmTradingLineHitThreshold(p) {
    return Math.max(16, hitThreshold(p) + 4);
  }

  function isUserDrawing(p) {
    return !!(p && p.metadata && p.metadata.drawing_id);
  }

  function userDrawingType(p) {
    return String((p && p.metadata && p.metadata.drawing_type) || "");
  }

  function drawingExtendRight(p) {
    if (!p) return false;
    if (p.extend_right) return true;
    const meta = p.metadata || {};
    return !!meta.extend_right;
  }

  function isEditableUserSegment(p) {
    if (!p || p.type !== "line" || p.kind !== "segment" || !isUserDrawing(p)) return false;
    const t = userDrawingType(p);
    return t === "trend" || t === "measure";
  }

  function isEditableTrendSegment(p) {
    return isEditableUserSegment(p) && userDrawingType(p) === "trend";
  }

  function isEditableUserZone(p) {
    if (!p || p.type !== "zone" || !isUserDrawing(p)) return false;
    const t = userDrawingType(p);
    return t === "rectangle" || t === "circle";
  }

  function isEditableTwoPointLine(p) {
    if (!p || p.type !== "line" || !isUserDrawing(p)) return false;
    return p.kind === "arrow" || isEditableUserSegment(p);
  }

  function plotInteractionMaxX() {
    return Math.max(0, plotRightX() - 1);
  }

  function isPlotInteractionX(x) {
    if (x == null || !Number.isFinite(Number(x))) return false;
    return Number(x) <= plotInteractionMaxX();
  }

  function isPriceScaleInteractionX(x) {
    if (x == null || !Number.isFinite(Number(x))) return false;
    return Number(x) > plotInteractionMaxX();
  }

  function notePriceScaleGesture(pointerId) {
    const id = pointerId == null ? 0 : Number(pointerId);
    if (!Number.isFinite(id)) return;
    priceScaleGestures.set(id, true);
  }

  function isPriceScaleGestureActive(pointerId) {
    if (!priceScaleGestures.size) return false;
    if (pointerId == null) return true;
    const id = Number(pointerId);
    if (!Number.isFinite(id)) return priceScaleGestures.size > 0;
    return priceScaleGestures.has(id);
  }

  function clearPriceScaleGesture(pointerId) {
    if (pointerId == null) {
      priceScaleGestures.clear();
      return;
    }
    const id = Number(pointerId);
    if (Number.isFinite(id)) priceScaleGestures.delete(id);
    else priceScaleGestures.clear();
  }

  function clampPlotXY(xy) {
    if (!xy) return null;
    const maxX = plotInteractionMaxX();
    const pb = plotBottomY();
    return {
      x: Math.max(0, Math.min(maxX, xy.x)),
      y: Math.max(0, Math.min(pb > 2 ? pb - 2 : pb, xy.y)),
    };
  }

  function segmentExtendedEnd(x1, y1, x2, y2) {
    const plotRight = plotRightX();
    const dx = x2 - x1;
    const dy = y2 - y1;
    if (Math.abs(dx) < 1e-6) return { x: x2, y: y2 };
    const yAtRight = y1 + (dy / dx) * (plotRight - x1);
    return { x: plotRight, y: yAtRight };
  }

  function hitTestXY(x, y) {
    if (!isPlotInteractionX(x)) return null;
    const hlmHit = hitTestHlmExitXY(x, y);
    if (hlmHit) return hlmHit;
    let best = null;
    let bestZ = -1e9;
    overlayRegistry.forEach(function (rec) {
      const p = rec.payload;
      if (!p || !p.metadata || !p.metadata.drawing_id) return;
      if (String(p.id || "").indexOf("__preview") === 0) return;
      let hit = false;
      const thresh = hitThreshold(p);
      if (p.type === "line" && p.kind === "horizontal") {
        const py = yOf(p.price);
        const action = String(p.metadata.hedge_action || "");
        const lineThresh =
          action === "initial_long_tp" || action === "initial_short_tp"
            ? hlmTradingLineHitThreshold(p)
            : thresh;
        hit = py != null && Math.abs(py - y) <= lineThresh && isPlotInteractionX(x);
      } else if (p.type === "line" && p.kind === "vertical") {
        const px = xOf(p.timestamp);
        hit = px != null && Math.abs(px - x) <= thresh && isPlotInteractionX(px);
      } else if (p.type === "line" && (p.kind === "segment" || p.kind === "arrow")) {
        const x1 = xOf(p.start_timestamp);
        const y1 = yOf(p.start_price);
        const x2 = xOf(p.end_timestamp);
        const y2 = yOf(p.end_price);
        if (x1 != null && y1 != null && x2 != null && y2 != null) {
          const segThresh = isEditableUserSegment(p)
            ? Math.max(12, thresh + 6)
            : Math.max(7, thresh);
          let ex = x2;
          let ey = y2;
          if (drawingExtendRight(p)) {
            const ext = segmentExtendedEnd(x1, y1, x2, y2);
            ex = ext.x;
            ey = ext.y;
          }
          hit = distToSeg(x, y, x1, y1, ex, ey) <= segThresh;
        }
      } else if (p.type === "zone") {
        const x1 = xOf(p.start_timestamp);
        const x2 = p.end_timestamp != null ? xOf(p.end_timestamp) : null;
        const y1 = yOf(p.top_price);
        const y2 = yOf(p.bottom_price);
        if (x1 != null && x2 != null && y1 != null && y2 != null) {
          const left = Math.min(x1, x2);
          const right = Math.max(x1, x2);
          const top = Math.min(y1, y2);
          const bot = Math.max(y1, y2);
          if (p.shape === "ellipse") {
            const cx = (left + right) / 2;
            const cy = (top + bot) / 2;
            const rx = Math.max(2, (right - left) / 2);
            const ry = Math.max(2, (bot - top) / 2);
            const nx = (x - cx) / rx;
            const ny = (y - cy) / ry;
            hit = nx * nx + ny * ny <= 1.12;
          } else {
            hit = x >= left && x <= right && y >= top && y <= bot;
          }
        }
      } else if (p.type === "position") {
        const x1 = xOf(p.start_timestamp);
        const x2 = xOf(p.end_timestamp);
        const yE = yOf(p.entry_price);
        const yT = yOf(p.target_price);
        const yS = yOf(p.stop_price);
          const pts = positionHandlePoints(p);
          if (pts) {
            for (let hi = 0; hi < pts.length; hi++) {
              if (Math.hypot(x - pts[hi].x, y - pts[hi].y) <= 14) {
                hit = true;
                break;
              }
            }
          }
          if (!hit && x1 != null && x2 != null && yE != null && yT != null && yS != null) {
          const left = Math.min(x1, x2);
          const right = Math.max(x1, x2);
          const top = Math.min(yE, yT, yS);
          const bot = Math.max(yE, yT, yS);
          const inside = x >= left && x <= right && y >= top && y <= bot;
          const nearEntry = Math.abs(y - yE) <= thresh && x >= left && x <= right;
          hit = inside || nearEntry;
        }
      } else if (p.type === "label" || p.type === "marker") {
        const px = xOf(p.timestamp);
        const py = p.price != null ? yOf(p.price) : null;
        hit = px != null && py != null && Math.hypot(px - x, py - y) <= 18;
      }
      if (hit && (p.z_order || 0) >= bestZ) {
        bestZ = p.z_order || 0;
        best = p.id;
      }
    });
    return best;
  }

  function setPanEnabled(on) {
    if (!chart) return;
    chart.applyOptions({
      handleScroll: {
        mouseWheel: true,
        pressedMouseMove: !!on,
        horzTouchDrag: !!on,
      },
    });
  }

  function setInteractionMode(mode) {
    interactionMode = mode || "select";
    if (interactionMode === "select") {
      toolClickCount = 0;
      setPanEnabled(!dragState);
    } else if (
      interactionMode === "wall_bp" ||
      interactionMode === "wall_target" ||
      interactionMode === "wall_xray"
    ) {
      toolClickCount = 0;
      setPanEnabled(false);
      setChartCursor("crosshair");
    } else {
      toolClickCount = 0;
      setPanEnabled(false);
    }
  }

  function getInteractionMode() {
    return interactionMode || "select";
  }

  function finishToolToSelect() {
    setInteractionMode("select");
    clearPreview();
    if (window.bridge && window.bridge.on_tool_idle) {
      window.bridge.on_tool_idle();
    }
  }

  function clearPreview() {
    previewAnchor = null;
    if (overlayRegistry.has("__preview__")) {
      removeOverlay("__preview__");
    }
  }

  function setPreviewAnchor(anchor) {
    if (!anchor) {
      clearPreview();
      return;
    }
    previewAnchor = anchor;
  }

  function previewStyle() {
    const color = (previewAnchor && previewAnchor.color) || "#8b9bb4";
    const width = Number((previewAnchor && previewAnchor.width) || 2);
    return { color: color, line_style: "dashed", width: width, opacity: 0.75 };
  }

  function previewPayload(tool, aTime, aPrice, bTime, bPrice) {
    const style = previewStyle();
    if (tool === "trend" || tool === "measure") {
      return {
        id: "__preview__",
        type: "line",
        kind: "segment",
        start_timestamp: aTime,
        start_price: aPrice,
        end_timestamp: bTime,
        end_price: bPrice,
        style: style,
        visible: true,
        z_order: 90,
        metadata: { source: "preview" },
      };
    }
    if (tool === "arrow") {
      return {
        id: "__preview__",
        type: "line",
        kind: "arrow",
        start_timestamp: aTime,
        start_price: aPrice,
        end_timestamp: bTime,
        end_price: bPrice,
        style: style,
        visible: true,
        z_order: 90,
        metadata: { source: "preview" },
      };
    }
    if (tool === "long_position" || tool === "short_position") {
      const side = tool === "long_position" ? "long" : "short";
      const prices = pricesFromTwoPoints(side, aPrice, bPrice);
      if (!prices) return null;
      const stats = computePositionStats(
        side,
        prices.entry,
        prices.stop,
        prices.target,
        DEFAULT_POS_NOTIONAL
      );
      const labels = formatPositionLabels(stats);
      return {
        id: "__preview__",
        type: "position",
        side: side,
        start_timestamp: Math.min(aTime, bTime),
        end_timestamp: Math.max(aTime, bTime),
        entry_price: prices.entry,
        stop_price: prices.stop,
        target_price: prices.target,
        position_notional: DEFAULT_POS_NOTIONAL,
        entry_label: labels.entry,
        stop_label: labels.stop,
        target_label: labels.target,
        profit_color: COLORS.up,
        loss_color: COLORS.down,
        fill_opacity: 0.18,
        style: { color: COLORS.ema20, line_style: "dashed", width: style.width, opacity: 0.9 },
        visible: true,
        z_order: 90,
        metadata: { source: "preview" },
      };
    }
    if (tool === "rectangle" || tool === "circle") {
      return {
        id: "__preview__",
        type: "zone",
        shape: tool === "circle" ? "ellipse" : "rect",
        start_timestamp: Math.min(aTime, bTime),
        end_timestamp: Math.max(aTime, bTime),
        top_price: Math.max(aPrice, bPrice),
        bottom_price: Math.min(aPrice, bPrice),
        opacity: tool === "circle" ? 0.08 : 0.1,
        border_style: "dashed",
        border_width: style.width,
        style: style,
        visible: true,
        z_order: 90,
        metadata: { source: "preview" },
      };
    }
    return null;
  }

  function updatePreviewFromParam(param) {
    if (!previewAnchor || !previewAnchor.tool) return;
    const pt = pointFromParam(param);
    if (pt.time == null || pt.price == null) return;
    const payload = previewPayload(
      previewAnchor.tool,
      previewAnchor.time,
      previewAnchor.price,
      pt.time,
      pt.price
    );
    if (payload) addOverlay(payload);
  }

  function rawChartXYFromEvent(ev) {
    const el = $("chart");
    if (!el || !ev) return null;
    const rect = el.getBoundingClientRect();
    const x = Number(ev.clientX) - rect.left;
    const y = Number(ev.clientY) - rect.top;
    if (!Number.isFinite(x) || !Number.isFinite(y)) return null;
    return { x: x, y: y };
  }

  function claimPriceScalePointerDown(ev) {
    const raw = rawChartXYFromEvent(ev);
    if (!raw || !isPriceScaleInteractionX(raw.x)) return false;
    notePriceScaleGesture(ev && ev.pointerId);
    return true;
  }

  function xyFromEvent(ev) {
    const raw = rawChartXYFromEvent(ev);
    if (!raw) return null;
    return clampPlotXY(raw);
  }

  function marketPointFromXY(xy) {
    if (!chart || !candleSeries || !xy) return null;
    const candles = (lastPayload && lastPayload.candles) || [];
    if (!candles.length) return null;

    let price = null;
    try {
      price = candleSeries.coordinateToPrice(xy.y);
    } catch (errPrice) {
      price = null;
    }
    // Y on the time axis (or tiny slack past the plot) → clamp into the plot.
    if (price == null || Number.isNaN(Number(price))) {
      const yMax = plotBottomY();
      const yClamped = Math.max(0, Math.min(yMax > 0 ? yMax - 1 : xy.y, xy.y));
      try {
        price = candleSeries.coordinateToPrice(yClamped);
      } catch (errPrice2) {
        price = null;
      }
    }
    if (price == null || Number.isNaN(Number(price))) return null;

    const time = unixFromPlotX(xy.x);
    if (time == null || !Number.isFinite(Number(time))) return null;
    return { time: Number(time), price: Number(price) };
  }

  function snapshotGeometry(p) {
    return {
      price: p.price,
      timestamp: p.timestamp,
      start_timestamp: p.start_timestamp,
      start_price: p.start_price,
      end_timestamp: p.end_timestamp,
      end_price: p.end_price,
      top_price: p.top_price,
      bottom_price: p.bottom_price,
      entry_price: p.entry_price,
      stop_price: p.stop_price,
      target_price: p.target_price,
      position_notional: p.position_notional,
    };
  }

  function detectDragMode(p, xy) {
    const HANDLE = 14;
    if (p.type === "position") {
      const pts = positionHandlePoints(p);
      if (pts) {
        for (let i = 0; i < pts.length; i++) {
          if (Math.hypot(xy.x - pts[i].x, xy.y - pts[i].y) <= HANDLE) {
            return pts[i].mode;
          }
        }
      }
      return "move";
    }
    if (p.type === "line" && p.kind === "horizontal" && isUserDrawing(p)) {
      return "move";
    }
    if (p.type === "line" && p.kind === "horizontal" && isHlmExitOverlay(p)) {
      const hk = hlmExitKind(p);
      if (
        hk === "long_tp" ||
        hk === "short_sl" ||
        hk === "short_tp" ||
        hk === "long_sl" ||
        hk === "long_limit_real" ||
        hk === "long_limit_prepared" ||
        hk === "hedge_open_real" ||
        hk === "hedge_close_25_real" ||
        hk === "re_hedge_real" ||
        hk === "hedge_close_rest_real"
      ) {
        const handle = hlmExitHandlePlotXY(p);
        if (handle && Math.hypot(xy.x - handle.x, xy.y - handle.y) <= HANDLE) {
          return "move";
        }
        return "move";
      }
    }
    if (p.type === "line" && p.kind === "vertical" && isUserDrawing(p)) {
      return "move";
    }
    if (isEditableTwoPointLine(p)) {
      const x1 = xOf(p.start_timestamp);
      const y1 = yOf(p.start_price);
      const x2 = xOf(p.end_timestamp);
      const y2 = yOf(p.end_price);
      if (x1 != null && y1 != null && Math.hypot(xy.x - x1, xy.y - y1) <= HANDLE) {
        return "resize-start";
      }
      if (x2 != null && y2 != null && Math.hypot(xy.x - x2, xy.y - y2) <= HANDLE) {
        return "resize-end";
      }
      return "move";
    }
    if (p.shape === "ellipse" || isEditableUserZone(p)) {
      const x1 = xOf(p.start_timestamp);
      const x2 = p.end_timestamp != null ? xOf(p.end_timestamp) : null;
      const y1 = yOf(p.top_price);
      const y2 = yOf(p.bottom_price);
      if (x1 == null || x2 == null || y1 == null || y2 == null) return "move";
      const left = Math.min(x1, x2);
      const right = Math.max(x1, x2);
      const top = Math.min(y1, y2);
      const bot = Math.max(y1, y2);
      const corners = [
        { mode: "resize-nw", x: left, y: top },
        { mode: "resize-ne", x: right, y: top },
        { mode: "resize-sw", x: left, y: bot },
        { mode: "resize-se", x: right, y: bot },
      ];
      for (let i = 0; i < corners.length; i++) {
        if (Math.hypot(xy.x - corners[i].x, xy.y - corners[i].y) <= HANDLE) {
          return corners[i].mode;
        }
      }
      return "move";
    }
    return "move";
  }

  function candleIndexForTime(unix, candles) {
    candles = candles || (lastPayload && lastPayload.candles) || [];
    if (!candles.length || unix == null || !Number.isFinite(Number(unix))) {
      return null;
    }
    const t = Number(unix);
    let lo = 0;
    let hi = candles.length - 1;
    if (t <= candles[0].time) return 0;
    if (t >= candles[hi].time) return hi;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      const mt = candles[mid].time;
      if (mt === t) return mid;
      if (mt < t) lo = mid + 1;
      else hi = mid - 1;
    }
    const a = Math.max(0, lo - 1);
    const b = Math.min(candles.length - 1, lo);
    return Math.abs(candles[a].time - t) <= Math.abs(candles[b].time - t) ? a : b;
  }

  function normalizeMeasureAnchor(a) {
    if (!a) return null;
    if (a.price == null || a.time == null) return null;
    const price = Number(a.price);
    const time = Number(a.time);
    if (!Number.isFinite(price) || !Number.isFinite(time)) return null;
    let logical = a.logical != null ? Number(a.logical) : null;
    if (logical != null && !Number.isFinite(logical)) logical = null;
    const index = a.index != null ? a.index : candleIndexForTime(time);
    return { time: time, price: price, index: index, logical: logical };
  }

  function measureAnchorFromXY(xy) {
    const mp = marketPointFromXY(xy);
    if (!mp) return null;
    let logical = null;
    if (chart && chart.timeScale().coordinateToLogical) {
      try {
        logical = chart.timeScale().coordinateToLogical(xy.x);
      } catch (err) {
        logical = null;
      }
    }
    return normalizeMeasureAnchor({
      time: mp.time,
      price: mp.price,
      logical: logical,
    });
  }

  function computeShiftMeasure(start, end, candles) {
    const a = normalizeMeasureAnchor(start);
    const b = normalizeMeasureAnchor(end);
    if (!a || !b) return null;
    const series = candles || (lastPayload && lastPayload.candles) || [];
    const priceChange = b.price - a.price;
    let percentChange = null;
    if (a.price !== 0) {
      percentChange = (priceChange / a.price) * 100;
    }
    const i0 = candles
      ? candleIndexForTime(a.time, series)
      : a.index != null
        ? a.index
        : candleIndexForTime(a.time, series);
    const i1 = candles
      ? candleIndexForTime(b.time, series)
      : b.index != null
        ? b.index
        : candleIndexForTime(b.time, series);
    const barDistance =
      i0 == null || i1 == null ? 0 : Math.abs(i1 - i0);
    const barInclusive = barDistance + 1;
    const elapsedSeconds = Math.abs(b.time - a.time);
    let high = null;
    let low = null;
    let volume = null;
    if (i0 != null && i1 != null && series.length) {
      const from = Math.min(i0, i1);
      const to = Math.max(i0, i1);
      let hi = -Infinity;
      let lo = Infinity;
      let vol = 0;
      let hasVol = false;
      for (let i = from; i <= to && i < series.length; i++) {
        const c = series[i];
        if (!c) continue;
        if (c.high != null && Number(c.high) > hi) hi = Number(c.high);
        if (c.low != null && Number(c.low) < lo) lo = Number(c.low);
        if (c.volume != null && Number.isFinite(Number(c.volume))) {
          vol += Number(c.volume);
          hasVol = true;
        }
      }
      if (hi !== -Infinity) high = hi;
      if (lo !== Infinity) low = lo;
      if (hasVol) volume = vol;
    }
    let tone = "neutral";
    if (priceChange > 0) tone = "up";
    else if (priceChange < 0) tone = "down";
    const color =
      tone === "up" ? COLORS.up : tone === "down" ? COLORS.down : COLORS.muted;
    return {
      startPrice: a.price,
      endPrice: b.price,
      startTime: a.time,
      endTime: b.time,
      startIndex: i0,
      endIndex: i1,
      priceChange: priceChange,
      percentChange: percentChange,
      barDistance: barDistance,
      barInclusive: barInclusive,
      elapsedSeconds: elapsedSeconds,
      high: high,
      low: low,
      volume: volume,
      tone: tone,
      color: color,
    };
  }

  function formatElapsedSeconds(seconds) {
    let s = Math.abs(Math.round(Number(seconds) || 0));
    const days = Math.floor(s / 86400);
    s %= 86400;
    const hours = Math.floor(s / 3600);
    s %= 3600;
    const minutes = Math.floor(s / 60);
    const secs = s % 60;
    const parts = [];
    if (days) parts.push(days + "d");
    if (hours) parts.push(hours + "h");
    if (minutes) parts.push(minutes + "m");
    if (!parts.length) parts.push(secs ? secs + "s" : "0m");
    return parts.join(" ");
  }

  function formatSignedFixed(value, digits) {
    if (!Number.isFinite(value)) return "—";
    if (Math.abs(value) < 1e-12) return (0).toFixed(digits);
    const sign = value > 0 ? "+" : "\u2212";
    return sign + Math.abs(value).toFixed(digits);
  }

  function shiftMeasureColor() {
    if (!shiftMeasure || !shiftMeasure.stats) return COLORS.muted;
    return shiftMeasure.stats.color || COLORS.muted;
  }

  function ensureShiftMeasureDom() {
    let root = $("shift-measure");
    if (root) return root;
    const layer = overlayLayer();
    if (!layer) return null;
    root = document.createElement("div");
    root.id = "shift-measure";
    root.innerHTML =
      '<div class="sm-rect"></div>' +
      '<svg class="sm-svg" xmlns="http://www.w3.org/2000/svg">' +
      '<line class="sm-line" x1="0" y1="0" x2="0" y2="0" />' +
      "</svg>" +
      '<div class="sm-dot sm-dot-start"></div>' +
      '<div class="sm-dot sm-dot-end"></div>' +
      '<div class="sm-box">' +
      '<div class="sm-prices"></div>' +
      '<div class="sm-delta"></div>' +
      '<div class="sm-meta"></div>' +
      '<div class="sm-extra"></div>' +
      "</div>";
    layer.appendChild(root);
    return root;
  }

  function hideShiftMeasureDom() {
    const root = $("shift-measure");
    if (root) {
      root.style.display = "none";
      root.classList.remove("visible");
    }
  }

  function layoutShiftMeasure() {
    if (!shiftMeasure) {
      hideShiftMeasureDom();
      return;
    }
    const root = ensureShiftMeasureDom();
    if (!root) return;
    const x1 = xOf(shiftMeasure.start.time);
    const y1 = yOf(shiftMeasure.start.price);
    const x2 = xOf(shiftMeasure.end.time);
    const y2 = yOf(shiftMeasure.end.price);
    if (x1 == null || y1 == null || x2 == null || y2 == null) {
      root.style.display = "none";
      root.classList.remove("visible");
      return;
    }
    const stats = shiftMeasure.stats || computeShiftMeasure(shiftMeasure.start, shiftMeasure.end);
    shiftMeasure.stats = stats;
    const color = (stats && stats.color) || COLORS.muted;
    root.style.setProperty("--sm-color", color);
    root.style.setProperty("--sm-fill", hexAlpha(color, 0.14));
    root.style.display = "block";
    root.classList.add("visible");
    const left = Math.min(x1, x2);
    const top = Math.min(y1, y2);
    const width = Math.max(1, Math.abs(x2 - x1));
    const height = Math.max(1, Math.abs(y2 - y1));
    const rect = root.querySelector(".sm-rect");
    rect.style.left = left + "px";
    rect.style.top = top + "px";
    rect.style.width = width + "px";
    rect.style.height = height + "px";
    const line = root.querySelector(".sm-line");
    line.setAttribute("x1", String(x1));
    line.setAttribute("y1", String(y1));
    line.setAttribute("x2", String(x2));
    line.setAttribute("y2", String(y2));
    line.setAttribute("stroke", color);
    const d1 = root.querySelector(".sm-dot-start");
    const d2 = root.querySelector(".sm-dot-end");
    d1.style.left = x1 + "px";
    d1.style.top = y1 + "px";
    d2.style.left = x2 + "px";
    d2.style.top = y2 + "px";
    const box = root.querySelector(".sm-box");
    const pct =
      stats && stats.percentChange != null
        ? " (" + formatSignedFixed(stats.percentChange, 2) + "%)"
        : "";
    box.querySelector(".sm-prices").textContent =
      fmt(stats.startPrice) + " \u2192 " + fmt(stats.endPrice);
    box.querySelector(".sm-delta").textContent =
      formatSignedFixed(stats.priceChange, 4) + pct;
    const kerzen = stats.barDistance === 1 ? "1 Kerze" : stats.barDistance + " Kerzen";
    box.querySelector(".sm-meta").textContent =
      kerzen + " \u00b7 " + formatElapsedSeconds(stats.elapsedSeconds);
    const extra = box.querySelector(".sm-extra");
    const extraParts = [];
    if (stats.high != null && stats.low != null) {
      extraParts.push("H " + fmt(stats.high) + "  L " + fmt(stats.low));
    }
    extra.textContent = extraParts.join("  ");
    extra.style.display = extraParts.length ? "block" : "none";
    const size = chartSize();
    const bw = Math.max(box.offsetWidth || 0, 148);
    const bh = Math.max(box.offsetHeight || 0, 52);
    let bx = x2 + 12;
    let by = y2 - bh / 2;
    if (bx + bw > size.w - 6) bx = x2 - bw - 12;
    if (bx < 6) bx = 6;
    if (bx + bw > size.w - 6) bx = Math.max(6, size.w - bw - 6);
    if (by < 6) by = y2 + 12;
    if (by + bh > size.h - 6) by = size.h - bh - 6;
    if (by < 6) by = 6;
    box.style.left = bx + "px";
    box.style.top = by + "px";
  }

  function abortDrawingPreview() {
    if (previewAnchor) {
      clearPreview();
    }
    emitDrawing({ type: "cancel_preview" });
  }

  function releaseShiftMeasureCapture() {
    const el = shiftMeasureCaptureEl || $("chart");
    const pid = shiftMeasure && shiftMeasure.pointerId;
    if (el && pid != null && el.releasePointerCapture) {
      try {
        if (!el.hasPointerCapture || el.hasPointerCapture(pid)) {
          el.releasePointerCapture(pid);
        }
      } catch (err) {
        /* already released */
      }
    }
    shiftMeasureCaptureEl = null;
  }

  function restorePanAfterMeasure() {
    setPanEnabled(interactionMode === "select" && !dragState);
  }

  function beginShiftMeasure(anchor, ev) {
    clearPreview();
    if (dragState) {
      dragState = null;
    }
    setPanEnabled(false);
    shiftMeasure = {
      dragging: true,
      pointerId: ev && ev.pointerId != null ? ev.pointerId : null,
      start: anchor,
      end: {
        time: anchor.time,
        price: anchor.price,
        index: anchor.index,
        logical: anchor.logical,
      },
    };
    shiftMeasure.stats = computeShiftMeasure(shiftMeasure.start, shiftMeasure.end);
    const captureEl = (ev && ev.target) || $("chart");
    if (captureEl && ev && ev.pointerId != null && captureEl.setPointerCapture) {
      try {
        captureEl.setPointerCapture(ev.pointerId);
        shiftMeasureCaptureEl = captureEl;
      } catch (err) {
        shiftMeasureCaptureEl = null;
      }
    }
    layoutShiftMeasure();
    return true;
  }

  function updateShiftMeasure(anchor) {
    if (!shiftMeasure || !anchor) return false;
    shiftMeasure.end = anchor;
    shiftMeasure.stats = computeShiftMeasure(shiftMeasure.start, shiftMeasure.end);
    layoutShiftMeasure();
    return true;
  }

  function finishShiftMeasure(ev) {
    if (!shiftMeasure) return false;
    if (shiftMeasure.dragging) {
      if (ev) {
        const xy = xyFromEvent(ev);
        if (xy) {
          const anchor = measureAnchorFromXY(xy);
          if (anchor) updateShiftMeasure(anchor);
        }
      }
      shiftMeasure.dragging = false;
      releaseShiftMeasureCapture();
      suppressNextClick = true;
      restorePanAfterMeasure();
    }
    layoutShiftMeasure();
    return true;
  }

  function clearShiftMeasure() {
    const was = !!shiftMeasure;
    if (shiftMeasure && shiftMeasure.dragging) {
      releaseShiftMeasureCapture();
      restorePanAfterMeasure();
    }
    shiftMeasure = null;
    shiftMeasurePendingXy = null;
    if (shiftMeasureRaf != null) {
      cancelAnimationFrame(shiftMeasureRaf);
      shiftMeasureRaf = null;
    }
    hideShiftMeasureDom();
    return was;
  }

  function clearShiftMeasureIfIdle() {
    if (shiftMeasure && !shiftMeasure.dragging) {
      clearShiftMeasure();
      return true;
    }
    return false;
  }

  function scheduleShiftMeasureMove(ev) {
    const xy = xyFromEvent(ev);
    if (!xy) return;
    shiftMeasurePendingXy = xy;
    if (shiftMeasureRaf != null) return;
    shiftMeasureRaf = requestAnimationFrame(function () {
      shiftMeasureRaf = null;
      if (!shiftMeasure || !shiftMeasure.dragging || !shiftMeasurePendingXy) return;
      const anchor = measureAnchorFromXY(shiftMeasurePendingXy);
      if (anchor) updateShiftMeasure(anchor);
    });
  }

  function shiftHeld(ev) {
    if (ev) {
      if (ev.shiftKey) return true;
      if (ev.getModifierState && ev.getModifierState("Shift")) return true;
    }
    return !!(hostShift || window.__hostShift);
  }

  function syncShiftFromPointer(ev) {
    // After TF clicks / focus changes, hostShift can go stale while the key
    // is still physically held — trust the pointer event modifiers.
    if (!ev) return;
    const on = !!(ev.shiftKey || (ev.getModifierState && ev.getModifierState("Shift")));
    if (on || hostShift || window.__hostShift) setHostShift(on);
  }

  function setHostShift(on) {
    const next = !!on;
    const prev = hostShift;
    hostShift = next;
    window.__hostShift = next;
    // While Shift is held, block LWC pan so a near-miss measure click does not
    // start a chart drag instead (felt like "measure broken after TF change").
    if (next !== prev && !(shiftMeasure && shiftMeasure.dragging)) {
      if (next) setPanEnabled(false);
      else restorePanAfterMeasure();
    }
    return hostShift;
  }

  function formatCopiedPrice(price) {
    const n = Number(price);
    if (!Number.isFinite(n)) return "";
    const fromVal = precisionFromMagnitude(Math.abs(n));
    const chartP = lastPriceFormat && lastPriceFormat.precision != null ? lastPriceFormat.precision : 2;
    const digits = Math.max(fromVal, chartP);
    return n.toFixed(digits);
  }

  function formatDisplayPrice(price) {
    return formatCopiedPrice(price);
  }

  function showCopyToast(text) {
    let el = $("copy-toast");
    if (!el) {
      el = document.createElement("div");
      el.id = "copy-toast";
      document.body.appendChild(el);
    }
    el.textContent = "Preis kopiert: " + text;
    el.classList.add("visible");
    clearTimeout(showCopyToast._t);
    showCopyToast._t = setTimeout(function () {
      el.classList.remove("visible");
    }, 1400);
  }

  function copyText(text) {
    if (!text) return Promise.resolve(false);
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).then(function () { return true; }).catch(function () {
        return copyTextFallback(text);
      });
    }
    return Promise.resolve(copyTextFallback(text));
  }

  function copyTextFallback(text) {
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.left = "-9999px";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      document.body.removeChild(ta);
      return !!ok;
    } catch (err) {
      return false;
    }
  }

  function priceAtEvent(ev) {
    const xy = xyFromEvent(ev);
    if (xy && candleSeries) {
      let px = null;
      try {
        px = candleSeries.coordinateToPrice(xy.y);
      } catch (errPrice) {
        px = null;
      }
      if (px == null || Number.isNaN(Number(px))) {
        const yMax = plotBottomY();
        const yClamped = Math.max(0, Math.min(yMax > 0 ? yMax - 1 : xy.y, xy.y));
        try {
          px = candleSeries.coordinateToPrice(yClamped);
        } catch (errPrice2) {
          px = null;
        }
      }
      if (px != null && !Number.isNaN(Number(px))) return Number(px);
    }
    if (lastCursorPrice != null && Number.isFinite(Number(lastCursorPrice))) {
      return Number(lastCursorPrice);
    }
    return null;
  }

  function contextMenuViewportXY(ev) {
    return {
      x: ev.clientX != null ? ev.clientX : 0,
      y: ev.clientY != null ? ev.clientY : 0,
    };
  }

  function ensureChartContextMenu() {
    if (chartContextMenuEl) return chartContextMenuEl;
    const el = document.createElement("div");
    el.id = "chart-ctx-menu";
    el.className = "chart-ctx-menu";
    el.hidden = true;
    el.addEventListener("mousedown", function (e) {
      if (e.stopPropagation) e.stopPropagation();
    });
    document.body.appendChild(el);
    chartContextMenuEl = el;
    if (!el._ctxMenuClickBound) {
      el._ctxMenuClickBound = true;
      el.addEventListener("click", function (e) {
        const btn = e.target && e.target.closest ? e.target.closest("button[data-act]") : null;
        if (!btn || !chartContextMenuOpen) return;
        const act = btn.getAttribute("data-act");
        const price = chartContextMenuStoredPrice;
        const text = chartContextMenuStoredText;
        const nearSnap = chartContextMenuNearAlert;
        const hlmTgt = chartContextMenuHlmTarget;
        const simTgt = chartContextMenuSimFillTarget;
        const entryTgt = chartContextMenuEntryTarget;
        hideChartContextMenu();
        if (act === "copy-price") {
          copyText(text).then(function (ok) {
            if (ok) showCopyToast(text);
          });
        } else if (act === "create-alert") {
          if (window.bridge && window.bridge.on_price_alert_create && price != null) {
            window.bridge.on_price_alert_create(String(price));
          }
        } else if (act === "delete-alert" && nearSnap) {
          if (window.bridge && window.bridge.on_price_alert_delete) {
            window.bridge.on_price_alert_delete(JSON.stringify({
              alert_key: nearSnap.alert_key,
              target_price: nearSnap.target_price,
              trigger: nearSnap.trigger,
            }));
          }
        } else if (act === "hlm-assign") {
          if (window.__HLM_ASSIGN_DEBUG) {
            try {
              console.info("[hlm-assign] click", {
                target: hlmTgt,
                action: btn.getAttribute("data-hlm-action"),
              });
            } catch (dbgErr) {
              /* ignore */
            }
          }
          if (!hlmTgt || !window.bridge || !window.bridge.on_hlm_hedge_assign) return;
          window.bridge.on_hlm_hedge_assign(
            JSON.stringify({
              drawing_id: hlmTgt.drawing_id,
              overlay_id: hlmTgt.overlay_id,
              hedge_action: btn.getAttribute("data-hlm-action") || "",
              trigger_direction: btn.getAttribute("data-hlm-direction") || null,
            })
          );
        } else if (act === "hlm-clear") {
          const clr = hlmTgt || simTgt;
          if (!clr || !window.bridge || !window.bridge.on_hlm_hedge_clear) return;
          window.bridge.on_hlm_hedge_clear(
            JSON.stringify({ drawing_id: clr.drawing_id, overlay_id: clr.overlay_id })
          );
        } else if (act === "hlm-sim-fill") {
          if (!simTgt || !window.bridge || !window.bridge.on_hlm_sim_fill) return;
          window.bridge.on_hlm_sim_fill(
            JSON.stringify({
              drawing_id: simTgt.drawing_id || null,
              overlay_id: simTgt.overlay_id,
              fill_price: simTgt.price,
              hedge_action: simTgt.hedge_action,
              hlm_exit_kind: simTgt.hlm_exit_kind,
              hlm_pending_entry: simTgt.hlm_pending_entry,
            })
          );
        } else if (act === "hlm-real-cancel") {
          if (!entryTgt || !window.bridge || !window.bridge.on_hlm_real_entry_cancel) return;
          window.bridge.on_hlm_real_entry_cancel(JSON.stringify(entryTgt));
        } else if (act === "hlm-prepared-cancel") {
          if (!entryTgt || !window.bridge || !window.bridge.on_hlm_prepared_entry_cancel) return;
          window.bridge.on_hlm_prepared_entry_cancel(JSON.stringify(entryTgt));
        } else if (act === "drawing-delete") {
          const del = hlmTgt || simTgt;
          if (!del || !window.bridge || !window.bridge.on_drawing_delete) return;
          if (window.__HLM_DELETE_DEBUG) {
            try {
              console.info("[hlm-delete]", JSON.stringify(del));
            } catch (dbgErr) {
              /* ignore */
            }
          }
          window.bridge.on_drawing_delete(
            JSON.stringify({ drawing_id: del.drawing_id, overlay_id: del.overlay_id })
          );
        }
      });
    }
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") hideChartContextMenu();
    });
    document.addEventListener("mousedown", function (e) {
      if (!chartContextMenuOpen || !chartContextMenuEl) return;
      if (chartContextMenuEl.contains(e.target)) return;
      hideChartContextMenu();
    });
    return el;
  }

  function hideChartContextMenu() {
    chartContextMenuOpen = false;
    chartContextMenuNearAlert = null;
    chartContextMenuStoredPrice = null;
    chartContextMenuStoredText = "";
    chartContextMenuHlmTarget = null;
    chartContextMenuSimFillTarget = null;
    chartContextMenuEntryTarget = null;
    if (chartContextMenuEl) chartContextMenuEl.hidden = true;
  }

  function priceAlertHitTolerance() {
    const mv = lastPriceFormat && lastPriceFormat.minMove != null ? Number(lastPriceFormat.minMove) : 0.0001;
    return Math.max(mv * 3, Math.abs(mv));
  }

  function findPriceAlertNearPrice(price) {
    const p = Number(price);
    if (!Number.isFinite(p)) return null;
    const tol = priceAlertHitTolerance();
    for (let i = 0; i < priceAlertLineRows.length; i++) {
      const row = priceAlertLineRows[i];
      if (!row) continue;
      if (Math.abs(Number(row.target_price) - p) <= tol) return row;
    }
    return null;
  }

  function clearPriceAlertLines() {
    if (!candleSeries) {
      priceAlertLineRows = [];
      return;
    }
    for (let i = 0; i < priceAlertLineRows.length; i++) {
      const row = priceAlertLineRows[i];
      if (row && row.handle) {
        try {
          candleSeries.removePriceLine(row.handle);
        } catch (err) { /* ignore */ }
      }
    }
    priceAlertLineRows = [];
  }

  function setPriceAlertLines(rows) {
    clearPriceAlertLines();
    if (!candleSeries) return;
    const list = Array.isArray(rows) ? rows : [];
    for (let i = 0; i < list.length; i++) {
      const r = list[i];
      if (!r || r.target_price == null) continue;
      const px = Number(r.target_price);
      if (!Number.isFinite(px)) continue;
      const label = "🔔 " + formatCopiedPrice(px);
      try {
        const handle = candleSeries.createPriceLine({
          price: px,
          color: "rgba(250, 204, 21, 0.92)",
          lineWidth: 2,
          lineStyle: LightweightCharts.LineStyle.Dashed,
          axisLabelVisible: true,
          title: label,
        });
        priceAlertLineRows.push({
          alert_key: r.alert_key,
          target_price: px,
          trigger: r.trigger,
          handle: handle,
        });
      } catch (err) {
        /* best-effort */
      }
    }
  }

  var HLM_DISPLAY_ONLY_EXIT_KINDS = {
    combined_be: true,
    projected_combined_be: true,
    actual_long_avg: true,
    actual_short_avg: true,
    short_sl: true,
    effective_long_be: true,
  };

  function hlmHasAssignedAction(p) {
    const meta = (p && p.metadata) || {};
    return !!(meta.hedge_action && HLM_ACTION_LABELS[meta.hedge_action]);
  }

  function hlmSimFillablePayload(p) {
    if (!p || p.type !== "line" || p.kind !== "horizontal") return false;
    const kind = hlmExitKind(p);
    if (kind === "long_limit_prepared" || kind === "long_tp") return true;
    if (kind && HLM_DISPLAY_ONLY_EXIT_KINDS[kind]) return false;
    if (isHlmExitOverlay(p)) return false;
    return isUserDrawing(p) && hlmHasAssignedAction(p);
  }

  function hlmSimContextMenusEnabled() {
    return window.__HLM_SIM_ENABLED !== false;
  }

  function hlmOperatorUiModeIsSim() {
    return window.__HLM_OPERATOR_UI_MODE === "sim";
  }

  function hlmOperatorUiModeIsReal() {
    return window.__HLM_OPERATOR_UI_MODE !== "sim";
  }

  /** User hlines only — avoids hitTestHlmExitXY stealing assign/sim menu targets. */
  function pickUserHlineAtXY(x, y, predicate) {
    if (!isPlotInteractionX(x)) return null;
    let bestId = null;
    let bestZ = -1e9;
    let bestDy = 1e9;
    overlayRegistry.forEach(function (rec) {
      const p = rec.payload;
      if (!p || isHlmExitOverlay(p)) return;
      if (p.type !== "line" || p.kind !== "horizontal" || !isUserDrawing(p)) return;
      if (userDrawingType(p) !== "hline") return;
      if (predicate && !predicate(p)) return;
      const py = yOf(p.price);
      const thresh = Math.max(12, hitThreshold(p) + 6);
      if (py == null) return;
      const dy = Math.abs(py - y);
      if (dy > thresh) return;
      const z = p.z_order || 0;
      if (z > bestZ || (z === bestZ && dy < bestDy)) {
        bestZ = z;
        bestDy = dy;
        bestId = rec.id || p.id;
      }
    });
    if (!bestId) return null;
    const rec = overlayRegistry.get(bestId);
    if (!rec || !rec.payload) return null;
    const p = rec.payload;
    const meta = p.metadata || {};
    const did = String(meta.drawing_id || "");
    if (!did) return null;
    return { rec: rec, payload: p, overlay_id: bestId, drawing_id: did, price: p.price };
  }

  function hlmContextTargetFromEvent(ev) {
    if (!hlmSimContextMenusEnabled()) return null;
    const xy = xyFromEvent(ev);
    if (!xy) return null;
    const picked = pickUserHlineAtXY(xy.x, xy.y, function (p) {
      return !hlmHasAssignedAction(p);
    });
    if (!picked) return null;
    return {
      drawing_id: picked.drawing_id,
      overlay_id: picked.overlay_id,
      price: picked.price,
    };
  }

  function hlmEntryCancelTargetFromEvent(ev) {
    if (!hlmSimContextMenusEnabled()) return null;
    const xy = xyFromEvent(ev);
    if (!xy) return null;
    const hit = hitTestHlmExitXY(xy.x, xy.y);
    if (!hit) return null;
    const rec = overlayRegistry.get(hit);
    if (!rec || !rec.payload) return null;
    const kind = hlmExitKind(rec.payload);
    if (kind !== "long_limit_real" && kind !== "long_limit_prepared") return null;
    const meta = rec.payload.metadata || {};
    const sym = String(
      rec.payload.symbol || (window.__researchHlmFocusSymbol && window.__researchHlmFocusSymbol()) || ""
    ).toUpperCase();
    return {
      overlay_id: hit,
      price: rec.payload.price,
      hlm_exit_kind: kind,
      symbol: sym,
      order_id: String(meta.order_id || meta.exchange_order_id || ""),
      order_link_id: String(meta.order_link_id || ""),
      leaves_qty: String(meta.leaves_qty || meta.limit_qty || ""),
      limit_price: String(meta.limit_price || rec.payload.axis_price_label || rec.payload.price || ""),
      live_line_ref: String(meta.live_line_ref || "live-entry"),
    };
  }

  function appendHlmEntryCancelMenu(html, target) {
    if (!target) return html;
    let out = html;
    if (target.hlm_exit_kind === "long_limit_real") {
      out += '<div class="chart-ctx-section">REAL Limit Entry</div>';
      out +=
        '<div class="chart-ctx-muted">' +
        (target.symbol || "—") +
        " · Order " +
        (target.order_id || "—") +
        "<br/>Limit " +
        (target.limit_price || "—") +
        " · Qty " +
        (target.leaves_qty || "—") +
        "</div>";
      out +=
        '<button type="button" data-act="hlm-real-cancel">REAL Limit Order stornieren</button>';
      out += '<hr class="chart-ctx-sep" />';
    } else if (target.hlm_exit_kind === "long_limit_prepared") {
      out +=
        '<button type="button" data-act="hlm-prepared-cancel">Vorbereitete Limit Order löschen</button>';
      out += '<hr class="chart-ctx-sep" />';
    }
    return out;
  }

  function hlmSimFillTargetFromEvent(ev) {
    if (!hlmSimContextMenusEnabled()) return null;
    const xy = xyFromEvent(ev);
    if (!xy) return null;
    let p = null;
    let hit = hitTestXY(xy.x, xy.y);
    if (hit) {
      const rec = overlayRegistry.get(hit);
      if (rec && rec.payload && hlmSimFillablePayload(rec.payload)) {
        p = rec.payload;
        hit = rec.id || rec.payload.id || hit;
      }
    }
    if (!p) {
      const picked = pickUserHlineAtXY(xy.x, xy.y, function (row) {
        return hlmSimFillablePayload(row);
      });
      if (picked) {
        p = picked.payload;
        hit = picked.overlay_id;
      }
    }
    if (!p) return null;
    const meta = p.metadata || {};
    const kind = hlmExitKind(p);
    const did = String(meta.drawing_id || "");
    const tgt = {
      overlay_id: hit,
      price: p.price,
      hlm_exit_kind: kind || null,
      hedge_action: meta.hedge_action || null,
      hlm_pending_entry: !!(meta.hlm_pending_entry || kind === "long_limit_prepared"),
    };
    if (did) tgt.drawing_id = did;
    return tgt;
  }

  var HLM_CTX_COLORS = {
    hedge_open_50: "#e53935",
    hedge_close_25: "#ff9800",
    hedge_close_rest: "#43a047",
    re_hedge_50: "#9c27b0",
    combined_tp: "#9c27b0",
    emergency_exit: "#8b0000",
  };

  function hlmCtxSwatch(action) {
    const c = HLM_CTX_COLORS[action] || "#8b93a7";
    return '<span class="hlm-ctx-swatch" style="background:' + c + '"></span>';
  }

  function hlmCtxBtn(action, label, direction) {
    const dirAttr = direction ? ' data-hlm-direction="' + direction + '"' : "";
    return (
      '<button type="button" data-act="hlm-assign" data-hlm-action="' +
      action +
      '"' +
      dirAttr +
      ">" +
      hlmCtxSwatch(action) +
      label.replace(/([↑↓])$/, '<span class="hlm-ctx-direction-arrow">$1</span>') +
      "</button>"
    );
  }

  function appendHlmSimFillMenu(html, simTarget) {
    if (!simTarget) return html;
    let out = html;
    out +=
      '<button type="button" data-act="hlm-sim-fill" class="chart-ctx-sim-fill">Als gefüllt markieren (SIM)</button>';
    if (simTarget.drawing_id) {
      out += '<button type="button" data-act="hlm-clear">Hedge-Funktion entfernen</button>';
      out +=
        '<button type="button" class="chart-ctx-delete-line" data-act="drawing-delete">🗑️ Linie löschen</button>';
    }
    out += '<hr class="chart-ctx-sep" />';
    return out;
  }

  function appendHlmContextMenu(html, target) {
    if (!target) return html;
    let out = html;
    out += '<div class="chart-ctx-section">Hedge-Funktion zuweisen</div>';
    out += hlmCtxBtn("hedge_open_50", "Hedge Open 50 %");
    out += hlmCtxBtn("hedge_close_25", "Hedge Close 25 % ↓", "down");
    out += hlmCtxBtn("hedge_close_25", "Hedge Close 25 % ↑", "up");
    out += hlmCtxBtn("hedge_close_rest", "Hedge Close Rest ↓", "down");
    out += hlmCtxBtn("hedge_close_rest", "Hedge Close Rest ↑", "up");
    out += hlmCtxBtn("re_hedge_50", "Re-Hedge auf 50 %");
    out += hlmCtxBtn("initial_long_tp", "Initial Take Profit");
    out += hlmCtxBtn("combined_tp", "Combined Take Profit");
    out += hlmCtxBtn("emergency_exit", "Emergency Exit");
    out += '<button type="button" data-act="hlm-clear">Hedge-Funktion entfernen</button>';
    out += '<hr class="chart-ctx-sep" />';
    out +=
      '<button type="button" class="chart-ctx-delete-line" data-act="drawing-delete">🗑️ Linie löschen</button>';
  return out;
  }

  function onChartContextMenu(ev) {
    /* Legacy path: priceAtEvent → formatCopiedPrice → copyText (now on menu pick only). */
    if (ev.preventDefault) ev.preventDefault();
    if (ev.stopPropagation) ev.stopPropagation();
    if (shiftMeasure && shiftMeasure.dragging) return false;
    const xy = xyFromEvent(ev);
    if (xy) {
      const size = chartSize();
      if (xy.y < 0 || xy.y > size.h || xy.x < 0 || xy.x > size.w) return false;
    }
    const hlmTarget = hlmContextTargetFromEvent(ev);
    const entryCancelTarget = hlmEntryCancelTargetFromEvent(ev);
    const simFillTarget = hlmSimFillTargetFromEvent(ev);
    const price = priceAtEvent(ev);
    const text = formatCopiedPrice(price);
    if (!text && !hlmTarget && !simFillTarget) return false;
    const near = findPriceAlertNearPrice(price);
    const menu = ensureChartContextMenu();
    chartContextMenuNearAlert = near;
    chartContextMenuStoredPrice = price;
    chartContextMenuStoredText = text;
    chartContextMenuHlmTarget = hlmTarget;
    chartContextMenuEntryTarget = entryCancelTarget;
    chartContextMenuSimFillTarget = simFillTarget;
    const hitTgt = entryCancelTarget || simFillTarget || hlmTarget;
    if (hitTgt && hitTgt.overlay_id) {
      emitDrawing({ type: "hit", overlay_id: hitTgt.overlay_id });
    }
    const pos = contextMenuViewportXY(ev);
    menu.style.left = pos.x + "px";
    menu.style.top = pos.y + "px";
    let html = "";
    if (hlmSimContextMenusEnabled()) {
      if (hlmOperatorUiModeIsReal()) {
        html = appendHlmEntryCancelMenu(html, entryCancelTarget);
        html = appendHlmContextMenu(html, hlmTarget);
      }
      if (hlmOperatorUiModeIsSim()) {
        html = appendHlmSimFillMenu(html, simFillTarget);
        html = appendHlmContextMenu(html, hlmTarget);
      }
    }
    if (near && near.alert_key) {
      html += '<button type="button" data-act="delete-alert">Preisalarm löschen</button>';
    } else if (text) {
      html += '<button type="button" data-act="create-alert">🔔 Preisalarm erstellen</button>';
    }
    if (text) {
      html += '<button type="button" data-act="copy-price">Preis kopieren</button>';
    }
    menu.innerHTML = html;
    menu.hidden = false;
    const viewH = window.innerHeight || 0;
    const viewW = window.innerWidth || 0;
    const rect = menu.getBoundingClientRect();
    if (viewH && rect.bottom > viewH - 4) {
      menu.style.top = Math.max(4, pos.y - rect.height) + "px";
    }
    if (viewW && rect.right > viewW - 4) {
      menu.style.left = Math.max(4, pos.x - rect.width) + "px";
    }
    chartContextMenuOpen = true;
    return false;
  }

  function onShiftMeasureDown(ev) {
    if (shiftMeasure && shiftMeasure.dragging) return false;
    if (ev.button != null && ev.button !== 0) return false;
    if (ev.buttons != null && ev.buttons !== 0 && ev.buttons !== 1) return false;
    syncShiftFromPointer(ev);
    if (!shiftHeld(ev)) return false;
    if (!chart || !candleSeries) return false;
    const candles = (lastPayload && lastPayload.candles) || [];
    if (!candles.length) return false;
    const xy = xyFromEvent(ev);
    if (!xy) return false;
    const size = chartSize();
    // Allow a few px of slack; reject only clear misses (e.g. outside pane).
    if (xy.x < -4 || xy.y < -4 || xy.x > size.w + 4 || xy.y > size.h + 4) return false;
    // Clicks on the price axis have no reliable mapping — skip quietly.
    const plotW = plotRightX();
    if (plotW > 0 && xy.x > plotW + 2) return false;
    const anchor = measureAnchorFromXY(xy);
    if (!anchor) return false;
    if (ev.preventDefault) ev.preventDefault();
    if (ev.stopPropagation) ev.stopPropagation();
    if (ev.stopImmediatePropagation) ev.stopImmediatePropagation();
    beginShiftMeasure(anchor, ev);
    return true;
  }

  function onShiftMeasureMoveCapture(ev) {
    if (!shiftMeasure || !shiftMeasure.dragging) return;
    if (ev.preventDefault) ev.preventDefault();
    if (ev.stopPropagation) ev.stopPropagation();
    scheduleShiftMeasureMove(ev);
  }

  function onShiftMeasureUpCapture(ev) {
    if (!shiftMeasure || !shiftMeasure.dragging) return;
    if (ev.pointerId != null && shiftMeasure.pointerId != null && ev.pointerId !== shiftMeasure.pointerId) {
      return;
    }
    if (ev.preventDefault) ev.preventDefault();
    if (ev.stopPropagation) ev.stopPropagation();
    finishShiftMeasure(ev);
  }

  function onLostPointerCapture(ev) {
    clearPriceScaleGesture(ev && ev.pointerId);
    if (!shiftMeasure || !shiftMeasure.dragging) return;
    if (ev && (ev.buttons || ev.pressure > 0)) return;
  }

  function onWindowBlur() {
    clearPriceScaleGesture();
    if (shiftMeasure && shiftMeasure.dragging) {
      finishShiftMeasure();
    }
  }

  function onDocumentMouseOut(ev) {
    if (ev.relatedTarget != null) return;
    clearPriceScaleGesture();
    if (shiftMeasure && shiftMeasure.dragging) {
      finishShiftMeasure();
    }
  }

  function bindShiftMeasureHandlers() {
    if (shiftMeasureHandlersBound) return;
    const el = $("chart");
    shiftMeasureHandlersBound = true;
    window.addEventListener("pointerdown", onShiftMeasureDown, true);
    window.addEventListener("pointermove", onShiftMeasureMoveCapture, true);
    window.addEventListener("pointerup", onShiftMeasureUpCapture, true);
    window.addEventListener("pointercancel", onShiftMeasureUpCapture, true);
    if (el) el.addEventListener("lostpointercapture", onLostPointerCapture);
    window.addEventListener("blur", onWindowBlur);
    window.addEventListener("keydown", onShiftKey);
    window.addEventListener("keyup", onShiftKey);
    document.addEventListener("mouseout", onDocumentMouseOut);
  }

  function unbindShiftMeasureHandlers() {
    if (!shiftMeasureHandlersBound) return;
    const el = $("chart");
    window.removeEventListener("pointerdown", onShiftMeasureDown, true);
    window.removeEventListener("pointermove", onShiftMeasureMoveCapture, true);
    window.removeEventListener("pointerup", onShiftMeasureUpCapture, true);
    window.removeEventListener("pointercancel", onShiftMeasureUpCapture, true);
    if (el) el.removeEventListener("lostpointercapture", onLostPointerCapture);
    window.removeEventListener("blur", onWindowBlur);
    window.removeEventListener("keydown", onShiftKey);
    window.removeEventListener("keyup", onShiftKey);
    document.removeEventListener("mouseout", onDocumentMouseOut);
    shiftMeasureHandlersBound = false;
  }

  function onShiftKey(ev) {
    if (ev.key !== "Shift" && ev.code !== "ShiftLeft" && ev.code !== "ShiftRight") return;
    setHostShift(ev.type === "keydown");
  }

  function destroyUi() {
    clearShiftMeasure();
    unbindShiftMeasureHandlers();
    return true;
  }

  function snapshotShiftMeasure() {
    if (!shiftMeasure) return null;
    const root = $("shift-measure");
    return {
      dragging: !!shiftMeasure.dragging,
      visible: !!(root && root.style.display !== "none"),
      start: {
        time: shiftMeasure.start.time,
        price: shiftMeasure.start.price,
        index: shiftMeasure.start.index,
      },
      end: {
        time: shiftMeasure.end.time,
        price: shiftMeasure.end.price,
        index: shiftMeasure.end.index,
      },
      stats: shiftMeasure.stats || null,
      tone: shiftMeasure.stats ? shiftMeasure.stats.tone : null,
      color: shiftMeasureColor(),
      inOverlayRegistry: overlayRegistry.has("shift-measure"),
      handlersBound: shiftMeasureHandlersBound,
    };
  }

  function apiStartShiftMeasure(start) {
    const anchor = normalizeMeasureAnchor(start);
    if (!anchor) return false;
    return beginShiftMeasure(anchor, null);
  }

  function apiUpdateShiftMeasure(end) {
    if (!shiftMeasure) return false;
    const anchor = normalizeMeasureAnchor(end);
    if (!anchor) return false;
    return updateShiftMeasure(anchor);
  }

  function makeFakePointer(opts) {
    opts = opts || {};
    const el = $("chart");
    const rect = el ? el.getBoundingClientRect() : { left: 0, top: 0 };
    const x = opts.x != null ? opts.x : (opts.clientX != null ? opts.clientX - rect.left : 40);
    const y = opts.y != null ? opts.y : (opts.clientY != null ? opts.clientY - rect.top : 40);
    return {
      button: opts.button != null ? opts.button : 0,
      shiftKey: !!opts.shiftKey,
      pointerId: opts.pointerId != null ? opts.pointerId : 1,
      clientX: rect.left + x,
      clientY: rect.top + y,
      preventDefault: function () {},
      stopPropagation: function () {},
      stopImmediatePropagation: function () {},
    };
  }

  function panPressedMouseMove() {
    if (!chart) return null;
    try {
      const opts = chart.options();
      return opts && opts.handleScroll ? !!opts.handleScroll.pressedMouseMove : null;
    } catch (err) {
      return null;
    }
  }

  function cursorForDragMode(mode) {
    if (mode === "resize-tp" || mode === "resize-sl" || mode === "resize-entry") return "ns-resize";
    if (mode === "resize-left" || mode === "resize-right") return "ew-resize";
    if (mode === "resize-start" || mode === "resize-end") return "nwse-resize";
    if (mode && String(mode).indexOf("resize-") === 0) return "nwse-resize";
    return "move";
  }

  function setChartCursor(kind) {
    const el = $("chart");
    const pane = $("price-pane");
    const value = kind || "crosshair";
    if (el) el.style.cursor = value;
    if (pane) pane.style.cursor = value;
    if (el) {
      const canvases = el.querySelectorAll("canvas");
      for (let i = 0; i < canvases.length; i++) canvases[i].style.cursor = value;
    }
  }

  function wallBpHitTest(y) {
    if (!candleSeries || !wallBreakpointLine || y == null) return false;
    try {
      const opts = wallBreakpointLine.options ? wallBreakpointLine.options() : null;
      const price = opts && opts.price != null ? Number(opts.price) : null;
      if (price == null || Number.isNaN(price)) return false;
      const py = candleSeries.priceToCoordinate(price);
      if (py == null || Number.isNaN(py)) return false;
      return Math.abs(py - y) <= 8;
    } catch (err) {
      return false;
    }
  }

  function onPointerDown(ev) {
    if (ev.button != null && ev.button !== 0) return;
    if (shiftHeld(ev) || (shiftMeasure && shiftMeasure.dragging)) return;
    if (!chart) return;
    if (claimPriceScalePointerDown(ev)) return;
    const xy = xyFromEvent(ev);
    if (!xy) return;
    if ((interactionMode === "select" || interactionMode === "wall_bp") && wallBpHitTest(xy.y)) {
      if (ev.preventDefault) ev.preventDefault();
      if (ev.stopPropagation) ev.stopPropagation();
      wallBpDrag = { moved: false };
      setPanEnabled(false);
      setChartCursor("ns-resize");
      const el = $("chart");
      if (el && ev.pointerId != null && el.setPointerCapture) {
        try {
          el.setPointerCapture(ev.pointerId);
        } catch (err) {
          /* ignore */
        }
      }
      return;
    }
    if (interactionMode !== "select") return;
    const hit = hitTestXY(xy.x, xy.y);
    /* HLM_TP_DIAG_BEGIN POINTER_DECISION */
    hlmTpDiagPointerDecision(xy, hit);
    /* HLM_TP_DIAG_END POINTER_DECISION */
    if (!hit) return;
    const rec = overlayRegistry.get(hit);
    if (!rec || !rec.payload || !rec.payload.metadata) return;
    const p = rec.payload;
    if (hlmPointerRelevantPayload(p)) {
      hlmIframePointerTrace("hlm_pointer_hit", hlmPointerMeta(p, hit, xy, { phase: "pointer_down" }));
    }
    if (rec.payload.metadata.locked && !isHlmExitOverlay(rec.payload)) {
      if (hlmPointerRelevantPayload(p)) {
        hlmIframePointerTrace(
          "hlm_pointer_drag_blocked",
          hlmPointerMeta(p, hit, xy, { reason: "locked_non_hlm_exit" })
        );
      }
      return;
    }
    const kind = p.kind;
    const hlmKind = hlmExitKind(p);
    if (isUserDrawing(p) && !isHlmExitOverlay(p)) {
      const uAction = String((p.metadata || {}).hedge_action || "");
      if (uAction === "hedge_open_50") {
        var realHedgePresent = !!(
          window.__HLM_REAL_HEDGE_ORDER_ID && window.__HLM_REAL_HEDGE_LIVE_LINE_REF
        );
        if (!realHedgePresent) {
          overlayRegistry.forEach(function (rec) {
            if (realHedgePresent) return;
            if (rec && rec.payload && hlmExitKind(rec.payload) === "hedge_open_real") {
              realHedgePresent = true;
            }
          });
        }
        if (realHedgePresent) {
          hlmIframePointerTrace(
            "hlm_pointer_drag_blocked",
            hlmPointerMeta(p, hit, xy, { reason: "obsolete_sim_drawing_real_hedge_present", hedge_action: uAction })
          );
          return;
        }
      }
      if (uAction === "re_hedge_50") {
        var realRehedgePresent = !!(
          window.__HLM_REAL_REHEDGE_ORDER_ID && window.__HLM_REAL_REHEDGE_LIVE_LINE_REF
        );
        if (!realRehedgePresent) {
          overlayRegistry.forEach(function (rec) {
            if (realRehedgePresent) return;
            if (rec && rec.payload && hlmExitKind(rec.payload) === "re_hedge_real") {
              realRehedgePresent = true;
            }
          });
        }
        if (realRehedgePresent) {
          hlmIframePointerTrace(
            "hlm_pointer_drag_blocked",
            hlmPointerMeta(p, hit, xy, {
              reason: "obsolete_sim_drawing_real_hedge_present",
              hedge_action: uAction,
              obsolete_target: "re_hedge_real",
              stale_strategy_editable_flag:
                window.__HLM_REHEDGE_PREVIEW_STRATEGY_EDITABLE === true,
            })
          );
          return;
        }
      }
      if (uAction === "hedge_close_25") {
        var realTpPresent = !!(
          window.__HLM_REAL_PARTIAL_TP_ORDER_ID && window.__HLM_REAL_PARTIAL_TP_LIVE_LINE_REF
        );
        if (!realTpPresent) {
          overlayRegistry.forEach(function (rec) {
            if (realTpPresent) return;
            if (rec && rec.payload && hlmExitKind(rec.payload) === "hedge_close_25_real") {
              realTpPresent = true;
            }
          });
        }
        if (realTpPresent) {
          hlmIframePointerTrace(
            "hlm_pointer_drag_blocked",
            hlmPointerMeta(p, hit, xy, {
              reason: "obsolete_sim_drawing_real_tp_present",
              hedge_action: uAction,
              stale_strategy_editable_flag:
                window.__HLM_PARTIAL_TP_PREVIEW_STRATEGY_EDITABLE === true,
            })
          );
          return;
        }
      }
      if (uAction === "hedge_close_rest") {
        var realCrPresent = false;
        overlayRegistry.forEach(function (rec) {
          if (realCrPresent) return;
          if (rec && rec.payload && hlmExitKind(rec.payload) === "hedge_close_rest_real") {
            realCrPresent = true;
          }
        });
        if (realCrPresent) {
          hlmIframePointerTrace(
            "hlm_pointer_drag_blocked",
            hlmPointerMeta(p, hit, xy, { reason: "obsolete_sim_drawing_real_close_rest_present", hedge_action: uAction })
          );
          return;
        }
      }
    }
    const movable =
      (hlmKind === "long_tp" ||
        hlmKind === "short_sl" ||
        hlmKind === "short_tp" ||
        hlmKind === "long_sl" ||
        hlmKind === "long_limit_real" ||
        hlmKind === "long_limit_prepared" ||
        hlmKind === "hedge_open_real" ||
        hlmKind === "hedge_close_25_real" ||
        hlmKind === "re_hedge_real" ||
        hlmKind === "hedge_close_rest_real") ||
      (p.type === "line" && (kind === "horizontal" || kind === "vertical" || kind === "arrow") && isUserDrawing(p)) ||
      isEditableUserSegment(p) ||
      (p.type === "zone" && (p.shape === "ellipse" || isEditableUserZone(p))) ||
      p.type === "position";
    if (!movable) {
      if (hlmPointerRelevantPayload(p)) {
        hlmIframePointerTrace("hlm_pointer_drag_blocked", hlmPointerMeta(p, hit, xy, { reason: "not_movable" }));
      }
      return;
    }
    if (hlmKind === "combined_be") return;
    if (
      hlmKind === "long_limit_prepared" &&
      (window.__HLM_PENDING_ENTRY_SESSION === true ||
        window.__HLM_REAL_SESSION_ACTIVE === true ||
        window.__HLM_ENTRY_COORDINATION_ACTIVE === true)
    ) {
      const sym = String(
        (p.symbol || (window.__researchHlmFocusSymbol && window.__researchHlmFocusSymbol()) || "").toUpperCase()
      );
      if (typeof window.__researchHlmEntryDragFrontendAudit === "function") {
        window.__researchHlmEntryDragFrontendAudit({
          symbol: sym,
          overlay_id: hit,
          overlay_role: "long_limit_prepared",
          phase: "pointer_down_blocked_local",
          local_blocker: "prepared_overlay_exclusive_real_pending",
          entry_generation: window.__HLM_ENTRY_LINK_GENERATION,
          handler: "chart_pointer_down",
          will_dispatch: false,
          pointer_down_ms:
            typeof performance !== "undefined" && performance.now ? performance.now() : null,
          requested_price: p.price,
        });
      }
      return;
    }
    if (
      hlmKind === "long_limit_real" ||
      hlmKind === "hedge_open_real" ||
      hlmKind === "hedge_close_25_real" ||
      hlmKind === "re_hedge_real" ||
      hlmKind === "hedge_close_rest_real"
    ) {
      if (p.metadata && p.metadata.execution_status === "AMENDING") return;
      if (p.metadata && p.metadata.execution_status === "CANCELLING") return;
      if (p.metadata && p.metadata.execution_status === "REPLACING") return;
      if (p.metadata && p.metadata.draggable === false) {
        if (hlmKind === "hedge_close_25_real" && hlmPointerRelevantPayload(p)) {
          hlmIframePointerTrace(
            "hlm_pointer_drag_blocked",
            hlmPointerMeta(p, hit, xy, {
              reason: "partial_tp_overlay_not_draggable",
              locked: p.metadata.locked,
              order_id: p.metadata.order_id || p.metadata.exchange_order_id || null,
            })
          );
        }
        return;
      }
    }
    if (ev.preventDefault) ev.preventDefault();
    if (ev.stopPropagation) ev.stopPropagation();
    if (ev.stopImmediatePropagation) ev.stopImmediatePropagation();
    const mode = detectDragMode(p, xy);
    dragState = {
      overlayId: hit,
      kind: kind || p.shape || p.type,
      mode: mode,
      moved: false,
      grab: marketPointFromXY(xy),
      orig: snapshotGeometry(p),
    };
    const tradingDragRole = hlmTradingDragRoleFromPayload(p);
    /* HLM_TP_DIAG_BEGIN DRAG_START */
    hlmTpDiagDragStart(p, hit, xy, tradingDragRole, mode);
    /* HLM_TP_DIAG_END DRAG_START */
    if (tradingDragRole) {
      hlmIframePointerTrace(
        "hlm_pointer_drag_start",
        hlmPointerMeta(p, hit, xy, { drag_role: tradingDragRole, drag_mode: mode })
      );
      emitDrawing({
        type: "drag_start",
        overlay_id: hit,
        price: p.price != null ? p.price : p.end_price,
        symbol: hlmDragSymbolFromPayload(p),
        metadata: Object.assign({}, p.metadata || {}, {
          hlm_trading_drag_role: tradingDragRole,
          hlm_exit_kind: hlmExitKind(p) || undefined,
        }),
      });
    }
    setPanEnabled(false);
    setChartCursor(cursorForDragMode(mode));
    const el = $("chart");
    if (el && ev.pointerId != null && el.setPointerCapture) {
      try {
        el.setPointerCapture(ev.pointerId);
      } catch (err) {
        /* ignore */
      }
    }
  }

  function onPointerMove(ev) {
    if (isPriceScaleGestureActive(ev && ev.pointerId)) return;
    if (shiftMeasure && shiftMeasure.dragging) {
      scheduleShiftMeasureMove(ev);
      return;
    }
    if (wallBpDrag && candleSeries && chart) {
      const xy = xyFromEvent(ev);
      if (!xy) return;
      const price = candleSeries.coordinateToPrice(xy.y);
      if (price == null || Number.isNaN(price)) return;
      wallBpDrag.moved = true;
      setWallBreakpoint({
        price: Number(price),
        title: (wallBreakpointLine && wallBreakpointLine.options && wallBreakpointLine.options().title) || "BP",
        color: "#f59e0b",
      });
      if (typeof window.__mpOnWallBpDrag === "function") {
        window.__mpOnWallBpDrag({ price: Number(price) });
      }
      return;
    }
    if (!dragState || !candleSeries || !chart) return;
    const xy = xyFromEvent(ev);
    if (!xy) return;
    const rec = overlayRegistry.get(dragState.overlayId);
    if (!rec || !rec.payload) return;
    dragState.moved = true;
    if (dragState.kind === "horizontal") {
      const price = candleSeries.coordinateToPrice(xy.y);
      if (price == null || Number.isNaN(price)) return;
      const sym = hlmDragSymbolFromPayload(rec.payload);
      let nextPrice = Number(price);
      const tradingRole = hlmTradingDragRoleFromPayload(rec.payload);
      if ((isHlmExitOverlay(rec.payload) || tradingRole) && sym) {
        if (typeof window.__researchRoundPriceToTick === "function") {
          const rounded = window.__researchRoundPriceToTick(nextPrice, sym);
          if (rounded != null) nextPrice = rounded;
        }
        if (typeof window.__researchFormatTradePrice === "function") {
          const label = window.__researchFormatTradePrice(nextPrice, sym);
          if (label) rec.payload.axis_price_label = label;
        }
      } else if (rec.payload.axis_price_label != null) {
        rec.payload.axis_price_label = String(price);
      }
      rec.payload.price = nextPrice;
      renderHorizontal(rec);
      if (tradingRole) emitHlmTradingDragMove(rec);
      if (window.__HLM_EXIT_DRAG_DEBUG && isHlmExitOverlay(rec.payload)) {
        try {
          console.info("[hlm-exit-drag] move", {
            id: dragState.overlayId,
            price: price,
          });
        } catch (dbgMv) {
          /* ignore */
        }
      }
      return;
    }
    if (dragState.kind === "vertical") {
      const t = unixFromPlotX(xy.x);
      if (t == null) return;
      rec.payload.timestamp = Number(t);
      renderVertical(rec);
      return;
    }
    const mp = marketPointFromXY(xy);
    if (!mp) return;
    const orig = dragState.orig || {};
    const grab = dragState.grab;
    const mode = dragState.mode || "move";
    if (mode === "move" && grab) {
      const dt = mp.time - grab.time;
      const dp = mp.price - grab.price;
      if (isEditableTwoPointLine(rec.payload)) {
        rec.payload.start_timestamp = orig.start_timestamp + dt;
        rec.payload.end_timestamp = orig.end_timestamp + dt;
        rec.payload.start_price = orig.start_price + dp;
        rec.payload.end_price = orig.end_price + dp;
      } else if (rec.payload.shape === "ellipse" || isEditableUserZone(rec.payload)) {
        rec.payload.start_timestamp = orig.start_timestamp + dt;
        rec.payload.end_timestamp = orig.end_timestamp + dt;
        rec.payload.top_price = orig.top_price + dp;
        rec.payload.bottom_price = orig.bottom_price + dp;
      } else if (rec.payload.type === "position") {
        rec.payload.start_timestamp = orig.start_timestamp + dt;
        rec.payload.end_timestamp = orig.end_timestamp + dt;
        rec.payload.entry_price = orig.entry_price + dp;
        rec.payload.stop_price = orig.stop_price + dp;
        rec.payload.target_price = orig.target_price + dp;
      }
    } else if (rec.payload.type === "position") {
      if (mode === "resize-entry" && grab) {
        const dp = mp.price - grab.price;
        rec.payload.entry_price = orig.entry_price + dp;
        rec.payload.stop_price = orig.stop_price + dp;
        rec.payload.target_price = orig.target_price + dp;
      } else if (mode === "resize-tp") {
        rec.payload.target_price = mp.price;
      } else if (mode === "resize-sl") {
        rec.payload.stop_price = mp.price;
      } else if (mode === "resize-left") {
        rec.payload.start_timestamp = mp.time;
      } else if (mode === "resize-right") {
        rec.payload.end_timestamp = mp.time;
      }
    } else if (mode === "resize-start") {
      rec.payload.start_timestamp = mp.time;
      rec.payload.start_price = mp.price;
    } else if (mode === "resize-end") {
      rec.payload.end_timestamp = mp.time;
      rec.payload.end_price = mp.price;
    } else if (mode.indexOf("resize-") === 0 && (rec.payload.shape === "ellipse" || isEditableUserZone(rec.payload))) {
      if (mode === "resize-nw" || mode === "resize-sw") {
        rec.payload.start_timestamp = mp.time;
      } else {
        rec.payload.end_timestamp = mp.time;
      }
      if (mode === "resize-nw" || mode === "resize-ne") {
        rec.payload.top_price = mp.price;
      } else {
        rec.payload.bottom_price = mp.price;
      }
    }
    renderOneOverlay(rec);
  }

  function onPointerUp(ev) {
    clearPriceScaleGesture(ev && ev.pointerId);
    if (shiftMeasure && shiftMeasure.dragging) {
      finishShiftMeasure(ev);
      return;
    }
    if (wallBpDrag) {
      if (wallBpDrag.moved) suppressNextClick = true;
      wallBpDrag = null;
      setPanEnabled(
        interactionMode === "select" ||
          interactionMode === "wall_bp" ||
          interactionMode === "wall_target" ||
          interactionMode === "wall_xray"
      );
      setChartCursor(
        interactionMode === "wall_bp" ||
          interactionMode === "wall_target" ||
          interactionMode === "wall_xray"
          ? "crosshair"
          : "crosshair"
      );
      return;
    }
    if (!dragState) return;
    const rec = overlayRegistry.get(dragState.overlayId);
    const moved = dragState.moved;
    const mode = dragState.mode || "move";
    const payload = rec ? rec.payload : null;
    const overlayId = dragState.overlayId;
    dragState = null;
    setPanEnabled(interactionMode === "select");
    setChartCursor("crosshair");
    if (moved && payload) {
      suppressNextClick = true;
      const event = {
        type: "drag",
        overlay_id: overlayId,
        time: payload.timestamp != null ? payload.timestamp : payload.end_timestamp,
        price: payload.price != null ? payload.price : payload.end_price,
        mode: mode,
      };
      if (isEditableTwoPointLine(payload)) {
        event.start_timestamp = payload.start_timestamp;
        event.start_price = payload.start_price;
        event.end_timestamp = payload.end_timestamp;
        event.end_price = payload.end_price;
      } else if (payload.shape === "ellipse" || isEditableUserZone(payload)) {
        event.start_timestamp = payload.start_timestamp;
        event.start_price = payload.top_price;
        event.end_timestamp = payload.end_timestamp;
        event.end_price = payload.bottom_price;
      } else if (payload.type === "position") {
        event.start_timestamp = payload.start_timestamp;
        event.end_timestamp = payload.end_timestamp;
        event.entry_price = payload.entry_price;
        event.stop_price = payload.stop_price;
        event.target_price = payload.target_price;
        event.position_notional = payload.position_notional;
        event.price = payload.entry_price;
        event.time = payload.end_timestamp;
      }
      if (isHlmExitOverlay(payload)) {
        const hk = hlmExitKind(payload);
        event.metadata = Object.assign({}, payload.metadata || {}, { hlm_exit_kind: hk });
        event.symbol = hlmDragSymbolFromPayload(payload);
        if (
          (hk === "long_tp" ||
            hk === "short_sl" ||
            hk === "short_tp" ||
            hk === "long_sl" ||
            hk === "long_limit_real" ||
            hk === "long_limit_prepared" ||
            hk === "hedge_open_real") &&
          event.price != null
        ) {
          const sym = String((payload.symbol || window.__researchHlmFocusSymbol && window.__researchHlmFocusSymbol()) || "").toUpperCase();
          if (sym && typeof window.__researchRoundPriceToTick === "function") {
            const rounded = window.__researchRoundPriceToTick(event.price, sym);
            if (rounded != null) {
              event.price = rounded;
              payload.price = rounded;
              if (typeof window.__researchFormatTradePrice === "function") {
                const label = window.__researchFormatTradePrice(rounded, sym);
                if (label) payload.axis_price_label = label;
              }
            }
          }
        }
      }
      if (isUserDrawing(payload) && payload.metadata) {
        event.metadata = Object.assign({}, payload.metadata);
        event.symbol = hlmDragSymbolFromPayload(payload);
        const tradingRole = hlmTradingDragRoleFromPayload(payload);
        if (tradingRole && event.price != null) {
          const sym = hlmDragSymbolFromPayload(payload);
          if (sym && typeof window.__researchRoundPriceToTick === "function") {
            const rounded = window.__researchRoundPriceToTick(event.price, sym);
            if (rounded != null) {
              event.price = rounded;
              payload.price = rounded;
            }
          }
        }
      }
      if (window.__HLM_EXIT_DRAG_DEBUG && isHlmExitOverlay(payload)) {
        try {
          console.info("[hlm-exit-drag] commit", event);
        } catch (dbgUp) {
          /* ignore */
        }
      }
      emitDrawing(event);
    }
  }

  function onChartKey(ev) {
    if (ev.key === "Escape" && shiftMeasure) {
      clearShiftMeasure();
      ev.preventDefault();
    }
    if (!window.bridge || !window.bridge.on_chart_key) return;
    if (ev.key === "Escape") {
      window.bridge.on_chart_key("escape");
      ev.preventDefault();
    } else if (ev.key === "Delete" || ev.key === "Backspace") {
      window.bridge.on_chart_key("delete");
      ev.preventDefault();
    }
  }

  function lockedScaleProvider() {
    const minV =
      lastLowerPayload && lastLowerPayload.price_min != null
        ? Number(lastLowerPayload.price_min)
        : 0;
    const maxV =
      lastLowerPayload && lastLowerPayload.price_max != null
        ? Number(lastLowerPayload.price_max)
        : 100;
    return function () {
      return { priceRange: { minValue: minV, maxValue: maxV } };
    };
  }

  function oscValueRange(data) {
    const vals = [];
    const list = data || [];
    for (let i = 0; i < list.length; i++) {
      const raw = list[i] && list[i].value;
      if (raw == null || raw === "") continue;
      const n = Number(raw);
      if (!Number.isFinite(n) || n <= 0) continue;
      vals.push(n);
    }
    if (!vals.length) return null;
    let min = vals[0];
    let max = vals[0];
    for (let i = 1; i < vals.length; i++) {
      if (vals[i] < min) min = vals[i];
      if (vals[i] > max) max = vals[i];
    }
    if (max === min) {
      const pad = Math.max(Math.abs(min) * 0.0025, 1);
      return { minValue: min - pad, maxValue: max + pad };
    }
    const pad = (max - min) * 0.12;
    return { minValue: min - pad, maxValue: max + pad };
  }

  function oscMinMove(range) {
    const span = range ? Number(range.maxValue) - Number(range.minValue) : 0;
    if (!(span > 0) || !Number.isFinite(span)) return 1;
    const step = Math.pow(10, Math.floor(Math.log10(span / 80)));
    return Math.max(1, step);
  }

  function fittedOscScaleProvider(range) {
    const priceRange = range;
    return function () {
      return {
        priceRange: priceRange,
        margins: { above: 0.04, below: 0.04 },
      };
    };
  }

  function compactOscPriceFormat(range) {
    const span = range ? Number(range.maxValue) - Number(range.minValue) : 0;
    return {
      type: "custom",
      minMove: oscMinMove(range),
      formatter: function (price) {
        const n = Number(price);
        if (!Number.isFinite(n)) return "";
        const abs = Math.abs(n);
        const sign = n < 0 ? "-" : "";
        if (abs >= 1e9) {
          const digits = span > 0 && span / abs < 0.08 ? 3 : 2;
          return sign + (abs / 1e9).toFixed(digits) + "B";
        }
        if (abs >= 1e6) {
          const digits = span > 0 && span / abs < 0.08 ? 3 : 2;
          return sign + (abs / 1e6).toFixed(digits) + "M";
        }
        if (abs >= 1e4) return sign + (abs / 1e3).toFixed(1) + "K";
        return sign + String(Math.round(abs));
      },
    };
  }

  function fitAutoOscToVisibleRange(logicalRange) {
    if (!oscChart || !lowerVisible) return;
    oscSeriesById.forEach(function (series, id) {
      const meta = oscSeriesMeta.get(id);
      if (!meta || !meta.auto_scale || !meta.data || !meta.data.length) return;
      const data = meta.data;
      let lo = 0;
      let hi = data.length - 1;
      const range = logicalRange || (chart && chart.timeScale().getVisibleLogicalRange())
        || oscChart.timeScale().getVisibleLogicalRange();
      if (range && range.from != null && range.to != null) {
        lo = Math.max(0, Math.floor(Number(range.from)));
        hi = Math.min(data.length - 1, Math.ceil(Number(range.to)));
      }
      if (hi < lo) return;
      const fitted = oscValueRange(data.slice(lo, hi + 1));
      if (!fitted) return;
      meta.priceRange = fitted;
      try {
        series.applyOptions({
          autoscaleInfoProvider: fittedOscScaleProvider(fitted),
          priceFormat: compactOscPriceFormat(fitted),
        });
        oscChart.priceScale(meta.priceScaleId || "right").applyOptions({ autoScale: true });
      } catch (err) {
        /* ignore */
      }
    });
  }

  function sanitizeOscPoints(data) {
    const out = [];
    let lastT = null;
    const list = data || [];
    for (let i = 0; i < list.length; i++) {
      const p = list[i];
      if (!p || p.time == null) continue;
      const t = Number(p.time);
      if (!Number.isFinite(t) || (lastT != null && t <= lastT)) continue;
      lastT = t;
      if (p.value == null || p.value === "") {
        out.push({ time: t });
        continue;
      }
      const v = Number(p.value);
      if (!Number.isFinite(v)) {
        out.push({ time: t });
        continue;
      }
      out.push({ time: t, value: v });
    }
    return out;
  }

  function alignOscPointsToCandles(data) {
    const candles = (lastPayload && lastPayload.candles) || [];
    const pts = sanitizeOscPoints(data);
    const valued = [];
    for (let i = 0; i < pts.length; i++) {
      if (pts[i].value != null) valued.push(pts[i]);
    }
    if (!candles.length) return valued.length ? valued : pts;

    const candleTimes = [];
    let lastT = null;
    for (let i = 0; i < candles.length; i++) {
      const t = Number(candles[i].time);
      if (!Number.isFinite(t) || (lastT != null && t <= lastT)) continue;
      lastT = t;
      candleTimes.push(t);
    }
    if (!candleTimes.length) return valued.length ? valued : pts;

    const byT = new Map();
    valued.forEach(function (p) {
      byT.set(p.time, p.value);
    });
    let exact = 0;
    for (let i = 0; i < candleTimes.length; i++) {
      if (byT.has(candleTimes[i])) exact += 1;
    }

    const out = [];
    if (exact >= Math.max(1, candleTimes.length * 0.5)) {
      for (let i = 0; i < candleTimes.length; i++) {
        const t = candleTimes[i];
        if (byT.has(t)) out.push({ time: t, value: byT.get(t) });
        else out.push({ time: t });
      }
      return out;
    }

    let j = 0;
    let lastVal = null;
    for (let i = 0; i < candleTimes.length; i++) {
      const t = candleTimes[i];
      while (j < valued.length && valued[j].time <= t) {
        lastVal = valued[j].value;
        j += 1;
      }
      if (lastVal == null) out.push({ time: t });
      else out.push({ time: t, value: lastVal });
    }
    return out;
  }

  function oscSize() {
    const el = $("oscillator");
    return {
      w: el ? el.clientWidth : 0,
      h: el ? el.clientHeight : 0,
    };
  }

  function setLowerOpen(open) {
    const app = $("app");
    if (!app) return;
    if (open) {
      app.classList.add("lower-open");
    } else {
      app.classList.remove("lower-open");
    }
    lowerVisible = !!open;
  }

  function initLowerSplit() {
    const handle = $("lower-split");
    const app = $("app");
    const lower = $("lower-pane");
    if (!handle || !app || !lower) return;
    let dragging = false;
    handle.addEventListener("pointerdown", function (ev) {
      if (!lowerVisible) return;
      dragging = true;
      handle.setPointerCapture(ev.pointerId);
      ev.preventDefault();
    });
    handle.addEventListener("pointermove", function (ev) {
      if (!dragging) return;
      const rect = app.getBoundingClientRect();
      if (!rect.height) return;
      let pct = ((rect.bottom - ev.clientY) / rect.height) * 100;
      if (pct < 12) pct = 12;
      if (pct > 40) pct = 40;
      lower.style.height = pct + "%";
      resize();
    });
    function stopDrag() {
      dragging = false;
    }
    handle.addEventListener("pointerup", stopDrag);
    handle.addEventListener("pointercancel", stopDrag);
  }

  function ensureOscChart() {
    if (oscChart) return oscChart;
    const el = $("oscillator");
    if (!el || typeof LightweightCharts === "undefined") return null;
    const size = oscSize();
    const w = Math.max(size.w, 16);
    const h = Math.max(size.h, 16);
    oscChart = LightweightCharts.createChart(el, {
      layout: {
        background: { color: COLORS.bg },
        textColor: COLORS.text,
        fontFamily: 'Inter, "Segoe UI", Ubuntu, system-ui, sans-serif',
      },
      grid: {
        vertLines: { color: COLORS.grid },
        horzLines: { color: COLORS.grid },
      },
      crosshair: {
        mode: LightweightCharts.CrosshairMode.Normal,
        vertLine: { color: "#5b6478", width: 1, style: 3, labelBackgroundColor: "#2a2e39" },
        horzLine: { color: "#5b6478", width: 1, style: 3, labelBackgroundColor: "#2a2e39" },
      },
      rightPriceScale: {
        borderColor: COLORS.border,
        autoScale: true,
        scaleMargins: OSC_SCALE_MARGINS,
        minimumWidth: 56,
      },
      leftPriceScale: {
        visible: false,
        borderColor: COLORS.border,
        autoScale: false,
        scaleMargins: OSC_SCALE_MARGINS,
        minimumWidth: 56,
      },
      timeScale: {
        borderColor: COLORS.border,
        timeVisible: false,
        secondsVisible: false,
        rightOffset: DEFAULT_RIGHT_OFFSET,
        barSpacing: DEFAULT_BAR_SPACING,
        minBarSpacing: 2,
        visible: true,
      },
      handleScroll: {
        mouseWheel: true,
        pressedMouseMove: true,
        horzTouchDrag: true,
        vertTouchDrag: false,
      },
      handleScale: {
        axisPressedMouseMove: { time: true, price: true },
        mouseWheel: true,
        pinch: true,
        axisDoubleClickReset: { time: true, price: true },
      },
      localization: {
        timeFormatter: crosshairTimeFormatter,
      },
      width: w,
      height: h,
    });
    lastAppliedOscSize = { w: size.w, h: size.h };

    oscTimeBase = oscChart.addLineSeries({
      color: "rgba(0,0,0,0)",
      lineWidth: 1,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
      visible: false,
      priceScaleId: "left",
      autoscaleInfoProvider: function () {
        return { priceRange: { minValue: 0, maxValue: 1 } };
      },
    });

    oscChart.timeScale().subscribeVisibleLogicalRangeChange(function (range) {
      if (programmaticNavDepth > 0) return;
      if (!chart || !lowerVisible || timeSyncLock || !range) return;
      timeSyncLock = true;
      try {
        const cur = chart.timeScale().getVisibleLogicalRange();
        if (!sameLogical(cur, range)) {
          chart.timeScale().setVisibleLogicalRange(range);
        }
      } catch (err) {
        /* ignore */
      }
      timeSyncLock = false;
      fitAutoOscToVisibleRange(range);
    });

    oscChart.subscribeCrosshairMove(function (param) {
      if (localXhairLock) return;
      if (!window.bridge) return;
      if (!param || param.time == null) {
        return;
      }
      const unix = Number(param.time);
      applyLocalPriceCrosshair(unix);
      if (unix === lastCrosshairTime) return;
      lastCrosshairTime = unix;
      if (typeof window.bridge.on_crosshair_move === "function") {
        window.bridge.on_crosshair_move(unix);
      }
    });

    oscChart.subscribeClick(function (param) {
      if (!window.bridge || !param || param.time == null) return;
      if (typeof window.bridge.on_chart_click === "function") {
        window.bridge.on_chart_click(Number(param.time));
      }
    });

    return oscChart;
  }

  function resizeOsc() {
    if (!oscChart || !lowerVisible) return;
    const size = oscSize();
    if (size.w < 16 || size.h < 16) return;
    oscChart.applyOptions({ width: size.w, height: size.h });
    lastAppliedOscSize = size;
    syncOscLogicalFromMain(
      chart ? chart.timeScale().getVisibleLogicalRange() : null
    );
  }

  function sameLogical(a, b) {
    if (!a || !b) return false;
    return Math.abs(Number(a.from) - Number(b.from)) < 0.05
      && Math.abs(Number(a.to) - Number(b.to)) < 0.05;
  }

  function syncOpiFromMain(immediate, traceReason) {
    if (window.OpiRuntimeTrace && OpiRuntimeTrace.isEnabled && OpiRuntimeTrace.isEnabled()) {
      OpiRuntimeTrace.noteSync(!!immediate, traceReason || null);
    }
    if (window.OpiPane && OpiPane.sync) {
      OpiPane.sync(null, !!immediate);
    }
    if (window.MarketActivityPane && MarketActivityPane.sync) {
      MarketActivityPane.sync(null, !!immediate);
    }
  }

  function syncOscLogicalFromMain(range) {
    if (!oscChart || !lowerVisible || timeSyncLock || !range) return;
    if (programmaticNavDepth > TIME_SYNC_MAX_DEPTH) return;
    timeSyncLock = true;
    try {
      const cur = oscChart.timeScale().getVisibleLogicalRange();
      if (!sameLogical(cur, range)) {
        oscChart.timeScale().setVisibleLogicalRange(range);
      }
    } catch (err) {
      /* ignore */
    }
    timeSyncLock = false;
    fitAutoOscToVisibleRange(range);
  }

  function updateOscTimeBase() {
    if (!oscTimeBase) return;
    const candles = (lastPayload && lastPayload.candles) || [];
    const data = [];
    let lastT = null;
    for (let i = 0; i < candles.length; i++) {
      const t = Number(candles[i].time);
      if (!Number.isFinite(t) || (lastT != null && t <= lastT)) continue;
      lastT = t;
      data.push({ time: t });
    }
    try {
      oscTimeBase.setData(data);
    } catch (err) {
      /* whitespace-only points rejected on some builds */
    }
    if (window.OpiPane && OpiPane.setTimeBase) {
      const times = [];
      for (let i = 0; i < candles.length; i++) times.push(Number(candles[i].time));
      OpiPane.setTimeBase(times);
    }
  }

  function clearOscPriceLines() {
    oscPriceLines.forEach(function (item) {
      try {
        if (item && item.series && item.line) item.series.removePriceLine(item.line);
      } catch (err) {
        /* ignore */
      }
    });
    oscPriceLines = [];
  }

  function applyOscLevels(levels) {
    clearOscPriceLines();
    const host = oscSeriesById.get("k") || oscSeriesById.get("d") || oscTimeBase;
    if (!host || !levels) return;
    const style =
      LightweightCharts.LineStyle && LightweightCharts.LineStyle.Dashed != null
        ? LightweightCharts.LineStyle.Dashed
        : 2;
    for (let i = 0; i < levels.length; i++) {
      const lv = levels[i];
      if (!lv || lv.price == null) continue;
      const line = host.createPriceLine({
        price: Number(lv.price),
        color: lv.color || "#6b7388",
        lineWidth: 1,
        lineStyle: style,
        axisLabelVisible: true,
        title: lv.title || "",
      });
      oscPriceLines.push({ series: host, line: line });
    }
  }

  function applyOscSeries(seriesList) {
    oscValueByTime = new Map();
    const wanted = {};
    (seriesList || []).forEach(function (spec) {
      if (spec && spec.id) wanted[spec.id] = spec;
    });
    oscSeriesById.forEach(function (series, id) {
      if (!wanted[id]) {
        try {
          oscChart.removeSeries(series);
        } catch (err) {
          /* ignore */
        }
        oscSeriesById.delete(id);
        oscSeriesMeta.delete(id);
      }
    });
    Object.keys(wanted).forEach(function (id) {
      const spec = wanted[id];
      const scaleId = spec.priceScaleId || "right";
      const autoScale = spec.auto_scale === true;
      const prev = oscSeriesMeta.get(id);
      let series = oscSeriesById.get(id);
      if (series && prev && (prev.priceScaleId !== scaleId || prev.auto_scale !== autoScale)) {
        try {
          oscChart.removeSeries(series);
        } catch (err) {
          /* ignore */
        }
        oscSeriesById.delete(id);
        oscSeriesMeta.delete(id);
        series = null;
      }
      const data = autoScale ? alignOscPointsToCandles(spec.data || []) : sanitizeOscPoints(spec.data || []);
      const fittedRange = autoScale ? oscValueRange(data) : null;
      const seriesOpts = {
        color: spec.color || "#5b8def",
        lineWidth: 2,
        priceLineVisible: false,
        lastValueVisible: true,
        crosshairMarkerVisible: true,
        visible: spec.visible !== false,
        priceScaleId: scaleId,
      };
      if (autoScale) {
        seriesOpts.priceFormat = compactOscPriceFormat(fittedRange);
        if (fittedRange) {
          seriesOpts.autoscaleInfoProvider = fittedOscScaleProvider(fittedRange);
        }
      } else {
        seriesOpts.autoscaleInfoProvider = lockedScaleProvider();
      }
      if (!series) {
        try {
          series = oscChart.addLineSeries(seriesOpts);
        } catch (err) {
          if (seriesOpts.priceFormat && seriesOpts.priceFormat.type === "custom") {
            seriesOpts.priceFormat = { type: "price", precision: 0, minMove: 1 };
            series = oscChart.addLineSeries(seriesOpts);
          } else {
            throw err;
          }
        }
        oscSeriesById.set(id, series);
      } else {
        series.applyOptions(seriesOpts);
      }
      oscSeriesMeta.set(id, {
        priceScaleId: scaleId,
        auto_scale: autoScale,
        priceRange: fittedRange,
        data: data,
      });
      try {
        series.setData(data);
      } catch (err) {
        /* skip corrupt points rather than leaving a blank pane */
      }
      if (id === "k" || (oscValueByTime.size === 0 && id === "oi")) {
        for (let i = 0; i < data.length; i++) {
          if (data[i].value != null) oscValueByTime.set(data[i].time, data[i].value);
        }
      }
    });
    if (oscChart && lastLowerPayload && lastLowerPayload.auto_scale) {
      try {
        oscChart.priceScale("right").applyOptions({ autoScale: true });
      } catch (err) {
        /* ignore */
      }
      fitAutoOscToVisibleRange(
        chart ? chart.timeScale().getVisibleLogicalRange() : null
      );
    }
  }

  function applyLocalOscCrosshair(unix) {
    if (!oscChart || !lowerVisible || localXhairLock) return;
    localXhairLock = true;
    try {
      applyLocalOscCrosshairUnlocked(unix);
    } finally {
      localXhairLock = false;
    }
  }

  function applyLocalOscCrosshairUnlocked(unix) {
    if (!oscChart || !lowerVisible) return;
    const series = oscSeriesById.get("k") || oscSeriesById.get("oi") || oscTimeBase;
    if (!series) return;
    const value = oscValueByTime.has(unix) ? oscValueByTime.get(unix) : 50;
    try {
      oscChart.setCrosshairPosition(value, unix, series);
    } catch (err) {
      /* ignore */
    }
  }

  function applyLocalPriceCrosshair(unix) {
    if (!chart || !candleSeries || localXhairLock) return;
    const candle = candleByTime.get(unix);
    if (!candle) return;
    localXhairLock = true;
    try {
      chart.setCrosshairPosition(candle.close, unix, candleSeries);
    } catch (err) {
      /* ignore */
    }
    localXhairLock = false;
  }

  function opiStackVisible() {
    const stack = $("opi-stack");
    return !!(stack && !stack.hidden);
  }

  function applyLocalMarketActivityCrosshair(unix) {
    if (!window.MarketActivityPane || !MarketActivityPane.setSyncedCrosshair) return;
    var stack = $("market-activity-stack");
    if (!stack || stack.hidden) return;
    try { MarketActivityPane.setSyncedCrosshair(Number(unix)); } catch (err) { /* ignore */ }
  }

  function applyLocalOpiCrosshair(unix) {
    if (!opiStackVisible() || localXhairLock) return;
    localXhairLock = true;
    try {
      applyLocalOpiCrosshairUnlocked(unix);
    } finally {
      localXhairLock = false;
    }
  }

  function applyLocalOpiCrosshairUnlocked(unix) {
    if (!opiStackVisible() || !window.OpiPane || !OpiPane.setSyncedCrosshair) return;
    try {
      OpiPane.setSyncedCrosshair(Number(unix));
    } catch (err) {
      /* ignore */
    }
  }

  function mergeStochOi(stoch, oi) {
    stoch = stoch || { visible: false };
    oi = oi || { visible: false };
    const stochOn = !!stoch.visible;
    const oiOn = !!oi.visible;
    if (!stochOn && !oiOn) {
      return { id: "none", visible: false, series: [], levels: [] };
    }
    const series = [];
    const titles = [];
    if (stochOn) {
      titles.push(stoch.title || "Stochastic");
      (stoch.series || []).forEach(function (s) {
        series.push(Object.assign({}, s, {
          auto_scale: false,
          priceScaleId: oiOn ? "left" : "right",
        }));
      });
    }
    if (oiOn) {
      titles.push(oi.title || "Open Interest");
      (oi.series || []).forEach(function (s) {
        series.push(Object.assign({}, s, {
          auto_scale: true,
          priceScaleId: "right",
        }));
      });
    }
    return {
      id: stochOn && oiOn ? "stoch+oi" : (stochOn ? "stochastic" : "open_interest"),
      title: titles.join("  ·  "),
      visible: true,
      dual_scale: stochOn && oiOn,
      auto_scale: oiOn,
      price_min: stochOn ? (stoch.price_min != null ? stoch.price_min : 0) : null,
      price_max: stochOn ? (stoch.price_max != null ? stoch.price_max : 100) : null,
      series: series,
      levels: stochOn ? (stoch.levels || []) : [],
    };
  }

  function applyOscScaleMode(payload) {
    if (!oscChart) return;
    const dual = !!(payload && payload.dual_scale);
    const autoRight = !!(payload && payload.auto_scale);
    oscChart.applyOptions({
      leftPriceScale: {
        visible: dual,
        borderColor: COLORS.border,
        autoScale: false,
        scaleMargins: OSC_SCALE_MARGINS,
        minimumWidth: dual ? 56 : 0,
      },
      rightPriceScale: {
        visible: true,
        borderColor: COLORS.border,
        autoScale: autoRight,
        scaleMargins: OSC_SCALE_MARGINS,
        minimumWidth: 56,
      },
    });
  }

  function applyLowerPane(payload) {
    lastLowerPayload = payload || { id: "none", visible: false };
    const visible = !!(lastLowerPayload && lastLowerPayload.visible);
    const legend = $("osc-legend");
    if (!visible) {
      setLowerOpen(false);
      if (legend) legend.textContent = "";
      if (oscChart) {
        applyOscSeries([]);
        clearOscPriceLines();
        if (oscTimeBase) oscTimeBase.setData([]);
        applyOscScaleMode({ dual_scale: false, auto_scale: false });
      }
      if (chart) {
        resize();
      }
      return;
    }
    setLowerOpen(true);
    ensureOscChart();
    applyOscScaleMode(lastLowerPayload);
    if (chart && oscChart) {
      try {
        const opt = chart.timeScale().options();
        oscChart.timeScale().applyOptions({
          barSpacing: opt.barSpacing,
          rightOffset: opt.rightOffset,
        });
      } catch (err) {
        /* ignore */
      }
    }
    if (legend) legend.textContent = lastLowerPayload.title || "";
    updateOscTimeBase();
    applyOscSeries(lastLowerPayload.series || []);
    applyOscLevels(lastLowerPayload.levels || []);
    resize();
    syncOscLogicalFromMain(
      chart ? chart.timeScale().getVisibleLogicalRange() : null
    );
  }

  function rebuildLowerPane() {
    applyLowerPane(mergeStochOi(lastStochPayload, lastOiPayload));
  }

  function setLowerPane(payload) {
    lastStochPayload = payload || { id: "stochastic", visible: false };
    rebuildLowerPane();
  }

  function setOiPane(payload) {
    lastOiPayload = payload || { id: "open_interest", visible: false };
    rebuildLowerPane();
  }

  function setOpiPane(payload) {
    if (!window.OpiPane) return;
    if (window.OpiRuntimeTrace && OpiRuntimeTrace.isEnabled && OpiRuntimeTrace.isEnabled()) {
      var bars = (payload && payload.bars) || [];
      var firstBar = null;
      var lastBar = null;
      if (bars.length) {
        firstBar = Number(bars[0].time);
        lastBar = Number(bars[bars.length - 1].time);
      }
      OpiRuntimeTrace._push("setOpiPane", {
        visible: payload ? payload.visible !== false : false,
        clear: !payload || payload.visible === false,
        error: payload && payload.error ? String(payload.error).slice(0, 120) : null,
        preserveData: !!(payload && payload.preserveData),
        barCount: bars.length,
        firstBar: firstBar,
        lastBar: lastBar,
      });
    }
    if (!payload || payload.visible === false) {
      OpiPane.clear();
      return;
    }
    if (payload.error) {
      if (payload.preserveData) {
        OpiPane.setError(String(payload.error));
        return;
      }
      OpiPane.clear();
      OpiPane.setError(String(payload.error));
      return;
    }
    OpiPane.setError(null);
    var diagId = payload && payload._diagUpdateId != null ? Number(payload._diagUpdateId) : null;
    function snapForTrace() {
      try {
        return window.OpiRuntimeTrace && OpiRuntimeTrace.logicalSnap
          ? OpiRuntimeTrace.logicalSnap()
          : null;
      } catch (err) {
        return { err: String(err) };
      }
    }
    if (window.OpiRuntimeTrace && OpiRuntimeTrace._push) {
      OpiRuntimeTrace._push("before_setOpiPane", { updateId: diagId, logical: snapForTrace() });
    }
    var candles = (lastPayload && lastPayload.candles) || [];
    if (OpiPane.setTimeBase && candles.length) {
      var times = [];
      for (var i = 0; i < candles.length; i++) {
        var t = Number(candles[i].time);
        if (Number.isFinite(t)) times.push(t);
      }
      if (times.length) OpiPane.setTimeBase(times);
    }
    OpiPane.apply(payload);
    if (window.OpiPane && OpiPane.reassertMainLogical) {
      OpiPane.reassertMainLogical("setOpiPane_post_apply");
    }
    if (window.OpiRuntimeTrace && OpiRuntimeTrace._push) {
      OpiRuntimeTrace._push("after_setOpiPane", { updateId: diagId, logical: snapForTrace() });
    }
    if (window.OpiPane && OpiPane.reassertAfterLayout) {
      OpiPane.reassertAfterLayout("setOpiPane", { updateId: diagId });
    }
  }

  function clearOpiPane() {
    if (window.OpiRuntimeTrace && OpiRuntimeTrace.isEnabled && OpiRuntimeTrace.isEnabled()) {
      OpiRuntimeTrace._push("clearOpiPane", {});
    }
    if (window.OpiPane) OpiPane.clear();
  }

  function setMarketActivityPane(payload) {
    if (!window.MarketActivityPane) return;
    if (!payload || payload.visible === false) {
      MarketActivityPane.clear();
      return;
    }
    var candles = (lastPayload && lastPayload.candles) || [];
    if (MarketActivityPane.setTimeBase && candles.length) {
      var times = [];
      for (var i = 0; i < candles.length; i++) {
        var t = Number(candles[i].time);
        if (Number.isFinite(t)) times.push(t);
      }
      if (times.length) MarketActivityPane.setTimeBase(times);
    }
    MarketActivityPane.apply(payload);
    if (MarketActivityPane.reassertMainLogical) {
      MarketActivityPane.reassertMainLogical("setMarketActivityPane_post_apply");
    }
    if (MarketActivityPane.reassertAfterLayout) {
      MarketActivityPane.reassertAfterLayout("setMarketActivityPane");
    }
  }

  function clearMarketActivityPane() {
    if (window.MarketActivityPane) MarketActivityPane.clear();
  }

  function connectBridge() {
    if (window.bridge) {
      if (window.bridge.on_chart_ready) {
        window.bridge.on_chart_ready();
      }
      return;
    }
    if (
      typeof qt !== "undefined" &&
      qt.webChannelTransport &&
      typeof QWebChannel === "function"
    ) {
      new QWebChannel(qt.webChannelTransport, function (channel) {
        window.bridge = channel.objects.bridge;
        if (window.bridge && window.bridge.on_chart_ready) {
          window.bridge.on_chart_ready();
        }
      });
      return;
    }
    setTimeout(connectBridge, 40);
  }

  function debugInfo() {
    const candles = (lastPayload && lastPayload.candles) || [];
    const el = $("chart");
    let candleOpts = null;
    let logical = null;
    let barsInfo = null;
    try {
      candleOpts = candleSeries ? candleSeries.options() : null;
    } catch (e) {
      candleOpts = { error: String(e) };
    }
    try {
      logical = chart ? chart.timeScale().getVisibleLogicalRange() : null;
    } catch (e) {
      logical = { error: String(e) };
    }
    try {
      if (candleSeries && logical && candleSeries.barsInLogicalRange) {
        barsInfo = candleSeries.barsInLogicalRange(logical);
      }
    } catch (e) {
      barsInfo = { error: String(e) };
    }
    return {
      paneReady: !!(chart && candleSeries),
      timeframe: lastPayload ? lastPayload.timeframe : null,
      payloadCount: candles.length,
      candleSetCount: lastCandleSetCount,
      setDataError: lastSetDataError,
      first3: candles.slice(0, 3),
      last3: candles.slice(-3),
      emaOverlayCount: emaOverlaySeries.size,
      emaOverlayIds: Array.from(emaOverlaySeries.keys()),
      emaOverlayPeriods: ((lastEmaOverlays && lastEmaOverlays.series) || []).map(function (s) {
        return s.period;
      }),
      clipOverlayStats: lastClipOverlayStats,
      size: { w: el ? el.clientWidth : 0, h: el ? el.clientHeight : 0 },
      candleVisible: candleOpts ? candleOpts.visible : null,
      candleUpColor: candleOpts ? candleOpts.upColor : null,
      wickVisible: candleOpts ? candleOpts.wickVisible : null,
      logical: logical,
      barsInfo: barsInfo,
      overlayCount: overlayRegistry.size + researchMarkers.size,
      researchMarkerCount: researchMarkers.size,
      overlayLayoutCount: overlayLayoutCount,
      overlaySamples: overlayDebugSamples(),
      priceYSample: lastPriceYSample,
      interactionMode: interactionMode,
      previewActive: !!previewAnchor,
      priceAutoScale: priceScaleAuto(),
      barSpacing: timeScaleOption("barSpacing"),
      rightOffset: timeScaleOption("rightOffset"),
      defaultVisibleBars: DEFAULT_VISIBLE_BARS,
      defaultRightOffset: DEFAULT_RIGHT_OFFSET,
      resetViewCount: resetViewCount,
      viewManual: viewManual,
      followLive: followLive,
      lastReset: lastResetResult,
      candlePaintPending: candlePaintPending,
      lastAppliedSize: lastAppliedSize,
      visibleTime: getVisibleTimeRange(),
      shiftMeasure: snapshotShiftMeasure(),
      shiftMeasureVisible: !!(shiftMeasure && $("shift-measure") && $("shift-measure").style.display !== "none"),
      shiftMeasureDragging: !!(shiftMeasure && shiftMeasure.dragging),
      panPressedMouseMove: panPressedMouseMove(),
      shiftMeasureHandlersBound: shiftMeasureHandlersBound,
      lastCursorPrice: lastCursorPrice,
      lowerPaneVisible: lowerVisible,
      lowerPaneId: lastLowerPayload ? lastLowerPayload.id : null,
      lowerPriceMin:
        lastLowerPayload && lastLowerPayload.price_min != null
          ? lastLowerPayload.price_min
          : null,
      lowerPriceMax:
        lastLowerPayload && lastLowerPayload.price_max != null
          ? lastLowerPayload.price_max
          : null,
      lowerKCount: lowerSeriesCount("k"),
      lowerDCount: lowerSeriesCount("d"),
      lowerOiCount: lowerSeriesCount("oi"),
      lowerLogical: oscLogicalRange(),
      lowerSize: oscSize(),
      lowerOpen: !!(
        $("app") && $("app").classList.contains("lower-open")
      ),
      opiLogical:
        window.OpiPane && OpiPane.debugLogicalRanges
          ? OpiPane.debugLogicalRanges()
          : null,
    };
  }

  function lowerSeriesCount(id) {
    const list =
      lastLowerPayload && lastLowerPayload.series ? lastLowerPayload.series : [];
    for (let i = 0; i < list.length; i++) {
      if (list[i] && list[i].id === id) {
        return (list[i].data || []).length;
      }
    }
    return 0;
  }

  function oscLogicalRange() {
    if (!oscChart) return null;
    try {
      return oscChart.timeScale().getVisibleLogicalRange();
    } catch (e) {
      return { error: String(e) };
    }
  }

  function priceScaleAuto() {
    if (!chart) return null;
    try {
      const opts = chart.priceScale("right").options();
      return opts ? !!opts.autoScale : null;
    } catch (e) {
      return null;
    }
  }

  function timeScaleOption(name) {
    if (!chart) return null;
    try {
      const opts = chart.timeScale().options();
      return opts ? opts[name] : null;
    } catch (e) {
      return null;
    }
  }

  window.chartApi = {
    getChart: function () {
      return chart;
    },
    getCandleSeries: function () {
      return candleSeries;
    },
    // FOOTPRINT_HOOK: thin barSpacing adapter for footprint zoom gates.
    getBarSpacing: function () {
      return timeScaleOption("barSpacing");
    },
    setData: setData,
    updateFormingBar: updateFormingBar,
    setIndicatorVisible: setIndicatorVisible,
    clear: clear,
    resize: resize,
    setSyncedCrosshair: setSyncedCrosshair,
    clearSyncedCrosshair: clearSyncedCrosshair,
    setSelectedMarker: setSelectedMarker,
    addOverlay: addOverlay,
    updateOverlay: updateOverlay,
    patchOverlayPrice: patchOverlayPrice,
    removeOverlay: removeOverlay,
    clearOverlays: clearOverlays,
    setInteractionMode: setInteractionMode,
    getInteractionMode: getInteractionMode,
    setPreviewAnchor: setPreviewAnchor,
    clearPreview: clearPreview,
    setLldEma: setLldEma,
    setEmaOverlays: setEmaOverlays,
    setLowerPane: setLowerPane,
    setOiPane: setOiPane,
    syncLowerTime: function () {
      updateOscTimeBase();
      syncOscLogicalFromMain(
        chart ? chart.timeScale().getVisibleLogicalRange() : null
      );
      syncOpiFromMain(true);
      return true;
    },
    layoutOverlays: layoutOverlays,
    applyPriceScaleMargins: applyPriceScaleMargins,
    noteScaleInteraction: noteScaleInteraction,
    scrollTimeScale: scrollTimeScale,
    computeDefaultLogicalRange: computeDefaultLogicalRange,
    applyDefaultView: applyDefaultView,
    resetView: resetView,
    isViewManual: function () {
      return !!viewManual;
    },
    DEFAULT_VISIBLE_BARS: DEFAULT_VISIBLE_BARS,
    DEFAULT_RIGHT_OFFSET: DEFAULT_RIGHT_OFFSET,
    computePositionStats: computePositionStats,
    pricesFromTwoPoints: pricesFromTwoPoints,
    computeShiftMeasure: computeShiftMeasure,
    startShiftMeasure: apiStartShiftMeasure,
    updateShiftMeasure: apiUpdateShiftMeasure,
    endShiftMeasure: finishShiftMeasure,
    clearShiftMeasure: clearShiftMeasure,
    getShiftMeasure: snapshotShiftMeasure,
    simulateShiftPointerDown: function (opts) {
      return onShiftMeasureDown(makeFakePointer(opts));
    },
    simulateLostPointerCapture: onLostPointerCapture,
    simulateWindowBlur: onWindowBlur,
    simulateWindowLeave: function () {
      onDocumentMouseOut({ relatedTarget: null });
    },
    dismissShiftMeasureByClick: clearShiftMeasureIfIdle,
    destroyUi: destroyUi,
    setHostShift: setHostShift,
    setVolumeProfile: setVolumeProfile,
    clearVolumeProfile: clearVolumeProfile,
    setOpiPane: setOpiPane,
    clearOpiPane: clearOpiPane,
    setMarketActivityPane: setMarketActivityPane,
    clearMarketActivityPane: clearMarketActivityPane,
    setExactOriginDensity: setExactOriginDensity,
    clearExactOriginDensity: clearExactOriginDensity,
    getExactOriginDensityDrawStats: getExactOriginDensityDrawStats,
    setOrderbookProfile: setOrderbookProfile,
    clearOrderbookProfile: clearOrderbookProfile,
    debugOrderbookProfile: debugOrderbookProfile,
    setWallBreakpoint: setWallBreakpoint,
    clearWallBreakpoint: clearWallBreakpoint,
    setWallTargetGuides: setWallTargetGuides,
    clearWallTargetGuides: clearWallTargetGuides,
    setWallTargetHighlight: setWallTargetHighlight,
    clearWallTargetHighlight: clearWallTargetHighlight,
    setPriceAlertLines: setPriceAlertLines,
    clearPriceAlertLines: clearPriceAlertLines,
    hideChartContextMenu: hideChartContextMenu,
    formatDisplayPrice: formatDisplayPrice,
    setXrayZone: setXrayZone,
    clearXrayZone: clearXrayZone,
    setOrderbookLevels: setOrderbookLevels,
    clearOrderbookLevels: clearOrderbookLevels,
    debugOrderbookLevels: debugOrderbookLevels,
    setTradeBubbles: setTradeBubbles,
    clearTradeBubbles: clearTradeBubbles,
    tradeBubbleAtUnix: tradeBubbleAtUnix,
    tradeBubbleAtPoint: tradeBubbleAtPoint,
    getVisibleTimeRange: getVisibleTimeRange,
    getVisiblePriceRange: getVisiblePriceRange,
    plotInteractionMaxX: plotInteractionMaxX,
    isPlotInteractionX: isPlotInteractionX,
    isPriceScaleInteractionX: isPriceScaleInteractionX,
    rawChartXYFromEvent: rawChartXYFromEvent,
    claimPriceScalePointerDown: claimPriceScalePointerDown,
    isPriceScaleGestureActive: isPriceScaleGestureActive,
    clearPriceScaleGesture: clearPriceScaleGesture,
    /** Automation: pointer-down on the right-hand price scale (must not start a drawing drag). */
    simulatePriceScalePointerDown: function (opts) {
      opts = opts || {};
      const ch = document.getElementById("chart");
      if (!ch) return { ok: false, reason: "no_chart" };
      const rect = ch.getBoundingClientRect();
      const maxX = plotInteractionMaxX();
      const x = opts.x != null ? Number(opts.x) : maxX + 8;
      const y = opts.y != null ? Number(opts.y) : 40;
      const pointerId = opts.pointerId != null ? opts.pointerId : 904;
      const before = dragState ? dragState.overlayId : null;
      onPointerDown(
        makeFakePointer({
          clientX: rect.left + x,
          clientY: rect.top + y,
          pointerId: pointerId,
          button: 0,
        })
      );
      return {
        ok: true,
        drag_started: !!dragState,
        prior_drag: before,
        price_scale_gesture: isPriceScaleGestureActive(pointerId),
        plot_max_x: maxX,
        x: x,
        y: y,
      };
    },
    /** Drag/automation: handle plot xy for long_tp | short_sl | combined_be. */
    /** Automation: pointer-down on HLM exit overlay (returns block reason if any). */
    simulateHlmExitPointerDown: function (overlayId) {
      const rec = overlayRegistry.get(String(overlayId || ""));
      if (!rec || !rec.payload || !isHlmExitOverlay(rec.payload)) {
        return { ok: false, reason: "overlay_missing" };
      }
      const handle = hlmExitHandlePlotXY(rec.payload);
      const ch = document.getElementById("chart");
      if (!handle || handle.x == null || handle.y == null || !ch) {
        return { ok: false, reason: "no_handle" };
      }
      const rect = ch.getBoundingClientRect();
      const before = dragState ? dragState.overlayId : null;
      onPointerDown(
        makeFakePointer({
          clientX: rect.left + handle.x,
          clientY: rect.top + handle.y,
          pointerId: 901,
          button: 0,
        })
      );
      return {
        ok: true,
        drag_started: !!(dragState && dragState.overlayId === overlayId),
        prior_drag: before,
        kind: hlmExitKind(rec.payload),
      };
    },
    countHlmExitKind: function (kind) {
      const want = String(kind || "");
      let n = 0;
      overlayRegistry.forEach(function (rec) {
        if (rec && rec.payload && hlmExitKind(rec.payload) === want) n += 1;
      });
      return n;
    },
    /** Read-only plot handle for browser E2E pointer targeting (not a drag simulator). */
    hlmExitHandleForKind: function (kind) {
      const want = String(kind || "");
      let found = null;
      overlayRegistry.forEach(function (rec, id) {
        if (found || !rec || !rec.payload || hlmExitKind(rec.payload) !== want) return;
        const handle = hlmExitHandlePlotXY(rec.payload);
        if (!handle || handle.x == null || handle.y == null) return;
        found = {
          overlay_id: id,
          handle: handle,
          price: rec.payload.price,
          kind: hlmExitKind(rec.payload),
        };
      });
      return found;
    },
    purgeHlmExitKind: function (kind, generation) {
      const want = String(kind || "");
      const ids = [];
      overlayRegistry.forEach(function (rec, id) {
        if (!rec || !rec.payload || hlmExitKind(rec.payload) !== want) return;
        const gen = rec.payload.metadata && rec.payload.metadata.entry_order_link_generation;
        if (generation != null && gen != null && Number(gen) !== Number(generation)) return;
        if (generation == null) {
          ids.push(id);
          return;
        }
        ids.push(id);
      });
      ids.forEach(function (id) {
        removeOverlay(id);
      });
      return ids.length;
    },
    simulateHlmExitDragRelease: function (overlayId, newPrice) {
      const oid = String(overlayId || "");
      const rec = overlayRegistry.get(oid);
      if (!rec || !rec.payload) return { ok: false, reason: "overlay_missing" };
      if (!dragState || dragState.overlayId !== oid) {
        const down = window.chartApi.simulateHlmExitPointerDown(oid);
        if (!down.ok || !down.drag_started) return { ok: false, reason: "pointer_down_failed", down: down };
      }
      const ch = document.getElementById("chart");
      const handle = hlmExitHandlePlotXY(rec.payload);
      if (!handle || !ch) return { ok: false, reason: "no_handle" };
      const rect = ch.getBoundingClientRect();
      const y1 = newPrice != null ? yOf(Number(newPrice)) : handle.y;
      onPointerMove(
        makeFakePointer({
          clientX: rect.left + handle.x,
          clientY: rect.top + (y1 != null ? y1 : handle.y),
          pointerId: 901,
          button: 0,
        })
      );
      onPointerUp(
        makeFakePointer({
          clientX: rect.left + handle.x,
          clientY: rect.top + (y1 != null ? y1 : handle.y),
          pointerId: 901,
          button: 0,
        })
      );
      return {
        ok: true,
        overlay_id: oid,
        price: rec.payload.price,
        kind: hlmExitKind(rec.payload),
      };
    },
    simulateUserDrawingDragMove: function (overlayId, newPrice) {
      const oid = String(overlayId || "");
      const rec = overlayRegistry.get(oid);
      if (!rec || !rec.payload) return { ok: false, reason: "overlay_missing" };
      const ch = document.getElementById("chart");
      if (!ch) return { ok: false, reason: "no_chart" };
      const handle =
        hlmExitHandlePlotXY(rec.payload) ||
        (rec.payload.price != null ? { x: ch.clientWidth / 2, y: yOf(Number(rec.payload.price)) } : null);
      if (!handle) return { ok: false, reason: "no_handle" };
      const rect = ch.getBoundingClientRect();
      const cx = rect.left + handle.x;
      const y0 = rect.top + handle.y;
      if (!dragState || dragState.overlayId !== oid) {
        onPointerDown(
          makeFakePointer({ clientX: cx, clientY: y0, pointerId: 903, button: 0 })
        );
      }
      const y1 = newPrice != null ? yOf(Number(newPrice)) : handle.y;
      const cy1 = rect.top + (y1 != null ? y1 : handle.y);
      onPointerMove(makeFakePointer({ clientX: cx, clientY: cy1, pointerId: 903, button: 0 }));
      return { ok: true, overlay_id: oid, price: rec.payload.price };
    },
    simulateUserDrawingDragRelease: function (overlayId, newPrice) {
      const oid = String(overlayId || "");
      const rec = overlayRegistry.get(oid);
      if (!rec || !rec.payload) return { ok: false, reason: "overlay_missing" };
      const p = rec.payload;
      const ch = document.getElementById("chart");
      if (!ch) return { ok: false, reason: "no_chart" };
      const handle = hlmExitHandlePlotXY(p) || (p.price != null ? { x: ch.clientWidth / 2, y: yOf(Number(p.price)) } : null);
      if (!handle) return { ok: false, reason: "no_handle" };
      const rect = ch.getBoundingClientRect();
      const cx = rect.left + handle.x;
      const y0 = rect.top + handle.y;
      onPointerDown(
        makeFakePointer({ clientX: cx, clientY: y0, pointerId: 902, button: 0 })
      );
      const y1 = newPrice != null ? yOf(Number(newPrice)) : handle.y;
      const cy1 = rect.top + (y1 != null ? y1 : handle.y);
      onPointerMove(makeFakePointer({ clientX: cx, clientY: cy1, pointerId: 902, button: 0 }));
      onPointerUp(makeFakePointer({ clientX: cx, clientY: cy1, pointerId: 902, button: 0 }));
      return { ok: true, overlay_id: oid, price: p.price, hedge_action: (p.metadata || {}).hedge_action };
    },
    hlmExitOverlaySummary: function () {
      const rows = [];
      overlayRegistry.forEach(function (rec) {
        const p = rec.payload;
        if (!p || !isHlmExitOverlay(p)) return;
        rows.push({
          id: rec.id || p.id,
          kind: hlmExitKind(p),
          price: p.price,
          draggable: (p.metadata && p.metadata.draggable) !== false,
        });
      });
      return rows;
    },
    hlmExitDragCoords: function (kindKey, endPrice) {
      const kind = String(kindKey || "").toLowerCase().replace(/\s+/g, "_");
      let mapKind = kind;
      if (kind.indexOf("long") >= 0 && kind.indexOf("tp") >= 0) mapKind = "long_tp";
      else if (kind.indexOf("short") >= 0 && kind.indexOf("tp") >= 0) mapKind = "short_tp";
      else if (kind.indexOf("short") >= 0 && kind.indexOf("sl") >= 0) mapKind = "short_sl";
      else if (kind.indexOf("long") >= 0 && kind.indexOf("sl") >= 0) mapKind = "long_sl";
      else if (kind.indexOf("break") >= 0 || kind === "be" || kind.indexOf("combined") >= 0) {
        mapKind = "combined_be";
      }
      let handle = null;
      overlayRegistry.forEach(function (rec) {
        const p = rec.payload;
        if (!isHlmExitOverlay(p)) return;
        if (hlmExitKind(p) !== mapKind) return;
        handle = hlmExitHandlePlotXY(p);
      });
      const y1 = endPrice != null ? yOf(Number(endPrice)) : null;
      const ch = document.getElementById("chart");
      const h = ch ? ch.clientHeight : 0;
      if (!handle || handle.x == null || handle.y == null) {
        return { ok: false, kind: mapKind, h: h };
      }
      const ok =
        y1 != null &&
        !Number.isNaN(y1) &&
        handle.y >= 0 &&
        handle.y <= h &&
        y1 >= 0 &&
        y1 <= h;
      return {
        ok: ok,
        kind: mapKind,
        x: handle.x,
        y0: handle.y,
        y1: y1,
        h: h,
        vis: getVisiblePriceRange(),
      };
    },
    focusPriceRange: function (lo, hi) {
      const ok = applyFocusedPriceRange(lo, hi);
      if (!ok) return false;
      layoutOverlays();
      updateSelectedLine();
      return true;
    },
    stabilizePriceScaleForDrag: function () {
      if (dragState) return false;
      const vis = getVisiblePriceRange();
      if (!vis) return false;
      return applyFocusedPriceRange(vis.from, vis.to);
    },
    setVisibleTimeRange: setVisibleTimeRange,
    focusOnTime: focusOnTime,
    setFollowLive: setFollowLive,
    setReplayViewLock: setReplayViewLock,
    clearReplayViewLock: clearReplayViewLock,
    enforceReplayViewLock: enforceReplayViewLock,
    debugInfo: debugInfo,
    stochLogicalSnapshot: function () {
      if (!oscChart || !lowerVisible) return { lowerVisible: false };
      try {
        const ml = chart ? chart.timeScale().getVisibleLogicalRange() : null;
        const sl = oscChart.timeScale().getVisibleLogicalRange();
        return {
          lowerVisible: true,
          mainLogical: ml,
          stochLogical: sl,
          parity: !!(ml && sl && sameLogical(ml, sl)),
        };
      } catch (err) {
        return { lowerVisible: true, err: String(err) };
      }
    },
  };

  const OpiRuntimeTrace = (function () {
    const MAX = 100;
    let enabled = false;
    const ring = [];
    let lastSyncLogAt = 0;
    function barSummary() {
      if (!window.OpiPane || !OpiPane.debugTraceState) return {};
      return OpiPane.debugTraceState();
    }
    function logicalSnap() {
      try {
        const d = debugInfo();
        const o = d.opiLogical || {};
        const m = o.main;
        const c = o.charts && o.charts.opi_total;
        return {
          baseTimesLen: o.baseTimesLen,
          payloadCount: d.payloadCount,
          mainFrom: m && m.from,
          mainTo: m && m.to,
          opiFrom: c && c.from,
          opiTo: c && c.to,
          dFrom: m && c ? +(c.from - m.from).toFixed(4) : null,
          visibleTime: d.visibleTime,
        };
      } catch (err) {
        return { err: String(err) };
      }
    }
    function push(event, extra) {
      if (!enabled) return;
      ring.push(Object.assign({
        t: new Date().toISOString(),
        layer: "iframe",
        event: event,
        logical: logicalSnap(),
        bars: barSummary(),
      }, extra || {}));
      while (ring.length > MAX) ring.shift();
    }
    return {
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
      peek: function () {
        return { logical: logicalSnap(), bars: barSummary() };
      },
      isEnabled: function () {
        return enabled;
      },
      noteSync: function (immediate, reason) {
        const now = Date.now();
        if (now - lastSyncLogAt < 250) return;
        lastSyncLogAt = now;
        push("syncOpiFromMain", { immediate: !!immediate, reason: reason || null });
      },
      _push: push,
      logicalSnap: logicalSnap,
    };
  })();
  window.OpiRuntimeTrace = OpiRuntimeTrace;

  window.addEventListener("DOMContentLoaded", function () {
    initChart();
    connectBridge();
  });
})();
