/**
 * HLM SAFE RESET — post-ack client effects (productive RESET path, testable).
 * No network I/O; callers supply hooks into research_charts / hedge manager UI.
 */
"use strict";

function normalizeSym(sym) {
  return String(sym || "").toUpperCase();
}

function validateConfirmedSafeReset(body, sym, hooks) {
  hooks = hooks || {};
  if (!body || typeof body !== "object") {
    return { ok: false, reason: "reset_not_acknowledged" };
  }
  if (body.ok !== true) {
    return { ok: false, reason: "reset_not_acknowledged" };
  }
  const symU = normalizeSym(sym);
  const bodySym = normalizeSym(body.symbol);
  if (!symU || !bodySym || symU !== bodySym) {
    return { ok: false, reason: "symbol_mismatch" };
  }
  const bodySid = String(body.live_setup_id || "").trim();
  if (!bodySid) {
    return { ok: false, reason: "missing_live_setup_id" };
  }
  if (typeof hooks.expectedLiveSetupId === "function") {
    const expected = String(hooks.expectedLiveSetupId(symU) || "").trim();
    if (expected && expected !== bodySid) {
      return { ok: false, reason: "setup_context_mismatch" };
    }
  }
  if (typeof hooks.expectedHedgeSetupId === "function") {
    const bodyHedge = String(body.hedge_setup_id || "").trim();
    const expectedH = String(hooks.expectedHedgeSetupId(symU) || "").trim();
    if (expectedH && bodyHedge && expectedH !== bodyHedge) {
      return { ok: false, reason: "setup_context_mismatch" };
    }
  }
  return { ok: true, symbol: symU, live_setup_id: bodySid };
}

/**
 * @param {string} sym
 * @param {object} body — successful safe-reset-setup response
 * @param {object} hooks
 */
async function applySafeResetPostAck(sym, body, hooks) {
  hooks = hooks || {};
  const valid = validateConfirmedSafeReset(body, sym, hooks);
  if (!valid.ok) {
    return valid;
  }
  const symU = valid.symbol;
  const trace = typeof hooks.trace === "function" ? hooks.trace : function () {};
  const t0 = typeof hooks.now === "function" ? hooks.now() : 0;

  if (body.setup_reset_epoch && typeof hooks.setSetupResetEpoch === "function") {
    hooks.setSetupResetEpoch(symU, String(body.setup_reset_epoch), body.live_setup_id || null);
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
  let purgeResult = {
    ok: removedIds.length === 0,
    api_available: false,
    removed_ids: [],
    failed_ids: removedIds.slice(),
    pane_count: 0,
  };
  trace("hlm_reset_local_purge_start", {
    symbol: symU,
    removed_count: removedIds.length,
    live_setup_id: body.live_setup_id || null,
  });
  if (removedIds.length) {
    if (typeof hooks.purgeDrawingsLocal === "function") {
      const pr = hooks.purgeDrawingsLocal(symU, removedIds);
      if (pr && typeof pr === "object") {
        purgeResult = pr;
      } else {
        purgeResult = {
          ok: false,
          api_available: false,
          removed_ids: [],
          failed_ids: removedIds.slice(),
          pane_count: 0,
          invalid_purge_result: true,
        };
      }
    } else {
      purgeResult = {
        ok: false,
        api_available: false,
        removed_ids: [],
        failed_ids: removedIds.slice(),
        pane_count: 0,
        missing_purge_hook: true,
      };
    }
  }
  trace("hlm_reset_local_purge_end", {
    symbol: symU,
    purge_ok: purgeResult.ok,
    api_available: purgeResult.api_available,
    removed_ids: purgeResult.removed_ids,
    failed_ids: purgeResult.failed_ids,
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

  let overlayRefreshOk = true;
  if (typeof hooks.refreshOverlaysForSymbol === "function") {
    trace("hlm_reset_overlay_refresh_start", { symbol: symU, symbol_clear_gen: clearGen });
    try {
      await hooks.refreshOverlaysForSymbol(symU, { symbolClearGen: clearGen });
      trace("hlm_reset_overlay_refresh_end", { symbol: symU, symbol_clear_gen: clearGen, ok: true });
    } catch (err) {
      overlayRefreshOk = false;
      trace("hlm_reset_overlay_refresh_end", {
        symbol: symU,
        symbol_clear_gen: clearGen,
        ok: false,
        error: String(err && (err.message || err)).slice(0, 160),
      });
    }
  }

  let fullReloadRan = false;
  const needFallbackReload =
    body.chart_reload_recommended === true &&
    typeof hooks.reloadVisible === "function" &&
    (!purgeResult.ok || purgeResult.failed_ids.length > 0 || !purgeResult.api_available);

  if (needFallbackReload) {
    trace("hlm_reset_full_reload_start", {
      symbol: symU,
      reason: "local_purge_incomplete",
      purge_ok: purgeResult.ok,
    });
    try {
      await hooks.reloadVisible();
      fullReloadRan = true;
      trace("hlm_reset_full_reload_end", { symbol: symU, ok: true });
    } catch (err2) {
      trace("hlm_reset_full_reload_end", {
        symbol: symU,
        ok: false,
        error: String(err2 && (err2.message || err2)).slice(0, 160),
      });
    }
  }

  if (typeof hooks.refreshLivePreviewLight === "function") {
    void hooks.refreshLivePreviewLight(symU);
  }

  return {
    ok: true,
    purged_count: purgeResult.removed_ids.length,
    purge_ok: purgeResult.ok,
    purge_failed_ids: purgeResult.failed_ids,
    overlay_refresh_ok: overlayRefreshOk,
    full_reload_ran: fullReloadRan,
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
    ok: body && body.ok === true,
  });
  if (!body || body.ok !== true) {
    if (typeof hooks.reportFailure === "function") {
      hooks.reportFailure(body);
    }
    return { ok: false, reason: "reset_not_acknowledged" };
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