"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const logic = require("../hlm_live_chart_sync_logic_v1.js");

function tickEq(sym, a, b) {
  const scale = 1e5;
  return Math.round(Number(a) * scale) === Math.round(Number(b) * scale);
}

describe("hlm_live_preview_drag_dispatch_v1", function () {
  it("reproduces missing chart_rollback session cleanup defect pre-fix (consumed blocks re-dispatch)", function () {
    const key = "DOGEUSDT|d-1";
    const store = {};
    const session = logic.createLivePreviewDragSession({
      pointer_session_key: key,
      original_visible_chart_price: 0.0433,
      authoritative_preview_price: "0.04331",
      movement_baseline_price: 0.04331,
      preview_revision: 4,
      drawing_id: "d-1",
    });
    session.operator_pointer_moved = true;
    store[key] = session;
    const first = logic.consumeDragSessionForDispatch(store, key);
    assert.equal(first.ok, true);
    const second = logic.consumeDragSessionForDispatch(store, key);
    assert.equal(second.ok, false);
    logic.clearDragSessionIfMatching(store, key, first.session_nonce);
    assert.equal(store[key], undefined);
  });

  it("DISARMED: one deliberate move → one dispatch; duplicate release blocked", function () {
    const key = "DOGEUSDT|d-tp";
    const store = {};
    const session = logic.createLivePreviewDragSession({
      pointer_session_key: key,
      original_visible_chart_price: 0.04331,
      authoritative_preview_price: "0.04331",
      preview_revision: 2,
      drawing_id: "d-tp",
    });
    store[key] = session;
    const noMove = logic.assessDisarmedPreviewDragDispatch({
      session: session,
      pointer_session_key: key,
      preview_revision: 2,
      release_price: session.movement_baseline_price,
      tick_equal_fn: logic.pricesNearlyEqual,
    });
    assert.equal(noMove.dispatch, false);
    assert.equal(noMove.reason, "no_operator_movement");

    const releaseOnly = logic.assessDisarmedPreviewDragDispatch({
      session: session,
      pointer_session_key: key,
      preview_revision: 2,
      release_price: 0.04345,
      tick_equal_fn: tickEq,
    });
    assert.equal(releaseOnly.dispatch, false);
    logic.noteOperatorDragMoveOnSession(session, 0.04345, tickEq);
    const allow = logic.assessDisarmedPreviewDragDispatch({
      session: session,
      pointer_session_key: key,
      preview_revision: 2,
      release_price: 0.04345,
      tick_equal_fn: tickEq,
    });
    assert.equal(allow.dispatch, true);
    const consumed = logic.consumeDragSessionForDispatch(store, key);
    assert.equal(consumed.ok, true);
    let postCount = 0;
    if (consumed.ok) postCount += 1;
    const dup = logic.assessDisarmedPreviewDragDispatch({
      session: store[key],
      pointer_session_key: key,
      preview_revision: 2,
      release_price: 0.04345,
      tick_equal_fn: tickEq,
    });
    assert.equal(dup.dispatch, false);
    assert.notEqual(dup.reason, undefined);
    if (logic.consumeDragSessionForDispatch(store, key).ok) postCount += 1;
    assert.equal(postCount, 1);
  });

  it("async cleanup cannot delete a newer session nonce", function () {
    const key = "DOGEUSDT|d-rh";
    const store = {};
    const oldS = logic.createLivePreviewDragSession({
      pointer_session_key: key,
      original_visible_chart_price: 0.04,
      authoritative_preview_price: "0.04",
    });
    const oldNonce = oldS.session_nonce;
    const consumed = logic.consumeDragSessionForDispatch(
      Object.assign({}, store, (store[key] = oldS) || {}),
      key
    );
    assert.equal(consumed.ok, true);
    const newS = logic.createLivePreviewDragSession({
      pointer_session_key: key,
      original_visible_chart_price: 0.05,
      authoritative_preview_price: "0.05",
    });
    store[key] = newS;
    const cleared = logic.clearDragSessionIfMatching(store, key, oldNonce);
    assert.equal(cleared, false);
    assert.equal(store[key].session_nonce, newS.session_nonce);
    logic.clearDragSessionIfMatching(store, key, newS.session_nonce);
    assert.equal(store[key], undefined);
  });
});

console.log("hlm_live_preview_drag_dispatch_v1_tests_ok");