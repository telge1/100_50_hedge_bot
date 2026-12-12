/**
 * Pre-START prepared drawing overlay authority — reproduces stale loadOverlays rebound without guard.
 */
const assert = require("assert");

function hlmPriceNumericEqual(a, b) {
  if (a == null || b == null) return false;
  return Number(a) === Number(b);
}

function hlmOverlayMatchesPreparedDrawingGuard(o, guard) {
  if (!o || !guard) return false;
  const meta = o.metadata || {};
  if (guard.overlayId && String(o.id || "") === guard.overlayId) return true;
  const did = String(meta.drawing_id || "");
  if (guard.drawingId && did === guard.drawingId) return true;
  const action = String(meta.hedge_action || "");
  return !!(guard.role && action === guard.role);
}

function hlmPreparedDrawingAuthorityPrice(guard) {
  if (!guard) return null;
  if (guard.dragActive === true) return guard.requestedPrice;
  if (guard.outcome === "pending" || guard.outcome === "uncertain") return guard.requestedPrice;
  if (guard.outcome === "confirmed") {
    return guard.confirmedPrice != null ? guard.confirmedPrice : guard.requestedPrice;
  }
  return guard.requestedPrice;
}

function hlmPatchOverlayPreparedDrawingPrice(o, price, guard, extraMeta) {
  const meta = Object.assign({}, o.metadata || {}, extraMeta || {});
  if (guard && guard.mutateSeq != null) meta.hlm_prepared_mutate_seq = guard.mutateSeq;
  return Object.assign({}, o, { price: Number(price), metadata: meta });
}

function mergeHlmPreparedDrawingOverlayAuthority(serverMerged, guard) {
  if (!guard) return (serverMerged || []).slice();
  return (serverMerged || []).map(function (o) {
    if (!hlmOverlayMatchesPreparedDrawingGuard(o, guard)) return o;
    const authority = hlmPreparedDrawingAuthorityPrice(guard);
    if (authority == null) return o;
    const serverPx = o.price;
    if (hlmPriceNumericEqual(serverPx, authority)) return o;
    return hlmPatchOverlayPreparedDrawingPrice(o, authority, guard, {
      hlm_prepared_pending: guard.outcome === "pending" || guard.dragActive === true,
    });
  });
}

/** First incorrect writer (repro): loadOverlays applies server overlay without prepared guard. */
function test_repro_stale_overlay_wins_without_guard() {
  const staleServer = [
    {
      id: "user:re_hedge",
      price: 0.0476,
      metadata: { hedge_action: "re_hedge_50", drawing_id: "d-91f56859fe28" },
    },
  ];
  const merged = mergeHlmPreparedDrawingOverlayAuthority(staleServer, null);
  assert.strictEqual(merged[0].price, 0.0476, "stale server price wins when guard missing");
}

function test_prepared_guard_blocks_stale_overlay_during_pending() {
  const guard = {
    role: "re_hedge_50",
    drawingId: "d-91f56859fe28",
    mutateSeq: 2,
    requestedPrice: 0.0477,
    outcome: "pending",
    dragActive: false,
  };
  const staleServer = [
    {
      id: "user:re_hedge",
      price: 0.0476,
      metadata: { hedge_action: "re_hedge_50", drawing_id: "d-91f56859fe28" },
    },
  ];
  const merged = mergeHlmPreparedDrawingOverlayAuthority(staleServer, guard);
  assert.strictEqual(merged[0].price, 0.0477);
  assert.strictEqual(merged[0].metadata.hlm_prepared_pending, true);
}

function test_prepared_guard_during_pointer_drag() {
  const guard = {
    role: "re_hedge_50",
    drawingId: "d-91f56859fe28",
    mutateSeq: 3,
    requestedPrice: 0.04775,
    outcome: "pending",
    dragActive: true,
  };
  const staleServer = [
    {
      id: "user:re_hedge",
      price: 0.0476,
      metadata: { hedge_action: "re_hedge_50", drawing_id: "d-91f56859fe28" },
    },
  ];
  const merged = mergeHlmPreparedDrawingOverlayAuthority(staleServer, guard);
  assert.strictEqual(merged[0].price, 0.04775);
}

function test_confirmed_guard_keeps_new_price() {
  const guard = {
    role: "re_hedge_50",
    drawingId: "d-91f56859fe28",
    mutateSeq: 4,
    requestedPrice: 0.0477,
    confirmedPrice: 0.0477,
    outcome: "confirmed",
    dragActive: false,
  };
  const staleServer = [
    {
      id: "user:re_hedge",
      price: 0.0476,
      metadata: { hedge_action: "re_hedge_50", drawing_id: "d-91f56859fe28" },
    },
  ];
  const merged = mergeHlmPreparedDrawingOverlayAuthority(staleServer, guard);
  assert.strictEqual(merged[0].price, 0.0477);
}

function run() {
  test_repro_stale_overlay_wins_without_guard();
  test_prepared_guard_blocks_stale_overlay_during_pending();
  test_prepared_guard_during_pointer_drag();
  test_confirmed_guard_keeps_new_price();
  console.log("test_hlm_prepared_drawing_overlay_authority_v1: ok");
}

run();