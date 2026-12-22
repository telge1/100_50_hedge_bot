/**
 * HLM chart performance P2 — refreshRealState trailing intent (Package 2 + R2 D1).
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const HLM = path.join(__dirname, "../static/js/research/hlm_hedge_manager_v1.js");

function assertProductionTrailingWiring() {
  const src = fs.readFileSync(HLM, "utf8");
  assert.ok(src.includes("var _realStateTrailingBySymbol = null"), "per-symbol trailing map");
  assert.ok(src.includes("var _realStateTrailingOrder = null"), "trailing FIFO order");
  assert.ok(src.includes("function mergeRealStateTrailingIntent"), "merge fn");
  assert.ok(src.includes("function dispatchRealStateTrailingFollowUp"), "dispatch fn");
  assert.ok(src.includes("dispatchRealStateTrailingFollowUp();"), "finally dispatch");
  const rs = src.indexOf("async function refreshRealState");
  const block = src.slice(rs, rs + 2800);
  assert.ok(block.includes("mergeRealStateTrailingIntent(key, opts)"), "merge on in-flight");
}

function mergeTrailingOpts(prev, incomingOpts) {
  prev = prev || {};
  return {
    full: !!(prev.full || incomingOpts.full),
    force_panel_refresh: !!(prev.force_panel_refresh || incomingOpts.force_panel_refresh),
    worker_tick: !!(prev.worker_tick || incomingOpts.worker_tick),
    pending_bind: !!(prev.pending_bind || incomingOpts.pending_bind),
    skip_overlay_refresh: !!(prev.skip_overlay_refresh && incomingOpts.skip_overlay_refresh),
    skip_panel_refresh: !!(prev.skip_panel_refresh && incomingOpts.skip_panel_refresh),
  };
}

function makeTrailingHarness() {
  let lastTg = 44;
  let bySymbol = null;
  let order = null;
  let flightPromise = null;
  const requests = [];

  function ensureStore() {
    if (!bySymbol) bySymbol = {};
    if (!order) order = [];
  }

  function merge(sym, opts) {
    opts = opts || {};
    const key = String(sym || "DOGEUSDT").toUpperCase();
    const incomingOpts = {
      full: opts.full === true,
      force_panel_refresh: opts.force_panel_refresh === true,
      worker_tick: opts.worker_tick === true,
      pending_bind: opts.pending_bind === true,
      skip_overlay_refresh: opts.skip_overlay_refresh === true,
      skip_panel_refresh: opts.skip_panel_refresh === true,
    };
    ensureStore();
    const existing = bySymbol[key];
    if (!existing) {
      bySymbol[key] = { key: key, opts: incomingOpts, tg: lastTg };
      if (order.indexOf(key) < 0) order.push(key);
      return;
    }
    existing.opts = mergeTrailingOpts(existing.opts, incomingOpts);
    existing.tg = lastTg;
  }

  function dispatchFollowUp() {
    if (!order || !order.length || !bySymbol) {
      bySymbol = null;
      order = null;
      return Promise.resolve();
    }
    const key = String(order.shift() || "").toUpperCase();
    const trailing = bySymbol[key];
    delete bySymbol[key];
    if (!Object.keys(bySymbol).length) {
      bySymbol = null;
      order = null;
    }
    if (!trailing || !trailing.key) return dispatchFollowUp();
    return refresh(trailing.key, Object.assign({}, trailing.opts));
  }

  async function refresh(sym, opts) {
    const key = String(sym || "DOGEUSDT").toUpperCase();
    if (flightPromise) {
      merge(key, opts);
      return flightPromise;
    }
    flightPromise = (async function () {
      try {
        requests.push({ key: key, opts: Object.assign({}, opts) });
        await new Promise(function (r) { setTimeout(r, opts.delayMs || 5); });
        return { ok: true };
      } finally {
        flightPromise = null;
        await dispatchFollowUp();
      }
    })();
    return flightPromise;
  }

  return { refresh, requests, merge, bySymbol: function () { return bySymbol; }, order: function () { return order; } };
}

async function test_slow_light_plus_full_yields_two_requests_full_wins() {
  const h = makeTrailingHarness();
  const p1 = h.refresh("DOGEUSDT", { delayMs: 20 });
  await new Promise(function (r) { setTimeout(r, 1); });
  const p2 = h.refresh("DOGEUSDT", { full: true });
  await p1;
  await p2;
  await new Promise(function (r) { setTimeout(r, 40); });
  assert.strictEqual(h.requests.length, 2);
  assert.strictEqual(h.requests[1].opts.full, true);
}

async function test_doge_then_btc_during_flight_both_run_fifo() {
  const h = makeTrailingHarness();
  void h.refresh("DOGEUSDT", { delayMs: 25 });
  await new Promise(function (r) { setTimeout(r, 2); });
  void h.refresh("BTCUSDT", { full: true, worker_tick: true });
  await new Promise(function (r) { setTimeout(r, 80); });
  assert.strictEqual(h.requests.length, 2);
  assert.strictEqual(h.requests[0].key, "DOGEUSDT");
  assert.strictEqual(h.requests[1].key, "BTCUSDT");
  assert.strictEqual(h.requests[1].opts.full, true);
  assert.strictEqual(h.requests[1].opts.worker_tick, true);
}

async function test_doge_queued_then_btc_then_more_doge_merges_same_symbol() {
  const h = makeTrailingHarness();
  void h.refresh("DOGEUSDT", { delayMs: 30 });
  await new Promise(function (r) { setTimeout(r, 1); });
  void h.refresh("DOGEUSDT", { pending_bind: true });
  void h.refresh("BTCUSDT", {});
  void h.refresh("DOGEUSDT", { full: true });
  await new Promise(function (r) { setTimeout(r, 120); });
  assert.strictEqual(h.requests.length, 3);
  assert.strictEqual(h.requests[0].key, "DOGEUSDT");
  assert.strictEqual(h.requests[1].key, "DOGEUSDT");
  assert.strictEqual(h.requests[1].opts.full, true);
  assert.strictEqual(h.requests[1].opts.pending_bind, true);
  assert.strictEqual(h.requests[2].key, "BTCUSDT");
}

async function test_repeated_intents_collapse_to_one_follow_up() {
  const h = makeTrailingHarness();
  void h.refresh("DOGEUSDT", { delayMs: 30 });
  await new Promise(function (r) { setTimeout(r, 1); });
  void h.refresh("DOGEUSDT", { pending_bind: true });
  void h.refresh("DOGEUSDT", { full: true });
  await new Promise(function (r) { setTimeout(r, 60); });
  assert.strictEqual(h.requests.length, 2);
  assert.strictEqual(h.requests[1].opts.full, true);
  assert.strictEqual(h.requests[1].opts.pending_bind, true);
}

async function test_no_intent_during_flight_no_extra_request() {
  const h = makeTrailingHarness();
  await h.refresh("DOGEUSDT", { delayMs: 5 });
  assert.strictEqual(h.requests.length, 1);
}

async function test_btc_full_does_not_force_worker_tick_on_queued_doge_light() {
  const h = makeTrailingHarness();
  void h.refresh("DOGEUSDT", { delayMs: 25 });
  await new Promise(function (r) { setTimeout(r, 2); });
  void h.refresh("BTCUSDT", { full: true, worker_tick: true });
  await new Promise(function (r) { setTimeout(r, 80); });
  assert.strictEqual(h.requests[1].opts.worker_tick, true);
  assert.strictEqual(h.requests[0].opts.worker_tick, undefined);
}

function test_merge_full_dominates_light() {
  const h = makeTrailingHarness();
  h.merge("DOGEUSDT", { full: false });
  h.merge("DOGEUSDT", { full: true });
  assert.strictEqual(h.bySymbol().DOGEUSDT.opts.full, true);
}

async function run() {
  assertProductionTrailingWiring();
  await test_slow_light_plus_full_yields_two_requests_full_wins();
  await test_doge_then_btc_during_flight_both_run_fifo();
  await test_doge_queued_then_btc_then_more_doge_merges_same_symbol();
  await test_repeated_intents_collapse_to_one_follow_up();
  await test_no_intent_during_flight_no_extra_request();
  await test_btc_full_does_not_force_worker_tick_on_queued_doge_light();
  test_merge_full_dominates_light();
  console.log("test_hlm_chart_p2_real_state_trailing_v1: OK");
}

run().catch(function (err) {
  console.error(err);
  process.exit(1);
});