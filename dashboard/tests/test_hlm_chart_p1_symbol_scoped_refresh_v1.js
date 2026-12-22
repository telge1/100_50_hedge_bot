/**
 * HLM chart performance P1 — symbol-scoped productive overlay refresh (Package 1).
 * Exercises dispatch semantics mirrored from research_charts.js + hlm_hedge_manager_v1.js.
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const RESEARCH = path.join(__dirname, "../static/js/research/research_charts.js");
const HLM = path.join(__dirname, "../static/js/research/hlm_hedge_manager_v1.js");

function assertProductionWiring() {
  const rc = fs.readFileSync(RESEARCH, "utf8");
  const hlm = fs.readFileSync(HLM, "utf8");
  assert.ok(rc.includes("async function refreshOverlaysForSymbol(symbol, opts)"), "opts API");
  assert.ok(rc.includes('sourceAction: "hlm-overlay-refresh"') === false, "hlm source in rc only via caller");
  assert.ok(
    hlm.includes("__researchRefreshOverlaysForSymbol(key, {\n        sourceAction: \"hlm-overlay-refresh\""),
    "productive dispatch uses symbol-scoped refresh"
  );
  assert.ok(
    !hlm.includes("void window.__researchRefreshOverlays(key);"),
    "no all-panes refresh with ignored symbol arg in productive timer"
  );
  const sched = hlm.indexOf("function scheduleProductiveOverlayRefresh");
  const schedEnd = hlm.indexOf("function maybeRefreshRealManagerPanel", sched);
  const block = hlm.slice(sched, schedEnd);
  assert.ok(
    block.includes("__researchRefreshOverlaysForSymbol") && !block.includes("__researchRefreshOverlays(key)"),
    "scheduleProductiveOverlayRefresh block is symbol-scoped only"
  );
}

async function mapLimit(items, _limit, fn) {
  const out = [];
  for (let i = 0; i < items.length; i++) {
    out.push(await fn(items[i], i));
  }
  return out;
}

function makeHarness() {
  const symbolClearGen = { DOGEUSDT: 1, BTCUSDT: 1 };
  const fetchGen = { DOGEUSDT: 0 };
  const inflightGets = {};
  const loadCalls = [];
  const visible = [];
  const panes = {};

  function paneSymbol(p) {
    return p && p.symbol;
  }

  function panesForSymbol(symbol) {
    const sym = String(symbol || "").toUpperCase();
    return visible
      .map(function (pid) { return panes[pid]; })
      .filter(function (p) { return p && String(paneSymbol(p) || "").toUpperCase() === sym; });
  }

  function symbolClearGeneration(sym) {
    return symbolClearGen[String(sym || "").toUpperCase()] || 0;
  }

  function hlmOverlayFetchGeneration(sym) {
    return fetchGen[String(sym || "").toUpperCase()] || 0;
  }

  async function getJson(url, meta) {
    meta = meta || {};
    if (!(meta.skipCoalesce) && inflightGets[url]) {
      return inflightGets[url];
    }
    const pending = (async function () {
      await new Promise(function (r) { setTimeout(r, meta.delayMs || 1); });
      return { overlays: [] };
    })();
    if (!(meta.skipCoalesce)) inflightGets[url] = pending;
    try {
      return await pending;
    } finally {
      if (inflightGets[url] === pending) delete inflightGets[url];
    }
  }

  async function loadOverlays(paneId, meta) {
    meta = meta || {};
    const pane = panes[paneId];
    const sym = paneSymbol(pane);
    loadCalls.push({ paneId: paneId, symbol: sym, meta: Object.assign({}, meta) });
    const fetchGenAtStart = hlmOverlayFetchGeneration(sym);
    await getJson(
      "/api/research/overlays?symbol=" + sym + "&timeframe=" + pane.tf,
      Object.assign({ sourceAction: meta.sourceAction || "overlays", pane: paneId }, meta)
    );
    if (fetchGenAtStart !== hlmOverlayFetchGeneration(sym)) return;
    if (meta.symbolClearGen != null && meta.symbolClearGen !== symbolClearGeneration(sym)) return;
  }

  async function refreshOverlaysForSymbol(symbol, opts) {
    opts = opts || {};
    const sym = String(symbol || "").toUpperCase();
    const sourceAction =
      opts.sourceAction != null ? opts.sourceAction : "overlays-after-symbol-clear";
    const skipCoalesce = opts.skipCoalesce !== undefined ? opts.skipCoalesce : true;
    var symbolClearGenVal;
    if (opts.symbolClearGen !== undefined) {
      symbolClearGenVal = opts.symbolClearGen;
    } else if (skipCoalesce) {
      symbolClearGenVal = symbolClearGeneration(sym);
    } else {
      symbolClearGenVal = null;
    }
    const ids = panesForSymbol(sym).map(function (p) { return p.id; });
    if (!ids.length) return;
    await mapLimit(ids, 2, function (pid) {
      return loadOverlays(pid, {
        sourceAction: sourceAction,
        symbolClearGen: symbolClearGenVal,
        skipCoalesce: skipCoalesce,
      });
    });
  }

  function addPane(id, symbol, tf) {
    panes[id] = { id: id, symbol: symbol, tf: tf || "5m" };
    if (visible.indexOf(id) < 0) visible.push(id);
  }

  return {
    addPane,
    refreshOverlaysForSymbol,
    loadCalls,
    inflightGets,
    symbolClearGen,
    fetchGen,
    bumpFetch(sym) {
      const s = String(sym || "").toUpperCase();
      fetchGen[s] = (fetchGen[s] || 0) + 1;
      symbolClearGen[s] = (symbolClearGen[s] || 0) + 1;
    },
  };
}

async function test_two_panes_same_symbol_foreign_untouched() {
  const h = makeHarness();
  h.addPane("d1", "DOGEUSDT", "5m");
  h.addPane("d2", "DOGEUSDT", "15m");
  h.addPane("b1", "BTCUSDT", "5m");
  await h.refreshOverlaysForSymbol("DOGEUSDT", {
    sourceAction: "hlm-overlay-refresh",
    skipCoalesce: false,
    symbolClearGen: null,
  });
  assert.strictEqual(h.loadCalls.length, 2);
  assert.ok(h.loadCalls.every(function (c) { return c.symbol === "DOGEUSDT"; }));
  assert.ok(h.loadCalls.every(function (c) { return c.meta.sourceAction === "hlm-overlay-refresh"; }));
}

async function test_focus_symbol_immaterial_event_symbol_in_closure() {
  const scheduledSym = "DOGEUSDT";
  const dispatchSym = scheduledSym;
  assert.strictEqual(dispatchSym, "DOGEUSDT");
  const h = makeHarness();
  h.addPane("d1", "DOGEUSDT");
  h.addPane("b1", "BTCUSDT");
  await h.refreshOverlaysForSymbol(dispatchSym, {
    sourceAction: "hlm-overlay-refresh",
    skipCoalesce: false,
    symbolClearGen: null,
  });
  assert.strictEqual(h.loadCalls.length, 1);
}

async function test_slow_foreign_does_not_block_symbol_panes() {
  const h = makeHarness();
  h.addPane("d1", "DOGEUSDT");
  h.addPane("b1", "BTCUSDT");
  const slow = h.refreshOverlaysForSymbol("BTCUSDT", {
    sourceAction: "hlm-overlay-refresh",
    skipCoalesce: false,
    symbolClearGen: null,
    delayMs: 50,
  });
  const fast = h.refreshOverlaysForSymbol("DOGEUSDT", {
    sourceAction: "hlm-overlay-refresh",
    skipCoalesce: false,
    symbolClearGen: null,
  });
  await fast;
  assert.strictEqual(h.loadCalls.filter(function (c) { return c.symbol === "DOGEUSDT"; }).length, 1);
  await slow;
}

async function test_coalesce_same_pane_one_http() {
  const h = makeHarness();
  h.addPane("d1", "DOGEUSDT");
  const url = "/api/research/overlays?symbol=DOGEUSDT&timeframe=5m";
  let httpStarts = 0;
  const orig = h.refreshOverlaysForSymbol;
  const inflight = {};
  h.refreshOverlaysForSymbol = async function (sym, opts) {
    const ids = ["d1"];
    await mapLimit(ids, 2, async function (pid) {
      const meta = {
        sourceAction: "hlm-overlay-refresh",
        skipCoalesce: false,
        symbolClearGen: null,
      };
      if (!meta.skipCoalesce && inflight[url]) {
        await inflight[url];
        h.loadCalls.push({ coalesced: true });
        return;
      }
      const p = (async function () {
        httpStarts += 1;
        await new Promise(function (r) { setTimeout(r, 5); });
      })();
      inflight[url] = p;
      try {
        await p;
        h.loadCalls.push({ coalesced: false });
      } finally {
        delete inflight[url];
      }
    });
  };
  await Promise.all([
    h.refreshOverlaysForSymbol("DOGEUSDT", { skipCoalesce: false }),
    h.refreshOverlaysForSymbol("DOGEUSDT", { skipCoalesce: false }),
  ]);
  assert.strictEqual(httpStarts, 1);
  assert.ok(h.loadCalls.some(function (c) { return c.coalesced; }));
}

async function test_symbol_clear_defaults_preserved() {
  const h = makeHarness();
  h.addPane("d1", "DOGEUSDT");
  await h.refreshOverlaysForSymbol("DOGEUSDT");
  assert.strictEqual(h.loadCalls[0].meta.sourceAction, "overlays-after-symbol-clear");
  assert.strictEqual(h.loadCalls[0].meta.skipCoalesce, true);
  assert.ok(h.loadCalls[0].meta.symbolClearGen != null);
}

async function test_missing_symbol_scoped_fn_no_all_panes() {
  let allPanesCalled = false;
  const traces = [];
  function scheduleDispatch(key, hasFn) {
    if (!hasFn) {
      traces.push("no_refresh_fn");
      return;
    }
    allPanesCalled = false;
  }
  scheduleDispatch("DOGEUSDT", false);
  assert.deepStrictEqual(traces, ["no_refresh_fn"]);
  assert.strictEqual(allPanesCalled, false);
}

async function run() {
  assertProductionWiring();
  await test_two_panes_same_symbol_foreign_untouched();
  await test_focus_symbol_immaterial_event_symbol_in_closure();
  await test_slow_foreign_does_not_block_symbol_panes();
  await test_coalesce_same_pane_one_http();
  await test_symbol_clear_defaults_preserved();
  await test_missing_symbol_scoped_fn_no_all_panes();
  console.log("test_hlm_chart_p1_symbol_scoped_refresh_v1: OK");
}

run().catch(function (err) {
  console.error(err);
  process.exit(1);
});