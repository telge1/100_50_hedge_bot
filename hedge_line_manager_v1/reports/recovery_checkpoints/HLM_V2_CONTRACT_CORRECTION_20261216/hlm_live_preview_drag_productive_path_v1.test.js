"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const logic = require("../hlm_live_chart_sync_logic_v1.js");

function tickEq(a, b) {
  return logic.pricesNearlyEqual(a, b);
}

function mockDispatchCounter() {
  var count = 0;
  return {
    post: function () {
      count += 1;
    },
    count: function () {
      return count;
    },
  };
}

function runProductiveRelease(opts) {
  opts = opts || {};
  var sym = opts.symbol || "DOGEUSDT";
  var key = opts.trace_key || sym + "|" + (opts.drawing_id || "d-1");
  var store = opts.session_store || {};
  var session = opts.session;
  if (session) store[key] = session;
  var disarmed = opts.disarmed === true;
  var plan = logic.orchestrateLivePreviewDragCommit({
    disarmed: disarmed,
    session_store: store,
    trace_key: key,
    dispatch_assess: {
      session: session,
      pointer_session_key: key,
      preview_revision: opts.preview_revision,
      setup_reset_epoch: opts.setup_reset_epoch,
      drawing_id: opts.drawing_id,
      release_price: opts.release_price,
      tick_equal_fn: tickEq,
    },
  });
  var posts = mockDispatchCounter();
  if (plan.post) posts.post();
  return { plan: plan, posts: posts.count(), store: store, key: key };
}

describe("hlm_live_preview_drag_productive_path_v1", function () {
  it("DISARMED: release without drag_move never POSTs (LONG + SHORT)", function () {
    for (const side of ["long", "short"]) {
      const session = logic.createLivePreviewDragSession({
        pointer_session_key: "DOGEUSDT|d-" + side,
        original_visible_chart_price: 0.04308,
        authoritative_preview_price: "0.04331",
        primary_side: side,
      });
      const out = runProductiveRelease({
        disarmed: true,
        session: session,
        trace_key: "DOGEUSDT|d-" + side,
        drawing_id: "d-" + side,
        release_price: 0.0435,
        preview_revision: 4,
      });
      assert.equal(out.posts, 0);
      assert.equal(out.plan.post, false);
      assert.equal(out.plan.reason, "no_operator_movement");
    }
  });

  it("DISARMED: drag_move then release POSTs once per side", function () {
    for (const side of ["long", "short"]) {
      const key = "DOGEUSDT|d-move-" + side;
      const session = logic.createLivePreviewDragSession({
        pointer_session_key: key,
        authoritative_preview_price: "0.04331",
        primary_side: side,
      });
      logic.noteOperatorDragMoveOnSession(session, 0.04345, tickEq);
      const first = runProductiveRelease({
        disarmed: true,
        session: session,
        trace_key: key,
        release_price: 0.04345,
      });
      assert.equal(first.posts, 1);
      const second = runProductiveRelease({
        disarmed: true,
        session: first.store[key],
        trace_key: key,
        release_price: 0.04345,
      });
      assert.equal(second.posts, 0);
    }
  });

  it("pre-submit / REAL route: orchestrator allows POST without session consume", function () {
    const posts = mockDispatchCounter();
    const plan = logic.orchestrateLivePreviewDragCommit({ disarmed: false });
    if (plan.post) posts.post();
    assert.equal(posts.count(), 1);
    assert.equal(plan.disarmed, false);
    assert.equal(plan.session_nonce, null);
  });

  it("RESET epoch rejects delayed older authority", function () {
    const older = logic.shouldAcceptSetupResetEpochUpdate({
      incoming_epoch: "2026-12-16T120100Z",
      current_epoch: "2026-12-16T120200Z",
      incoming_live_setup_id: "hlm-doge-live",
      current_live_setup_id: "hlm-doge-live",
    });
    assert.equal(older.accept, false);
    assert.equal(older.reason, "stale_setup_reset_epoch");
    const newer = logic.shouldAcceptSetupResetEpochUpdate({
      incoming_epoch: "2026-12-16T120300Z",
      current_epoch: "2026-12-16T120200Z",
      incoming_live_setup_id: "hlm-doge-live",
      current_live_setup_id: "hlm-doge-live",
    });
    assert.equal(newer.accept, true);
  });
});

console.log("hlm_live_preview_drag_productive_path_v1_tests_ok");