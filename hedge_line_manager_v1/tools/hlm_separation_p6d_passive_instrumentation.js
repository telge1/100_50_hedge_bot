/**
 * P6D passive observers — no bridge handler replacement.
 */
(function (g) {
  g.__P6D_POINTER_TRACE = [];
  g.__p6dDrawingEvents = [];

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

  g.__researchReadPaneBridgeState = function () {
    const fr = trpIframe();
    const w = fr && fr.contentWindow;
    if (!w || !w.bridge) return { ok: false, reason: "no_iframe_bridge" };
    const od = w.bridge.on_drawing_event;
    return {
      ok: true,
      bridge_generation: w.__HLM_PANE_BRIDGE_GENERATION != null ? w.__HLM_PANE_BRIDGE_GENERATION : null,
      pane_id: w.__HLM_PANE_BRIDGE_PANE_ID || null,
      has_dispatch: typeof w.__HLM_PANE_DRAWING_DISPATCH === "function",
      on_drawing_event_name: od && od.name ? od.name : null,
      on_drawing_event_hash: od ? String(od).slice(0, 120) : null,
      bridge_wrapped_e2e: !!(w.__p6dBridgeWrapped && w.__p6dWrappedBridgeRef === w.bridge),
    };
  };
})(typeof window !== "undefined" ? window : globalThis);