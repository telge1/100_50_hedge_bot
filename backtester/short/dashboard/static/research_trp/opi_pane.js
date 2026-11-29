/* Orderflow Price Impact — single combined chart (Variant B), logical sync only. */
(function (root) {
  "use strict";

  var main = null;
  var opiChart = null;
  var alignCandle = null;
  var baseLine = null;
  var sTotal = null;
  var sDelta = null;
  var sPrice = null;
  var baseTimes = [];
  var lock = false;
  var bars = [];
  var byTime = {};
  var meta = {};
  var rafId = 0;
  var scaleWidth = 84;
  var paintedOnBase = false;

  function $(id) {
    return document.getElementById(id);
  }

  function num(v) {
    var n = Number(v);
    return Number.isFinite(n) ? n : null;
  }

  function compact(v) {
    var n = Number(v);
    if (!Number.isFinite(n)) return "–";
    var sign = n < 0 ? "−" : "";
    var a = Math.abs(n);
    if (a >= 1e6) return sign + (a / 1e6).toFixed(2) + " Mio";
    if (a >= 1e3) return sign + (a / 1e3).toFixed(1) + "k";
    return sign + a.toFixed(0);
  }

  function mainTimeScaleOpts() {
    if (!main) return null;
    try {
      return main.timeScale().options();
    } catch (err) {
      return null;
    }
  }

  function combinedOpts(el) {
    var ro = 0;
    var bs = 7;
    var tsOpt = mainTimeScaleOpts();
    if (tsOpt) {
      if (tsOpt.rightOffset != null) ro = tsOpt.rightOffset;
      if (tsOpt.barSpacing != null) bs = tsOpt.barSpacing;
    }
    return {
      layout: { background: { color: "#131722" }, textColor: "#d1d4dc", fontFamily: "Inter, system-ui, sans-serif" },
      grid: { vertLines: { color: "#1e222d" }, horzLines: { color: "#1e222d" } },
      leftPriceScale: {
        visible: false,
        autoScale: true,
        minimumWidth: 0,
        borderVisible: false,
        scaleMargins: { top: 0.55, bottom: 0.05 },
      },
      rightPriceScale: {
        visible: true,
        borderColor: "#2a2e39",
        autoScale: true,
        minimumWidth: scaleWidth,
        scaleMargins: { top: 0.08, bottom: 0.42 },
      },
      timeScale: {
        borderColor: "#2a2e39",
        timeVisible: false,
        secondsVisible: false,
        visible: false,
        rightOffset: ro,
        barSpacing: bs,
        minBarSpacing: 2,
      },
      crosshair: { mode: 0 },
      handleScroll: false,
      handleScale: false,
      width: Math.max(el.clientWidth || 0, 16),
      height: Math.max(el.clientHeight || 0, 16),
    };
  }

  function applyTimeScaleOpts(opt) {
    if (!opiChart || !opt) return;
    try {
      opiChart.timeScale().applyOptions({
        barSpacing: opt.barSpacing,
        rightOffset: opt.rightOffset,
      });
    } catch (err) { /* ignore */ }
  }

  function matchPlotWidth() {
    if (!main || !opiChart) return;
    var w = scaleWidth;
    try {
      var live = main.priceScale("right").width();
      if (live >= 40) w = Math.round(live);
    } catch (err) { /* keep */ }
    try {
      opiChart.applyOptions({
        leftPriceScale: { visible: false, minimumWidth: 0 },
        rightPriceScale: { minimumWidth: w },
      });
    } catch (err2) { /* ignore */ }
  }

  function ensureOpiChart() {
    var el = $("opi-combined");
    if (!el || typeof LightweightCharts === "undefined") return null;
    if (opiChart) return opiChart;
    opiChart = LightweightCharts.createChart(el, combinedOpts(el));
    alignCandle = opiChart.addCandlestickSeries({
      visible: false,
      priceScaleId: "left",
      upColor: "rgba(0,0,0,0)",
      downColor: "rgba(0,0,0,0)",
      borderVisible: false,
      wickVisible: false,
    });
    baseLine = opiChart.addLineSeries({
      visible: false,
      color: "rgba(0,0,0,0)",
      priceScaleId: "left",
      autoscaleInfoProvider: function () {
        return { priceRange: { minValue: 0, maxValue: 1 } };
      },
    });
  sTotal = opiChart.addHistogramSeries({
      priceScaleId: "right",
      priceFormat: opiFormat(),
      priceLineVisible: false,
      lastValueVisible: false,
    });
    sDelta = opiChart.addHistogramSeries({
      priceScaleId: "left",
      priceFormat: moneyFormat(),
      priceLineVisible: false,
      lastValueVisible: false,
    });
    sPrice = opiChart.addLineSeries({
      priceScaleId: "right",
      color: "#c9a227",
      lineWidth: 2,
      priceFormat: pctFormat(),
      priceLineVisible: false,
      lastValueVisible: false,
    });
    opiChart.subscribeCrosshairMove(function (param) {
      hoverTime(param && param.time != null ? Number(param.time) : null);
    });
    return opiChart;
  }

  function pushBase() {
    if (!opiChart || !baseTimes.length) return;
    var tsOpt = mainTimeScaleOpts();
    if (tsOpt) applyTimeScaleOpts(tsOpt);
    var data = [];
    var candles = [];
    for (var i = 0; i < baseTimes.length; i++) {
      data.push({ time: baseTimes[i] });
      candles.push({ time: baseTimes[i], open: 1, high: 1, low: 1, close: 1 });
    }
    try { alignCandle.setData(candles); } catch (e1) {}
    try { baseLine.setData(data); } catch (e2) {}
  }

  function opiTotalPoint(bar) {
    if (!bar || bar.opi_total == null) return { time: bar.time };
    var v = num(bar.opi_total);
    if (v == null) return { time: bar.time };
    return { time: bar.time, value: v, color: v >= 0 ? "#5b8def" : "#f0616d" };
  }

  function deltaPoint(bar) {
    if (!bar || bar.delta_usdt == null) return { time: bar.time };
    var v = num(bar.delta_usdt);
    if (v == null) return { time: bar.time };
    return { time: bar.time, value: v, color: v >= 0 ? "#3dcc91" : "#f0616d" };
  }

  function pricePoint(bar) {
    if (!bar || bar.price_change_pct == null) return { time: bar.time };
    var v = num(bar.price_change_pct);
    if (v == null) return { time: bar.time };
    return { time: bar.time, value: v };
  }

  function project(mapFn) {
    if (!baseTimes.length) {
      var loose = [];
      for (var i = 0; i < bars.length; i++) loose.push(mapFn(bars[i]));
      return loose;
    }
    var out = [];
    for (var k = 0; k < baseTimes.length; k++) {
      var t = baseTimes[k];
      var bar = byTime[t];
      if (bar) out.push(mapFn(bar));
      else out.push({ time: t });
    }
    return out;
  }

  function opiFormat() {
    return {
      type: "custom",
      formatter: function (p) {
        var v = Number(p);
        if (!Number.isFinite(v)) return "–";
        return (v >= 0 ? "" : "−") + Math.abs(v).toFixed(3) + " %/M";
      },
      minMove: 0.001,
    };
  }

  function pctFormat() {
    return {
      type: "custom",
      formatter: function (p) {
        var v = Number(p);
        if (!Number.isFinite(v)) return "–";
        return (v >= 0 ? "+" : "") + v.toFixed(3) + "%";
      },
      minMove: 0.001,
    };
  }

  function moneyFormat() {
    return {
      type: "custom",
      formatter: function (p) { return compact(p); },
      minMove: 0.01,
    };
  }

  function hasSeriesValues() {
    for (var i = 0; i < bars.length; i++) {
      var b = bars[i];
      if (!b) continue;
      if (b.opi_total != null || b.delta_usdt != null || b.price_change_pct != null) return true;
    }
    return false;
  }

  function paintSeries() {
    if (!ensureOpiChart()) return false;
    if (!sTotal || !sDelta || !sPrice) return false;
    var total;
    var delta;
    var price;
    if (baseTimes.length) {
      total = project(opiTotalPoint);
      delta = project(deltaPoint);
      price = project(pricePoint);
    } else if (bars.length) {
      total = [];
      delta = [];
      price = [];
      for (var i = 0; i < bars.length; i++) {
        total.push(opiTotalPoint(bars[i]));
        delta.push(deltaPoint(bars[i]));
        price.push(pricePoint(bars[i]));
      }
    } else {
      return false;
    }
    try { sTotal.setData(total); } catch (e1) {}
    try { sDelta.setData(delta); } catch (e2) {}
    try { sPrice.setData(price); } catch (e3) {}
    return true;
  }

  function paintAll() {
    if (!opiChart && !ensureOpiChart()) return;
    if (baseTimes.length) pushBase();
    if (!paintSeries()) return;
    if (main && baseTimes.length) applySync(true);
  }

  function apply(payload) {
    bars = (payload && payload.bars) || [];
    meta = {
      window_minutes: payload && payload.window_minutes,
      symbol: payload && payload.symbol,
      timeframe: payload && payload.timeframe,
    };
    byTime = {};
    bars.forEach(function (b) { byTime[Number(b.time)] = b; });
    var stack = $("opi-stack");
    var app = $("app");
    var visible = bars.length > 0 && hasSeriesValues();
    if (stack) stack.hidden = !visible;
    if (app) app.classList.toggle("opi-open", visible);
    if (visible) {
      ensureOpiChart();
      paintAll();
    } else if (bars.length && !hasSeriesValues()) {
      setError("OPI – keine messbaren Werte in diesem Zeitfenster");
    }
    paintedOnBase = baseTimes.length > 0 && visible;
    alignHosts();
    resize();
    if (baseTimes.length) {
      applySync(true);
    }
  }

  function clear() {
    bars = [];
    byTime = {};
    meta = {};
    baseTimes = [];
    paintedOnBase = false;
    var stack = $("opi-stack");
    if (stack) stack.hidden = true;
    var app = $("app");
    if (app) app.classList.remove("opi-open");
    var tip = $("opi-tooltip");
    if (tip) tip.hidden = true;
    if (sTotal) try { sTotal.setData([]); } catch (e1) {}
    if (sDelta) try { sDelta.setData([]); } catch (e2) {}
    if (sPrice) try { sPrice.setData([]); } catch (e3) {}
  }

  function alignHosts() {
    var chartEl = $("chart");
    var stack = $("opi-stack");
    if (!chartEl || !stack) return;
    var c = chartEl.getBoundingClientRect();
    var s = stack.getBoundingClientRect();
    var left = Math.max(0, Math.round(c.left - s.left));
    var right = Math.max(0, Math.round(s.right - c.right));
    stack.style.paddingLeft = left ? left + "px" : "";
    stack.style.paddingRight = right ? right + "px" : "";
  }

  function sameLogical(a, b) {
    return !!(a && b && Math.abs(Number(a.from) - Number(b.from)) < 0.05
      && Math.abs(Number(a.to) - Number(b.to)) < 0.05);
  }

  function applySync(matchScaleNow) {
    if (!main || !opiChart || lock || baseTimes.length < 1) return;
    var tsOpt = mainTimeScaleOpts();
    var logRange = null;
    try { logRange = main.timeScale().getVisibleLogicalRange(); } catch (err) { logRange = null; }
    if (!logRange || logRange.from == null || logRange.to == null) return;
    lock = true;
    try {
      if (matchScaleNow) matchPlotWidth();
      applyTimeScaleOpts(tsOpt);
      var cur = null;
      try { cur = opiChart.timeScale().getVisibleLogicalRange(); } catch (e1) { cur = null; }
      if (!sameLogical(cur, logRange)) {
        try {
          opiChart.timeScale().setVisibleLogicalRange({
            from: logRange.from,
            to: logRange.to,
          });
        } catch (e2) { /* no points yet */ }
      }
    } finally {
      lock = false;
    }
  }

  function combinedLogical() {
    if (!opiChart) return null;
    try { return opiChart.timeScale().getVisibleLogicalRange(); } catch (err) { return null; }
  }

  function debugLogicalRanges() {
    if (!main) return null;
    var out = { charts: {}, baseTimesLen: baseTimes.length, variant: "p1s_single_chart" };
    try { out.main = main.timeScale().getVisibleLogicalRange(); } catch (err) { out.main = null; }
    try {
      var opt = main.timeScale().options();
      out.mainBarSpacing = opt && opt.barSpacing;
      out.mainRightOffset = opt && opt.rightOffset;
    } catch (err2) { /* ignore */ }
    var combined = combinedLogical();
    var tsOpt = null;
    if (opiChart) {
      try { tsOpt = opiChart.timeScale().options(); } catch (e3) { tsOpt = null; }
    }
    ["opi_total", "delta", "price"].forEach(function (key) {
      out.charts[key] = combined;
      if (tsOpt) {
        out.charts[key + "_barSpacing"] = tsOpt.barSpacing;
        out.charts[key + "_rightOffset"] = tsOpt.rightOffset;
      }
    });
    return out;
  }

  function resize() {
    alignHosts();
    if (!opiChart) return;
    var host = $("opi-combined");
    if (!host || host.clientWidth < 16 || host.clientHeight < 16) return;
    opiChart.applyOptions({
      width: Math.max(host.clientWidth, 16),
      height: Math.max(host.clientHeight, 16),
    });
    matchPlotWidth();
  }

  function sync(range, immediate) {
    if (!main || baseTimes.length < 1) return;
    if (immediate) {
      if (rafId) {
        cancelAnimationFrame(rafId);
        rafId = 0;
      }
      applySync(true);
      return;
    }
    if (rafId) return;
    rafId = requestAnimationFrame(function () {
      rafId = 0;
      applySync(false);
    });
  }

  function setTimeBase(times) {
    var next = [];
    var last = null;
    (times || []).forEach(function (t) {
      var n = Number(t);
      if (!Number.isFinite(n) || (last != null && n <= last)) return;
      last = n;
      next.push(n);
    });
    if (
      next.length === baseTimes.length
      && next.length
      && next[0] === baseTimes[0]
      && next[next.length - 1] === baseTimes[baseTimes.length - 1]
      && paintedOnBase
    ) {
      if (bars.length) {
        ensureOpiChart();
        paintAll();
      }
      return;
    }
    baseTimes = next;
    if (bars.length) {
      ensureOpiChart();
      paintAll();
      paintedOnBase = baseTimes.length > 0;
    } else if (opiChart) {
      pushBase();
    }
    sync(null, true);
  }

  function setError(text) {
    var el = $("opi-error");
    if (!text) {
      if (el) {
        el.hidden = true;
        el.textContent = "";
      }
      return;
    }
    if (el) {
      el.hidden = false;
      el.textContent = text;
    }
    var stack = $("opi-stack");
    if (stack) stack.hidden = false;
  }

  function hoverTime(unix) {
    var tip = $("opi-tooltip");
    if (!tip) return;
    var bar = unix == null ? null : byTime[unix];
    if (!bar) {
      tip.hidden = true;
      return;
    }
    var lines = [];
    lines.push("OPI · " + (meta.window_minutes || bar.window_minutes || "?") + " min");
    if (bar.status) lines.push(bar.status + (bar.quality && bar.quality !== "ok" ? " · " + bar.quality : ""));
    if (bar.buy_usdt != null) {
      lines.push("Buy " + compact(bar.buy_usdt) + " USDT");
      lines.push("Sell " + compact(bar.sell_usdt) + " USDT");
      lines.push("Total " + compact(bar.total_usdt) + " USDT");
      lines.push("Delta " + compact(bar.delta_usdt) + " USDT");
    }
    if (bar.price_change_pct != null) {
      lines.push("Preisänderung " + bar.price_change_pct + " %");
    }
    if (bar.opi_total != null) lines.push("OPI Total " + bar.opi_total + " % pro 1M USDT Vol");
    if (bar.opi_delta != null) lines.push("OPI Delta " + bar.opi_delta + " % pro 1M USDT |Delta|");
    tip.textContent = lines.join("\n");
    tip.hidden = false;
  }

  function attach(chart) {
    main = chart;
  }

  function debugPlotAlignment(anchorTimes) {
    if (!main || !opiChart) return { ok: false, err: "no_charts" };
    var mainWr = $("chart");
    var opiWr = $("opi-combined");
    var mRect = mainWr ? mainWr.getBoundingClientRect() : null;
    var oRect = opiWr ? opiWr.getBoundingClientRect() : null;
    var mainRs = null;
    var opiRs = null;
    try { mainRs = main.priceScale("right").width(); } catch (e1) {}
    try { opiRs = opiChart.priceScale("right").width(); } catch (e2) {}
    var out = {
      mainPlotRightWidth: mainRs,
      opiPlotRightWidth: opiRs,
      stackPaddingLeft: ($("opi-stack") && $("opi-stack").style.paddingLeft) || "",
      stackPaddingRight: ($("opi-stack") && $("opi-stack").style.paddingRight) || "",
      anchors: [],
    };
    (anchorTimes || []).forEach(function (t) {
      var unix = Number(t);
      var mx = null;
      var ox = null;
      try { mx = main.timeScale().timeToCoordinate(unix); } catch (e3) {}
      try { ox = opiChart.timeScale().timeToCoordinate(unix); } catch (e4) {}
      var dx = mx != null && ox != null ? +(ox - mx).toFixed(3) : null;
      out.anchors.push({ time: unix, mainX: mx, opiX: ox, deltaX: dx, ok: dx != null && Math.abs(dx) <= 2 });
    });
    out.ok = out.anchors.length && out.anchors.every(function (a) { return a.ok; });
    return out;
  }

  root.OpiPane = {
    attach: attach,
    apply: apply,
    clear: clear,
    resize: resize,
    sync: sync,
    setTimeBase: setTimeBase,
    setError: setError,
    hoverTime: hoverTime,
    debugLogicalRanges: debugLogicalRanges,
    debugPlotAlignment: debugPlotAlignment,
  };
})(typeof window !== "undefined" ? window : globalThis);