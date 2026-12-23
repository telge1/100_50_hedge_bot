/**
 * TG50 — iframe renderOneOverlay draws type:line/horizontal, not type:hline.
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const CHART = path.join(__dirname, "../static/research_trp/chart.js");

function renderTypeDispatch(payload, renderHorizontal) {
  const type = payload.type;
  if (type === "line" && payload.kind === "horizontal") {
    renderHorizontal(payload);
  }
}

function run() {
  const src = fs.readFileSync(CHART, "utf8");
  const block = src.slice(
    src.indexOf("function renderOneOverlay(rec)"),
    src.indexOf('} else if (type === "zone")', src.indexOf("function renderOneOverlay(rec)"))
  );
  assert.ok(!block.includes('type === "hline"'), "renderer has no hline branch");
  assert.ok(block.includes('type === "line" && rec.payload.kind === "horizontal"'));

  const calls = [];
  renderTypeDispatch({ type: "hline", price: 1 }, function () {
    calls.push("bad");
  });
  assert.strictEqual(calls.length, 0);

  renderTypeDispatch(
    { type: "line", kind: "horizontal", id: "hlm-exit:x:hedge_open_real" },
    function (p) {
      calls.push(p.id);
    }
  );
  renderTypeDispatch(
    { type: "line", kind: "horizontal", id: "hlm-exit:x:long_market_fill_real" },
    function (p) {
      calls.push(p.id);
    }
  );
  assert.deepStrictEqual(calls, [
    "hlm-exit:x:hedge_open_real",
    "hlm-exit:x:long_market_fill_real",
  ]);
}

run();
console.log("test_hlm_tg50_pushed_overlay_iframe_render_v1.js: OK");