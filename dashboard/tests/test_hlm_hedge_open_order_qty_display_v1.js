/**
 * HEDGE OPEN 50% trading-box order qty — productive wiring (TG46-class zero cum fill).
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const HLM = path.join(__dirname, "../static/js/research/hlm_hedge_manager_v1.js");

function hlmLifecycleQtyPositive(val) {
  if (val == null || String(val).trim() === "") return false;
  const n = Number(val);
  return Number.isFinite(n) ? n > 0 : true;
}

function hedgeOpenTradingBoxOrderQty(lc, auth) {
  lc = lc || {};
  const st = String((auth && auth.execution_status) || "").toUpperCase();
  if (st === "FILLED") {
    return lc.hedge_cum_filled_qty;
  }
  if (hlmLifecycleQtyPositive(lc.hedge_cum_filled_qty)) return lc.hedge_cum_filled_qty;
  if (lc.hedge_submitted_qty != null && String(lc.hedge_submitted_qty).trim() !== "") {
    return lc.hedge_submitted_qty;
  }
  return null;
}

function assertProductiveWiring() {
  const hlm = fs.readFileSync(HLM, "utf8");
  assert.ok(hlm.includes("function hedgeOpenTradingBoxOrderQty"), "productive helper present");
  assert.ok(hlm.includes("function hlmLifecycleQtyPositive"), "zero-safe qty guard present");
  assert.ok(
    !hlm.includes("lcQty: lc.hedge_cum_filled_qty"),
    "hedge open must not bind cum filled as sole lcQty"
  );
  assert.ok(
    hlm.includes('role.action === "hedge_open_50"'),
    "merge path uses hedge-open-specific qty"
  );
}

function assertDisplaySemantics() {
  const auth = { execution_status: "ACTIVE" };
  const lcPending = {
    hedge_cum_filled_qty: "0",
    hedge_submitted_qty: "250",
  };
  assert.strictEqual(hedgeOpenTradingBoxOrderQty(lcPending, auth), "250");

  const lcPartial = {
    hedge_cum_filled_qty: "125",
    hedge_submitted_qty: "250",
  };
  assert.strictEqual(hedgeOpenTradingBoxOrderQty(lcPartial, auth), "125");

  const lcFilled = {
    hedge_cum_filled_qty: "250",
    hedge_submitted_qty: "250",
  };
  assert.strictEqual(
    hedgeOpenTradingBoxOrderQty(lcFilled, { execution_status: "FILLED" }),
    "250"
  );

  assert.strictEqual(
    hedgeOpenTradingBoxOrderQty({ hedge_cum_filled_qty: "0" }, auth),
    null
  );
}

assertProductiveWiring();
assertDisplaySemantics();
console.log("test_hlm_hedge_open_order_qty_display_v1.js: OK");