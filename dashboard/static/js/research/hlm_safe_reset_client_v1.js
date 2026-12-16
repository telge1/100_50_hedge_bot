/**
 * HLM SAFE RESET — post-ack client effects (productive RESET path, testable).
 * No network I/O; callers supply hooks into research_charts / hedge manager UI.
 */
"use strict";

function normalizeSym(sym) {
  return String(sym || "").toUpperCase();
}

function validateConfirmedSafeReset(body, sym) {
  if (!body || body.ok === false) {
    return { ok: false, reason: "reset_not_ok" };
  }
  const symU = normalizeSym(sym);
  const bodySym = normalizeSym(body.symbol);
  if (!symU || !bodySym || symU !== bodySym) {
    return { ok: false, reason: "symbol_mismatch" };
  }
  return { ok: true, symbol: symU };
}

/**
 * @param {string} sym
 * @param {object} body — successful safe-reset-setup response
 * @param {object} hooks
 * @returns {Promise<{ok: boolean, purged_count?: number, full_reload_scheduled?: boolean}>}
 */
async function applySafeResetPostAck(sym, body, hooks) {
  hooks = hooks || {};
  const valid = validateConfirmedSafeReset(body, sym);
  if (!valid.ok) {
    return valid;
  }
  const symU = valid.symbol;
  const trace = typeof hooks.trace === "function" ? hooks.trace : function () {};
  const t0 = typeof hooks.now === "function" ? hooks.now() : 0;

  if (body.setup_reset_epoch) {
    if (typeof hooks.setSetupResetEpoch === "function") {
      hooks.setSetupResetEpoch(symU, String(body.setup_reset_epoch), body.live_setup_id || null);
    }
  }

  if (typeof hooks.noteResetWatermark === "function") {
    hooks.noteResetWatermark(symU, body);
  }
  if (typeof hooks.applyPreservedPreferences === "function") {
    hooks.applyPreservedPreferences(body.preserved_preferences || {});
  }
  if (typeof hooks.invalidatePreviewClient === "function") {
    hooks.invalidatePreviewClient(symU, {
      discarded_preview_id: body.discarded_preview_id || null,
    });
  }
  if (typeof hooks.clearTradingBox === "function") {
    hooks.clearTradingBox(symU);
  }

  const removedIds = Array.isArray(body.removed_drawing_ids) ? body.removed_drawing_ids.slice() : [];
  let purgedLocal = false;
  trace("hlm_reset_local_purge_start", {
    symbol: symU,
    removed_count: removedIds.length,
    live_setup_id: body.live_setup_id || null,
  });
  if (removedIds.length && typeof hooks.purgeDrawingsLocal === "function") {
    hooks.purgeDrawingsLocal(symU, removedIds);
    purgedLocal = true;
  }
  trace("hlm_reset_local_purge_end", {
    symbol: symU,
    purged_local: purgedLocal,
    ms: hooks.now ? hooks.now() - t0 : undefined,
  });

  if (body.snapshot && typeof hooks.applyWorkspaceSnapshot === "function") {
    await hooks.applyWorkspaceSnapshot(body.snapshot);
  } else if (body.snapshot && typeof hooks.applyWorkspace === "function") {
    hooks.applyWorkspace(body.snapshot);
  } else if (typeof hooks.refreshStatus === "function") {
    await hooks.refreshStatus(symU);
  }

  if (body.snapshot && body.snapshot.hlm && typeof hooks.renderPanel === "function") {
    hooks.renderPanel(body.snapshot.hlm);
    if (body.snapshot.sim_lab && typeof hooks.renderSimHistory === "function") {
      hooks.renderSimHistory(body.snapshot.sim_lab);
    }
  }

  if (typeof hooks.renderLivePreviewState === "function") {
    hooks.renderLivePreviewState();
  }

  const clearGen =
    typeof hooks.symbolClearGeneration === "function" ? hooks.symbolClearGeneration(symU) : null;

  if (typeof hooks.refreshOverlays === "function") {
    trace("hlm_reset_overlay_refresh_start", { symbol: symU, symbol_clear_gen: clearGen });
    void Promise.resolve(hooks.refreshOverlays(symU)).then(function () {
      trace("hlm_reset_overlay_refresh_end", { symbol: symU, symbol_clear_gen: clearGen });
    });
  }

  let fullReloadScheduled = false;
  const needFallbackReload =
    body.chart_reload_recommended === true &&
    (!purgedLocal || !removedIds.length) &&
    typeof hooks.reloadVisible === "function";

  if (needFallbackReload) {
    trace("hlm_reset_full_reload_start", { symbol: symU, reason: "fallback_no_local_purge" });
    await hooks.reloadVisible();
    trace("hlm_reset_full_reload_end", { symbol: symU });
    fullReloadScheduled = true;
  } else if (body.chart_reload_recommended === true && purgedLocal && typeof hooks.scheduleDeferredReload === "function") {
    fullReloadScheduled = hooks.scheduleDeferredReload(symU, clearGen) === true;
  }

  if (typeof hooks.refreshLivePreviewLight === "function") {
    void hooks.refreshLivePreviewLight(symU);
  }

  return {
    ok: true,
    purged_count: removedIds.length,
    purged_local: purgedLocal,
    full_reload_scheduled: fullReloadScheduled,
  };
}

async function runSafeResetClickFlow(sym, hooks) {
  hooks = hooks || {};
  const symU = normalizeSym(sym);
  if (!symU) return { ok: false, reason: "missing_symbol" };
  if (typeof hooks.confirmOperator !== "function" || !hooks.confirmOperator()) {
    return { ok: false, reason: "cancelled" };
  }
  traceReset(hooks, "hlm_reset_confirm_accepted", { symbol: symU });
  const payload = typeof hooks.buildPayload === "function" ? hooks.buildPayload(symU) : { symbol: symU, confirm: true };
  traceReset(hooks, "hlm_reset_request_dispatch", { symbol: symU });
  const tReq = hooks.now ? hooks.now() : 0;
  const body = await hooks.postReset(payload);
  traceReset(hooks, "hlm_reset_response_received", {
    symbol: symU,
    ms: hooks.now ? hooks.now() - tReq : undefined,
    ok: body && body.ok !== false,
  });
  if (!body || body.ok === false) {
    if (typeof hooks.reportFailure === "function") {
      hooks.reportFailure(body);
    }
    return { ok: false, reason: "reset_failed" };
  }
  return applySafeResetPostAck(symU, body, hooks);
}

function traceReset(hooks, name, payload) {
  if (typeof hooks.trace === "function") hooks.trace(name, payload || {});
}

var HlmSafeResetClientV1 = {
  validateConfirmedSafeReset: validateConfirmedSafeReset,
  applySafeResetPostAck: applySafeResetPostAck,
  runSafeResetClickFlow: runSafeResetClickFlow,
};

if (typeof window !== "undefined") {
  window.HlmSafeResetClientV1 = HlmSafeResetClientV1;
}
if (typeof module !== "undefined" && module.exports) {
  module.exports = HlmSafeResetClientV1;
}