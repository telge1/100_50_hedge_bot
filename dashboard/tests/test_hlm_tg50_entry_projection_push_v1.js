/**
 * TG50 — market entry line from canonical_projection.primary_entry (push path).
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

function loadEntryHarness() {
  const src = fs.readFileSync(RC, "utf8");
  const syncCalls = [];
  const pane = { id: "p0", pendingOverlays: [], symbol: "DOGEUSDT" };
  const ctx = {
    window: global,
    __HLM_HEDGE_SETUP_ID: "hlm-doge-tg50-live",
    panesForSymbol: function () {
      return [pane];
    },
    syncOverlays: function (p, next) {
      p.pendingOverlays = next;
      syncCalls.push(next.slice());
    },
    syncCalls: syncCalls,
    pane: pane,
  };
  const block = [
    extractFunctionSource(src, "hlmOverlayExitKind", "\n  var HLM_OPERATOR_SIM_DISPLAY_EXIT_KINDS"),
    extractFunctionSource(src, "hlmPriceNumericEqual", "\n\n  function hlmOverlayMatchesNativeAmendGuard"),
    extractFunctionSource(
      src,
      "applyHlmEntryLineFromPushedState",
      "\n\n  function applyHlmChartsFromPushedState"
    ),
  ].join("\n\n");
  vm.runInNewContext(block, ctx);
  return ctx;
}

function run() {
  const h = loadEntryHarness();
  const body = {
    real_session_active: true,
    live_setup_id: "hlm-doge-tg50-live",
    canonical_projection: {
      primary_entry: {
        resolution: "confirmed",
        avg_entry_price: "0.04934",
        quantity: "500",
        position_idx: 1,
      },
    },
    session: { trade_generation: 50 },
  };
  h.applyHlmEntryLineFromPushedState("DOGEUSDT", body);
  const rows = h.pane.pendingOverlays.filter(
    (o) => h.hlmOverlayExitKind(o) === "long_market_fill_real"
  );
  assert.strictEqual(rows.length, 1);
  assert.strictEqual(rows[0].type, "line");
  assert.strictEqual(rows[0].kind, "horizontal");
  assert.strictEqual(rows[0].id, "hlm-exit:hlm-doge-tg50:long_market_fill_real");

  h.applyHlmEntryLineFromPushedState("DOGEUSDT", body);
  assert.strictEqual(
    h.pane.pendingOverlays.filter((o) => h.hlmOverlayExitKind(o) === "long_market_fill_real").length,
    1
  );

  const shortBody = Object.assign({}, body, {
    canonical_projection: {
      primary_entry: {
        resolution: "confirmed",
        avg_entry_price: "0.0491",
        quantity: "100",
        position_idx: 2,
      },
    },
  });
  h.pane.pendingOverlays = [];
  h.applyHlmEntryLineFromPushedState("DOGEUSDT", shortBody);
  assert.strictEqual(
    h.hlmOverlayExitKind(h.pane.pendingOverlays[0]),
    "short_entry_real"
  );

  h.pane.pendingOverlays = [];
  h.applyHlmEntryLineFromPushedState("DOGEUSDT", {
    real_session_active: true,
    live_setup_id: "hlm-doge-tg50-live",
    canonical_projection: { primary_entry: { resolution: "pending" } },
  });
  assert.strictEqual(h.pane.pendingOverlays.length, 0);
}

run();
console.log("test_hlm_tg50_entry_projection_push_v1.js: OK");