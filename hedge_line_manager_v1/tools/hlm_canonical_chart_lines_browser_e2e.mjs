#!/usr/bin/env node
/** Browser E2E — canonical REAL exit lines (partial TP overlay + re-hedge), native amend via fake OM. */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const playwrightPkg = path.join(__dirname, "e2e-node/node_modules/playwright/index.mjs");
const { chromium } = await import(pathToFileURL(playwrightPkg).href);
const repoRoot = path.resolve(__dirname, "../..");
const harness = path.join(repoRoot, "dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py");
const port = Number(process.env.HLM_CANONICAL_CHART_LINES_E2E_PORT || 3227);
const sym = "DOGEUSDT";
const setupId = process.env.HLM_E2E_REGISTRY_SETUP || "hlm-canonical-chart-lines-e2e";

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

async function postJson(base, p, body) {
  const r = await fetch(`${base}${p}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  return r.json().catch(() => ({}));
}

async function getJson(base, p) {
  const r = await fetch(`${base}${p}`);
  return r.json().catch(() => ({}));
}

async function waitHealth(base, timeoutMs = 45000) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    try {
      const r = await fetch(`${base}/api/health`);
      if (r.status === 200 && (await r.json()).ok) return;
    } catch (e) {
      /* retry */
    }
    await sleep(250);
  }
  throw new Error("health_timeout");
}

function makeCandles(n = 90, mid = 0.0489) {
  const candles = [];
  const base = 1733000000;
  for (let i = 0; i < n; i++) {
    const t = base + i * 300;
    const p = mid + Math.sin(i / 12) * 0.0008;
    candles.push({ time: t, open: p - 0.0002, high: p + 0.0012, low: p - 0.0012, close: p });
  }
  return candles;
}

function countExitKinds(overlays) {
  const kinds = {};
  for (const o of overlays || []) {
    const k = (o.metadata || {}).hlm_exit_kind || (o.metadata || {}).hedge_action || o.id;
    kinds[k] = (kinds[k] || 0) + 1;
  }
  return kinds;
}

async function simulateExitDrag(pane, overlayId, price, meta) {
  return pane.evaluate(
    ({ oid, p, m }) => {
      if (!window.chartApi) {
        throw new Error("chart_api_missing");
      }
      const existing = window.chartApi.getOverlay && window.chartApi.getOverlay(oid);
      if (!existing) {
        const color =
          m.hlm_exit_kind === "re_hedge_real"
            ? "#9c27b0"
            : m.hlm_exit_kind === "hedge_close_25_real"
              ? "#ff9800"
              : "#ff9800";
        window.chartApi.addOverlay({
          id: oid,
          type: "line",
          kind: "horizontal",
          symbol: "DOGEUSDT",
          price: p,
          metadata: Object.assign({ hlm_system: true, draggable: true }, m),
          style: { color, width: 2, line_style: "solid" },
        });
      }
      if (window.chartApi.simulateHlmExitDragRelease) {
        return window.chartApi.simulateHlmExitDragRelease(oid, p);
      }
      if (!window.chartApi.simulateUserDrawingDragRelease) {
        throw new Error("simulate_drag_missing");
      }
      return window.chartApi.simulateUserDrawingDragRelease(oid, p);
    },
    { oid: overlayId, p: price, m: meta }
  );
}

async function main() {
  const base = `http://127.0.0.1:${port}`;
  const log = { steps: [], port, setupId };
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-canonical-lines-e2e-"));
  const pyBin =
    process.env.HLM_E2E_PYTHON ||
    (fs.existsSync(path.join(repoRoot, "dashboard/.venv/bin/python3"))
      ? path.join(repoRoot, "dashboard/.venv/bin/python3")
      : "python3");
  const poolsRoot = process.env.POOLS_OB_DELTA_BOT_ROOT || path.join(path.dirname(repoRoot), "pools+ob+delta_bot");
  const py = spawn(pyBin, [harness, "--port", String(port), "--root", tmpRoot], {
    cwd: repoRoot,
    env: {
      ...process.env,
      HLM_E2E_CANONICAL_CHART_LINES: "1",
      HLM_E2E_SAFE_RESET: "1",
      HLM_E2E_OPERATOR_WORKFLOW: "1",
      HLM_E2E_REGISTRY_SETUP: setupId,
      HLM_LIVE_PREVIEW_ENABLED: "1",
      HLM_SIM_ENABLED: "1",
      PYTHONPATH: [repoRoot, path.join(repoRoot, "dashboard"), poolsRoot].join(path.delimiter),
      HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
    },
    stdio: ["ignore", "ignore", "ignore"],
  });
  const cleanup = () => {
    try {
      py.kill("SIGTERM");
    } catch (e) {
      /* ignore */
    }
  };
  process.on("exit", cleanup);

  try {
    await waitHealth(base);
    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
    await page.goto(`${base}/e2e/operator-workflow`, { waitUntil: "load", timeout: 40000 });
    await page.waitForFunction(() => window.HlmHedgeManager, null, { timeout: 25000 });
    const paneEl = await page.waitForSelector("iframe#pane", { timeout: 15000 });
    const pane = await paneEl.contentFrame();
    if (!pane) throw new Error("pane_missing");
    await pane.waitForFunction(() => window.chartApi && window.bridge, null, { timeout: 20000 });
    await pane.evaluate(
      ({ candles, symbol }) => window.chartApi.setData({ candles, timeframe: "5m", symbol }),
      { candles: makeCandles(), symbol: sym }
    );
    await page.evaluate(() => window.__e2eWirePaneBridge && window.__e2eWirePaneBridge());
    await page.click("#hlmSafeResetSetupBtn");
    await sleep(800);

    const seed = await postJson(base, "/api/research/e2e/seed-canonical-p1hfg-exits", {
      tp_live_line_ref: "ll-tp-canonical",
      rehedge_live_line_ref: "ll-rh-canonical",
      hedge_open_live_line_ref: "ll-hedge-canonical",
    });
    if (!seed.ok) throw new Error("seed_fail:" + JSON.stringify(seed));
    log.steps.push({ seed });

    await page.evaluate(() => window.__researchRefreshOverlays && window.__researchRefreshOverlays("DOGEUSDT"));
    await page.evaluate(async () => {
      const r = await fetch("/api/research/hlm/live/preview?symbol=DOGEUSDT&finalize=light");
      const j = await r.json().catch(() => ({}));
      if (window.HlmHedgeManager && window.HlmHedgeManager.renderLivePreviewState) {
        window.HlmHedgeManager.renderLivePreviewState({
          preview: j.preview,
          validation: j.validation || { valid: true },
        });
      }
    });
    await sleep(600);
    const ov = await getJson(base, `/api/research/overlays?symbol=${sym}&timeframe=5m`);
    const overlays = ov.overlays || [];
    const kinds = countExitKinds(overlays);
    log.steps.push({ overlay_kinds: kinds });
    const tpExitId = `hlm-exit:${setupId}:hedge_close_25_real`;
    const hasTp = overlays.some((o) => o.id === tpExitId);
    const hasHedgeOpenReal = overlays.some(
      (o) => String((o.metadata || {}).hlm_exit_kind || "") === "hedge_open_real"
    );
    const simTpDup = overlays.filter(
      (o) =>
        (o.metadata || {}).hedge_action === "hedge_close_25" &&
        (o.metadata || {}).hlm_exit_kind !== "hedge_close_25_real"
    );
    if (!hasTp) throw new Error("missing_partial_tp_real_overlay");
    if (hasHedgeOpenReal) throw new Error("filled_hedge_overlay_still_visible");
    if (simTpDup.length > 0) throw new Error("duplicate_sim_partial_tp:" + simTpDup.length);

    const stats0 = await getJson(base, "/api/research/e2e/exchange-stats");
    const amend0 = Number(stats0.stats?.amend || 0);

    let tpPx = 0.04875;
    for (let i = 0; i < 3; i++) {
      tpPx += 0.00005;
      await simulateExitDrag(pane, tpExitId, tpPx, {
        hlm_exit_kind: "hedge_close_25_real",
        hedge_action: "hedge_close_25",
        live_line_ref: "ll-tp-canonical",
        order_id: seed.tp_order_id,
        draggable: true,
      });
      await sleep(400);
    }

    const stats1 = await getJson(base, "/api/research/e2e/exchange-stats");
    const amendTp = Number(stats1.stats?.amend || 0) - amend0;
    if (amendTp < 3) throw new Error("partial_tp_amend_count:" + amendTp);

    const rhOverlayId = `hlm-exit:${setupId}:re_hedge_real`;
    let rhPx = 0.04854;
    const rhTarget =
      overlays.find((o) => o.id === rhOverlayId) ||
      overlays.find((o) => (o.metadata || {}).hlm_exit_kind === "re_hedge_real") ||
      overlays.find((o) => (o.metadata || {}).hedge_action === "re_hedge_50");
    const rhDragId = rhTarget?.id || rhOverlayId;
    const rhMeta = {
      hlm_exit_kind: "re_hedge_real",
      hedge_action: "re_hedge_50",
      live_line_ref: "ll-rh-canonical",
      order_id: seed.rehedge_order_id,
      draggable: true,
      ...(rhTarget?.metadata || {}),
    };
    for (let j = 0; j < 3; j++) {
      rhPx -= 0.00005;
      await simulateExitDrag(pane, rhDragId, rhPx, rhMeta);
      await sleep(400);
    }
    const stats2 = await getJson(base, "/api/research/e2e/exchange-stats");
    const amendRh = Number(stats2.stats?.amend || 0) - Number(stats1.stats?.amend || 0);
    if (amendRh < 3) throw new Error("rehedge_amend_count:" + amendRh);

    await postJson(base, "/api/research/hlm/live/preview/sync", { symbol: sym });
    const prev = await getJson(base, `/api/research/hlm/live/preview?symbol=${sym}&finalize=light`);
    const tpLine = (prev.preview?.action_lines || []).find((l) => l.hedge_action === "hedge_close_25");
    if (!tpLine || tpLine.exchange_status !== "ACTIVE" || !tpLine.exchange_order_id) {
      throw new Error("preview_tp_not_active:" + JSON.stringify(tpLine));
    }
    await page.reload({ waitUntil: "load" });
    await sleep(800);
    const syncEl = await page.locator("#hlmSyncStatus").innerText();
    if (syncEl.toLowerCase().includes("aktualisierung")) {
      throw new Error("sync_stuck_busy:" + syncEl);
    }

    log.tag = "HLM_CANONICAL_CHART_LINES_BROWSER_VERIFIED";
    await browser.close();
    console.log(JSON.stringify(log, null, 2));
  } catch (err) {
    log.error = String(err);
    console.error(JSON.stringify(log, null, 2));
    process.exitCode = 1;
  } finally {
    cleanup();
  }
}

main();