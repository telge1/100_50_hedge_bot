/**
 * TG50 — initial TP stale-revision rebase wiring + eligible predicate behavior.
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const RC = path.join(__dirname, "../static/js/research/research_charts.js");

function extractFunctionSource(src, name, endAnchor) {
  const anchor = "function " + name;
  const start = src.indexOf(anchor);
  if (start < 0) throw new Error(name + " missing");
  const end = src.indexOf(endAnchor, start + anchor.length);
  if (end < 0) throw new Error(name + " end anchor missing: " + endAnchor);
  return src.slice(start, end).trim();
}

function loadEligibleBundle() {
  const src = fs.readFileSync(RC, "utf8");
  assert.ok(src.includes("function hlmPreviewDragAttemptStaleRebase"), "stale rebase helper");
  assert.ok(src.includes("stale_recovery_rebase"), "rebase revision_source");
  assert.ok(src.includes("rebasedFlag.done = true"), "at-most-once rebase guard");

  global.__HLM_REAL_SESSION_ACTIVE = true;
  global.__HLM_REAL_SESSION_IDENTITY = {
    symbol: "DOGEUSDT",
    live_setup_id: "hlm-doge-live",
    trade_generation: 50,
  };
  global.__HLM_LAST_REAL_STATE_SESSION = {
    live_setup_id: "hlm-doge-live",
    trade_generation: 50,
  };
  global.__HLM_PREVIEW_STRATEGY_EDITABLE = { trade_generation: 50, live_setup_id: "hlm-doge-live" };
  global.__HLM_INITIAL_LONG_TP_PREVIEW_STRATEGY_EDITABLE = true;
  global.__HLM_LIVE_LAST_PREVIEW = {
    chart_line_unified: { hedge_action: "initial_long_tp", drawing_id: "iltp-draw-1" },
  };
  const ctx = { window: global };
  const block = [
    extractFunctionSource(src, "realSessionIdentityMatchesDrag", "\n\n  function previewStrategyPreSubmitEditable"),
    extractFunctionSource(
      src,
      "previewStrategyPreSubmitEditable",
      "\n\n  function realPartialTpExitOverlayId"
    ),
    extractFunctionSource(
      src,
      "hlmPreviewDragStaleRebaseEligible",
      "\n\n  async function hlmPreviewDragAttemptStaleRebase"
    ),
  ].join("\n\n");
  vm.runInNewContext(block, ctx);
  return ctx;
}

function run() {
  const m = loadEligibleBundle();
  const req = { hedge_action: "initial_long_tp", sim_drawing_id: "iltp-draw-1", trigger_price: "0.051" };
  const recOk = { recovered: true, acceptance: { accepted: true } };
  assert.strictEqual(
    m.hlmPreviewDragStaleRebaseEligible("DOGEUSDT", req, recOk),
    true
  );

  global.__HLM_LAST_REAL_STATE_SESSION = {
    live_setup_id: "hlm-doge-live",
    trade_generation: 51,
  };
  assert.strictEqual(
    m.hlmPreviewDragStaleRebaseEligible("DOGEUSDT", req, recOk),
    false,
    "TG mismatch blocks rebase"
  );
  global.__HLM_LAST_REAL_STATE_SESSION = {
    live_setup_id: "hlm-doge-live",
    trade_generation: 50,
  };

  const recFail = { recovered: true, acceptance: { accepted: false } };
  assert.strictEqual(m.hlmPreviewDragStaleRebaseEligible("DOGEUSDT", req, recFail), false);

  global.__HLM_LIVE_LAST_PREVIEW.chart_line_unified.drawing_id = "other";
  assert.strictEqual(m.hlmPreviewDragStaleRebaseEligible("DOGEUSDT", req, recOk), false);
}

run();
console.log("test_hlm_tg50_preview_drag_stale_rebase_v1.js: OK");