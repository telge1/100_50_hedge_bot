/**
 * Pure LIVE chart ↔ preview sync helpers (browser + node:test).
 */
(function (root, factory) {
  var mod = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = mod;
  }
  root.HlmLiveChartSyncLogic = mod;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  function pricesNearlyEqual(a, b) {
    var x = Number(a);
    var y = Number(b);
    if (!Number.isFinite(x) || !Number.isFinite(y)) {
      return String(a) === String(b);
    }
    var scale = Math.max(Math.abs(x), Math.abs(y), 1);
    return Math.abs(x - y) <= scale * 1e-6 + 1e-12;
  }

  function createLivePreviewDragSession(input) {
    input = input || {};
    var visible = input.original_visible_chart_price;
    var auth = input.authoritative_preview_price;
    var corrected = input.corrected_chart_price != null ? input.corrected_chart_price : visible;
    if (auth != null && !pricesNearlyEqual(visible, auth)) {
      corrected = Number(auth);
    }
    return {
      pointer_session_key: String(input.pointer_session_key || ""),
      original_visible_chart_price: visible,
      authoritative_preview_price: auth,
      corrected_chart_price: corrected,
      preview_revision: input.preview_revision,
      setup_reset_epoch: input.setup_reset_epoch != null ? String(input.setup_reset_epoch) : null,
      hedge_action: input.hedge_action || null,
      drawing_id: input.drawing_id || null,
      primary_side: input.primary_side || null,
    };
  }

  /**
   * Block no-move release that would commit pre-realign stale iframe geometry.
   */
  function assessStaleNoMoveDragRelease(opts) {
    opts = opts || {};
    var releasePrice = opts.release_price;
    var auth = opts.authoritative_preview_price;
    var session = opts.session || {};
    var origVisible = session.original_visible_chart_price;
    if (origVisible == null || auth == null || releasePrice == null) {
      return { block: false };
    }
    if (
      pricesNearlyEqual(releasePrice, origVisible) &&
      !pricesNearlyEqual(auth, origVisible)
    ) {
      return {
        block: true,
        reason: "stale_no_move_from_original_visible",
        revert_price: String(auth),
        original_visible_chart_price: origVisible,
        authoritative_preview_price: auth,
        release_price: releasePrice,
      };
    }
    return { block: false };
  }

  function previewDocFromAssignBody(body) {
    return body && body.preview ? body.preview : null;
  }

  function revisionFromAssignBody(body) {
    var prev = previewDocFromAssignBody(body);
    if (body && body.preview_revision != null) return body.preview_revision;
    return prev && prev.revision != null ? prev.revision : null;
  }

  /**
   * Guards before chart patch / global preview mutation on chart-assign responses.
   */
  function shouldAcceptChartAssignResponse(body, ctx, clientState) {
    ctx = ctx || {};
    clientState = clientState || {};
    if (!body || body.ok === false) {
      return { accept: false, reason: "response_not_ok" };
    }
    if (typeof clientState.livePreviewResponseStale === "function") {
      var sym = String(
        (previewDocFromAssignBody(body) || {}).symbol || ctx.symbol || ""
      ).toUpperCase();
      if (clientState.livePreviewResponseStale(sym, body)) {
        return { accept: false, reason: "stale_preview_revision_or_identity" };
      }
    }
    var prev = previewDocFromAssignBody(body);
    var respEpoch =
      (prev && prev.setup_reset_epoch) || body.setup_reset_epoch || null;
    var reqEpoch = ctx.setup_reset_epoch != null ? String(ctx.setup_reset_epoch) : null;
    var clientEpoch =
      clientState.setup_reset_epoch != null ? String(clientState.setup_reset_epoch) : null;
    if (reqEpoch && respEpoch && reqEpoch !== String(respEpoch)) {
      return { accept: false, reason: "setup_reset_epoch_request_mismatch" };
    }
    if (clientEpoch && respEpoch && clientEpoch !== String(respEpoch)) {
      return { accept: false, reason: "setup_reset_epoch_client_mismatch" };
    }
    return { accept: true };
  }

  /**
   * Same-generation overlay responses: only apply the latest dispatched sequence.
   */
  function overlayPaneSequenceScope(paneId, sym, timeframe) {
    return (
      String(sym || "").toUpperCase() +
      "|" +
      String(paneId || "") +
      "|" +
      String(timeframe || "")
    );
  }

  function decideOverlayResponseApply(opts) {
    opts = opts || {};
    var fetchGen = opts.fetch_generation;
    var currentGen = opts.current_fetch_generation;
    if (fetchGen != null && currentGen != null && fetchGen !== currentGen) {
      return {
        apply: false,
        reason: "stale_fetch_generation",
        schedule_catchup: true,
      };
    }
    var symClear = opts.symbol_clear_generation;
    var currentSymClear = opts.current_symbol_clear_generation;
    if (symClear != null && currentSymClear != null && symClear !== currentSymClear) {
      return { apply: false, reason: "stale_symbol_clear_generation" };
    }
    var reqSeq = opts.request_sequence;
    var lastApplied = opts.last_applied_sequence || 0;
    var latestDispatched = opts.latest_dispatched_sequence || 0;
    if (reqSeq != null && reqSeq < lastApplied) {
      return { apply: false, reason: "stale_request_sequence" };
    }
    if (reqSeq != null && reqSeq < latestDispatched && lastApplied >= latestDispatched) {
      return { apply: false, reason: "superseded_by_newer_dispatch" };
    }
    return { apply: true, next_applied_sequence: reqSeq != null ? reqSeq : lastApplied };
  }

  return {
    pricesNearlyEqual: pricesNearlyEqual,
    createLivePreviewDragSession: createLivePreviewDragSession,
    assessStaleNoMoveDragRelease: assessStaleNoMoveDragRelease,
    shouldAcceptChartAssignResponse: shouldAcceptChartAssignResponse,
    overlayPaneSequenceScope: overlayPaneSequenceScope,
    decideOverlayResponseApply: decideOverlayResponseApply,
    revisionFromAssignBody: revisionFromAssignBody,
    previewDocFromAssignBody: previewDocFromAssignBody,
  };
});