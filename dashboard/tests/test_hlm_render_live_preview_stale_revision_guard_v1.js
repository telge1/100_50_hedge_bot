/**
 * renderLivePreviewState must not mutate UI when applyAcceptedLivePreviewRevision rejects.
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const REPO = path.resolve(__dirname, "..", "..");
const HLM_JS = path.join(REPO, "dashboard/static/js/research/hlm_hedge_manager_v1.js");
const TIMEOUT_MS = 20000;

function elStore(ids) {
  const map = {};
  ids.forEach(function (id) {
    map[id] = {
      id: id,
      hidden: false,
      value: "",
      textContent: "—",
      disabled: false,
      title: "",
      dataset: {},
      classList: { add: () => {}, remove: () => {}, toggle: () => {} },
      addEventListener: () => {},
      removeEventListener: () => {},
      setAttribute: () => {},
      removeAttribute: function () {
        delete this.title;
      },
      appendChild: () => {},
      querySelector: () => null,
      querySelectorAll: () => [],
    };
  });
  return map;
}

function loadHlm(extraWindow) {
  const domIds = [
    "hlmLivePreviewSection",
    "hlmHedgeOpenPx",
    "hlmHedgeTpPx",
    "hlmReHedgePx",
    "hlmHedgeOpenQty",
    "hlmHedgeTpQty",
    "hlmReHedgeQty",
    "hlmHedgeOpenSt",
    "hlmHedgeTpSt",
    "hlmReHedgeSt",
    "hlmLiveStatusText",
    "hlmLivePlannedQty",
    "hlmLiveReadiness",
    "hlmLiveEntryValid",
    "hlmLiveHedgeValid",
    "hlmLivePrepMode",
    "hlmLiveValid",
    "hlmLiveValidationReasons",
    "hlmLiveEntryOnlyWarn",
    "hlmLiveBlockers",
    "hlmLiveStartBtn",
    "hlmLiveMockPanel",
    "hlmLiveOrderPlan",
    "hlmTradeEntryType",
    "hlmTradeQty",
    "hlmTradeLimitPrice",
    "hlmCloseRestOffsetPct",
    "hlmOpsBlockers",
    "hlmCloseRestOffsetError",
    "hlmCloseRestTriggerPreviewPx",
    "researchSymbol",
  ];
  const els = elStore(domIds);
  const doc = {
    readyState: "complete",
    body: { classList: { contains: () => false } },
    getElementById: (id) => els[id] || null,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: () => {},
  };
  const sandbox = {
    console,
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    setImmediate,
    clearImmediate,
    performance: { now: () => Date.now() },
    Date,
    Math,
    JSON,
    Promise,
    Object,
    Array,
    String,
    Number,
    Boolean,
    Error,
    parseInt,
    parseFloat,
    document: doc,
    localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    sessionStorage: { getItem: () => null, setItem: () => {} },
    fetch: async () => ({
      ok: true,
      json: async () => ({ ok: true, mode: "OFF" }),
      text: async () => "{}",
    }),
    location: { href: "http://127.0.0.1/", search: "", pathname: "/" },
    history: { replaceState: () => {} },
    navigator: { userAgent: "node" },
    MutationObserver: function () {
      this.observe = () => {};
      this.disconnect = () => {};
    },
  };
  sandbox.addEventListener = () => {};
  sandbox.removeEventListener = () => {};
  sandbox.window = sandbox;
  sandbox.self = sandbox;
  sandbox.globalThis = sandbox;
  sandbox.window.__RESEARCH_HLM_LIVE_PREVIEW_ENABLED = true;
  sandbox.window.__RESEARCH_E2E_MINIMAL_HOST = true;
  sandbox.window.DASH_URL_PREFIX = "";
  sandbox.window.HlmExecutionTrace = {
    isActive: () => false,
    emit: () => {},
  };
  Object.assign(sandbox.window, extraWindow || {});

  vm.createContext(sandbox);
  vm.runInContext(fs.readFileSync(HLM_JS, "utf8"), sandbox, {
    filename: "hlm_hedge_manager_v1.js",
    timeout: TIMEOUT_MS,
  });
  return { hm: sandbox.window.HlmHedgeManager, els: els, win: sandbox.window };
}

function previewBody(rev, openPx, closePx, rePx, opts) {
  opts = opts || {};
  const strat = {
    planned_long_qty: "500",
    entry_type: "Market",
    close_rest_offset_pct: opts.close_rest_pct != null ? opts.close_rest_pct : "-0.3",
  };
  const body = {
    preview: {
      symbol: "DOGEUSDT",
      revision: rev,
      preview_id: opts.preview_id || "hlm-prev-stale-guard-test",
      live_setup_id: "hlm-dogeusdt-test-live",
      strategy: strat,
      action_lines: [
        { hedge_action: "hedge_open_50", trigger_price_exchange: openPx, exchange_status: "DRAFT" },
        { hedge_action: "hedge_close_25", trigger_price_exchange: closePx, exchange_status: "DRAFT" },
        { hedge_action: "re_hedge_50", trigger_price_exchange: rePx, exchange_status: "DRAFT" },
      ],
      order_plan: [],
    },
    validation: { valid: true, entry_valid: true, hedge_valid: true, ready_for_start: false },
  };
  if (opts.close_rest_offset != null) {
    body.close_rest_offset = opts.close_rest_offset;
  }
  return body;
}

function tradingSnapshot(els) {
  return {
    open: els.hlmHedgeOpenPx.textContent,
    close: els.hlmHedgeTpPx.textContent,
    re: els.hlmReHedgePx.textContent,
    status: els.hlmLiveStatusText.textContent,
    closeRestOffset: els.hlmCloseRestOffsetPct.value,
    closeRestTrigger: els.hlmCloseRestTriggerPreviewPx.textContent,
  };
}

function runScenario() {
  const { hm, els, win } = loadHlm();
  const REV9 = previewBody(9, "0.04795", "0.04787", "0.04770", { close_rest_pct: "-0.3" });
  const REV8_STALE = previewBody(8, "0.04788", "0.04785", "0.04710", {
    close_rest_pct: "-0.9",
    close_rest_offset: { offset_pct: "-0.9", trigger_preview_price: "0.04800" },
  });
  const REV10 = previewBody(10, "0.04796", "0.04788", "0.04771", { close_rest_pct: "-0.35" });

  hm.applyAcceptedLivePreviewRevision("DOGEUSDT", REV9, { source: "test_seed" });
  hm.renderLivePreviewState(REV9);
  const after9 = tradingSnapshot(els);
  assert.strictEqual(hm.getAcceptedPreviewRevision("DOGEUSDT"), 9);
  assert.ok(String(after9.open).indexOf("0.04795") >= 0);
  assert.strictEqual(after9.closeRestOffset, "-0.3");

  hm.renderLivePreviewState(REV8_STALE);
  const afterStaleRev = tradingSnapshot(els);
  assert.deepStrictEqual(afterStaleRev.open, after9.open);
  assert.deepStrictEqual(afterStaleRev.close, after9.close);
  assert.deepStrictEqual(afterStaleRev.re, after9.re);
  assert.deepStrictEqual(afterStaleRev.status, after9.status);
  assert.strictEqual(afterStaleRev.closeRestOffset, "-0.3");

  hm.applyAcceptedLivePreviewRevision("DOGEUSDT", REV10, { source: "test_accept_10" });
  hm.renderLivePreviewState(REV10);
  const after10 = tradingSnapshot(els);
  assert.ok(String(after10.open).indexOf("0.04796") >= 0);
  assert.strictEqual(hm.getAcceptedPreviewRevision("DOGEUSDT"), 10);

  return { after9, afterStaleRev, after10 };
}

function runDiscardedPreviewScenario() {
  const { hm, els, win } = loadHlm();
  const REV9 = previewBody(9, "0.04795", "0.04787", "0.04770");
  const REV9_MUTATED = previewBody(9, "0.04111", "0.04112", "0.04113");
  hm.applyAcceptedLivePreviewRevision("DOGEUSDT", REV9, { source: "test_seed" });
  hm.renderLivePreviewState(REV9);
  const beforeDiscard = tradingSnapshot(els);
  win.__HLM_PREVIEW_CLIENT_LIFECYCLE.invalidateLivePreviewClientState("DOGEUSDT", {
    discarded_preview_id: "hlm-prev-stale-guard-test",
  });
  hm.renderLivePreviewState(REV9_MUTATED);
  const afterDiscardRender = tradingSnapshot(els);
  assert.deepStrictEqual(afterDiscardRender.open, beforeDiscard.open);
  assert.deepStrictEqual(afterDiscardRender.close, beforeDiscard.close);
  assert.deepStrictEqual(afterDiscardRender.status, beforeDiscard.status);
}

function main() {
  runScenario();
  runDiscardedPreviewScenario();
  console.log("PASS renderLivePreviewState stale revision early-return guard");
  process.exit(0);
}

main();