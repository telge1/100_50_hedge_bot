/**
 * DIRECT_STATE_PUSH — canonical hlm-exit overlay IDs + renderer-shaped pushed rows.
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

function loadMergeBundle() {
  const src = fs.readFileSync(RC, "utf8");
  const pushStart = src.indexOf('type: "line"');
  const orderPush = src.indexOf("next.push({", src.indexOf("Object.keys(omap).forEach"));
  const pushBlock = src.slice(orderPush, orderPush + 800);
  assert.ok(
    pushBlock.includes('type: "line"') && pushBlock.includes('kind: "horizontal"'),
    "order_map push-create must use line/horizontal renderer contract"
  );
  assert.ok(!pushBlock.includes('type: "hline"'), "order_map push must not use hline");

  const ctx = { window: global };
  const block = [
    extractFunctionSource(src, "hlmOverlayExitKind", "\n  var HLM_OPERATOR_SIM_DISPLAY_EXIT_KINDS"),
    extractFunctionSource(
      src,
      "realPartialTpExitOverlayId",
      "\n\n  function realHedgeExitOverlayId"
    ),
    extractFunctionSource(src, "realHedgeExitOverlayId", "\n\n  function syncHlmHedgeBindingToPanes"),
    extractFunctionSource(
      src,
      "hasRealPartialTpOrderBound",
      "\n\n  function paneHasRealHedgeOpenOverlay"
    ),
    extractFunctionSource(
      src,
      "mergeHlmHedgeOverlayExclusivity",
      "\n\n  function hlmPriceNumericEqual"
    ),
    extractFunctionSource(
      src,
      "mergeHlmPartialTpOverlayExclusivity",
      "\n\n  function buildHlmHedgeBindingFromWindow"
    ),
  ].join("\n\n");
  vm.runInNewContext(block, ctx);

  return ctx;
}

function pushStyleOverlay(setupBase, chartKind, price) {
  const overlayId = "hlm-exit:" + setupBase + ":" + chartKind;
  return {
    id: overlayId,
    type: "line",
    kind: "horizontal",
    symbol: "DOGEUSDT",
    price: Number(price),
    axis_price_label: String(price),
    visible: true,
    style: { color: "#e53935", width: 2, line_style: "solid", opacity: 1 },
    metadata: {
      hlm_exit_kind: chartKind,
      hlm_system: true,
      owner: "HLM_LIVE_REAL",
      hlm_state_push_applied: true,
    },
  };
}

function run() {
  const m = loadMergeBundle();
  const setup = "hlm-doge-tg46";
  global.__HLM_HEDGE_SETUP_ID = setup + "-live";
  global.__HLM_REAL_SESSION_ACTIVE = true;
  global.__HLM_REAL_HEDGE_SIM_DRAWING_ID = null;
  global.__HLM_REAL_PARTIAL_TP_SIM_DRAWING_ID = null;
  global.__HLM_REAL_PARTIAL_TP_ORDER_ID = null;
  global.__HLM_REAL_PARTIAL_TP_LIVE_LINE_REF = null;

  const hedgeId = m.realHedgeExitOverlayId(setup + "-live");
  const tpId = m.realPartialTpExitOverlayId(setup + "-live");

  const hedgePush = pushStyleOverlay(setup, "hedge_open_real", "0.41234");
  assert.strictEqual(hedgePush.id, hedgeId);
  assert.strictEqual(hedgePush.kind, "horizontal");

  let merged = m.mergeHlmHedgeOverlayExclusivity([hedgePush], "DOGEUSDT");
  assert.strictEqual(merged.length, 1);
  assert.strictEqual(merged[0].id, hedgeId);

  const staleDup = pushStyleOverlay(setup, "hedge_open_real", "0.40999");
  staleDup.id = hedgeId + ":line";
  merged = m.mergeHlmHedgeOverlayExclusivity([hedgePush, staleDup], "DOGEUSDT");
  assert.strictEqual(
    merged.filter(function (o) {
      return m.hlmOverlayExitKind(o) === "hedge_open_real";
    }).length,
    1
  );
  assert.strictEqual(merged[0].id, hedgeId);

  const tpPush = pushStyleOverlay(setup, "hedge_close_25_real", "0.42000");
  assert.strictEqual(tpPush.id, tpId);
  merged = m.mergeHlmPartialTpOverlayExclusivity([tpPush], "DOGEUSDT");
  assert.strictEqual(merged.length, 1);
  assert.strictEqual(merged[0].id, tpId);

  const reHedgePush = pushStyleOverlay(setup, "re_hedge_real", "0.40500");
  assert.strictEqual(reHedgePush.id, "hlm-exit:" + setup + ":re_hedge_real");

  const simPreview = {
    id: "sim-hedge-preview:line",
    metadata: { hedge_action: "hedge_open_50", drawing_id: "sim-hedge-preview" },
  };
  merged = m.mergeHlmHedgeOverlayExclusivity([hedgePush, simPreview], "DOGEUSDT");
  assert.ok(
    !merged.some(function (o) {
      return o && String(o.metadata && o.metadata.hedge_action) === "hedge_open_50";
    })
  );
  assert.strictEqual(merged.length, 1);
  assert.strictEqual(merged[0].id, hedgeId);

  delete global.__HLM_HEDGE_SETUP_ID;
  delete global.__HLM_REAL_SESSION_ACTIVE;
}

run();
console.log("test_hlm_direct_state_push_canonical_overlay_id_v1.js: OK");