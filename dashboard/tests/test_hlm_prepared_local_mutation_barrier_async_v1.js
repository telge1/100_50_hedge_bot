/**
 * Supplementary Node checks — production source must export PLMA symbols (no reimplemented coordinator).
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const REPO = path.resolve(__dirname, "..", "..");
const HLM_JS = path.join(REPO, "dashboard/static/js/research/hlm_hedge_manager_v1.js");
const RC_JS = path.join(REPO, "dashboard/static/js/research/research_charts.js");
const NODE = process.execPath;

function readProductionSymbols() {
  const text = fs.readFileSync(HLM_JS, "utf8");
  const rc = fs.readFileSync(RC_JS, "utf8");
  const required = [
    "runPreparedLocalPreviewMutation",
    "preparedLocalPreviewMutationAuthorityEnabled",
    "plmaTrace",
    "queue_entry",
    "mutation_start",
    "mutation_complete",
    "runCanonicalLiveSyncDirect",
    "awaitPreparedLocalMutationLaneQuiescent",
    "registerLivePrepareInflight",
    "hlm_prepared_local_mutation_barrier_ok",
  ];
  for (const sym of required) {
    assert(text.includes(sym), "missing production symbol: " + sym);
  }
  assert(rc.includes("runPreparedLocalPreviewMutation"), "research_charts must route drags through PLMA");
  assert(!rc.includes("_hlmLivePreviewDragChainByKey"), "per-drawing drag chain must be removed");
  assert(rc.includes("hlmLivePreviewDragFreezeSetupResetEpoch"), "drag must freeze authoritative RESET epoch at dispatch");
  assert(rc.includes("setup_reset_epoch"), "drag POST must include setup_reset_epoch when guard active");
}

function previewRevisionFromResponse(body) {
  if (!body) return null;
  if (body.preview_revision != null) return body.preview_revision;
  return body.preview && body.preview.revision != null ? body.preview.revision : null;
}

function makeCoordinator() {
  const state = {
    realActive: false,
    previewEnabled: true,
    watermark: {},
    windowRevision: 1,
    chartAssignInflight: null,
    canonicalChain: null,
    canonicalInflight: null,
    previewInflight: null,
    previewInflightSym: "",
    prepareInflight: null,
    prepareInflightSym: "",
    debounce: null,
    debounceTimer: null,
    serverRevision: 1,
    trace: [],
    discarded: {},
  };

  function accept(symU, body, source) {
    const rev = previewRevisionFromResponse(body);
    const pid = body.preview && body.preview.preview_id;
    if (pid && state.discarded[symU] === pid) return false;
    const known = state.watermark[symU];
    if (known != null && rev != null && rev < known) return false;
    if (rev != null) {
      state.watermark[symU] = rev;
      state.windowRevision = rev;
    }
    state.trace.push({ type: "accept", sym: symU, rev, source });
    return true;
  }

  function scheduleCanonicalSync(symU, reason) {
    state.debounce = { symU, reason: reason || "" };
    if (state.debounceTimer) clearTimeout(state.debounceTimer);
    state.debounceTimer = setTimeout(function () {
      state.debounceTimer = null;
      const p = state.debounce;
      state.debounce = null;
      runCanonicalSync(p.symU, p.reason);
    }, 40);
  }

  function runCanonicalSync(symU, reason) {
    const work = delayed(function () {
      state.serverRevision += 1;
      const body = { preview: { symbol: symU, revision: state.serverRevision, preview_id: "p1" } };
      accept(symU, body, "canonical_sync:" + (reason || ""));
      return body;
    }, 30);
    state.canonicalInflight = work;
    state.canonicalChain = (state.canonicalChain || Promise.resolve())
      .catch(function () {})
      .then(function () {
        return work;
      });
    return state.canonicalChain;
  }

  function flushScheduledCanonicalLiveSync() {
    if (state.debounceTimer) {
      clearTimeout(state.debounceTimer);
      state.debounceTimer = null;
      const p = state.debounce;
      state.debounce = null;
      state.trace.push({ type: "flush", sym: p.symU });
      return runCanonicalSync(p.symU, p.reason || "debounce_flush");
    }
    return Promise.resolve(null);
  }

  async function awaitPreparedLocalPreviewMutationBarrier(symU) {
    if (!state.previewEnabled || state.realActive) return null;
    if (state.chartAssignInflight) await state.chartAssignInflight;
    const flushed = flushScheduledCanonicalLiveSync();
    if (flushed) await flushed;
    if (state.canonicalChain) await state.canonicalChain;
    else if (state.canonicalInflight) await state.canonicalInflight;
    if (state.previewInflight && state.previewInflightSym === symU) await state.previewInflight;
    if (state.prepareInflight && state.prepareInflightSym === symU) await state.prepareInflight;
    state.trace.push({
      type: "barrier_ok",
      sym: symU,
      revision: state.watermark[symU] || state.windowRevision,
    });
    return { revision: state.watermark[symU] || state.windowRevision };
  }

  function chartAssign(symU) {
    const work = delayed(function () {
      state.serverRevision += 1;
      const body = { preview: { symbol: symU, revision: state.serverRevision, preview_id: "p1" } };
      accept(symU, body, "chart_assign");
      return body;
    }, 25);
    state.chartAssignInflight = work.finally(function () {
      state.chartAssignInflight = null;
    });
    return state.chartAssignInflight;
  }

  async function commitDrag(symU) {
    await awaitPreparedLocalPreviewMutationBarrier(symU);
    const rev = state.watermark[symU] || state.windowRevision;
    if (rev !== state.serverRevision) {
      return { ok: false, reason: "stale preview revision", chart_rollback: true };
    }
    state.serverRevision += 1;
    accept(symU, { preview: { symbol: symU, revision: state.serverRevision, preview_id: "p1" } }, "drag");
    return { ok: true, revision: state.serverRevision };
  }

  return {
    state,
    accept,
    scheduleCanonicalSync,
    runCanonicalSync,
    chartAssign,
    commitDrag,
    awaitPreparedLocalPreviewMutationBarrier,
    flushScheduledCanonicalLiveSync,
  };
}

function delayed(fn, ms) {
  return new Promise(function (resolve) {
    setTimeout(function () {
      resolve(fn());
    }, ms);
  });
}

async function test_assign_then_immediate_drag() {
  const c = makeCoordinator();
  const sym = "DOGEUSDT";
  const assign = c.chartAssign(sym);
  c.scheduleCanonicalSync(sym, "assign");
  await assign;
  const drag = await c.commitDrag(sym);
  assert.strictEqual(drag.ok, true);
  assert.strictEqual(c.state.watermark[sym], c.state.serverRevision);
}

async function test_inflight_sync_before_drag_coalesces() {
  const c = makeCoordinator();
  const sym = "DOGEUSDT";
  c.state.watermark[sym] = 4;
  c.state.serverRevision = 4;
  c.state.windowRevision = 4;
  const sync = c.runCanonicalSync(sym, "assign");
  const dragP = c.commitDrag(sym);
  const [drag] = await Promise.all([dragP, sync]);
  assert.strictEqual(drag.ok, true);
  assert(c.state.trace.some((e) => e.type === "barrier_ok"));
}

async function test_debounced_sync_flushed_before_drag() {
  const c = makeCoordinator();
  const sym = "DOGEUSDT";
  c.state.watermark[sym] = 2;
  c.state.serverRevision = 2;
  c.scheduleCanonicalSync(sym, "assign");
  const drag = await c.commitDrag(sym);
  assert.strictEqual(drag.ok, true);
  assert(c.state.trace.some((e) => e.type === "flush"));
  assert(c.state.serverRevision >= 3);
}

async function test_rapid_consecutive_drags() {
  const c = makeCoordinator();
  const sym = "DOGEUSDT";
  c.state.watermark[sym] = 5;
  c.state.serverRevision = 5;
  const d1 = await c.commitDrag(sym);
  const d2 = await c.commitDrag(sym);
  assert.strictEqual(d1.ok, true);
  assert.strictEqual(d2.ok, true);
  assert.strictEqual(c.state.serverRevision, 7);
}

async function test_delayed_older_accept_rejected() {
  const c = makeCoordinator();
  const sym = "DOGEUSDT";
  acceptWrap(c, sym, 8, "drag");
  const ok = c.accept(sym, { preview: { symbol: sym, revision: 6, preview_id: "p1" } }, "delayed_sync");
  assert.strictEqual(ok, false);
  assert.strictEqual(c.state.watermark[sym], 8);
}

function acceptWrap(c, sym, rev, source) {
  c.state.serverRevision = Math.max(c.state.serverRevision, rev);
  c.accept(sym, { preview: { symbol: sym, revision: rev, preview_id: "p1" } }, source);
}

async function test_reset_discards_inflight_old_preview() {
  const c = makeCoordinator();
  const sym = "DOGEUSDT";
  c.state.discarded[sym] = "p-old";
  const ok = c.accept(sym, { preview: { symbol: sym, revision: 4, preview_id: "p-old" } }, "reset_response");
  assert.strictEqual(ok, false);
}

async function test_real_active_skips_barrier() {
  const c = makeCoordinator();
  c.state.realActive = true;
  c.state.serverRevision = 3;
  c.state.watermark.DOGEUSDT = 2;
  await c.awaitPreparedLocalPreviewMutationBarrier("DOGEUSDT");
  assert.strictEqual(c.state.watermark.DOGEUSDT, 2);
}

readProductionSymbols();
console.log("test_hlm_prepared_local_mutation_barrier_async_v1: ok (production PLMA source contract)");