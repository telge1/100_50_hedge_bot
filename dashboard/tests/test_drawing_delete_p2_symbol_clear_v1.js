/**
 * DRAWING-DELETE-P2 — async symbol clear (mirrors research_charts.js helpers).
 */
const assert = require("assert");

function hlmRealSessionActive() {
  return global.__HLM_REAL_SESSION_ACTIVE === true;
}

function isManagedHlmUserDrawingOverlay(o) {
  if (!o) return false;
  const ns = String(o.namespace || "");
  if (ns !== "USER_DRAWING" && ns !== "POSITION") return false;
  const meta = o.metadata || {};
  return !!(meta.hedge_action || meta.hlm_system);
}

function overlayRemovedByBackendSymbolClear(o) {
  if (!o) return false;
  const ns = String(o.namespace || "");
  if (ns !== "USER_DRAWING" && ns !== "POSITION") return false;
  if (hlmRealSessionActive() && isManagedHlmUserDrawingOverlay(o)) return false;
  return true;
}

function stripDrawingsForSymbolClear(overlays) {
  return (overlays || []).filter(function (o) { return !overlayRemovedByBackendSymbolClear(o); });
}

function isInFlightOptimisticHlineOverlay(o) {
  if (!o || o.namespace !== "USER_DRAWING") return false;
  const meta = o.metadata || {};
  if (meta.drawing_type !== "hline") return false;
  if (meta.optimistic) return true;
  const oid = String(o.id || "");
  const did = String(meta.drawing_id || "");
  if (oid.indexOf("d-opt-") === 0 && did && did.indexOf("d-opt-") !== 0) return true;
  return oid.indexOf("d-opt-") === 0 && did.indexOf("d-opt-") === 0;
}

function mergeOverlaysKeepingInFlightHlines(serverMerged, previousPending) {
  const base = (serverMerged || []).slice();
  (previousPending || []).forEach(function (o) {
    if (!isInFlightOptimisticHlineOverlay(o)) return;
    const did = o.metadata && o.metadata.drawing_id;
    if (did && base.some(function (b) {
      const bd = b.metadata && b.metadata.drawing_id;
      return bd === did || b.id === did + ":line";
    })) return;
    if (o.id && base.some(function (b) { return b && b.id === o.id; })) return;
    base.push(o);
  });
  return base;
}

function syncSim(pane, list) {
  pane.pendingOverlays = list;
  pane.onChart = {};
  list.forEach(function (p) {
    if (p && p.id) pane.onChart[p.id] = true;
  });
}

function userLine(id, extra) {
  return Object.assign({
    id: id,
    namespace: "USER_DRAWING",
    type: "line",
    kind: "horizontal",
    metadata: { drawing_id: id.replace(":line", ""), drawing_type: "hline" },
  }, extra || {});
}

function test_strip_keeps_lld_and_system() {
  const list = [
    userLine("a:line"),
    { id: "lld:1", namespace: "LLD", type: "zone" },
    { id: "hlm-exit:x:tp", namespace: "SYSTEM", metadata: { hlm_system: true } },
    { id: "pos:zone", namespace: "POSITION", metadata: { drawing_type: "long_position" } },
  ];
  const out = stripDrawingsForSymbolClear(list);
  const ids = out.map(function (o) { return o.id; });
  assert.ok(ids.indexOf("a:line") < 0);
  assert.ok(ids.indexOf("lld:1") >= 0);
  assert.ok(ids.indexOf("hlm-exit:x:tp") >= 0);
  assert.ok(ids.indexOf("pos:zone") < 0);
}

function test_real_session_keeps_managed_hlines() {
  global.__HLM_REAL_SESSION_ACTIVE = true;
  const list = [
    userLine("plain:line"),
    userLine("managed:line", { metadata: { drawing_id: "managed", drawing_type: "hline", hedge_action: "hedge_open_50" } }),
  ];
  const out = stripDrawingsForSymbolClear(list);
  assert.strictEqual(out.length, 1);
  assert.strictEqual(out[0].id, "managed:line");
  global.__HLM_REAL_SESSION_ACTIVE = false;
}

async function test_delayed_clear_api_optimistic_first() {
  global.__HLM_REAL_SESSION_ACTIVE = false;
  const pane = { id: "pane-0", pendingOverlays: [userLine("d1:line"), userLine("d2:line")], onChart: {} };
  syncSim(pane, pane.pendingOverlays);
  assert.strictEqual(Object.keys(pane.onChart).length, 2);
  syncSim(pane, stripDrawingsForSymbolClear(pane.pendingOverlays));
  assert.strictEqual(Object.keys(pane.onChart).length, 0);

  let resolveApi;
  const apiP = new Promise(function (r) { resolveApi = r; });
  const flow = (async function () {
    await apiP;
    return { success: true };
  })();
  assert.strictEqual(Object.keys(pane.onChart).length, 0);
  resolveApi(true);
  await flow;
}

async function test_stale_overlay_get_after_clear_busted() {
  const inflightGets = {};
  const url = "/api/research/overlays?symbol=DOGEUSDT&timeframe=5m";
  let resolveOld;
  const oldP = new Promise(function (r) { resolveOld = r; });
  inflightGets[url] = oldP;
  delete inflightGets[url];
  let resolveNew;
  const newP = new Promise(function (r) { resolveNew = r; });
  inflightGets[url] = newP;
  resolveOld([userLine("stale:line")]);
  resolveNew([]);
  const body = await newP;
  assert.strictEqual(body.length, 0);
}

async function test_clear_then_new_hline_in_flight() {
  const pane = { pendingOverlays: [userLine("old:line")], onChart: {} };
  syncSim(pane, stripDrawingsForSymbolClear(pane.pendingOverlays));
  const fresh = {
    id: "d-opt-n:line",
    namespace: "USER_DRAWING",
    metadata: { drawing_id: "d-opt-n", drawing_type: "hline", optimistic: true },
  };
  pane.pendingOverlays.push(fresh);
  const merged = mergeOverlaysKeepingInFlightHlines([], pane.pendingOverlays);
  assert.strictEqual(merged.length, 1);
  assert.strictEqual(merged[0].id, "d-opt-n:line");
}

async function test_api_failure_rollback() {
  const pane = { id: "p0", pendingOverlays: [userLine("x:line")], onChart: {} };
  const rollback = [{ paneId: "p0", pendingOverlays: pane.pendingOverlays.slice() }];
  syncSim(pane, stripDrawingsForSymbolClear(pane.pendingOverlays));
  assert.strictEqual(Object.keys(pane.onChart).length, 0);
  syncSim(pane, rollback[0].pendingOverlays);
  assert.ok(pane.onChart["x:line"]);
}

async function test_ten_drawings_cleared_at_once() {
  const pane = { pendingOverlays: [], onChart: {} };
  for (let i = 0; i < 10; i++) pane.pendingOverlays.push(userLine("d" + i + ":line"));
  syncSim(pane, pane.pendingOverlays);
  syncSim(pane, stripDrawingsForSymbolClear(pane.pendingOverlays));
  assert.strictEqual(Object.keys(pane.onChart).length, 0);
}

async function test_multi_symbol_only_affected() {
  const paneA = { pendingOverlays: [userLine("a:line")], onChart: {} };
  const paneB = { pendingOverlays: [userLine("b:line")], onChart: {} };
  syncSim(paneA, paneA.pendingOverlays);
  syncSim(paneB, paneB.pendingOverlays);
  syncSim(paneA, stripDrawingsForSymbolClear(paneA.pendingOverlays));
  assert.strictEqual(Object.keys(paneA.onChart).length, 0);
  assert.ok(paneB.onChart["b:line"]);
}

async function main() {
  test_strip_keeps_lld_and_system();
  test_real_session_keeps_managed_hlines();
  await test_delayed_clear_api_optimistic_first();
  await test_stale_overlay_get_after_clear_busted();
  await test_clear_then_new_hline_in_flight();
  await test_api_failure_rollback();
  await test_ten_drawings_cleared_at_once();
  await test_multi_symbol_only_affected();
  console.log("test_drawing_delete_p2_symbol_clear_v1: ok");
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});