/**
 * P6: in-flight optimistic hlines survive parallel loadOverlays merge (async).
 */
const assert = require("assert");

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

function serverOverlayHasDrawingId(list, drawingId) {
  if (!drawingId) return false;
  return (list || []).some(function (o) {
    if (!o) return false;
    const did = o.metadata && o.metadata.drawing_id;
    return did === drawingId || o.id === drawingId + ":line";
  });
}

function mergeOverlaysKeepingInFlightHlines(serverMerged, previousPending) {
  const base = (serverMerged || []).slice();
  (previousPending || []).forEach(function (o) {
    if (!isInFlightOptimisticHlineOverlay(o)) return;
    const did = o.metadata && o.metadata.drawing_id;
    if (did && serverOverlayHasDrawingId(base, did)) return;
    if (o.id && base.some(function (b) { return b && b.id === o.id; })) return;
    base.push(o);
  });
  return base;
}

function syncOverlaysSim(pane, list) {
  pane.pendingOverlays = list;
  const wanted = {};
  list.forEach(function (p) {
    if (p && p.id) wanted[p.id] = true;
  });
  const remove = [];
  Object.keys(pane.onChart || {}).forEach(function (id) {
    if (!wanted[id]) remove.push(id);
  });
  remove.forEach(function (id) {
    delete pane.onChart[id];
  });
  list.forEach(function (p) {
    if (p && p.id) pane.onChart[p.id] = p;
  });
}

function optimisticOverlay(drawingId, price) {
  return {
    id: drawingId + ":line",
    namespace: "USER_DRAWING",
    kind: "horizontal",
    price: price,
    metadata: {
      drawing_id: drawingId,
      drawing_type: "hline",
      optimistic: true,
    },
  };
}

async function test_parallel_overlay_refresh_before_persist() {
  const pane = { pendingOverlays: [], onChart: {} };
  const opt = optimisticOverlay("d-opt-1", 0.05);
  pane.pendingOverlays = [opt];
  syncOverlaysSim(pane, pane.pendingOverlays);
  assert.ok(pane.onChart["d-opt-1:line"]);

  let resolveServer;
  const serverPromise = new Promise(function (r) {
    resolveServer = r;
  });

  async function simulateLoadOverlays() {
    const server = await serverPromise;
    const merged = mergeOverlaysKeepingInFlightHlines(server, pane.pendingOverlays);
    syncOverlaysSim(pane, merged);
  }

  const loadP = simulateLoadOverlays();
  assert.ok(pane.onChart["d-opt-1:line"], "still visible while server in flight");
  resolveServer([{ id: "other:line", namespace: "SYSTEM" }]);
  await loadP;
  assert.ok(pane.onChart["d-opt-1:line"], "optimistic kept until server has drawing");
}

async function test_late_overlay_after_reconcile_uses_server() {
  const pane = {
    pendingOverlays: [{
      id: "d-opt-1:line",
      namespace: "USER_DRAWING",
      metadata: { drawing_id: "d-real-1", drawing_type: "hline", optimistic: false },
      price: 0.06,
    }],
    onChart: { "d-opt-1:line": true },
  };
  const server = [{
    id: "d-real-1:line",
    namespace: "USER_DRAWING",
    metadata: { drawing_id: "d-real-1", drawing_type: "hline" },
    price: 0.06,
  }];
  const merged = mergeOverlaysKeepingInFlightHlines(server, pane.pendingOverlays);
  const ids = merged.map(function (o) { return o.id; });
  assert.ok(ids.indexOf("d-real-1:line") >= 0);
  assert.ok(ids.indexOf("d-opt-1:line") < 0);
}

function test_reconcile_inplace_preserves_overlay_key() {
  const optId = "d-opt-9:line";
  const list = [{ id: optId, metadata: { drawing_id: "d-opt-9", drawing_type: "hline", optimistic: true } }];
  const selectedId = "d-00009";
  const next = list.map(function (o) {
    if (o.id !== optId) return o;
    return Object.assign({}, o, {
      metadata: Object.assign({}, o.metadata, {
        drawing_id: selectedId,
        optimistic: false,
      }),
    });
  });
  assert.strictEqual(next[0].id, optId);
  assert.strictEqual(next[0].metadata.drawing_id, selectedId);
  assert.strictEqual(next[0].metadata.optimistic, false);
}

async function test_five_rapid_opts_all_kept_during_stale_server() {
  const pane = { pendingOverlays: [], onChart: {} };
  for (let i = 0; i < 5; i++) {
    pane.pendingOverlays.push(optimisticOverlay("d-opt-" + i, 0.05 + i * 0.001));
  }
  const merged = mergeOverlaysKeepingInFlightHlines([], pane.pendingOverlays);
  assert.strictEqual(merged.length, 5);
}

async function main() {
  await test_parallel_overlay_refresh_before_persist();
  await test_late_overlay_after_reconcile_uses_server();
  test_reconcile_inplace_preserves_overlay_key();
  await test_five_rapid_opts_all_kept_during_stale_server();
  console.log("test_drawing_persist_p6_overlay_preserve_v1: ok");
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});