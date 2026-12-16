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
  var POST_ASSIGN_STATUS_REFRESH_MS = 3200;

  function dragExchangeFollowupAuthorizesLightRefresh(dragBody) {
    return !!(dragBody && dragBody.exchange_followup === EXCHANGE_FOLLOWUP_LIGHT);
  }

  function shouldScheduleCanonicalExchangeSyncAfterAssign() {
    return false;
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

  /**
   * Reject coordinator / live_get status when response belongs to another lifecycle.
   */
  function shouldApplyLiveGetExchangeSyncStatus(body, context) {
    context = context || {};
    if (!body || body.ok === false || body.success === false) return false;
    var symU = normalizeSym(context.symbol);
    var respSym = normalizeSym(body.symbol || (body.preview && body.preview.symbol));
    if (symU && respSym && symU !== respSym) return false;
    if (context.live_setup_id && body.live_setup_id && context.live_setup_id !== body.live_setup_id) {
      return false;
    }
    if (typeof context.livePreviewResponseStale === "function") {
      if (context.livePreviewResponseStale(symU, body)) return false;
    }
    if (context.setup_reset_epoch != null && body.preview && body.preview.setup_reset_epoch != null) {
      if (String(body.preview.setup_reset_epoch) !== String(context.setup_reset_epoch)) return false;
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

  function planPostAssignExchangeStatusRefresh(context) {
    context = context || {};
    return {
      delayMs: POST_ASSIGN_STATUS_REFRESH_MS,
      cancelToken: String(context.symbol || "").toUpperCase() + "|" + String(context.epoch != null ? context.epoch : ""),
    };
  }

  return {
    EXCHANGE_FOLLOWUP_LIGHT: EXCHANGE_FOLLOWUP_LIGHT,
    POST_ASSIGN_STATUS_REFRESH_MS: POST_ASSIGN_STATUS_REFRESH_MS,
    dragExchangeFollowupAuthorizesLightRefresh: dragExchangeFollowupAuthorizesLightRefresh,
    shouldScheduleCanonicalExchangeSyncAfterAssign: shouldScheduleCanonicalExchangeSyncAfterAssign,
    decidePostDragClientScheduling: decidePostDragClientScheduling,
    shouldApplyLiveGetExchangeSyncStatus: shouldApplyLiveGetExchangeSyncStatus,
    exchangeSyncUiFromCoordinatorSlot: exchangeSyncUiFromCoordinatorSlot,
    planPostAssignExchangeStatusRefresh: planPostAssignExchangeStatusRefresh,
    syncStatusFromPreviewMinimal: syncStatusFromPreviewMinimal,
  };
});