/**
 * Native amend overlay authority — stale overlay must not rebound pending / confirmed prices.
 */
const assert = require("assert");

function hlmPriceNumericEqual(a, b) {
  if (a == null || b == null) return false;
  return Number(a) === Number(b);
}

function hlmOverlayMatchesNativeAmendGuard(o, guard) {
  if (!o || !guard) return false;
  const meta = o.metadata || {};
  const oid = String(o.id || "");
  if (guard.overlayId && oid === guard.overlayId) return true;
  if (guard.orderId && String(meta.order_id || "") === String(guard.orderId)) return true;
  const exitKind = String(meta.hlm_exit_kind || "");
  if (guard.exitKind && exitKind === guard.exitKind) return true;
  return false;
}

function hlmNativeAmendAuthorityPrice(guard) {
  if (!guard) return null;
  if (guard.outcome === "pending" || guard.outcome === "uncertain") return guard.requestedPrice;
  if (guard.outcome === "confirmed") {
    return guard.confirmedPrice != null ? guard.confirmedPrice : guard.requestedPrice;
  }
  if (guard.outcome === "rejected") {
    return guard.confirmedBaseline != null ? guard.confirmedBaseline : guard.confirmedPrice;
  }
  return null;
}

function hlmPatchOverlayNativeAmendPrice(o, price, guard, extraMeta) {
  const n = Number(price);
  const meta = Object.assign({}, o.metadata || {}, extraMeta || {});
  if (guard && guard.amendSeq != null) meta.hlm_native_amend_seq = guard.amendSeq;
  return Object.assign({}, o, { price: n, axis_price_label: String(price), metadata: meta });
}

function mergeHlmNativeAmendOverlayAuthority(serverMerged, guard) {
  const base = (serverMerged || []).slice();
  if (!guard) return base;
  return base.map(function (o) {
    if (!hlmOverlayMatchesNativeAmendGuard(o, guard)) return o;
    const meta = o.metadata || {};
    const execSt = String(meta.execution_status || "").toUpperCase();
    if (execSt === "FILLED" || execSt === "CANCELLED") return o;
    const authority = hlmNativeAmendAuthorityPrice(guard);
    if (authority == null) return o;
    const serverPx = o.price != null ? o.price : o.axis_price_label;
    if (hlmPriceNumericEqual(serverPx, authority)) return o;
    return hlmPatchOverlayNativeAmendPrice(o, authority, guard, {
      hlm_native_amend_pending: guard.outcome === "pending" || guard.outcome === "uncertain",
      hlm_native_amend_outcome: guard.outcome,
    });
  });
}

function test_a_pending_stale_overlay_no_rebound() {
  const guard = {
    sym: "DOGEUSDT",
    role: "hedge_close_25",
    overlayId: "hlm-exit:hlm-test:hedge_close_25_real",
    orderId: "tp-1",
    exitKind: "hedge_close_25_real",
    amendSeq: 2,
    requestedPrice: 0.072,
    confirmedBaseline: 0.07,
    outcome: "pending",
  };
  const server = [
    {
      id: "hlm-exit:hlm-test:hedge_close_25_real",
      price: 0.07,
      metadata: { hlm_exit_kind: "hedge_close_25_real", order_id: "tp-1", execution_status: "ACTIVE" },
    },
  ];
  const merged = mergeHlmNativeAmendOverlayAuthority(server, guard);
  assert.strictEqual(merged[0].price, 0.072);
  assert.strictEqual(merged[0].metadata.hlm_native_amend_pending, true);
}

function test_b_confirmed_stale_overlay_keeps_new_price() {
  const guard = {
    overlayId: "hlm-exit:hlm-test:hedge_close_25_real",
    amendSeq: 3,
    requestedPrice: 0.072,
    confirmedPrice: 0.072,
    outcome: "confirmed",
  };
  const server = [{ id: guard.overlayId, price: 0.07, metadata: { hlm_exit_kind: "hedge_close_25_real" } }];
  const merged = mergeHlmNativeAmendOverlayAuthority(server, guard);
  assert.strictEqual(merged[0].price, 0.072);
  assert.strictEqual(merged[0].metadata.hlm_native_amend_outcome, "confirmed");
}

function test_c_reject_restores_baseline() {
  const guard = {
    overlayId: "hlm-exit:x:hedge_close_25_real",
    amendSeq: 4,
    requestedPrice: 0.073,
    confirmedBaseline: 0.071,
    outcome: "rejected",
  };
  const server = [{ id: guard.overlayId, price: 0.073, metadata: {} }];
  const merged = mergeHlmNativeAmendOverlayAuthority(server, guard);
  assert.strictEqual(merged[0].price, 0.071);
}

function test_d_uncertain_stays_pending() {
  const guard = {
    overlayId: "hlm-exit:x:hedge_close_25_real",
    amendSeq: 5,
    requestedPrice: 0.074,
    confirmedBaseline: 0.071,
    outcome: "uncertain",
  };
  const server = [{ id: guard.overlayId, price: 0.071, metadata: {} }];
  const merged = mergeHlmNativeAmendOverlayAuthority(server, guard);
  assert.strictEqual(merged[0].price, 0.074);
  assert.strictEqual(merged[0].metadata.hlm_native_amend_pending, true);
}

function test_e_terminal_filled_ignores_guard() {
  const guard = {
    overlayId: "hlm-exit:x:hedge_close_25_real",
    outcome: "pending",
    requestedPrice: 0.075,
    amendSeq: 6,
  };
  const server = [
    {
      id: guard.overlayId,
      price: 0.07,
      metadata: { execution_status: "FILLED" },
    },
  ];
  const merged = mergeHlmNativeAmendOverlayAuthority(server, guard);
  assert.strictEqual(merged[0].price, 0.07);
}

function test_f_obsolete_generation_guard_ignored() {
  const guard = null;
  const server = [{ id: "hlm-exit:x:hedge_close_25_real", price: 0.07, metadata: {} }];
  const merged = mergeHlmNativeAmendOverlayAuthority(server, guard);
  assert.strictEqual(merged[0].price, 0.07);
}

function run() {
  test_a_pending_stale_overlay_no_rebound();
  test_b_confirmed_stale_overlay_keeps_new_price();
  test_c_reject_restores_baseline();
  test_d_uncertain_stays_pending();
  test_e_terminal_filled_ignores_guard();
  test_f_obsolete_generation_guard_ignored();
  console.log("test_hlm_native_amend_overlay_authority_v1: ok");
}

run();