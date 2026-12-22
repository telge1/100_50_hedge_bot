/**
 * HLM chart performance P3 — one-shot overlay refresh retry after drag end (R3 dispatch-clear).
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const HLM = path.join(__dirname, "../static/js/research/hlm_hedge_manager_v1.js");

function assertProductionP3Wiring() {
  const src = fs.readFileSync(HLM, "utf8");
  assert.ok(src.includes("var _realOverlayRefreshDroppedKeys = null"), "per-symbol dropped map");
  assert.ok(src.includes("function clearProductiveOverlayRefreshDropped"), "clear on dispatch");
  assert.ok(src.includes("function noteProductiveOverlayRefreshDropped"), "note dropped");
  assert.ok(src.includes("function maybeRetryProductiveOverlayRefreshAfterDrag"), "drag-end retry");
  assert.ok(src.includes('caller: "drag_end_retry"'), "retry caller trace");
  assert.ok(src.includes("maybeRetryProductiveOverlayRefreshAfterDrag();"), "poll tick hook");
  assert.ok(src.includes("var _realOverlayRefreshPendingKey = null"), "shared debounce pending key");
  const sched = src.indexOf("function scheduleProductiveOverlayRefresh");
  const schedEnd = src.indexOf("function maybeRefreshRealManagerPanel", sched);
  const block = src.slice(sched, schedEnd);
  assert.ok(
    block.indexOf("noteProductiveOverlayRefreshDropped(key)") !==
      block.lastIndexOf("noteProductiveOverlayRefreshDropped(key)"),
    "both drag drop sites"
  );
  assert.ok(block.includes("clearProductiveOverlayRefreshDropped(key)"), "dispatch clears dropped entry");
  const retryFn = src.slice(
    src.indexOf("function maybeRetryProductiveOverlayRefreshAfterDrag"),
    src.indexOf("function scheduleProductiveOverlayRefresh")
  );
  assert.ok(!retryFn.includes("delete _realOverlayRefreshDroppedKeys"), "retry does not clear map on schedule");
}

function makeDragRetryHarness() {
  let dragLock = false;
  let droppedKeys = null;
  let timer = null;
  let pendingKey = null;
  const schedules = [];

  function noteDropped(sym) {
    const key = String(sym || "DOGEUSDT").toUpperCase();
    if (!droppedKeys) droppedKeys = {};
    droppedKeys[key] = true;
  }

  function clearDropped(sym) {
    const key = String(sym || "DOGEUSDT").toUpperCase();
    if (!droppedKeys || !droppedKeys[key]) return;
    delete droppedKeys[key];
    if (!Object.keys(droppedKeys).length) droppedKeys = null;
  }

  function schedule(sym, meta) {
    meta = meta || {};
    const key = String(sym || "DOGEUSDT").toUpperCase();
    if (dragLock) {
      noteDropped(key);
      return { dropped: true };
    }
    if (timer) clearTimeout(timer);
    pendingKey = key;
    timer = setTimeout(function () {
      timer = null;
      pendingKey = null;
      if (dragLock) {
        noteDropped(key);
        return;
      }
      clearDropped(key);
      schedules.push({ key: key, caller: meta.caller || "schedule" });
    }, 0);
    return { scheduled: true };
  }

  function maybeRetryAfterDrag() {
    if (!droppedKeys || dragLock) return;
    const keys = Object.keys(droppedKeys);
    if (!keys.length) {
      droppedKeys = null;
      return;
    }
    const key = keys[0];
    if (timer && pendingKey === key) {
      return;
    }
    schedule(key, { caller: "drag_end_retry" });
  }

  return {
    set drag(v) { dragLock = !!v; },
    get drag() { return dragLock; },
    schedule,
    maybeRetryAfterDrag,
    schedules,
    droppedKeys: function () { return droppedKeys; },
    async flush() {
      await new Promise(function (r) { setTimeout(r, 5); });
    },
  };
}

async function test_refresh_suppressed_during_drag() {
  const h = makeDragRetryHarness();
  h.drag = true;
  h.schedule("DOGEUSDT", { caller: "refreshRealState" });
  await h.flush();
  assert.strictEqual(h.schedules.length, 0);
  assert.ok(h.droppedKeys().DOGEUSDT);
}

async function test_retry_once_after_drag_end() {
  const h = makeDragRetryHarness();
  h.drag = true;
  h.schedule("DOGEUSDT");
  h.drag = false;
  h.maybeRetryAfterDrag();
  await h.flush();
  assert.strictEqual(h.schedules.length, 1);
  assert.strictEqual(h.schedules[0].caller, "drag_end_retry");
  assert.strictEqual(h.droppedKeys(), null);
}

async function test_doge_and_btc_both_retried_on_separate_poll_ticks() {
  const h = makeDragRetryHarness();
  h.drag = true;
  h.schedule("DOGEUSDT");
  h.schedule("BTCUSDT");
  assert.ok(h.droppedKeys().DOGEUSDT);
  assert.ok(h.droppedKeys().BTCUSDT);
  h.drag = false;
  h.maybeRetryAfterDrag();
  await h.flush();
  assert.strictEqual(h.schedules.length, 1);
  h.maybeRetryAfterDrag();
  await h.flush();
  assert.strictEqual(h.schedules.length, 2);
  assert.strictEqual(h.schedules[0].key, "DOGEUSDT");
  assert.strictEqual(h.schedules[1].key, "BTCUSDT");
  assert.strictEqual(h.droppedKeys(), null);
}

async function test_multiple_drops_same_symbol_one_retry() {
  const h = makeDragRetryHarness();
  h.drag = true;
  h.schedule("DOGEUSDT");
  h.schedule("DOGEUSDT");
  assert.ok(h.droppedKeys().DOGEUSDT);
  h.drag = false;
  h.maybeRetryAfterDrag();
  await h.flush();
  assert.strictEqual(h.schedules.length, 1);
  h.maybeRetryAfterDrag();
  await h.flush();
  assert.strictEqual(h.schedules.length, 1);
}

async function test_no_drop_no_retry() {
  const h = makeDragRetryHarness();
  h.drag = false;
  h.maybeRetryAfterDrag();
  await h.flush();
  assert.strictEqual(h.schedules.length, 0);
}

async function test_active_drag_blocks_retry() {
  const h = makeDragRetryHarness();
  h.drag = true;
  h.schedule("DOGEUSDT");
  h.maybeRetryAfterDrag();
  await h.flush();
  assert.strictEqual(h.schedules.length, 0);
  assert.ok(h.droppedKeys().DOGEUSDT);
}

async function test_new_drag_before_retry_redrops() {
  const h = makeDragRetryHarness();
  h.drag = true;
  h.schedule("DOGEUSDT");
  h.drag = false;
  h.drag = true;
  h.schedule("DOGEUSDT", { caller: "drag_end_retry" });
  await h.flush();
  assert.strictEqual(h.schedules.length, 0);
  assert.ok(h.droppedKeys().DOGEUSDT);
}

async function test_doge_retry_superseded_by_btc_schedule_stays_queued() {
  const h = makeDragRetryHarness();
  h.drag = true;
  h.schedule("DOGEUSDT");
  h.drag = false;
  h.maybeRetryAfterDrag();
  assert.ok(h.droppedKeys().DOGEUSDT, "DOGE still queued after retry schedule (not cleared on schedule)");
  h.schedule("BTCUSDT", { caller: "refreshRealState" });
  assert.ok(h.droppedKeys().DOGEUSDT, "DOGE remains when BTC replaces debounce timer");
  await h.flush();
  assert.strictEqual(h.schedules.length, 1);
  assert.strictEqual(h.schedules[0].key, "BTCUSDT");
  assert.ok(h.droppedKeys().DOGEUSDT, "DOGE catch-up still required after BTC dispatch");
  h.maybeRetryAfterDrag();
  await h.flush();
  assert.strictEqual(h.schedules.length, 2);
  assert.strictEqual(h.schedules[1].key, "DOGEUSDT");
  assert.strictEqual(h.droppedKeys(), null);
}

async function test_regular_dispatch_clears_dropped_without_retry_caller() {
  const h = makeDragRetryHarness();
  h.drag = true;
  h.schedule("DOGEUSDT");
  h.drag = false;
  assert.ok(h.droppedKeys().DOGEUSDT);
  h.schedule("DOGEUSDT", { caller: "refreshRealState" });
  await h.flush();
  assert.strictEqual(h.schedules.length, 1);
  assert.strictEqual(h.schedules[0].caller, "refreshRealState");
  assert.strictEqual(h.droppedKeys(), null);
  h.maybeRetryAfterDrag();
  await h.flush();
  assert.strictEqual(h.schedules.length, 1);
}

async function run() {
  assertProductionP3Wiring();
  await test_refresh_suppressed_during_drag();
  await test_retry_once_after_drag_end();
  await test_doge_and_btc_both_retried_on_separate_poll_ticks();
  await test_multiple_drops_same_symbol_one_retry();
  await test_no_drop_no_retry();
  await test_active_drag_blocks_retry();
  await test_new_drag_before_retry_redrops();
  await test_doge_retry_superseded_by_btc_schedule_stays_queued();
  await test_regular_dispatch_clears_dropped_without_retry_caller();
  console.log("test_hlm_chart_p3_drag_end_overlay_retry_v1: OK");
}

run().catch(function (err) {
  console.error(err);
  process.exit(1);
});