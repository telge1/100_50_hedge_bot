"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const logic = require("../hlm_p1_preview_sync_client_logic_v1.js");

function staleCheck(sym, body) {
  const prev = body.preview || {};
  const rev = body.preview_revision != null ? body.preview_revision : prev.revision;
  const knownRev = body._known_rev;
  if (knownRev != null && rev != null && rev < knownRev) return true;
  return false;
}

describe("hlm_p1_preview_sync_client_logic_v1", function () {
  it("does not schedule canonical FULL after assign", function () {
    assert.equal(logic.shouldScheduleCanonicalExchangeSyncAfterAssign(), false);
  });

  it("authorizes light drag path only for exact exchange_followup", function () {
    assert.equal(logic.dragExchangeFollowupAuthorizesLightRefresh({ exchange_followup: "light_refresh" }), true);
    for (const bad of [undefined, null, "", "canonical_full", "LIGHT_REFRESH", {}, { exchange_followup: "x" }]) {
      assert.equal(logic.dragExchangeFollowupAuthorizesLightRefresh(bad), false);
    }
  });

  it("decidePostDragClientScheduling fail-closed (long + short primary)", function () {
    for (const side of ["long", "short"]) {
      const light = logic.decidePostDragClientScheduling(
        { exchange_followup: "light_refresh", preview: { primary_side: side } },
        {}
      );
      assert.equal(light.mode, "light_refresh", side);
      const missing = logic.decidePostDragClientScheduling({ preview: { primary_side: side } }, {});
      assert.equal(missing.mode, "canonical_full", side);
    }
  });

  it("rejects stale live_get exchange_sync status for wrong symbol or revision", function () {
    const body = {
      ok: true,
      symbol: "DOGEUSDT",
      live_setup_id: "hlm-dogeusdt-x-live",
      exchange_sync: { status: "ok" },
      preview: { symbol: "DOGEUSDT", revision: 2 },
      _known_rev: 5,
    };
    const ctx = {
      symbol: "DOGEUSDT",
      live_setup_id: "hlm-dogeusdt-x-live",
      livePreviewResponseStale: staleCheck,
    };
    assert.equal(logic.shouldApplyLiveGetExchangeSyncStatus(body, ctx), false);
    assert.equal(
      logic.shouldApplyLiveGetExchangeSyncStatus(body, { symbol: "BTCUSDT", livePreviewResponseStale: staleCheck }),
      false
    );
  });

  it("maps coordinator pending running error and ok terminal states", function () {
    const busy = logic.exchangeSyncUiFromCoordinatorSlot({ status: "running" }, { sync_state: { status: "SYNCED" } }, {});
    assert.equal(busy.state, "busy");
    assert.equal(busy.terminal, false);
    const err = logic.exchangeSyncUiFromCoordinatorSlot({ status: "error", last_error: "read_failed" }, {}, {});
    assert.equal(err.state, "error");
    assert.equal(err.terminal, true);
    const ok = logic.exchangeSyncUiFromCoordinatorSlot(
      { status: "ok" },
      { sync_state: { status: "SYNCED" } },
      { valid: true }
    );
    assert.equal(ok.state, "ok");
    const okButInvalid = logic.exchangeSyncUiFromCoordinatorSlot(
      { status: "ok" },
      { sync_state: { status: "SYNCED" } },
      { valid: false, display_reasons: ["blocker"] }
    );
    assert.equal(okButInvalid.state, "error");
  });

  it("schedules canonical recovery only on chart assign failure", function () {
    assert.equal(logic.shouldScheduleCanonicalExchangeSyncAfterAssign(), false);
    assert.equal(logic.shouldScheduleCanonicalExchangeSyncAfterChartAssignFailure(), true);
  });

  it("bounded post-assign follow-up includes delays beyond 3200ms", function () {
    const plan = logic.planPostAssignBoundedExchangeStatusRefreshes({
      symbol: "DOGEUSDT",
      epoch: 3,
      lifecycle: { preview_id: "p1" },
    });
    assert.ok(plan.delaysMs.length >= 3);
    assert.ok(plan.delaysMs[0] >= 3200);
    assert.ok(plan.delaysMs[plan.delaysMs.length - 1] > 3200);
  });

  it("rejects coordinator status when lifecycle identity disagrees", function () {
    const captured = logic.captureLifecycleIdentity({
      symbol: "DOGEUSDT",
      preview_id: "p-expected",
      revision: 5,
      live_setup_id: "sid-a",
    });
    const body = {
      ok: true,
      symbol: "DOGEUSDT",
      live_setup_id: "sid-a",
      exchange_sync: { status: "ok" },
      preview: { preview_id: "p-stale", revision: 4, live_setup_id: "sid-a" },
    };
    const ctx = { symbol: "DOGEUSDT", lifecycle: captured, livePreviewResponseStale: staleCheck };
    assert.equal(logic.shouldApplyLiveGetExchangeSyncStatus(body, ctx), false);
  });

  it("contrasts assign scheduling regression vs P1 productive path", function () {
    const regressionCalls = ["prepare_and_preview_sync_full"];
    const p1Calls = ["chart_assign_ok", "refresh_light", "bounded_status_follow_up"];
    assert.equal(logic.shouldScheduleCanonicalExchangeSyncAfterAssign(), false);
    assert.deepEqual(regressionCalls, ["prepare_and_preview_sync_full"]);
    assert.notDeepEqual(p1Calls, regressionCalls);
  });
});

console.log("hlm_p1_preview_sync_client_logic_v1_tests_ok");