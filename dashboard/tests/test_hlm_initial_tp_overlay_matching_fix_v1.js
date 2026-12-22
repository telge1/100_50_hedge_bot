/**
 * INITIAL_TP_OVERLAY_MATCHING_FIX — native amend overlay guard matching via hlmDragRoleToExitKinds.
 * Loads the live function from hlm_hedge_manager_v1.js; merge logic mirrors research_charts.js (read-only).
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const HLM = path.join(__dirname, "../static/js/research/hlm_hedge_manager_v1.js");

function loadHlmDragRoleToExitKinds() {
  const src = fs.readFileSync(HLM, "utf8");
  const anchor = "function hlmDragRoleToExitKinds(role)";
  const start = src.indexOf(anchor);
  if (start < 0) throw new Error("hlmDragRoleToExitKinds missing");
  const end = src.indexOf("\n  function beginNativeAmendOverlayGuard", start);
  if (end < 0) throw new Error("hlmDragRoleToExitKinds end anchor missing");
  const block = src.slice(start, end);
  const body = block.replace(anchor, "").trim();
  if (!body.startsWith("{") || !body.endsWith("}")) throw new Error("unexpected fn shape");
  // eslint-disable-next-line no-new-func
  return new Function("role", body.slice(1, -1));
}

function hlmPriceNumericEqual(a, b) {
  if (a == null || b == null) return false;
  return Number(a) === Number(b);
}

function hlmOverlayMatchesNativeAmendGuard(o, guard, hlmDragRoleToExitKinds) {
  if (!o || !guard) return false;
  const meta = o.metadata || {};
  const oid = String(o.id || "");
  if (guard.overlayId && (oid === guard.overlayId || oid.indexOf(guard.overlayId) >= 0)) {
    return true;
  }
  if (guard.orderId) {
    const mapped = String(meta.order_id || meta.exchange_order_id || "");
    if (mapped && mapped === String(guard.orderId)) return true;
  }
  const exitKind = String(meta.hlm_exit_kind || "");
  if (guard.exitKind && exitKind && exitKind === guard.exitKind) return true;
  const kinds = hlmDragRoleToExitKinds(guard.role) || [];
  if (exitKind && kinds.indexOf(exitKind) >= 0) return true;
  const action = String(meta.hedge_action || "");
  if (action && kinds.indexOf(action) >= 0) return true;
  return false;
}

function hlmNativeAmendAuthorityPrice(guard) {
  if (!guard) return null;
  if (guard.outcome === "pending" || guard.outcome === "uncertain") {
    return guard.requestedPrice;
  }
  if (guard.outcome === "confirmed") {
    return guard.confirmedPrice != null ? guard.confirmedPrice : guard.requestedPrice;
  }
  if (guard.outcome === "rejected") {
    return guard.confirmedBaseline != null ? guard.confirmedBaseline : guard.confirmedPrice;
  }
  return null;
}

function hlmPatchOverlayNativeAmendPrice(o, price, guard) {
  const n = Number(price);
  if (!Number.isFinite(n) || !o) return o;
  const pxStr = String(price);
  return Object.assign({}, o, {
    price: n,
    axis_price_label: pxStr,
    metadata: Object.assign({}, o.metadata || {}, {
      hlm_operator_requested_price: guard.requestedPrice,
      hlm_exchange_confirmed_price: price,
    }),
  });
}

function mergeOverlayAuthorityForGuard(serverOverlay, guard, hlmDragRoleToExitKinds) {
  if (!hlmOverlayMatchesNativeAmendGuard(serverOverlay, guard, hlmDragRoleToExitKinds)) {
    return { matched: false, overlay: serverOverlay };
  }
  const authority = hlmNativeAmendAuthorityPrice(guard);
  if (authority == null) return { matched: true, overlay: serverOverlay };
  const serverPx = serverOverlay.price != null ? serverOverlay.price : serverOverlay.axis_price_label;
  if (hlmPriceNumericEqual(serverPx, authority)) {
    return { matched: true, converged: true, overlay: serverOverlay };
  }
  return {
    matched: true,
    converged: false,
    overlay: hlmPatchOverlayNativeAmendPrice(serverOverlay, authority, guard),
  };
}

function initialLongTpOverlay(stalePrice) {
  return {
    id: "hlm-doge:initial_long_tp:line",
    price: stalePrice,
    axis_price_label: String(stalePrice),
    metadata: {
      hedge_action: "initial_long_tp",
      hlm_exit_kind: "initial_long_tp",
      hedge_setup_id: "hlm-dogeusdt-baee881d-live",
    },
  };
}

function longTpCanonicalOverlay(stalePrice) {
  return {
    id: "hlm-doge:long_tp:line",
    price: stalePrice,
    metadata: {
      hedge_action: "long_tp",
      hlm_exit_kind: "long_tp",
    },
  };
}

function run() {
  const hlmDragRoleToExitKinds = loadHlmDragRoleToExitKinds();
  const confirmed = "0.05029";
  const stale = "0.05024";
  const guard = {
    sym: "DOGEUSDT",
    role: "long_tp",
    outcome: "confirmed",
    requestedPrice: confirmed,
    confirmedPrice: confirmed,
  };

  // Initial TP overlay must match long_tp drag role.
  const kindsLongTp = hlmDragRoleToExitKinds("long_tp");
  assert.ok(kindsLongTp.indexOf("long_tp") >= 0, "long_tp kind preserved");
  assert.ok(
    kindsLongTp.indexOf("initial_long_tp") >= 0,
    "initial_long_tp must be included for long_tp drag role"
  );

  const initMatch = mergeOverlayAuthorityForGuard(initialLongTpOverlay(stale), guard, hlmDragRoleToExitKinds);
  assert.strictEqual(initMatch.matched, true, "initial_long_tp overlay should match guard");
  assert.strictEqual(String(initMatch.overlay.price), confirmed, "confirmed price must replace stale server overlay");

  const canonMatch = mergeOverlayAuthorityForGuard(longTpCanonicalOverlay(stale), guard, hlmDragRoleToExitKinds);
  assert.strictEqual(canonMatch.matched, true);
  assert.strictEqual(String(canonMatch.overlay.price), confirmed);

  // Stale price must not win when matched.
  assert.notStrictEqual(String(initMatch.overlay.price), stale);

  // Foreign overlay: short_sl must not match long_tp guard.
  const shortSl = {
    id: "x:short_sl",
    price: stale,
    metadata: { hedge_action: "short_sl", hlm_exit_kind: "short_sl" },
  };
  assert.strictEqual(
    hlmOverlayMatchesNativeAmendGuard(shortSl, guard, hlmDragRoleToExitKinds),
    false
  );

  // Other roles unchanged (spot-check).
  assert.deepStrictEqual(hlmDragRoleToExitKinds("short_sl"), ["short_sl"]);
  assert.deepStrictEqual(hlmDragRoleToExitKinds("hedge_close_25"), [
    "hedge_close_25_real",
    "hedge_close_25",
  ]);
  assert.deepStrictEqual(hlmDragRoleToExitKinds("re_hedge_50"), ["re_hedge_real", "re_hedge_50"]);

  // Convergence: authority equals server → no patch, converged flag.
  const convergedGuard = Object.assign({}, guard, { confirmedPrice: stale, requestedPrice: stale });
  const already = mergeOverlayAuthorityForGuard(initialLongTpOverlay(stale), convergedGuard, hlmDragRoleToExitKinds);
  assert.strictEqual(already.converged, true);
  assert.strictEqual(Number(already.overlay.price), Number(stale));

  // Session isolation: different role guard does not match initial_long_tp overlay.
  const wrongGuard = Object.assign({}, guard, { role: "hedge_close_25" });
  assert.strictEqual(
    hlmOverlayMatchesNativeAmendGuard(initialLongTpOverlay(stale), wrongGuard, hlmDragRoleToExitKinds),
    false
  );

  console.log("test_hlm_initial_tp_overlay_matching_fix_v1: PASS");
}

run();