"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const client = require("../hlm_safe_reset_client_v1.js");

function ackBody(overrides) {
  return Object.assign(
    {
      ok: true,
      symbol: "DOGEUSDT",
      live_setup_id: "hlm-dogeusdt-baee881d-live",
      removed_drawing_ids: [],
      chart_reload_recommended: true,
      preserved_preferences: {},
      snapshot: { hlm: { symbol: "DOGEUSDT", lines: [] } },
    },
    overrides || {}
  );
}

describe("hlm_safe_reset_productive_path_v1", function () {
  it("rejects non-explicit success acknowledgment (LONG + SHORT)", async function () {
    for (const side of ["long", "short"]) {
      const purged = [];
      const cleared = [];
      for (const body of [
        { ok: false, symbol: "DOGEUSDT", primary_side: side },
        { ok: undefined, symbol: "DOGEUSDT", primary_side: side },
        { symbol: "DOGEUSDT", primary_side: side },
        { ok: 1, symbol: "DOGEUSDT", live_setup_id: "x", primary_side: side },
      ]) {
        const out = await client.applySafeResetPostAck("DOGEUSDT", body, {
          purgeDrawingsLocal: function (_s, ids) {
            purged.push.apply(purged, ids);
          },
          clearTradingBox: function () {
            cleared.push("tb");
          },
        });
        assert.equal(out.ok, false);
        assert.equal(out.reason, "reset_not_acknowledged");
      }
      assert.equal(purged.length, 0);
      assert.equal(cleared.length, 0);
    }
  });

  it("rejects missing or mismatched setup context before local effects", async function () {
    const effects = [];
    const outMissing = await client.applySafeResetPostAck(
      "DOGEUSDT",
      { ok: true, symbol: "DOGEUSDT", removed_drawing_ids: ["d-x"] },
      {
        clearTradingBox: function () {
          effects.push("tb");
        },
        purgeDrawingsLocal: function () {
          effects.push("purge");
        },
      }
    );
    assert.equal(outMissing.ok, false);
    assert.equal(outMissing.reason, "missing_live_setup_id");

    const outMismatch = await client.applySafeResetPostAck(
      "DOGEUSDT",
      ackBody({ live_setup_id: "hlm-dogeusdt-other-live", removed_drawing_ids: ["d-y"] }),
      {
        expectedLiveSetupId: function () {
          return "hlm-dogeusdt-baee881d-live";
        },
        clearTradingBox: function () {
          effects.push("tb2");
        },
        purgeDrawingsLocal: function () {
          effects.push("purge2");
        },
      }
    );
    assert.equal(outMismatch.ok, false);
    assert.equal(outMismatch.reason, "setup_context_mismatch");
    assert.equal(effects.length, 0);
  });

  it("successful RESET purges then awaits symbol overlay refresh (no deferred reload)", async function () {
    const order = [];
    const removed = ["d-a", "d-b"];
    await client.applySafeResetPostAck(
      "DOGEUSDT",
      ackBody({ removed_drawing_ids: removed }),
      {
        clearTradingBox: function () {
          order.push("trading_box");
        },
        purgeDrawingsLocal: function (_s, ids) {
          order.push("purge:" + ids.join(","));
          return {
            ok: true,
            api_available: true,
            removed_ids: ids.slice(),
            failed_ids: [],
            pane_count: 2,
          };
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
        refreshOverlaysForSymbol: function () {
          order.push("overlay_start");
          return new Promise(function (resolve) {
            setTimeout(function () {
              order.push("overlay_end");
              resolve();
            }, 5);
          });
        },
        reloadVisible: function () {
          order.push("full_reload");
          return Promise.resolve();
        },
        refreshLivePreviewLight: function () {
          order.push("preview_light");
        },
        setSetupResetEpoch: function () {
          order.push("epoch");
        },
      }
    );
    const purgeIdx = order.indexOf("purge:d-a,d-b");
    assert.ok(purgeIdx >= 0);
    assert.ok(order.indexOf("trading_box") < purgeIdx);
    assert.ok(purgeIdx < order.indexOf("workspace"));
    assert.ok(order.indexOf("overlay_start") < order.indexOf("overlay_end"));
    assert.ok(!order.includes("deferred_reload"));
    assert.ok(!order.includes("full_reload"));
  });

  it("missing chart API / failed purge triggers sync full reload fallback", async function () {
    const reloaded = [];
    const outApi = await client.applySafeResetPostAck(
      "DOGEUSDT",
      ackBody({ removed_drawing_ids: ["d-miss"] }),
      {
        purgeDrawingsLocal: function () {
          return {
            ok: false,
            api_available: false,
            removed_ids: [],
            failed_ids: ["d-miss"],
            pane_count: 0,
          };
        },
        reloadVisible: function () {
          reloaded.push(1);
          return Promise.resolve();
        },
        refreshOverlaysForSymbol: function () {
          return Promise.resolve();
        },
      }
    );
    assert.equal(outApi.ok, true);
    assert.equal(outApi.purge_ok, false);
    assert.equal(outApi.full_reload_ran, true);
    assert.equal(reloaded.length, 1);
  });

  it("overlay refresh failure is reported without claiming deferred reload protection", async function () {
    const out = await client.applySafeResetPostAck(
      "DOGEUSDT",
      ackBody({ removed_drawing_ids: ["d-1"], chart_reload_recommended: false }),
      {
        purgeDrawingsLocal: function (_s, ids) {
          return {
            ok: true,
            api_available: true,
            removed_ids: ids,
            failed_ids: [],
            pane_count: 1,
          };
        },
        refreshOverlaysForSymbol: function () {
          return Promise.reject(new Error("overlay_fetch_failed"));
        },
      }
    );
    assert.equal(out.ok, true);
    assert.equal(out.overlay_refresh_ok, false);
    assert.equal(out.full_reload_ran, false);
  });

  it("symbol clear generation at overlay refresh reflects post-purge bump", async function () {
    let gen = 1;
    const applied = [];
    await client.applySafeResetPostAck(
      "DOGEUSDT",
      ackBody({ removed_drawing_ids: ["d-old"], chart_reload_recommended: true }),
      {
        symbolClearGeneration: function () {
          return gen;
        },
        purgeDrawingsLocal: function () {
          gen += 1;
          return {
            ok: true,
            api_available: true,
            removed_ids: ["d-old"],
            failed_ids: [],
            pane_count: 1,
            clear_generation: gen,
          };
        },
        refreshOverlaysForSymbol: function () {
          applied.push(gen);
          return Promise.resolve();
        },
        reloadVisible: function () {
          return Promise.resolve();
        },
      }
    );
    assert.deepEqual(applied, [2]);
  });

  it("new drawings after RESET are not torn down by deferred full reload", async function () {
    const reloads = [];
    await client.applySafeResetPostAck(
      "DOGEUSDT",
      ackBody({ removed_drawing_ids: ["d-stale"] }),
      {
        purgeDrawingsLocal: function (_s, ids) {
          return {
            ok: true,
            api_available: true,
            removed_ids: ids,
            failed_ids: [],
            pane_count: 1,
          };
        },
        refreshOverlaysForSymbol: function () {
          return Promise.resolve();
        },
        reloadVisible: async function () {
          reloads.push("reload");
        },
      }
    );
    assert.deepEqual(reloads, []);
  });

  it("unrelated symbol validation rejects purge", async function () {
    const purged = [];
    const out = await client.applySafeResetPostAck(
      "BTCUSDT",
      ackBody({ removed_drawing_ids: ["d-x"] }),
      {
        purgeDrawingsLocal: function (_s, ids) {
          purged.push(ids);
        },
      }
    );
    assert.equal(out.ok, false);
    assert.equal(purged.length, 0);
  });

  it("runSafeResetClickFlow requires body.ok === true and setup id", async function () {
    let posts = 0;
    const fail = await client.runSafeResetClickFlow("DOGEUSDT", {
      confirmOperator: function () {
        return true;
      },
      buildPayload: function (symU) {
        return { symbol: symU, confirm: true };
      },
      postReset: async function () {
        posts += 1;
        return { ok: true, symbol: "DOGEUSDT", removed_drawing_ids: ["d-1"], snapshot: {} };
      },
      purgeDrawingsLocal: function () {},
    });
    assert.equal(posts, 1);
    assert.equal(fail.ok, false);

    posts = 0;
    const ok = await client.runSafeResetClickFlow("DOGEUSDT", {
      confirmOperator: function () {
        return true;
      },
      buildPayload: function (symU) {
        return { symbol: symU, confirm: true };
      },
      postReset: async function () {
        posts += 1;
        return ackBody({
          removed_drawing_ids: ["d-1"],
          chart_reload_recommended: true,
          snapshot: {},
        });
      },
      purgeDrawingsLocal: function (_s, ids) {
        return {
          ok: true,
          api_available: true,
          removed_ids: ids,
          failed_ids: [],
          pane_count: 1,
        };
      },
      clearTradingBox: function () {},
      renderLivePreviewState: function () {},
      refreshOverlaysForSymbol: function () {
        return Promise.resolve();
      },
    });
    assert.equal(posts, 1);
    assert.equal(ok.ok, true);
    assert.equal(ok.purged_count, 1);
    assert.equal(ok.purge_ok, true);
  });
});