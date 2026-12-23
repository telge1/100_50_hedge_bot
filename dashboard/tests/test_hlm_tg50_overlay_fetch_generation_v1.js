/**
 * TG50 — overlay fetch generation must not bump on routine refresh dispatch.
 * Slow valid GET must apply; semantic bump still rejects stale generation.
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const HLM = path.join(__dirname, "../static/js/research/hlm_hedge_manager_v1.js");

function assertNoPerRefreshBump() {
  const src = fs.readFileSync(HLM, "utf8");
  const sched = src.indexOf("function scheduleProductiveOverlayRefresh");
  const schedEnd = src.indexOf("function maybeRefreshRealManagerPanel", sched);
  const block = src.slice(sched, schedEnd);
  assert.ok(
    !block.includes("__researchBumpHlmOverlayFetch"),
    "scheduleProductiveOverlayRefresh must not bump overlay fetch generation"
  );
  const pendingBranch = src.indexOf("if (body.pending_entry_session_active)");
  const pendingSlice = src.slice(pendingBranch, pendingBranch + 400);
  assert.ok(
    !pendingSlice.includes("__researchBumpHlmOverlayFetch"),
    "pending_entry refresh must not bump overlay fetch generation"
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
  const fetchGen = { DOGEUSDT: 0 };
  const applied = [];
  const rejected = [];

  function hlmOverlayFetchGeneration(sym) {
    return fetchGen[String(sym || "").toUpperCase()] || 0;
  }

  async function getJson(_url, meta) {
    await new Promise(function (r) {
      setTimeout(r, meta && meta.delayMs != null ? meta.delayMs : 8);
    });
    return { overlays: [{ id: "srv-hedge", metadata: { hlm_exit_kind: "hedge_open_real" }, price: 1 }] };
  }

  async function loadOverlays(paneId, meta) {
    const sym = "DOGEUSDT";
    const fetchGenAtStart = hlmOverlayFetchGeneration(sym);
    await getJson("/overlays", meta);
    if (fetchGenAtStart !== hlmOverlayFetchGeneration(sym)) {
      rejected.push({ reason: "stale_fetch_generation", expected: fetchGenAtStart });
      return;
    }
    applied.push({ paneId: paneId, gen: fetchGenAtStart });
  }

  async function refreshOverlaysForSymbol(symbol, opts) {
    opts = opts || {};
    await loadOverlays("p1", { sourceAction: opts.sourceAction || "hlm-overlay-refresh" });
  }

  function scheduleProductive(sym) {
    return refreshOverlaysForSymbol(sym, { sourceAction: "hlm-overlay-refresh" });
  }

  return {
    fetchGen,
    applied,
    rejected,
    scheduleProductive,
    semanticBump(sym) {
      const s = String(sym || "DOGEUSDT").toUpperCase();
      fetchGen[s] = (fetchGen[s] || 0) + 1;
    },
  };
}

async function test_slow_get_without_dispatch_bump_applies() {
  const h = makeHarness();
  const p1 = h.scheduleProductive("DOGEUSDT");
  const p2 = h.scheduleProductive("DOGEUSDT");
  await Promise.all([p1, p2]);
  assert.strictEqual(h.rejected.length, 0, "no stale rejection when generation stable");
  assert.ok(h.applied.length >= 1);
}

async function test_semantic_bump_still_rejects() {
  const h = makeHarness();
  const pending = (async function () {
    await h.scheduleProductive("DOGEUSDT");
  })();
  h.semanticBump("DOGEUSDT");
  await pending;
  assert.strictEqual(h.applied.length, 0);
  assert.strictEqual(h.rejected.length, 1);
}

async function run() {
  assertNoPerRefreshBump();
  await test_slow_get_without_dispatch_bump_applies();
  await test_semantic_bump_still_rejects();
  console.log("test_hlm_tg50_overlay_fetch_generation_v1.js: OK");
}

run().catch(function (err) {
  console.error(err);
  process.exit(1);
});