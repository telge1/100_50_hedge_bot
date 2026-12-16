/**
 * P1 preview sync client scheduling (browser + node:test).
 * Productive assign/drag paths must call these helpers — keep in sync with tests.
 */
(function (root, factory) {
  var mod = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = mod;
  }
  root.HlmP1PreviewSyncLogic = mod;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var EXCHANGE_FOLLOWUP_LIGHT = "light_refresh";
  var POST_ASSIGN_STATUS_DELAYS_MS = [3200, 6500, 10000];

  function dragExchangeFollowupAuthorizesLightRefresh(dragBody) {
    return !!(dragBody && dragBody.exchange_followup === EXCHANGE_FOLLOWUP_LIGHT);
  }

  function shouldScheduleCanonicalExchangeSyncAfterAssign() {
    return false;
  }

  function shouldScheduleCanonicalExchangeSyncAfterChartAssignFailure() {
    return true;
  }

  /**
   * @returns {{ mode: "canonical_full"|"light_refresh", reason: string }}
   */
  function decidePostDragClientScheduling(dragBody, context) {
    context = context || {};
    if (context.realCancelReplaceOk) {
      return { mode: "canonical_full", reason: "real_cancel_replace_ok" };
    }
    if (dragExchangeFollowupAuthorizesLightRefresh(dragBody)) {
      return { mode: "light_refresh", reason: "server_exchange_followup_light_refresh" };
    }
    return { mode: "canonical_full", reason: "exchange_followup_missing_or_not_light" };
  }

  function normalizeSym(sym) {
    return String(sym || "").toUpperCase();
  }

  function captureLifecycleIdentity(input) {
    input = input || {};
    return {
      symbol: normalizeSym(input.symbol),
      epoch: input.epoch != null ? input.epoch : null,
      preview_id: input.preview_id != null ? String(input.preview_id) : null,
      revision:
        input.revision != null && !Number.isNaN(Number(input.revision)) ? Number(input.revision) : null,
      live_setup_id: input.live_setup_id != null ? String(input.live_setup_id) : null,
      setup_reset_epoch: input.setup_reset_epoch != null ? String(input.setup_reset_epoch) : null,
    };
  }

  function responseMatchesCapturedLifecycle(body, captured) {
    if (!body || !captured) return false;
    var prev = body.preview || {};
    var respSym = normalizeSym(body.symbol || prev.symbol);
    if (captured.symbol && respSym && captured.symbol !== respSym) return false;
    if (captured.live_setup_id && body.live_setup_id && captured.live_setup_id !== body.live_setup_id) {
      return false;
    }
    if (captured.live_setup_id && prev.live_setup_id && captured.live_setup_id !== prev.live_setup_id) {
      return false;
    }
    if (captured.preview_id && prev.preview_id && captured.preview_id !== prev.preview_id) {
      return false;
    }
    if (captured.revision != null && prev.revision != null && Number(prev.revision) < captured.revision) {
      return false;
    }
    if (
      captured.setup_reset_epoch &&
      prev.setup_reset_epoch != null &&
      String(prev.setup_reset_epoch) !== captured.setup_reset_epoch
    ) {
      return false;
    }
    return true;
  }

  /**
   * Reject coordinator / live_get status when response belongs to another lifecycle.
   */
  function shouldApplyLiveGetExchangeSyncStatus(body, context) {
    context = context || {};
    if (!body || body.ok === false || body.success === false) return false;
    if (context.lifecycle && !responseMatchesCapturedLifecycle(body, context.lifecycle)) return false;
    var symU = normalizeSym(context.symbol);
    var respSym = normalizeSym(body.symbol || (body.preview && body.preview.symbol));
    if (symU && respSym && symU !== respSym) return false;
    if (context.live_setup_id && body.live_setup_id && context.live_setup_id !== body.live_setup_id) {
      return false;
    }
    if (typeof context.livePreviewResponseStale === "function") {
      if (context.livePreviewResponseStale(symU, body)) return false;
    }
    return true;
  }

  /**
   * @returns {{ state: string, detail: string, terminal: boolean }}
   */
  function exchangeSyncUiFromCoordinatorSlot(slot, preview, validation) {
    slot = slot || {};
    var st = String(slot.status || "idle");
    if (st === "pending" || st === "running") {
      return {
        state: "busy",
        detail: "Exchange-Validierung läuft …",
        terminal: false,
      };
    }
    if (st === "error") {
      return {
        state: "error",
        detail: String(slot.last_error || "Exchange-Validierung fehlgeschlagen"),
        terminal: true,
      };
    }
    if (st === "ok") {
      var prevUi = syncStatusFromPreviewMinimal(preview, validation);
      if (prevUi.state === "error") {
        return {
          state: "error",
          detail: prevUi.detail || "Setup unvollständig",
          terminal: true,
        };
      }
      return { state: "ok", detail: "", terminal: true };
    }
    return { state: "busy", detail: "Exchange-Validierung ausstehend …", terminal: false };
  }

  function syncStatusFromPreviewMinimal(prev, val) {
    if (!prev) return { state: "error", detail: "Kein Preview" };
    var st = (prev.sync_state && prev.sync_state.status) || "";
    var reasons = (prev.sync_state && prev.sync_state.reasons) || [];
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

  function planPostAssignBoundedExchangeStatusRefreshes(context) {
    context = context || {};
    return {
      cancelToken:
        String(context.symbol || "").toUpperCase() +
        "|" +
        String(context.epoch != null ? context.epoch : "") +
        "|" +
        String((context.lifecycle && context.lifecycle.preview_id) || ""),
      delaysMs: POST_ASSIGN_STATUS_DELAYS_MS.slice(),
    };
  }

  return {
    EXCHANGE_FOLLOWUP_LIGHT: EXCHANGE_FOLLOWUP_LIGHT,
    POST_ASSIGN_STATUS_DELAYS_MS: POST_ASSIGN_STATUS_DELAYS_MS,
    dragExchangeFollowupAuthorizesLightRefresh: dragExchangeFollowupAuthorizesLightRefresh,
    shouldScheduleCanonicalExchangeSyncAfterAssign: shouldScheduleCanonicalExchangeSyncAfterAssign,
    shouldScheduleCanonicalExchangeSyncAfterChartAssignFailure:
      shouldScheduleCanonicalExchangeSyncAfterChartAssignFailure,
    decidePostDragClientScheduling: decidePostDragClientScheduling,
    captureLifecycleIdentity: captureLifecycleIdentity,
    responseMatchesCapturedLifecycle: responseMatchesCapturedLifecycle,
    shouldApplyLiveGetExchangeSyncStatus: shouldApplyLiveGetExchangeSyncStatus,
    exchangeSyncUiFromCoordinatorSlot: exchangeSyncUiFromCoordinatorSlot,
    planPostAssignBoundedExchangeStatusRefreshes: planPostAssignBoundedExchangeStatusRefreshes,
    syncStatusFromPreviewMinimal: syncStatusFromPreviewMinimal,
  };
});