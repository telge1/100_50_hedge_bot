#!/usr/bin/env node
/** Isolated harness E2E — hedge_close_25 preview drag (no production drawings). */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../..");
const harness = path.join(repoRoot, "dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py");
const port = Number(process.env.HLM_CLOSE25_DRAG_E2E_PORT || 3223);
const sym = "DOGEUSDT";

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

async function getJson(base, p, opts = {}) {
  const r = await fetch(`${base}${p}`, opts);
  return r.json().catch(() => ({}));
}

async function postJson(base, p, body) {
  const r = await fetch(`${base}${p}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  const data = await r.json().catch(() => ({}));
  data._httpStatus = r.status;
  return data;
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

function isUserHlineOverlay(o) {
  const m = o?.metadata || {};
  return o?.type === "line" && (m.drawing_type === "hline" || m.source === "drawing") && !m.hedge_action;
}

async function findUnassignedHlineNear(base, price) {
  const ov = await getJson(base, "/api/research/overlays?symbol=DOGEUSDT&timeframe=5m");
  const rows = (ov.overlays || []).filter((o) => {
    return isUserHlineOverlay(o) && Math.abs(Number(o.price) - Number(price)) < 0.004;
  });
  rows.sort((a, b) => String(b.metadata?.drawing_id || "").localeCompare(String(a.metadata?.drawing_id || "")));
  return rows[0] || null;
}

async function drawHlineAtPrice(base, page, pane, price) {
  await page.evaluate(async (p) => window.__e2ePlaceHline(p), price);
  await sleep(500);
  const row = await findUnassignedHlineNear(base, price);
  if (!row) throw new Error("hline_not_persisted:" + price);
  await page.evaluate(() => window.__e2eRefreshPaneOverlays());
  await sleep(300);
}

async function assignHedgeViaContextMenu(page, pane, price, action, direction) {
  await page.evaluate(() => window.__e2eRefreshPaneOverlays());
  await sleep(250);
  await pane.evaluate((targetPrice) => {
    const ch = document.getElementById("chart");
    const series = window.chartApi && window.chartApi.getCandleSeries();
    if (!ch || !series) throw new Error("ctx_chart_missing");
    const rect = ch.getBoundingClientRect();
    let bestY = Math.floor(ch.clientHeight / 2);
    let bestD = 1e9;
    for (let y = 8; y < ch.clientHeight - 8; y += 2) {
      const pr = series.coordinateToPrice(y);
      if (pr == null) continue;
      const d = Math.abs(Number(pr) - Number(targetPrice));
      if (d < bestD) {
        bestD = d;
        bestY = y;
      }
    }
    const ev = new MouseEvent("contextmenu", {
      bubbles: true,
      cancelable: true,
      view: window,
      clientX: rect.left + rect.width * 0.55,
      clientY: rect.top + bestY,
    });
    ch.dispatchEvent(ev);
  }, price);
  await pane.waitForSelector("#chart-ctx-menu:not([hidden]) button[data-hlm-action]", { timeout: 12000 });
  let sel = `button[data-act="hlm-assign"][data-hlm-action="${action}"]`;
  if (direction) sel += `[data-hlm-direction="${direction}"]`;
  else sel += `:not([data-hlm-direction])`;
  const btn = await pane.$(sel);
  if (!btn) throw new Error("ctx_btn_missing:" + action + ":" + direction);
  await btn.click();
  await sleep(900);
}

function makeCandles(n = 90, mid = 0.052) {
  const candles = [];
  const base = 1733000000;
  for (let i = 0; i < n; i++) {
    const t = base + i * 300;
    const p = mid + Math.sin(i / 12) * 0.004;
    candles.push({ time: t, open: p - 0.0006, high: p + 0.012, low: p - 0.012, close: p });
  }
  return candles;
}

async function main() {
  const base = `http://127.0.0.1:${port}`;
  const log = { steps: [], port };
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-close25-drag-e2e-"));
  const pyBin =
    process.env.HLM_E2E_PYTHON ||
    (fs.existsSync(path.join(repoRoot, "dashboard/.venv_test/bin/python3"))
      ? path.join(repoRoot, "dashboard/.venv_test/bin/python3")
      : "python3");
  const poolsRoot = process.env.POOLS_OB_DELTA_BOT_ROOT || path.join(path.dirname(repoRoot), "pools+ob+delta_bot");
  const py = spawn(pyBin, [harness, "--port", String(port), "--root", tmpRoot], {
    cwd: repoRoot,
    env: {
      ...process.env,
      HLM_E2E_SAFE_RESET: "1",
      HLM_E2E_OPERATOR_WORKFLOW: "1",
      HLM_E2E_REGISTRY_SETUP: "hlm-close25-drag-e2e",
      PYTHONPATH: [repoRoot, path.join(repoRoot, "dashboard"), poolsRoot].join(path.delimiter),
      POOLS_OB_DELTA_BOT_ROOT: poolsRoot,
      HLM_FORBID_LIVE_EXCHANGE_WRITES: "1",
      HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
      HLM_LIVE_PREVIEW_ENABLED: "1",
      HLM_SIM_ENABLED: "1",
      HLM_LIVE_READINESS_MOCK: "1",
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
    const page = await browser.newPage({ viewport: { width: 1180, height: 900 } });
    page.setDefaultTimeout(28000);
    await page.goto(`${base}/e2e/operator-workflow`, { waitUntil: "load", timeout: 35000 });
    await page.waitForFunction(() => window.HlmHedgeManager && window.__HLM_TRADE_ENTRY_BOUND === true, null, {
      timeout: 25000,
    });
    const paneEl = await page.waitForSelector("iframe#pane", { timeout: 15000 });
    const pane = await paneEl.contentFrame();
    if (!pane) throw new Error("pane_missing");
    await pane.waitForFunction(() => window.chartApi && window.LightweightCharts, null, { timeout: 20000 });
    await page.evaluate(() => window.__e2eWirePaneBridge && window.__e2eWirePaneBridge());
    await pane.evaluate(
      (candles) => {
        window.chartApi.setData({ candles, timeframe: "5m", symbol: "DOGEUSDT" });
      },
      makeCandles()
    );

    await page.click("#hlmSafeResetSetupBtn");
    await sleep(1000);
    await page.selectOption("#hlmTradeEntryType", "Limit");
    await page.fill("#hlmTradeQty", "500");
    await page.fill("#hlmTradeLimitPrice", "0.04847");
    await page.click("#hlmTradePrepareLong");
    await sleep(800);

    const assigns = [
      ["hedge_open_50", 0.0512, null],
      ["hedge_close_25", 0.0505, "down"],
      ["re_hedge_50", 0.0503, null],
    ];
    for (const [action, price, dir] of assigns) {
      await drawHlineAtPrice(base, page, pane, price);
      await assignHedgeViaContextMenu(page, pane, price, action, dir);
      await page.evaluate(() => window.__e2eRefreshPaneOverlays());
      await sleep(400);
    }
    await sleep(2500);

    await postJson(base, "/api/research/e2e/reset-preview-drag-log", {});
    let prevSnap = await getJson(base, `/api/research/hlm/live/preview?symbol=${sym}&finalize=light`);
    const close0 = (prevSnap.preview?.action_lines || []).find((l) => l.hedge_action === "hedge_close_25");
    if (!close0) throw new Error("missing_close_25_line");
    const sid = close0.sim_drawing_id;
    const initialRev = Number(prevSnap.preview?.revision || 0);
    let rev = initialRev;
    let expectPx = Number(close0.trigger_price_exchange);

    for (let i = 0; i < 3; i++) {
      expectPx += 0.00011;
      const out = await postJson(base, "/api/research/hlm/live/preview/drag", {
        symbol: sym,
        sim_drawing_id: sid,
        trigger_price: String(expectPx.toFixed(5)),
        revision: rev,
      });
      if (!out || out.ok === false) throw new Error("api_drag_fail_" + i + ":" + JSON.stringify(out));
      rev = Number(out.preview?.revision || rev);
    }

    const dragLog = await getJson(base, "/api/research/e2e/preview-drag-log");
    const closeDrags = (dragLog.log || []).filter((r) => String(r.sim_drawing_id || "") === String(sid));
    if (closeDrags.length !== 3) throw new Error("close25_drag_posts:" + closeDrags.length);

    const prev1 = await getJson(base, `/api/research/hlm/live/preview?symbol=${sym}&finalize=light`);
    const close1 = (prev1.preview?.action_lines || []).find((l) => l.hedge_action === "hedge_close_25");
    const pxEx = close1?.trigger_price_exchange;
    if (pxEx !== String(expectPx.toFixed(5))) throw new Error("preview_px:" + pxEx + ":want:" + expectPx.toFixed(5));
    await page.evaluate(
      ({ p, preview }) => {
        if (window.HlmHedgeManager && window.HlmHedgeManager.renderLivePreviewState) {
          window.HlmHedgeManager.renderLivePreviewState({
            preview,
            validation: window.__HLM_LIVE_LAST_VALIDATION || { valid: true },
          });
        }
      },
      { p: prev1.preview, preview: prev1.preview }
    );
    const tpBox = await page.locator("#hlmHedgeTpPx").innerText();
    const ws = await getJson(base, "/api/research/workspace");
    const drawing = (ws.drawings || []).find((d) => d.drawing_id === sid);
    log.steps.push({
      preview_px: pxEx,
      trading_box: tpBox.trim(),
      drawing_px: drawing?.price,
      drag_posts: closeDrags.length,
    });
    if (drawing && Math.abs(Number(drawing.price) - Number(pxEx)) > 0.00002) {
      throw new Error("drawing_mismatch");
    }

    log.steps.push({ initial_rev: initialRev, final_rev: rev });
    log.tag = "HLM_HEDGE_CLOSE_25_DRAG_RECOVERY_VERIFIED";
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