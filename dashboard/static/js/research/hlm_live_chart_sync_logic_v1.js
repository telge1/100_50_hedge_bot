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

  var _dragSessionNonceSeq = 0;

  function allocateDragSessionNonce() {
    _dragSessionNonceSeq += 1;
    return _dragSessionNonceSeq;
  }

  function createLivePreviewDragSession(input) {
    input = input || {};
    var visible = input.original_visible_chart_price;
    var auth = input.authoritative_preview_price;
    var corrected = input.corrected_chart_price != null ? input.corrected_chart_price : visible;
    if (auth != null && !pricesNearlyEqual(visible, auth)) {
      corrected = Number(auth);
    }
    var baseline = input.movement_baseline_price != null ? input.movement_baseline_price : corrected;
    return {
      pointer_session_key: String(input.pointer_session_key || ""),
      session_nonce: input.session_nonce != null ? Number(input.session_nonce) : allocateDragSessionNonce(),
      status: "active",
      original_visible_chart_price: visible,
      authoritative_preview_price: auth,
      corrected_chart_price: corrected,
      movement_baseline_price: baseline,
      operator_pointer_moved: false,
      preview_revision: input.preview_revision,
      setup_reset_epoch: input.setup_reset_epoch != null ? String(input.setup_reset_epoch) : null,
      hedge_action: input.hedge_action || null,
      drawing_id: input.drawing_id || null,
      primary_side: input.primary_side || null,
    };
  }

  /**
   * Record operator pointer movement from chart drag_move (not programmatic patches).
   */
  function noteOperatorDragMoveOnSession(session, movePrice, tickEqualFn) {
    if (!session || session.status !== "active") return session;
    if (movePrice == null || session.movement_baseline_price == null) return session;
    var eq = typeof tickEqualFn === "function" ? tickEqualFn : pricesNearlyEqual;
    if (!eq(movePrice, session.movement_baseline_price)) {
      session.operator_pointer_moved = true;
    }
    return session;
  }

  function operatorMovementDetected(session, releasePrice, tickEqualFn) {
    if (!session) return false;
    if (session.operator_pointer_moved === true) return true;
    if (releasePrice == null || session.movement_baseline_price == null) return false;
    var eq = typeof tickEqualFn === "function" ? tickEqualFn : pricesNearlyEqual;
    return !eq(releasePrice, session.movement_baseline_price);
  }

  function sessionsMatchForRelease(session, ctx) {
    ctx = ctx || {};
    if (!session || session.status !== "active") {
      return { ok: false, reason: "session_missing_or_inactive" };
    }
    if (ctx.pointer_session_key && String(session.pointer_session_key) !== String(ctx.pointer_session_key)) {
      return { ok: false, reason: "pointer_session_key_mismatch" };
    }
    if (ctx.preview_revision != null && session.preview_revision != null) {
      if (Number(session.preview_revision) !== Number(ctx.preview_revision)) {
        return { ok: false, reason: "preview_revision_mismatch" };
      }
    }
    if (ctx.setup_reset_epoch != null && session.setup_reset_epoch != null) {
      if (String(session.setup_reset_epoch) !== String(ctx.setup_reset_epoch)) {
        return { ok: false, reason: "setup_reset_epoch_mismatch" };
      }
    }
    if (ctx.drawing_id != null && session.drawing_id != null) {
      if (String(session.drawing_id) !== String(ctx.drawing_id)) {
        return { ok: false, reason: "drawing_id_mismatch" };
      }
    }
    return { ok: true };
  }

  /**
   * DISARMED preview drag: require valid session + real operator movement (tick-aware).
   */
  function assessDisarmedPreviewDragDispatch(opts) {
    opts = opts || {};
    var session = opts.session;
    var match = sessionsMatchForRelease(session, opts);
    if (!match.ok) return { dispatch: false, reason: match.reason };
    if (session.status === "consumed") {
      return { dispatch: false, reason: "session_already_consumed" };
    }
    if (!operatorMovementDetected(session)) {
      return {
        dispatch: false,
        reason: "no_operator_movement",
        revert_price:
          session.authoritative_preview_price != null
            ? String(session.authoritative_preview_price)
            : null,
      };
    }
    return { dispatch: true, session_nonce: session.session_nonce };
  }

  function consumeDragSessionForDispatch(store, traceKey) {
    if (!store || !traceKey) {
      return { ok: false, reason: "missing_store_or_key" };
    }
    var session = store[traceKey];
    if (!session || session.status !== "active") {
      return { ok: false, reason: "session_missing_or_inactive" };
    }
    var nonce = session.session_nonce;
    session.status = "consumed";
    return { ok: true, session: session, session_nonce: nonce };
  }

  function clearDragSessionIfMatching(store, traceKey, sessionNonce) {
    if (!store || !traceKey) return false;
    var session = store[traceKey];
    if (!session) return false;
    if (sessionNonce != null && Number(session.session_nonce) !== Number(sessionNonce)) {
      return false;
    }
    delete store[traceKey];
    return true;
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
    allocateDragSessionNonce: allocateDragSessionNonce,
    createLivePreviewDragSession: createLivePreviewDragSession,
    noteOperatorDragMoveOnSession: noteOperatorDragMoveOnSession,
    operatorMovementDetected: operatorMovementDetected,
    compareSetupResetEpoch: compareSetupResetEpoch,
    shouldAcceptSetupResetEpochUpdate: shouldAcceptSetupResetEpochUpdate,
    orchestrateLivePreviewDragCommit: orchestrateLivePreviewDragCommit,
    assessDisarmedPreviewDragDispatch: assessDisarmedPreviewDragDispatch,
    consumeDragSessionForDispatch: consumeDragSessionForDispatch,
    clearDragSessionIfMatching: clearDragSessionIfMatching,
    sessionsMatchForRelease: sessionsMatchForRelease,
    assessStaleNoMoveDragRelease: assessStaleNoMoveDragRelease,
    shouldAcceptChartAssignResponse: shouldAcceptChartAssignResponse,
    overlayPaneSequenceScope: overlayPaneSequenceScope,
    decideOverlayResponseApply: decideOverlayResponseApply,
    revisionFromAssignBody: revisionFromAssignBody,
    previewDocFromAssignBody: previewDocFromAssignBody,
  };
});