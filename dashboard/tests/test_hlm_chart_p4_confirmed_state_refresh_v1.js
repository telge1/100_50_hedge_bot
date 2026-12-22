/**
 * HLM chart performance P4 — full state refresh without HTTP worker_tick (display paths).
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const HLM = path.join(__dirname, "../static/js/research/hlm_hedge_manager_v1.js");

function realStatePostBody(sym, opts) {
  opts = opts || {};
  const key = String(sym || "DOGEUSDT").toUpperCase();
  if (opts.full) {
    return {
      symbol: key,
      full_state: true,
      state_mode: "full",
      worker_tick: opts.worker_tick !== false,
    };
  }
  return {
    symbol: key,
    ui_poll: true,
    light_amend_refresh: true,
    state_mode: "light",
    worker_tick: false,
    pending_bind: opts.pending_bind === true,
  };
}

function assertProductionP4Wiring() {
  const src = fs.readFileSync(HLM, "utf8");
  const needle = "refreshRealState(symU, { full: true, worker_tick: false })";
  assert.strictEqual(
    (src.match(new RegExp(needle.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "g")) || []).length,
    2,
    "assign and clear explicit display refresh"
  );
  assert.ok(
    src.includes("await refreshRealState(sym, { full: true, worker_tick: false });"),
    "START display refresh without worker tick"
  );
  assert.ok(src.includes("worker_tick: opts.worker_tick !== false"), "global full default unchanged");
}

function test_post_body_display_full_no_tick() {
  const body = realStatePostBody("DOGEUSDT", { full: true, worker_tick: false });
  assert.strictEqual(body.state_mode, "full");
  assert.strictEqual(body.full_state, true);
  assert.strictEqual(body.worker_tick, false);
}

function test_post_body_default_full_still_ticks() {
  const body = realStatePostBody("DOGEUSDT", { full: true });
  assert.strictEqual(body.worker_tick, true);
}

function test_post_body_light_unchanged() {
  const body = realStatePostBody("DOGEUSDT", {});
  assert.strictEqual(body.state_mode, "light");
  assert.strictEqual(body.worker_tick, false);
}

function test_trailing_merge_display_does_not_force_tick() {
  function merge(prev, incoming) {
    prev = prev || {};
    return {
      full: !!(prev.full || incoming.full),
      worker_tick: !!(prev.worker_tick || incoming.worker_tick),
    };
  }
  const merged = merge({ full: true, worker_tick: false }, { full: true, worker_tick: false });
  assert.strictEqual(merged.worker_tick, false);
  const escalated = merge({ full: true, worker_tick: false }, { worker_tick: true });
  assert.strictEqual(escalated.worker_tick, true);
}

function run() {
  assertProductionP4Wiring();
  test_post_body_display_full_no_tick();
  test_post_body_default_full_still_ticks();
  test_post_body_light_unchanged();
  test_trailing_merge_display_does_not_force_tick();
  console.log("test_hlm_chart_p4_confirmed_state_refresh_v1: OK");
}

run();