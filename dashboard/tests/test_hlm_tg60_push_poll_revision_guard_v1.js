/**
 * TG60 — poll and SSE share trade-generation + state_revision apply gate.
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const HM = path.join(__dirname, "../static/js/research/hlm_hedge_manager_v1.js");

function extractFunctionSource(src, name, endAnchor) {
  const anchor = "function " + name;
  const start = src.indexOf(anchor);
  if (start < 0) throw new Error(name + " missing");
  const end = src.indexOf(endAnchor, start + anchor.length);
  if (end < 0) throw new Error(name + " end anchor missing: " + endAnchor);
  return src.slice(start, end).trim();
}

function loadRevisionGuardBundle() {
  const src = fs.readFileSync(HM, "utf8");
  const block = [
    "var _hlmStatePushLastApplied = null;",
    extractFunctionSource(src, "hlmStatePushStore", "\n\n  function stateRevisionFromRealBody"),
    extractFunctionSource(src, "stateRevisionFromRealBody", "\n\n  function tradeGenerationFromRealBody"),
    extractFunctionSource(src, "tradeGenerationFromRealBody", "\n\n  function noteHlmStatePushApplied"),
    extractFunctionSource(src, "noteHlmStatePushApplied", "\n\n  function shouldApplyIncomingRealState"),
    extractFunctionSource(src, "shouldApplyIncomingRealState", "\n\n  async function applyRealStateBody"),
  ].join("\n\n");
  const ctx = { _hlmStatePushLastApplied: null };
  vm.runInNewContext(block, ctx);
  return ctx;
}

function sessBody(rev, tg) {
  return { ok: true, session: { state_revision: rev, trade_generation: tg } };
}

function run() {
  const g = loadRevisionGuardBundle();
  const sym = "DOGEUSDT";
  g._hlmStatePushLastApplied = null;

  assert.strictEqual(g.shouldApplyIncomingRealState(sym, sessBody(100, 5), { source: "poll" }), true);
  g.noteHlmStatePushApplied(sym, {
    state_revision: 100,
    trade_generation: 5,
  });

  assert.strictEqual(
    g.shouldApplyIncomingRealState(sym, sessBody(99, 5), { source: "sse", seq: 2 }),
    false,
    "stale SSE revision 99 after poll 100"
  );
  assert.strictEqual(
    g.shouldApplyIncomingRealState(sym, sessBody(101, 5), { source: "sse", seq: 2 }),
    true,
    "newer SSE revision 101 accepted"
  );
  g.noteHlmStatePushApplied(sym, { seq: 2, state_revision: 101, trade_generation: 5 });

  assert.strictEqual(
    g.shouldApplyIncomingRealState(sym, sessBody(100, 5), { source: "poll" }),
    false,
    "stale poll revision 100 after SSE 101"
  );

  assert.strictEqual(g.shouldApplyIncomingRealState(sym, sessBody(101, 5), { source: "poll" }), true);
  assert.strictEqual(
    g.shouldApplyIncomingRealState(sym, sessBody(101, 5), { source: "sse", seq: 3 }),
    true,
    "identical revision remains idempotent for SSE"
  );

  g.noteHlmStatePushApplied(sym, { state_revision: 102, trade_generation: 5 });
  assert.strictEqual(
    g.shouldApplyIncomingRealState(sym, sessBody(102, 5), { source: "sse", seq: 2 }),
    false,
    "SSE seq regression rejected"
  );

  assert.strictEqual(g.shouldApplyIncomingRealState(sym, sessBody(103, 5), { source: "sse", seq: 4 }), true);
  g.noteHlmStatePushApplied(sym, { seq: 4, state_revision: 103, trade_generation: 5 });

  assert.strictEqual(g.shouldApplyIncomingRealState(sym, sessBody(1, 6), { source: "poll" }), true);
  g.noteHlmStatePushApplied(sym, { state_revision: 1, trade_generation: 6 });

  const last = g.hlmStatePushStore()[sym];
  assert.strictEqual(last.seq, 4, "poll note must not erase last SSE seq");
  assert.strictEqual(last.state_revision, 1);
  assert.strictEqual(last.trade_generation, 6);

  g._hlmStatePushLastApplied = null;
  g.noteHlmStatePushApplied(sym, { seq: 10, state_revision: 50, trade_generation: 7 });
  g.noteHlmStatePushApplied(sym, { state_revision: 55, trade_generation: 7 });
  const merged = g.hlmStatePushStore()[sym];
  assert.strictEqual(merged.seq, 10);
  assert.strictEqual(merged.state_revision, 55);
}

run();
console.log("test_hlm_tg60_push_poll_revision_guard_v1.js: OK");