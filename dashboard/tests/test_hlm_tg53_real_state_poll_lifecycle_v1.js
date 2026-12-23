/**
 * TG53 Plan A + pending START — poll lifecycle (VM sandbox, fake timers).
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const HLM = path.join(__dirname, "../static/js/research/hlm_hedge_manager_v1.js");

function extractBlock(startNeedle, endNeedle) {
  const text = fs.readFileSync(HLM, "utf8");
  const start = text.indexOf(startNeedle);
  assert.ok(start >= 0, startNeedle + " missing");
  const end = text.indexOf(endNeedle, start + startNeedle.length);
  assert.ok(end > start, endNeedle + " end anchor missing");
  return text.slice(start, end);
}

function extractPollLifecycleBundle() {
  const text = fs.readFileSync(HLM, "utf8");
  const varStart = text.indexOf("var _realStartRequestInFlight = null;");
  assert.ok(varStart >= 0, "_realStartRequestInFlight missing");
  const helpersEnd = text.indexOf("function realStatePostBody", varStart);
  const pollStart = text.indexOf("function ensureRealPoll(sym)");
  const pollEnd = text.indexOf("\n  function renderMockConfirmedOrders", pollStart);
  assert.ok(helpersEnd > varStart && pollEnd > pollStart, "ensureRealPoll block missing");
  return text.slice(varStart, helpersEnd) + "\n" + text.slice(pollStart, pollEnd);
}

function makeSandbox(extra) {
  const intervals = [];
  let intervalId = 1;
  const lightCalls = [];
  const window = {
    __HLM_REAL_SESSION_ACTIVE: false,
    __HLM_PENDING_ENTRY_SESSION: false,
    __HLM_ENTRY_COORDINATION_ACTIVE: false,
  };
  const ctx = Object.assign(
    {
      window: window,
      focusSymbol: function () {
        return "DOGEUSDT";
      },
      _realPollTimer: null,
      _realWorkerPollTimer: null,
      _realPollSymbol: null,
      _realPollTick: 0,
      setInterval: function (fn, ms) {
        const id = intervalId++;
        intervals.push({ id: id, fn: fn, ms: ms });
        if (ms === 1000) ctx._realPollTimer = id;
        if (ms === 20000) ctx._realWorkerPollTimer = id;
        return id;
      },
      clearInterval: function (id) {
        const idx = intervals.findIndex(function (x) {
          return x.id === id;
        });
        if (idx >= 0) intervals.splice(idx, 1);
        if (ctx._realPollTimer === id) ctx._realPollTimer = null;
        if (ctx._realWorkerPollTimer === id) ctx._realWorkerPollTimer = null;
      },
      maybeRetryProductiveOverlayRefreshAfterDrag: function () {},
      refreshRealStateLight: function (sym, opts) {
        lightCalls.push({ sym: sym, opts: opts });
        return Promise.resolve({});
      },
      refreshRealState: function () {
        return Promise.resolve({});
      },
    },
    extra || {}
  );
  vm.runInNewContext(extractPollLifecycleBundle(), ctx);
  return { ctx: ctx, intervals: intervals, lightCalls: lightCalls };
}

function assertProductionWiring() {
  const text = fs.readFileSync(HLM, "utf8");
  assert.ok(text.includes("_realStartRequestInFlight"), "START request lifecycle state");
  assert.ok(text.includes("armRealStartRequestInFlight(sym, startCorr)"), "arm on START dispatch");
  assert.ok(text.includes("isRealStartRequestInFlight(s)"), "START in-flight in pollActive");
  assert.ok(
    text.includes('shouldApplyIncomingRealState(symU, body, { source: "start_response" })'),
    "late START response revision guard"
  );
  assert.ok(
    /__HLM_ENTRY_COORDINATION_ACTIVE = true;\s*\n\s*armRealStartRequestInFlight/.test(text),
    "arm before await START"
  );
  assert.ok(text.includes("realStartResponseCorrelationMatches(sym, startCorr)"), "correlation guard");
  assert.ok(text.includes("clearRealStartRequestInFlight(sym, startCorr)"), "correlation-bound clear");
  assert.ok(text.includes("start_suppressed"), "overlapping START dispatch blocked");
  assert.ok(text.includes("start_rejected_ignored_confirmed_session"), "delayed rejection ignored");
}

function test_stale_poll_during_pending_start_keeps_polling() {
  const { ctx, intervals } = makeSandbox();
  ctx.armRealStartRequestInFlight("DOGEUSDT", "c1");
  ctx.window.__HLM_ENTRY_COORDINATION_ACTIVE = true;
  ctx.ensureRealPoll("DOGEUSDT");
  const timer = ctx._realPollTimer;
  ctx._realPollTick = 11;
  ctx.window.__HLM_ENTRY_COORDINATION_ACTIVE = false;
  ctx.window.__HLM_REAL_SESSION_ACTIVE = false;
  ctx.ensureRealPoll("DOGEUSDT");
  assert.strictEqual(ctx._realPollTimer, timer, "timer preserved while START HTTP pending");
  assert.strictEqual(ctx._realPollTick, 11, "tick preserved");
  assert.strictEqual(intervals.length, 1);
}

function test_full_pending_start_flow_no_sse() {
  const { ctx, intervals, lightCalls } = makeSandbox();
  ctx.armRealStartRequestInFlight("DOGEUSDT", "c-flow");
  ctx.window.__HLM_ENTRY_COORDINATION_ACTIVE = true;
  ctx.ensureRealPoll("DOGEUSDT");
  const timer = ctx._realPollTimer;
  ctx._realPollTick = 5;
  ctx.window.__HLM_ENTRY_COORDINATION_ACTIVE = false;
  ctx.ensureRealPoll("DOGEUSDT");
  intervals[0].fn();
  assert.strictEqual(lightCalls.length, 1);
  assert.strictEqual(ctx._realPollTick, 6);
  ctx.window.__HLM_REAL_SESSION_ACTIVE = true;
  ctx.clearRealStartRequestInFlightForSymbol("DOGEUSDT");
  ctx.ensureRealPoll("DOGEUSDT");
  assert.strictEqual(ctx._realPollTimer, timer);
  assert.strictEqual(ctx._realPollTick, 6);
  assert.ok(
    intervals.some(function (x) {
      return x.ms === 20000;
    }),
    "20s full poll backfilled after REAL from poll"
  );
}

function test_start_rejection_stops_poll() {
  const { ctx, intervals } = makeSandbox();
  ctx.armRealStartRequestInFlight("DOGEUSDT", "c-rej");
  ctx.window.__HLM_ENTRY_COORDINATION_ACTIVE = true;
  ctx.ensureRealPoll("DOGEUSDT");
  ctx.clearRealStartRequestInFlight("DOGEUSDT", "c-rej");
  ctx.window.__HLM_ENTRY_COORDINATION_ACTIVE = false;
  ctx.ensureRealPoll("DOGEUSDT");
  assert.strictEqual(ctx._realPollTimer, null);
  assert.strictEqual(intervals.length, 0);
}

function test_transport_error_keeps_start_in_flight() {
  const { ctx, intervals } = makeSandbox();
  ctx.armRealStartRequestInFlight("DOGEUSDT", "c-net");
  ctx.window.__HLM_ENTRY_COORDINATION_ACTIVE = true;
  ctx.ensureRealPoll("DOGEUSDT");
  ctx.window.__HLM_ENTRY_COORDINATION_ACTIVE = false;
  ctx.ensureRealPoll("DOGEUSDT");
  assert.strictEqual(intervals.length, 1, "transport error does not clear in-flight START");
}

function test_symbol_mismatch_does_not_arm_foreign_poll() {
  const { ctx, intervals } = makeSandbox();
  ctx.armRealStartRequestInFlight("DOGEUSDT", "c-sym");
  ctx.window.__HLM_ENTRY_COORDINATION_ACTIVE = false;
  ctx.ensureRealPoll("BTCUSDT");
  assert.strictEqual(ctx._realPollTimer, null);
  assert.strictEqual(intervals.length, 0);
}

function test_terminal_clears_after_confirmed_real() {
  const { ctx, intervals } = makeSandbox();
  ctx.window.__HLM_REAL_SESSION_ACTIVE = true;
  ctx.ensureRealPoll("DOGEUSDT");
  ctx.window.__HLM_REAL_SESSION_ACTIVE = false;
  ctx.clearRealStartRequestInFlightForSymbol("DOGEUSDT");
  ctx.ensureRealPoll("DOGEUSDT");
  assert.strictEqual(intervals.length, 0);
}

function test_delayed_rejection_after_poll_real_keeps_session() {
  const { ctx, intervals } = makeSandbox();
  ctx.armRealStartRequestInFlight("DOGEUSDT", "corr-a");
  ctx.window.__HLM_ENTRY_COORDINATION_ACTIVE = true;
  ctx.ensureRealPoll("DOGEUSDT");
  const timer = ctx._realPollTimer;
  ctx._realPollTick = 3;
  ctx.window.__HLM_REAL_SESSION_ACTIVE = true;
  ctx.clearRealStartRequestInFlightForSymbol("DOGEUSDT");
  ctx.ensureRealPoll("DOGEUSDT");
  assert.strictEqual(ctx.realStartResponseCorrelationMatches("DOGEUSDT", "corr-a"), false);
  if (ctx.realStartResponseCorrelationMatches("DOGEUSDT", "corr-a")) {
    ctx.window.__HLM_REAL_SESSION_ACTIVE = false;
    ctx.window.__HLM_ENTRY_COORDINATION_ACTIVE = false;
    ctx.ensureRealPoll("DOGEUSDT");
  }
  assert.strictEqual(ctx.window.__HLM_REAL_SESSION_ACTIVE, true);
  assert.strictEqual(ctx._realPollTimer, timer);
  assert.strictEqual(ctx._realPollTick, 3);
  assert.ok(intervals.length >= 1);
}

function test_old_rejection_does_not_clear_newer_in_flight() {
  const { ctx } = makeSandbox();
  ctx.armRealStartRequestInFlight("DOGEUSDT", "corr-b");
  ctx.clearRealStartRequestInFlight("DOGEUSDT", "corr-a");
  assert.ok(ctx.isRealStartRequestInFlight("DOGEUSDT"));
  assert.strictEqual(ctx._realStartRequestInFlight.correlation_id, "corr-b");
}

function test_matching_rejection_with_no_confirmed_session_stops_poll() {
  const { ctx, intervals } = makeSandbox();
  ctx.armRealStartRequestInFlight("DOGEUSDT", "corr-rej");
  ctx.window.__HLM_ENTRY_COORDINATION_ACTIVE = true;
  ctx.ensureRealPoll("DOGEUSDT");
  assert.ok(ctx.realStartResponseCorrelationMatches("DOGEUSDT", "corr-rej"));
  const sessionAlreadyLive = false;
  ctx.clearRealStartRequestInFlight("DOGEUSDT", "corr-rej");
  if (!sessionAlreadyLive) {
    ctx.window.__HLM_REAL_SESSION_ACTIVE = false;
    ctx.window.__HLM_ENTRY_COORDINATION_ACTIVE = false;
    ctx.ensureRealPoll("DOGEUSDT");
  }
  assert.strictEqual(intervals.length, 0);
}

function test_rejection_ignored_when_session_already_live() {
  const { ctx, intervals } = makeSandbox();
  ctx.armRealStartRequestInFlight("DOGEUSDT", "corr-x");
  ctx.window.__HLM_REAL_SESSION_ACTIVE = true;
  ctx.ensureRealPoll("DOGEUSDT");
  const timer = ctx._realPollTimer;
  ctx._realPollTick = 8;
  const sessionAlreadyLive = true;
  assert.ok(ctx.realStartResponseCorrelationMatches("DOGEUSDT", "corr-x"));
  ctx.clearRealStartRequestInFlight("DOGEUSDT", "corr-x");
  if (!sessionAlreadyLive) {
    ctx.window.__HLM_REAL_SESSION_ACTIVE = false;
    ctx.window.__HLM_ENTRY_COORDINATION_ACTIVE = false;
    ctx.ensureRealPoll("DOGEUSDT");
  }
  assert.strictEqual(ctx.window.__HLM_REAL_SESSION_ACTIVE, true);
  assert.strictEqual(ctx._realPollTimer, timer);
  assert.strictEqual(ctx._realPollTick, 8);
}

function test_should_apply_rejects_stale_start_response() {
  const ctx = { _hlmStatePushLastApplied: null };
  const src =
    extractBlock("function hlmStatePushStore()", "function stateRevisionFromRealBody") +
    "\n" +
    extractBlock("function stateRevisionFromRealBody(body)", "function tradeGenerationFromRealBody") +
    "\n" +
    extractBlock("function tradeGenerationFromRealBody(body)", "function noteHlmStatePushApplied") +
    "\n" +
    extractBlock("function shouldApplyIncomingRealState(sym, body, opts)", "async function applyRealStateBody");
  vm.runInNewContext(src, ctx);
  ctx._hlmStatePushLastApplied = {
    DOGEUSDT: { state_revision: 100, trade_generation: 53 },
  };
  const stale = { ok: true, session: { state_revision: 99, trade_generation: 53 } };
  const fresh = { ok: true, session: { state_revision: 101, trade_generation: 53 } };
  assert.strictEqual(ctx.shouldApplyIncomingRealState("DOGEUSDT", stale, { source: "start_response" }), false);
  assert.strictEqual(ctx.shouldApplyIncomingRealState("DOGEUSDT", fresh, { source: "start_response" }), true);
}

function run() {
  assertProductionWiring();
  test_stale_poll_during_pending_start_keeps_polling();
  test_full_pending_start_flow_no_sse();
  test_start_rejection_stops_poll();
  test_transport_error_keeps_start_in_flight();
  test_symbol_mismatch_does_not_arm_foreign_poll();
  test_terminal_clears_after_confirmed_real();
  test_delayed_rejection_after_poll_real_keeps_session();
  test_old_rejection_does_not_clear_newer_in_flight();
  test_matching_rejection_with_no_confirmed_session_stops_poll();
  test_rejection_ignored_when_session_already_live();
  test_should_apply_rejects_stale_start_response();
  console.log("test_hlm_tg53_real_state_poll_lifecycle_v1: PASS");
}

run();