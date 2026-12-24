#!/usr/bin/env node
/** TG26 FINAL QA — three independent browser drag gates (isolated harness per test). */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../..");
const canonicalRepo =
  process.env.HLM_CANONICAL_REPO_ROOT ||
  "/home/telgenbuescher/projects/spread_recovery_hedge_short_dev";
const e2eNodeDir =
  process.env.HLM_E2E_NODE_DIR || path.join(canonicalRepo, "hedge_line_manager_v1/tools/e2e-node");
const require = createRequire(path.join(e2eNodeDir, "package.json"));
const { chromium } = require("playwright");
const harness = path.join(repoRoot, "dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py");
const sym = "DOGEUSDT";
const setupId = process.env.HLM_E2E_REGISTRY_SETUP || "hlm-tg26-browser-qa";

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

function normPx(v) {
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v ?? "").trim();
  return n.toFixed(5);
}

const BE_LEG_CFG = {
  long_tp: { phase: "be_exits", overlayKey: "long_tp_overlay_id", px: 0.0486, step: 0.00005 },
  short_sl: { phase: "be_exits", overlayKey: "short_sl_overlay_id", px: 0.04858, step: -0.00005 },
  short_tp: { phase: "short_be_exits", overlayKey: "short_tp_overlay_id", px: 0.047, step: -0.00005 },
  long_sl: { phase: "short_be_exits", overlayKey: "long_sl_overlay_id", px: 0.0469, step: 0.00005 },
};

async function postJson(base, p, body) {
  const r = await fetch(`${base}${p}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  return { status: r.status, body: await r.json().catch(() => ({})) };
}

async function getJson(base, p) {
  const r = await fetch(`${base}${p}`);
  return r.json().catch(() => ({}));
}

async function waitHealth(base, timeoutMs = 60000) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    try {
      const r = await fetch(`${base}/api/health`);
      if (r.status === 200 && (await r.json()).ok) return;
    } catch (e) {
      /* retry */
    }
    await sleep(300);
  }
  throw new Error("health_timeout");
}

function makeCandles(n = 90, mid = 0.0495) {
  const candles = [];
  const base = 1733000000;
  for (let i = 0; i < n; i++) {
    const t = base + i * 300;
    const p = mid + Math.sin(i / 12) * 0.0008;
    candles.push({ time: t, open: p - 0.0002, high: p + 0.0012, low: p - 0.0012, close: p });
  }
  return candles;
}

function startHarness(port) {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), `hlm-tg26-qa-${port}-`));
  const pyBin =
    process.env.HLM_E2E_PYTHON ||
    (fs.existsSync(path.join(repoRoot, "dashboard/.venv/bin/python3"))
      ? path.join(repoRoot, "dashboard/.venv/bin/python3")
      : "python3");
  const poolsRoot = process.env.POOLS_OB_DELTA_BOT_ROOT || path.join(path.dirname(repoRoot), "pools+ob+delta_bot");
  const pyPath = [path.join(repoRoot, "src"), repoRoot, path.join(repoRoot, "dashboard"), poolsRoot].join(
    path.delimiter
  );
  const py = spawn(pyBin, [harness, "--port", String(port), "--root", tmpRoot], {
    cwd: repoRoot,
    env: {
      ...process.env,
      HLM_E2E_CANONICAL_CHART_LINES: "1",
      HLM_E2E_OPERATOR_WORKFLOW: "1",
      HLM_E2E_REGISTRY_SETUP: setupId,
      HLM_LIVE_PREVIEW_ENABLED: "1",
      HLM_SIM_ENABLED: "1",
      HLM_DEV_MODE: "1",
      HLM_EXIT_ORDERS_DRY: "0",
      PYTHONPATH: pyPath,
      HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
      HLM_HEDGE_EXECUTION_ENABLED: "1",
    },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let pyErr = "";
  py.stderr.on("data", (d) => {
    pyErr += String(d);
  });
  return {
    port,
    base: `http://127.0.0.1:${port}`,
    py,
  pyErr: () => pyErr,
    stop: () => {
      try {
        py.kill("SIGTERM");
      } catch (e) {
        /* ignore */
      }
    },
  };
}

async function openOperatorPane(base) {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  await page.goto(`${base}/e2e/operator-workflow`, { waitUntil: "load", timeout: 45000 });
  await page.waitForFunction(() => window.HlmHedgeManager, null, { timeout: 30000 });
  const paneEl = await page.waitForSelector("iframe#pane", { timeout: 20000 });
  const pane = await paneEl.contentFrame();
  if (!pane) throw new Error("pane_missing");
  await pane.waitForFunction(() => window.chartApi && window.bridge, null, { timeout: 25000 });
  await pane.evaluate(
    ({ candles, symbol }) => window.chartApi.setData({ candles, timeframe: "5m", symbol }),
    { candles: makeCandles(), symbol: sym }
  );
  return { browser, page, pane };
}

async function wireSeed(page, pane, base, seedBody) {
  const prev = await getJson(base, `/api/research/hlm/live/preview?symbol=${sym}&finalize=light`);
  const editable = seedBody.preview_strategy_editable || {};
  const liveSid = seedBody.live_setup_id;
  await page.evaluate(
    ({ preview, seed, editable, sym, liveSid }) => {
      window.__HLM_REAL_SESSION_ACTIVE = true;
      window.__HLM_DYNAMIC_EXITS_ARMED = seed.dynamic_exits_armed === true;
      window.__HLM_LIVE_LAST_PREVIEW = preview.preview || preview;
      window.__HLM_INITIAL_LONG_TP_PREVIEW_STRATEGY_EDITABLE = editable.initial_long_tp === true;
      window.__HLM_PREVIEW_STRATEGY_EDITABLE = editable;
      window.__HLM_REAL_SESSION_IDENTITY = { symbol: sym, live_setup_id: liveSid, trade_generation: 26 };
      window.__e2eWirePaneBridge && window.__e2eWirePaneBridge();
      if (window.HlmHedgeManager?.renderLivePreviewState) {
        window.HlmHedgeManager.renderLivePreviewState({
          preview: preview.preview || preview,
          validation: preview.validation || { valid: true },
        });
      }
      if (window.__e2eLiveFlags && (preview.preview || preview).revision) {
        window.__e2eLiveFlags.revision = (preview.preview || preview).revision;
      }
    },
    { preview: prev, seed: seedBody, editable, sym, liveSid }
  );
  const ov = await getJson(base, `/api/research/overlays?symbol=${sym}&timeframe=5m`);
  await pane.evaluate(
    ({ ovs }) => {
      window.chartApi.clearOverlays();
      for (const o of ovs || []) {
        if (o) window.chartApi.addOverlay(o);
      }
    },
    { ovs: ov.overlays || [] }
  );
  await sleep(400);
  return ov.overlays || [];
}

async function rewireLive(page, pane, base) {
  const prev = await getJson(base, `/api/research/hlm/live/preview?symbol=${sym}&finalize=light`);
  await page.evaluate(({ preview }) => {
    window.__HLM_REAL_SESSION_ACTIVE = true;
    window.__HLM_DYNAMIC_EXITS_ARMED = true;
    window.__HLM_LIVE_LAST_PREVIEW = preview.preview || preview;
    if (window.HlmHedgeManager?.renderLivePreviewState) {
      window.HlmHedgeManager.renderLivePreviewState({
        preview: preview.preview || preview,
        validation: preview.validation || { valid: true },
      });
    }
  }, { preview: prev });
  const ov = await getJson(base, `/api/research/overlays?symbol=${sym}&timeframe=5m`);
  await pane.evaluate(
    ({ ovs }) => {
      window.chartApi.clearOverlays();
      for (const o of ovs || []) {
        if (o) window.chartApi.addOverlay(o);
      }
    },
    { ovs: ov.overlays || [] }
  );
  await sleep(400);
}

async function syncOverlaysFromServer(pane, base) {
  const ov = await getJson(base, `/api/research/overlays?symbol=${sym}&timeframe=5m`);
  await pane.evaluate(
    ({ ovs }) => {
      window.chartApi.clearOverlays();
      for (const o of ovs || []) {
        if (o) window.chartApi.addOverlay(o);
      }
    },
    { ovs: ov.overlays || [] }
  );
  await sleep(200);
  return ov.overlays || [];
}

async function overlayPrice(pane, base, overlayId) {
  const ovs = await syncOverlaysFromServer(pane, base);
  const server = ovs.find((o) => o.id === overlayId);
  const chartPx = await pane.evaluate((oid) => {
    const o = window.chartApi?.getOverlay?.(oid);
    return o?.price ?? null;
  }, overlayId);
  if (chartPx != null) return chartPx;
  return server?.price ?? null;
}

async function refreshTradingPanel(page, base) {
  const st = await getJson(base, `/api/research/hlm/status?symbol=${sym}`);
  await page.evaluate((data) => {
    if (window.HlmHedgeManager?.renderFromSnap) window.HlmHedgeManager.renderFromSnap(data);
  }, st);
  return st;
}

async function assertLegConfirmed(page, base, pane, overlayId, leg) {
  await refreshTradingPanel(page, base);
  const legApi = await getJson(base, `/api/research/e2e/tg26/exit-leg?symbol=${sym}&leg=${leg}`);
  const chartPx = await overlayPrice(pane, base, overlayId);
  const ex = normPx(legApi.exchange_confirmed_price);
  if (normPx(chartPx) !== ex) {
    throw new Error(`chart_leg_mismatch:${leg}:chart=${chartPx}:session=${ex}`);
  }
  const st = await getJson(base, `/api/research/hlm/status?symbol=${sym}`);
  const stLeg = (st.exit_orders?.legs || {})[leg] || {};
  if (stLeg.confirmed_price != null && normPx(stLeg.confirmed_price) !== ex) {
    throw new Error(`trading_box_leg_mismatch:${leg}:status=${stLeg.confirmed_price}:session=${ex}`);
  }
  return ex;
}

async function simulateExitDrag(pane, overlayId, price, meta) {
  return pane.evaluate(
    async ({ oid, p, m }) => {
      if (!window.chartApi?.simulateHlmExitPointerDown) throw new Error("pointer_sim_missing");
      window.chartApi.simulateHlmExitPointerDown(oid);
      if (!window.chartApi.simulateHlmExitDragRelease) throw new Error("release_sim_missing");
      const existing = window.chartApi.getOverlay && window.chartApi.getOverlay(oid);
      if (!existing && window.chartApi.addOverlay) {
        window.chartApi.addOverlay({
          id: oid,
          type: "line",
          kind: "horizontal",
          symbol: "DOGEUSDT",
          price: p,
          metadata: Object.assign({ hlm_system: true, draggable: true }, m),
          style: { color: "#43a047", width: 2, line_style: "solid" },
        });
      }
      return window.chartApi.simulateHlmExitDragRelease(oid, p);
    },
    { oid: overlayId, p: price, m: meta }
  );
}

async function runInitialTpTest(port) {
  const h = startHarness(port);
  try {
    await waitHealth(h.base);
    const ts0 = Number((await getJson(h.base, "/api/research/e2e/exchange-stats")).stats?.trading_stop || 0);
    const seed = await postJson(h.base, "/api/research/e2e/seed-tg26-integrated", { phase: "initial_long_tp" });
    if (!seed.body?.ok) throw new Error("seed:" + JSON.stringify(seed.body));
    const { browser, page, pane } = await openOperatorPane(h.base);
    try {
      await wireSeed(page, pane, h.base, seed.body);
      const tpDid = seed.body.initial_tp_drawing_id;
      let px = Number(seed.body.chart_line_unified?.trigger_price_exchange || 0.05019);
      let acceptedDrags = 0;
      for (let i = 0; i < 3; i++) {
        px += 0.00005;
        await pane.evaluate(({ oid, p }) => {
          if (window.chartApi?.simulateHlmExitPointerDown) window.chartApi.simulateHlmExitPointerDown(oid);
        }, { oid: tpDid + ":line", p: px });
        const prev = await getJson(h.base, `/api/research/hlm/live/preview?symbol=${sym}&finalize=light`);
        const prevDoc = prev.preview || prev;
        const rev = prevDoc.revision ?? seed.body.preview_revision;
        await page.evaluate(
          ({ revision }) => {
            if (window.__e2eLiveFlags) window.__e2eLiveFlags.revision = revision;
          },
          { revision: rev }
        );
        const server = await postJson(h.base, "/api/research/e2e/parent-handle-drawing-event", {
          type: "drag",
          symbol: sym,
          overlay_id: tpDid + ":line",
          price: px,
          metadata: { hedge_action: "initial_long_tp", drawing_id: tpDid, sim_drawing_id: tpDid },
          live_preview_flags: { active: true, revision: rev },
        });
        if (server.status >= 500) {
          throw new Error("server:" + JSON.stringify(server) + " harness_stderr:" + h.pyErr().slice(-2000));
        }
        const body = server.body || {};
        const op = body.initial_long_tp_operator || body.cancel_replace_plan?.initial_long_tp_operator;
        if (server.status < 400 && body.ok !== false) {
          acceptedDrags += 1;
        } else if (server.status >= 400 && body.chart_rollback) {
          const reason = String(op?.reason || body.reason || "");
          if (reason.includes("initial_tp_submit_in_flight") || reason.includes("pending_rest")) {
            break;
          }
          throw new Error("drag_reject:" + JSON.stringify(op || body));
        }
        await sleep(400);
      }
      const ts1 = Number((await getJson(h.base, "/api/research/e2e/exchange-stats")).stats?.trading_stop || 0);
      if (ts1 - ts0 < 1) throw new Error("trading_stop_delta:" + (ts1 - ts0));
      if (acceptedDrags < 1) throw new Error("no_accepted_initial_tp_drag");
      return { pass: true, trading_stop_delta: ts1 - ts0, accepted_drags: acceptedDrags };
    } finally {
      await browser.close();
    }
  } finally {
    h.stop();
  }
}

async function runBeLegTest(port, leg) {
  const cfg = BE_LEG_CFG[leg];
  if (!cfg) throw new Error("unknown_leg:" + leg);
  const h = startHarness(port);
  try {
    await waitHealth(h.base);
    const ts0 = Number((await getJson(h.base, "/api/research/e2e/exchange-stats")).stats?.trading_stop || 0);
    const seed = await postJson(h.base, "/api/research/e2e/seed-tg26-integrated", { phase: cfg.phase });
    if (!seed.body?.ok) throw new Error("seed:" + JSON.stringify(seed.body));
    const overlayId = seed.body[cfg.overlayKey];
    const { browser, page, pane } = await openOperatorPane(h.base);
    try {
      const overlays = await wireSeed(page, pane, h.base, seed.body);
      if (!overlays.some((o) => o.id === overlayId)) {
        throw new Error("missing_overlay:" + overlayId);
      }
      let px = cfg.px;
      for (let i = 0; i < 3; i++) {
        px += cfg.step;
        const ptr = await simulateExitDrag(pane, overlayId, px, {
          hlm_exit_kind: leg,
          drag_handler: leg,
          draggable: true,
        });
        if (ptr && ptr.ok === false) throw new Error("pointer:" + JSON.stringify(ptr));
        await sleep(450);
      }
      const handler = await getJson(h.base, "/api/research/e2e/last-drag-handler");
      const red = handler.result?.real_exit_drag || {};
      if (!red.ok) throw new Error("real_exit_drag:" + JSON.stringify(handler.result));
      if (String(red.leg || "") !== leg) throw new Error("leg_mismatch:" + red.leg);
      const confirmed = await assertLegConfirmed(page, h.base, pane, overlayId, leg);
      const ts1 = Number((await getJson(h.base, "/api/research/e2e/exchange-stats")).stats?.trading_stop || 0);
      if (ts1 - ts0 < 1) throw new Error("trading_stop_delta:" + (ts1 - ts0));
      return { pass: true, leg, trading_stop_delta: ts1 - ts0, writes: red.actual_exchange_writes, confirmed };
    } finally {
      await browser.close();
    }
  } finally {
    h.stop();
  }
}

async function runShortBeDragAndReload(port) {
  const h = startHarness(port);
  try {
    await waitHealth(h.base);
    const ts0 = Number((await getJson(h.base, "/api/research/e2e/exchange-stats")).stats?.trading_stop || 0);
    const seed = await postJson(h.base, "/api/research/e2e/seed-tg26-integrated", { phase: "short_be_exits" });
    if (!seed.body?.ok) throw new Error("seed:" + JSON.stringify(seed.body));
    const shortOid = seed.body.short_tp_overlay_id;
    const longSlOid = seed.body.long_sl_overlay_id;
    const { browser, page, pane } = await openOperatorPane(h.base);
    try {
      await wireSeed(page, pane, h.base, seed.body);
      const longSlBefore = normPx(await overlayPrice(pane, h.base, longSlOid));
      let tpPx = BE_LEG_CFG.short_tp.px;
      for (let i = 0; i < 3; i++) {
        tpPx += BE_LEG_CFG.short_tp.step;
        const ptr = await simulateExitDrag(pane, shortOid, tpPx, {
          hlm_exit_kind: "short_tp",
          drag_handler: "short_tp",
          draggable: true,
        });
        if (ptr && ptr.ok === false) throw new Error("short_tp_pointer:" + JSON.stringify(ptr));
        await sleep(450);
      }
      let handler = await getJson(h.base, "/api/research/e2e/last-drag-handler");
      let red = handler.result?.real_exit_drag || {};
      if (!red.ok || String(red.leg) !== "short_tp") throw new Error("short_tp_drag:" + JSON.stringify(handler.result));
      const longSlAfterTp = normPx(await overlayPrice(pane, h.base, longSlOid));
      if (longSlAfterTp !== longSlBefore) {
        throw new Error(`cross_couple_short_tp:long_sl:${longSlBefore}->${longSlAfterTp}`);
      }
      const shortConfirmed = await assertLegConfirmed(page, h.base, pane, shortOid, "short_tp");

      const shortTpFrozen = normPx(await overlayPrice(pane, h.base, shortOid));
      let slPx = BE_LEG_CFG.long_sl.px;
      for (let i = 0; i < 3; i++) {
        slPx += BE_LEG_CFG.long_sl.step;
        const ptr = await simulateExitDrag(pane, longSlOid, slPx, {
          hlm_exit_kind: "long_sl",
          drag_handler: "long_sl",
          draggable: true,
        });
        if (ptr && ptr.ok === false) throw new Error("long_sl_pointer:" + JSON.stringify(ptr));
        await sleep(450);
      }
      handler = await getJson(h.base, "/api/research/e2e/last-drag-handler");
      red = handler.result?.real_exit_drag || {};
      if (!red.ok || String(red.leg) !== "long_sl") throw new Error("long_sl_drag:" + JSON.stringify(handler.result));
      const shortTpAfterSl = normPx(await overlayPrice(pane, h.base, shortOid));
      if (shortTpAfterSl !== shortTpFrozen) {
        throw new Error(`cross_couple_long_sl:short_tp:${shortTpFrozen}->${shortTpAfterSl}`);
      }
      const longSlConfirmed = await assertLegConfirmed(page, h.base, pane, longSlOid, "long_sl");

      await page.reload({ waitUntil: "load", timeout: 45000 });
      const paneEl = await page.waitForSelector("iframe#pane", { timeout: 20000 });
      const pane2 = await paneEl.contentFrame();
      if (!pane2) throw new Error("pane_missing_after_reload");
      await pane2.waitForFunction(() => window.chartApi && window.bridge, null, { timeout: 25000 });
      await pane2.evaluate(
        ({ candles, symbol }) => window.chartApi.setData({ candles, timeframe: "5m", symbol }),
        { candles: makeCandles(), symbol: sym }
      );
      await rewireLive(page, pane2, h.base);
      const shortReload = normPx(await overlayPrice(pane2, h.base, shortOid));
      const longSlReload = normPx(await overlayPrice(pane2, h.base, longSlOid));
      if (shortReload !== shortConfirmed) {
        throw new Error(`reload_short_tp:${shortConfirmed}->${shortReload}`);
      }
      if (longSlReload !== longSlConfirmed) {
        throw new Error(`reload_long_sl:${longSlConfirmed}->${longSlReload}`);
      }
      await assertLegConfirmed(page, h.base, pane2, shortOid, "short_tp");
      await assertLegConfirmed(page, h.base, pane2, longSlOid, "long_sl");
      const ts1 = Number((await getJson(h.base, "/api/research/e2e/exchange-stats")).stats?.trading_stop || 0);
      if (ts1 - ts0 < 2) throw new Error("trading_stop_delta:" + (ts1 - ts0));
      return {
        pass: true,
        short_tp: shortConfirmed,
        long_sl: longSlConfirmed,
        trading_stop_delta: ts1 - ts0,
      };
    } finally {
      await browser.close();
    }
  } finally {
    h.stop();
  }
}

async function main() {
  const results = {
    candidate: process.env.TG26_QA_CANDIDATE_SHA || "2a8b5ba3",
    tests: {},
  };
  const cases = [
    ["initial_long_tp", 3231, () => runInitialTpTest(3231)],
    ["be_long_tp", 3232, () => runBeLegTest(3232, "long_tp")],
    ["be_short_sl", 3233, () => runBeLegTest(3233, "short_sl")],
    ["short_be_tp_sl_reload", 3234, () => runShortBeDragAndReload(3234)],
    ["short_be_short_tp", 3235, () => runBeLegTest(3235, "short_tp")],
    ["short_be_long_sl", 3236, () => runBeLegTest(3236, "long_sl")],
  ];
  for (const [name, , fn] of cases) {
    try {
      results.tests[name] = await fn();
      results.tests[name].pass = true;
    } catch (err) {
      results.tests[name] = { pass: false, error: String(err) };
    }
  }
  results.all_pass = Object.values(results.tests).every((t) => t.pass);
  console.log(JSON.stringify(results, null, 2));
  process.exitCode = results.all_pass ? 0 : 1;
}

main();