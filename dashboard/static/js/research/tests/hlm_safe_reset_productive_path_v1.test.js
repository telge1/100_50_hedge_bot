"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const client = require("../hlm_safe_reset_client_v1.js");

describe("hlm_safe_reset_productive_path_v1", function () {
  it("failed RESET removes nothing (LONG + SHORT)", async function () {
    for (const side of ["long", "short"]) {
      const sym = "DOGEUSDT";
      const purged = [];
      const out = await client.applySafeResetPostAck(
        sym,
        { ok: false, symbol: sym, primary_side: side },
        {
          purgeDrawingsLocal: function (_s, ids) {
            purged.push.apply(purged, ids);
          },
          clearTradingBox: function () {
            purged.push("tb");
          },
        }
      );
      assert.equal(out.ok, false);
      assert.equal(purged.length, 0);
    }
  });

  it("successful RESET purges confirmed IDs before async overlay refresh", async function () {
    const order = [];
    const removed = ["d-a", "d-b"];
    const body = {
      ok: true,
      symbol: "DOGEUSDT",
      live_setup_id: "hlm-dogeusdt-baee881d-live",
      removed_drawing_ids: removed,
      setup_reset_epoch: "2026-12-16T131745Z",
      chart_reload_recommended: true,
      preserved_preferences: {},
      snapshot: { hlm: { symbol: "DOGEUSDT", lines: [] } },
    };
    await client.applySafeResetPostAck("DOGEUSDT", body, {
      clearTradingBox: function () {
        order.push("trading_box");
      },
      purgeDrawingsLocal: function (_s, ids) {
        order.push("purge:" + ids.join(","));
      },
      applyWorkspace: function () {
        order.push("workspace");
      },
      renderPanel: function () {
        order.push("panel");
      },
      renderLivePreviewState: function () {
        order.push("preview_state");
      },
      refreshOverlays: function () {
        order.push("overlay_start");
        return new Promise(function (resolve) {
          setTimeout(function () {
            order.push("overlay_end");
            resolve();
          }, 5);
        });
      },
      scheduleDeferredReload: function () {
        order.push("deferred_reload");
        return true;
      },
      refreshLivePreviewLight: function () {
        order.push("preview_light");
      },
      setSetupResetEpoch: function () {
        order.push("epoch");
      },
    });
    const purgeIdx = order.indexOf("purge:d-a,d-b");
    const overlayEnd = order.indexOf("overlay_end");
    assert.ok(purgeIdx >= 0);
    assert.ok(order.indexOf("trading_box") < purgeIdx);
    assert.ok(purgeIdx < order.indexOf("workspace"));
    assert.ok(order.indexOf("overlay_start") < overlayEnd || overlayEnd < 0);
    assert.ok(order.includes("deferred_reload"));
    assert.ok(!order.includes("full_reload"));
  });

  it("stale overlay generation hook prevents resurrect (simulated)", async function () {
    let gen = 1;
    const applied = [];
    await client.applySafeResetPostAck(
      "DOGEUSDT",
      {
        ok: true,
        symbol: "DOGEUSDT",
        removed_drawing_ids: ["d-old"],
        chart_reload_recommended: true,
        snapshot: {},
      },
      {
        symbolClearGeneration: function () {
          return gen;
        },
        purgeDrawingsLocal: function () {
          gen += 1;
        },
        refreshOverlays: function () {
          applied.push(gen);
          return Promise.resolve();
        },
        scheduleDeferredReload: function (_s, g) {
          assert.equal(g, 2);
          return true;
        },
      }
    );
    assert.deepEqual(applied, [2]);
  });

  it("unrelated symbol validation rejects purge", async function () {
    const purged = [];
    const out = await client.applySafeResetPostAck(
      "BTCUSDT",
      { ok: true, symbol: "DOGEUSDT", removed_drawing_ids: ["d-x"] },
      {
        purgeDrawingsLocal: function (_s, ids) {
          purged.push(ids);
        },
      }
    );
    assert.equal(out.ok, false);
    assert.equal(purged.length, 0);
  });

  it("runSafeResetClickFlow productive path dispatches only after confirm", async function () {
    let posts = 0;
    const out = await client.runSafeResetClickFlow("DOGEUSDT", {
      confirmOperator: function () {
        return true;
      },
      buildPayload: function (symU) {
        return { symbol: symU, confirm: true };
      },
      postReset: async function () {
        posts += 1;
        return {
          ok: true,
          symbol: "DOGEUSDT",
          removed_drawing_ids: ["d-1"],
          chart_reload_recommended: true,
          snapshot: {},
        };
      },
      purgeDrawingsLocal: function () {},
      clearTradingBox: function () {},
      renderLivePreviewState: function () {},
      scheduleDeferredReload: function () {
        return true;
      },
    });
    assert.equal(posts, 1);
    assert.equal(out.ok, true);
    assert.equal(out.purged_count, 1);
  });
});