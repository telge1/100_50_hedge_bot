/**
 * UI-1B — preview revision watermark + mutation queue (actual hlm_hedge_manager_v1.js).
 * Run: node hedge_line_manager_v1/tools/hlm_ui_1b_preview_revision_mutation_harness_v1.mjs
 */
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(__dirname, "../..");
const HLM_JS = path.join(REPO, "dashboard/static/js/research/hlm_hedge_manager_v1.js");

function makeEl(id) {
  const el = {
    hidden: false,
    textContent: "",
    disabled: false,
    title: "",
    value: "",
    dataset: {},
    classList: { add() {}, remove() {}, contains() { return false; } },
    appendChild() {},
    addEventListener() {},
    removeAttribute() {},
    setAttribute() {},
  };
  if (id === "hlmTradeQty") {
    el.value = "500";
    el.dataset.hlmRealFormHydrated = "1";
  }
  if (id === "hlmLiveStartBtn") {
    el.disabled = false;
  }
  return el;
}

function loadHlmManager() {
  globalThis.window = globalThis;
  globalThis.document = {
    readyState: "complete",
    getElementById: (id) => makeEl(id),
    addEventListener() {},
  };
  globalThis.performance = { now: () => Date.now() };
  globalThis.window.__HLM_E2E_SUPPRESS_HLM_INIT = true;
  globalThis.window.__RESEARCH_HLM_LIVE_PREVIEW_ENABLED = true;
  globalThis.window.__HLM_PREVIEW_MUTATION_LIFECYCLE_TEST = true;
  globalThis.window.__researchHlmFocusSymbol = () => "DOGEUSDT";
  globalThis.fetch = async (url) => {
    const u = String(url);
    if (u.indexOf("/live/preview") >= 0) {
      const prev = globalThis.window.__HLM_LIVE_LAST_PREVIEW || {
        symbol: "DOGEUSDT",
        preview_id: "p-light",
        live_setup_id: "hlm-dogeusdt-test-live",
        revision: 70,
        strategy: {},
      };
      return {
        ok: true,
        json: async () => ({
          ok: true,
          preview: prev,
          validation: { valid: true },
          preview_revision: prev.revision,
        }),
      };
    }
    return { ok: false, json: async () => ({ ok: false }) };
  };
  const code = fs.readFileSync(HLM_JS, "utf8");
  vm.runInThisContext(code, { filename: "hlm_hedge_manager_v1.js" });
  return {
    lc: globalThis.window.__HLM_PREVIEW_CLIENT_LIFECYCLE,
    mgr: globalThis.window.HlmHedgeManager,
  };
}

function seedPreview(sym, revision, previewId) {
  const preview = {
    symbol: sym,
    live_setup_id: "hlm-dogeusdt-test-live",
    preview_id: previewId,
    revision: revision,
    strategy: { planned_long_qty: "500" },
    action_lines: [
      {
        hedge_action: "hedge_close_25",
        sim_drawing_id: "sim-tp",
        trigger_price_exchange: "0.04700",
      },
      {
        hedge_action: "initial_long_tp",
        sim_drawing_id: "sim-itp",
        trigger_price_exchange: "0.04800",
      },
      {
        hedge_action: "re_hedge_50",
        sim_drawing_id: "sim-rh",
        trigger_price_exchange: "0.04650",
      },
    ],
  };
  globalThis.window.__HLM_LIVE_LAST_PREVIEW = preview;
  globalThis.window.__HLM_LIVE_PREVIEW_REVISION = revision;
  return preview;
}

function acceptBody(sym, preview, validation) {
  const lc = globalThis.window.__HLM_PREVIEW_CLIENT_LIFECYCLE;
  const body = {
    preview: preview,
    validation: validation || { valid: true },
    preview_revision: preview.revision,
  };
  lc.noteAcceptedLivePreviewRevision(sym, body);
  globalThis.window.__HLM_LIVE_PREVIEW_REVISION = preview.revision;
  return body;
}

async function simulateConsecutiveDrags(sym, roles, startRev, previewId) {
  const lc = globalThis.window.__HLM_PREVIEW_CLIENT_LIFECYCLE;
  let rev = startRev;
  const sent = [];
  const pid = previewId || "pid-consecutive";
  seedPreview(sym, startRev, pid);
  acceptBody(sym, globalThis.window.__HLM_LIVE_LAST_PREVIEW, { valid: true });
  for (let i = 0; i < roles.length; i++) {
    const role = roles[i];
    const cmdSnap = lc.capturePreviewMutationCommandSnapshot(sym);
    await lc.enqueuePreviewMutation(
      sym,
      async function (ctx) {
        const payloadRev = ctx.readRevision();
        sent.push({ role: role, revision: payloadRev });
        const nextPreview = seedPreview(sym, rev + 1, pid);
        nextPreview.action_lines = nextPreview.action_lines.map(function (ln) {
          if (ln.hedge_action === role) {
            return Object.assign({}, ln, {
              trigger_price_exchange: (0.047 + i * 0.0001).toFixed(5),
            });
          }
          return ln;
        });
        rev += 1;
        const fin = ctx.finalizeAccept(acceptBody(sym, nextPreview, { valid: true }), {
          source: "harness_drag_" + role,
        });
        return { kind: "harness_drag", role: role, fin: fin, committed: !!(fin && fin.accepted) };
      },
      cmdSnap,
      { requirePreviewId: false, allowNoPreviewId: true }
    );
  }
  return { sent: sent, finalWatermark: lc.getRevisionWatermark(sym) };
}

async function testSkipRenderBlocksWatermarkDivergence(mgr, sym) {
  seedPreview(sym, 10, "p-10");
  acceptBody(sym, globalThis.window.__HLM_LIVE_LAST_PREVIEW, { valid: true });
  const lc = globalThis.window.__HLM_PREVIEW_CLIENT_LIFECYCLE;
  mgr.renderLivePreviewState(
    {
      preview: {
        symbol: sym,
        preview_id: "p-10",
        live_setup_id: "hlm-dogeusdt-test-live",
        revision: 12,
        strategy: {},
      },
      validation: { valid: true },
    },
    { skip_revision_accept: true, revision_source: "harness_divergent" }
  );
  const wm = lc.getRevisionWatermark(sym);
  const shown = globalThis.window.__HLM_LIVE_LAST_PREVIEW;
  if (wm !== 10) throw new Error("watermark_mutated_on_divergent_skip:" + wm);
  if (shown && shown.revision === 12) {
    throw new Error("last_preview_advanced_without_watermark");
  }
}

async function testConcurrentValidateSerialized(sym) {
  const lc = globalThis.window.__HLM_PREVIEW_CLIENT_LIFECYCLE;
  seedPreview(sym, 20, "p-20");
  acceptBody(sym, globalThis.window.__HLM_LIVE_LAST_PREVIEW, { valid: true });
  const order = [];
  const snap = lc.capturePreviewMutationCommandSnapshot(sym);
  const p1 = lc.enqueuePreviewMutation(
    sym,
    async function () {
      order.push("drag_start");
      await new Promise((r) => setTimeout(r, 30));
      order.push("drag_end");
      return { ok: true };
    },
    snap,
    { allowNoPreviewId: true }
  );
  const p2 = lc.enqueuePreviewMutation(
    sym,
    async function () {
      order.push("validate_start");
      return { ok: true };
    },
    snap,
    { allowNoPreviewId: true }
  );
  await Promise.all([p1, p2]);
  if (order.indexOf("validate_start") < order.indexOf("drag_end")) {
    throw new Error("validate_not_serialized_after_drag:" + order.join(","));
  }
}

async function testStaleResponseRejected(sym) {
  const lc = globalThis.window.__HLM_PREVIEW_CLIENT_LIFECYCLE;
  seedPreview(sym, 30, "p-30");
  acceptBody(sym, globalThis.window.__HLM_LIVE_LAST_PREVIEW, { valid: true });
  const stale = {
    preview: {
      symbol: sym,
      preview_id: "p-30",
      live_setup_id: "hlm-dogeusdt-test-live",
      revision: 29,
      strategy: {},
    },
    preview_revision: 29,
  };
  if (!lc.livePreviewResponseStale(sym, stale)) {
    throw new Error("expected_stale_response_rejected");
  }
}

async function main() {
  const { lc, mgr } = loadHlmManager();
  const sym = "DOGEUSDT";

  const partial = await simulateConsecutiveDrags(
    sym,
    ["hedge_close_25", "hedge_close_25", "hedge_close_25"],
    40,
    "p-partial"
  );
  if (partial.sent[0].revision !== 40 || partial.sent[1].revision !== 41 || partial.sent[2].revision !== 42) {
    throw new Error("partial_tp_revision_chain:" + JSON.stringify(partial.sent));
  }
  if (partial.finalWatermark !== 43) throw new Error("partial_tp_final_wm:" + partial.finalWatermark);

  const initial = await simulateConsecutiveDrags(
    sym,
    ["initial_long_tp", "initial_long_tp", "initial_long_tp"],
    50,
    "p-initial"
  );
  if (initial.sent[2].revision !== 52) throw new Error("initial_tp_revision_chain:" + JSON.stringify(initial.sent));

  const rehedge = await simulateConsecutiveDrags(sym, ["re_hedge_50", "re_hedge_50"], 60, "p-rehedge");
  if (rehedge.finalWatermark !== 62) throw new Error("rehedge_final_wm:" + rehedge.finalWatermark);

  await testSkipRenderBlocksWatermarkDivergence(mgr, sym);
  await testConcurrentValidateSerialized(sym);
  await testStaleResponseRejected(sym);

  const lightRev = 70;
  seedPreview(sym, lightRev, "p-light");
  acceptBody(sym, globalThis.window.__HLM_LIVE_LAST_PREVIEW, { valid: true });
  await lc.refreshLivePreview(sym, { finalize: "light" });
  if (lc.getRevisionWatermark(sym) !== lightRev) {
    throw new Error("light_poll_revision_neutral_wm:" + lc.getRevisionWatermark(sym));
  }

  console.log("UI1B_preview_revision_harness_pass");
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});