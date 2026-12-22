/**
 * STALE_TRADE_GENERATION_STATE_APPLY — productive shouldApplyIncomingRealState guards.
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const HLM = path.join(__dirname, "../static/js/research/hlm_hedge_manager_v1.js");

function extractFunctionSource(src, name, endAnchor) {
  const anchor = "function " + name;
  const start = src.indexOf(anchor);
  if (start < 0) throw new Error(name + " missing");
  const end = src.indexOf(endAnchor, start + anchor.length);
  if (end < 0) throw new Error(name + " end anchor missing: " + endAnchor);
  return src.slice(start, end).trim();
}

function loadApplyGuard() {
  const src = fs.readFileSync(HLM, "utf8");
  assert.ok(src.includes("function tradeGenerationFromRealBody"), "tradeGenerationFromRealBody required");
  const prelude = [
    "var _hlmStatePushLastApplied = null;",
    extractFunctionSource(src, "hlmStatePushStore", "\n\n  function stateRevisionFromRealBody"),
    extractFunctionSource(src, "stateRevisionFromRealBody", "\n\n  function tradeGenerationFromRealBody"),
    extractFunctionSource(src, "tradeGenerationFromRealBody", "\n\n  function noteHlmStatePushApplied"),
    extractFunctionSource(src, "noteHlmStatePushApplied", "\n\n  function shouldApplyIncomingRealState"),
    extractFunctionSource(src, "shouldApplyIncomingRealState", "\n\n  async function applyRealStateBody"),
  ].join("\n\n");
  const ctx = vm.createContext({});
  vm.runInContext(prelude, ctx);
  return ctx;
}

function bodyFor(tg, rev) {
  return {
    ok: true,
    session: { trade_generation: tg, state_revision: rev },
    real_session_active: true,
  };
}

function run() {
  const m = loadApplyGuard();
  const sym = "DOGEUSDT";

  m.noteHlmStatePushApplied(sym, { seq: 100, state_revision: 42, trade_generation: 47 });

  assert.strictEqual(
    m.shouldApplyIncomingRealState(sym, bodyFor(46, 42), { source: "poll" }),
    false,
    "stale TG46 poll at same revision as TG47 push"
  );

  assert.strictEqual(
    m.shouldApplyIncomingRealState(sym, bodyFor(47, 43), { source: "poll" }),
    true,
    "same-generation newer revision still applies"
  );

  assert.strictEqual(
    m.shouldApplyIncomingRealState(sym, bodyFor(47, 41), { source: "poll" }),
    false,
    "same-generation older revision still rejected"
  );

  assert.strictEqual(
    m.shouldApplyIncomingRealState(sym, bodyFor(48, 1), { source: "poll" }),
    true,
    "newer trade generation accepted even with lower revision"
  );

  assert.strictEqual(
    m.shouldApplyIncomingRealState(sym, bodyFor(46, 42), { source: "sse", seq: 101 }),
    false,
    "stale generation rejected on SSE despite higher seq"
  );

  assert.strictEqual(
    m.shouldApplyIncomingRealState(sym, bodyFor(47, 42), { source: "sse", seq: 99 }),
    false,
    "SSE monotonic seq guard preserved"
  );

  assert.strictEqual(
    m.shouldApplyIncomingRealState(sym, bodyFor(47, 42), { source: "sse", seq: 101 }),
    true,
    "SSE same generation higher seq applies"
  );

  m.noteHlmStatePushApplied(sym, { seq: 200, state_revision: 10, trade_generation: 47 });
  assert.strictEqual(
    m.shouldApplyIncomingRealState(sym, { ok: true, session: { state_revision: 9 } }, { source: "poll" }),
    false,
    "missing incoming trade_generation still uses revision guard"
  );
}

run();
console.log("test_hlm_stale_trade_generation_state_apply_v1.js: OK");