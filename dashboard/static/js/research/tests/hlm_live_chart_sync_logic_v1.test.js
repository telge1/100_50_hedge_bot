"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const logic = require("../hlm_live_chart_sync_logic_v1.js");

function staleCheck(sym, body) {
  const prev = body.preview || {};
  const rev = body.preview_revision != null ? body.preview_revision : prev.revision;
  const knownRev = body._known_rev;
  if (knownRev != null && rev != null && rev < knownRev) return true;
  if (prev.preview_id && body._discarded === prev.preview_id) return true;
  return false;
}

describe("hlm_live_chart_sync_logic_v1", function () {
  it("retains original stale geometry separate from corrected chart price", function () {
    const session = logic.createLivePreviewDragSession({
      pointer_session_key: "DOGEUSDT|d-1",
      original_visible_chart_price: 0.04308,
      authoritative_preview_price: "0.04331",
      preview_revision: 4,
      setup_reset_epoch: "epoch-a",
      hedge_action: "hedge_close_25",
      drawing_id: "d-1",
      primary_side: "long",
    });
    assert.equal(session.original_visible_chart_price, 0.04308);
    assert.equal(session.authoritative_preview_price, "0.04331");
    assert.ok(logic.pricesNearlyEqual(session.corrected_chart_price, 0.04331));
  });

  it("blocks no-move release after stale geometry (long + short primary)", function () {
    for (const side of ["long", "short"]) {
      const session = logic.createLivePreviewDragSession({
        original_visible_chart_price: 0.04308,
        authoritative_preview_price: "0.04331",
        primary_side: side,
      });
      const block = logic.assessStaleNoMoveDragRelease({
        release_price: 0.04308,
        authoritative_preview_price: "0.04331",
        session: session,
      });
      assert.equal(block.block, true, side);
      assert.equal(block.revert_price, "0.04331");
    }
  });

  it("allows intentional manual drag away from stale start", function () {
    const session = logic.createLivePreviewDragSession({
      original_visible_chart_price: 0.04308,
      authoritative_preview_price: "0.04331",
    });
    const ok = logic.assessStaleNoMoveDragRelease({
      release_price: 0.0435,
      authoritative_preview_price: "0.04331",
      session: session,
    });
    assert.equal(ok.block, false);
  });

  it("rejects delayed chart assign when client reset epoch advanced", function () {
    const body = {
      ok: true,
      preview: {
        symbol: "DOGEUSDT",
        preview_id: "hlm-prev-new",
        revision: 5,
        setup_reset_epoch: "epoch-old",
      },
      authoritative_trigger_price_exchange: "0.04331",
    };
    const verdict = logic.shouldAcceptChartAssignResponse(
      body,
      { symbol: "DOGEUSDT", setup_reset_epoch: "epoch-old" },
      { setup_reset_epoch: "epoch-new", livePreviewResponseStale: staleCheck }
    );
    assert.equal(verdict.accept, false);
    assert.equal(verdict.reason, "setup_reset_epoch_client_mismatch");
  });

  it("rejects chart assign stale revision via client hook", function () {
    const body = {
      ok: true,
      preview: { symbol: "DOGEUSDT", revision: 2, preview_id: "p1" },
      _known_rev: 4,
    };
    const verdict = logic.shouldAcceptChartAssignResponse(
      body,
      { symbol: "DOGEUSDT" },
      { livePreviewResponseStale: staleCheck }
    );
    assert.equal(verdict.accept, false);
  });

  it("scopes overlay sequences per pane so panes do not suppress each other", function () {
    const paneA = logic.overlayPaneSequenceScope("pane-0", "DOGEUSDT", "5m");
    const paneB = logic.overlayPaneSequenceScope("pane-1", "DOGEUSDT", "15m");
    const seqA1 = 1;
    const seqB1 = 1;
    const paneBFirst = logic.decideOverlayResponseApply({
      fetch_generation: 2,
      current_fetch_generation: 2,
      request_sequence: seqB1,
      last_applied_sequence: 0,
      latest_dispatched_sequence: 1,
    });
    assert.equal(paneBFirst.apply, true);
    const paneASlower = logic.decideOverlayResponseApply({
      fetch_generation: 2,
      current_fetch_generation: 2,
      request_sequence: seqA1,
      last_applied_sequence: 0,
      latest_dispatched_sequence: 1,
    });
    assert.equal(paneASlower.apply, true);
  });

  it("applies overlay only for latest in-flight sequence same generation", function () {
    const older = logic.decideOverlayResponseApply({
      fetch_generation: 3,
      current_fetch_generation: 3,
      request_sequence: 2,
      last_applied_sequence: 3,
      latest_dispatched_sequence: 3,
    });
    assert.equal(older.apply, false);
    assert.equal(older.reason, "stale_request_sequence");

    const newer = logic.decideOverlayResponseApply({
      fetch_generation: 3,
      current_fetch_generation: 3,
      request_sequence: 4,
      last_applied_sequence: 3,
      latest_dispatched_sequence: 4,
    });
    assert.equal(newer.apply, true);
    assert.equal(newer.next_applied_sequence, 4);
  });

  it("DISARMED dispatch requires operator movement vs movement baseline (tick)", function () {
    const key = "DOGEUSDT|d-2";
    const session = logic.createLivePreviewDragSession({
      pointer_session_key: key,
      original_visible_chart_price: 0.04345,
      authoritative_preview_price: "0.04331",
      preview_revision: 3,
    });
    const noPointerMove = logic.assessDisarmedPreviewDragDispatch({
      session: session,
      pointer_session_key: key,
      preview_revision: 3,
      release_price: session.movement_baseline_price,
      tick_equal_fn: logic.pricesNearlyEqual,
    });
    assert.equal(noPointerMove.dispatch, false);
    assert.equal(noPointerMove.reason, "no_operator_movement");
    const releaseOnly = logic.assessDisarmedPreviewDragDispatch({
      session: session,
      pointer_session_key: key,
      preview_revision: 3,
      release_price: 0.0435,
      tick_equal_fn: logic.pricesNearlyEqual,
    });
    assert.equal(releaseOnly.dispatch, false);
    assert.equal(releaseOnly.reason, "no_operator_movement");
    logic.noteOperatorDragMoveOnSession(session, 0.0435, logic.pricesNearlyEqual);
    const moved = logic.assessDisarmedPreviewDragDispatch({
      session: session,
      pointer_session_key: key,
      preview_revision: 3,
      release_price: 0.0435,
      tick_equal_fn: logic.pricesNearlyEqual,
    });
    assert.equal(moved.dispatch, true);
  });

  it("rejects regressive setup_reset_epoch updates", function () {
    const reg = logic.shouldAcceptSetupResetEpochUpdate({
      incoming_epoch: "2026-12-16T120100Z",
      current_epoch: "2026-12-16T120200Z",
      incoming_live_setup_id: "hlm-x-live",
      current_live_setup_id: "hlm-x-live",
    });
    assert.equal(reg.accept, false);
    assert.equal(reg.reason, "stale_setup_reset_epoch");
  });

  it("rejects overlay when fetch generation bumped during reset", function () {
    const v = logic.decideOverlayResponseApply({
      fetch_generation: 2,
      current_fetch_generation: 4,
      request_sequence: 5,
      last_applied_sequence: 4,
      latest_dispatched_sequence: 5,
    });
    assert.equal(v.apply, false);
    assert.equal(v.reason, "stale_fetch_generation");
    assert.equal(v.schedule_catchup, true);
  });
});

console.log("hlm_live_chart_sync_logic_v1_tests_ok");