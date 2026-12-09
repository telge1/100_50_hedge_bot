/**
 * P6D — productive research_charts.html pointer trace (TRP iframe).
 */
(function (g) {
  g.__P6D_POINTER_TRACE = [];
  g.__p6dDrawingEvents = [];

  function trace(stage, detail) {
    const row = Object.assign({ ts: Date.now(), stage: stage }, detail || {});
    g.__P6D_POINTER_TRACE.push(row);
    if (g.__P6D_POINTER_TRACE.length > 120) g.__P6D_POINTER_TRACE.shift();
  }

  function trpIframe() {
    return document.querySelector(".trp-pane iframe");
  }

  g.__p6dRegistryKinds = function () {
    const fr = trpIframe();
    const w = fr && fr.contentWindow;
    if (!w || !w.chartApi || !w.chartApi.countHlmExitKind) return null;
    return {
      hedge_open_real: w.chartApi.countHlmExitKind("hedge_open_real"),
      hedge_close_25_real: w.chartApi.countHlmExitKind("hedge_close_25_real"),
      re_hedge_real: w.chartApi.countHlmExitKind("re_hedge_real"),
    };
  };

  g.__p6dWrapTrpBridge = function () {
    const fr = trpIframe();
    const w = fr && fr.contentWindow;
    if (!w || !w.bridge || typeof w.bridge.on_drawing_event !== "function") return false;
    if (w.__p6dBridgeWrapped && w.__p6dWrappedBridgeRef === w.bridge) return true;
    w.__p6dBridgeWrapped = true;
    w.__p6dWrappedBridgeRef = w.bridge;
    const orig = w.bridge.on_drawing_event;
    w.bridge.on_drawing_event = function (blob) {
      let data;
      try {
        data = typeof blob === "string" ? JSON.parse(blob) : blob;
      } catch (e) {
        data = null;
      }
      if (data && (data.type === "drag_start" || data.type === "drag_move" || data.type === "drag")) {
        const evt = JSON.parse(JSON.stringify(data));
        g.__p6dDrawingEvents.push(evt);
        if (g.__p6dDrawingEvents.length > 80) g.__p6dDrawingEvents.shift();
        trace("chart_emit_" + data.type, {
          overlay_id: data.overlay_id,
          price: data.price,
          metadata: data.metadata,
          kinds: g.__p6dRegistryKinds(),
        });
      }
      if (typeof orig === "function") return orig.apply(this, arguments);
      if (typeof w.__HLM_PANE_DRAWING_DISPATCH === "function") {
        return w.__HLM_PANE_DRAWING_DISPATCH(blob);
      }
    };
    w.evalPriceToChartXY = function (targetPrice) {
      const ch = document.getElementById("chart");
      const series = window.chartApi && window.chartApi.getCandleSeries();
      if (!ch || !series) return null;
      let bestY = Math.floor(ch.clientHeight / 2);
      let bestD = 1e9;
      for (let y = 8; y < ch.clientHeight - 8; y += 2) {
        const pr = series.coordinateToPrice(y);
        if (pr == null) continue;
        const d = Math.abs(Number(pr) - Number(targetPrice));
        if (d < bestD) {
          bestD = d;
          bestY = y;
        }
      }
      const px = series.coordinateToPrice(bestY);
      return {
        x: Math.floor(ch.clientWidth * 0.55),
        y: bestY,
        mapped_price: px,
        target: targetPrice,
        delta: px != null ? Math.abs(Number(px) - Number(targetPrice)) : null,
      };
    };
    trace("bridge_wrapped", { kinds: g.__p6dRegistryKinds() });
    return true;
  };
})(typeof window !== "undefined" ? window : globalThis);