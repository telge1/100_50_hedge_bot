#!/usr/bin/env node
/**
 * Baseline prepare transfer — operator UI workflow (production hlm_hedge_manager_v1.js + chart.js).
 * Mutations only via page UI; GET-only assertions from the test harness.
 *
 * Scope note: isolated /e2e/operator-workflow shell (compact trading panel + TRP chart pane),
 * not the full multi-pane research_charts.html page (data/collector deps).
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../..");
const harness = path.join(repoRoot, "dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py");
const port = Number(process.env.HLM_BASELINE_TRANSFER_E2E_PORT || 3222);

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

function normPx(v) {
  if (v == null || v === "" || v === "—") return "";
  const n = Number(String(v).replace(/,/g, ""));
  return Number.isFinite(n) ? n.toFixed(5) : String(v).trim();
}

function previewLineMap(preview) {
  const out = {};
  for (const line of preview.action_lines || []) {
    if (line && line.hedge_action) {
      out[line.hedge_action] = normPx(line.trigger_price_exchange || line.trigger_price_raw);
    }
  }
  return out;
}

async function readTradingBoxPrices(page) {
  return page.evaluate(() => ({
    hedge_open_50: document.getElementById("hlmHedgeOpenPx")?.textContent?.trim() || "",
    hedge_close_25: document.getElementById("hlmHedgeTpPx")?.textContent?.trim() || "",
    re_hedge_50: document.getElementById("hlmReHedgePx")?.textContent?.trim() || "",
  }));
}

async function assertTradingBoxMatchesPreview(page, preview, draggedAction) {
  const expect = previewLineMap(preview);
  const boxes = await readTradingBoxPrices(page);
  for (const action of ["hedge_open_50", "hedge_close_25", "re_hedge_50"]) {
    const boxPx = normPx(boxes[action]);
    const want = expect[action];
    if (!want) continue;
    if (boxPx !== want) {
      throw new Error(
        "trading_box_mismatch:" +
          action +
          ":box=" +
          boxPx +
          ":preview=" +
          want +
          ":after_drag=" +
          String(draggedAction || "")
      );
    }
  }
}

/** Read-only status from harness (allowed). */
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

async function chartClickPosition(pane, price) {
  return pane.evaluate((targetPrice) => {
    const ch = document.getElementById("chart");
    const series = window.chartApi && window.chartApi.getCandleSeries();
    if (!ch || !series) return null;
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
    return { x: Math.floor(ch.clientWidth * 0.55), y: bestY };
  }, price);
}

async function drawHlineAtPrice(base, page, pane, price) {
  await page.evaluate(async (p) => window.__e2ePlaceHline(p), price);
  await sleep(500);
  const row = await findUnassignedHlineNear(base, price);
  if (!row) throw new Error("hline_not_persisted:" + price);
  await page.evaluate(() => window.__e2eRefreshPaneOverlays());
  await sleep(300);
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

async function waitPreviewGet(base, sym, pred, timeoutMs = 35000) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    const st = await getJson(base, `/api/research/hlm/live/preview?symbol=${sym}&finalize=full`);
    const p = st.preview || st;
    if (p && pred(p)) return p;
    await sleep(450);
  }
  throw new Error("preview_wait_timeout");
}

async function main() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-baseline-operator-e2e-"));
  const log = {
    tmpRoot,
    port,
    shell: "/e2e/operator-workflow",
    scope_limitation:
      "Production hlm_hedge_manager_v1.js + research_trp/chart.js context menu; not full research_charts.html dashboard.",
    steps: [],
  };
  const base = `http://127.0.0.1:${port}`;
  const sym = "DOGEUSDT";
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
      HLM_E2E_REGISTRY_SETUP: "hlm-baseline-operator-e2e",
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
    page.on("dialog", (d) => d.accept());

    await page.goto(`${base}/e2e/operator-workflow`, { waitUntil: "load", timeout: 35000 });
    await page.waitForFunction(
      () => window.HlmHedgeManager && window.__HLM_TRADE_ENTRY_BOUND === true,
      null,
      { timeout: 25000 }
    );
    const paneEl = await page.waitForSelector("iframe#pane", { timeout: 15000 });
    const pane = await paneEl.contentFrame();
    if (!pane) throw new Error("pane_missing");
    await pane.waitForFunction(() => window.chartApi && window.LightweightCharts, null, { timeout: 20000 });
    await page.evaluate(() => window.__e2eWirePaneBridge && window.__e2eWirePaneBridge());
    await pane.evaluate((candles) => {
      window.__HLM_SIM_ENABLED = true;
      window.chartApi.setData({ candles, timeframe: "5m", symbol: "DOGEUSDT" });
    }, makeCandles());
    await sleep(500);

    await page.click("#hlmSafeResetSetupBtn");
    await sleep(1200);
    log.steps.push({ reset_ui: true });

    await page.selectOption("#hlmTradeEntryType", "Limit");
    await page.fill("#hlmTradeQty", "500");
    await page.fill("#hlmTradeLimitPrice", "0.048475");
    await page.click("#hlmTradePrepareLong");
    await page.waitForFunction(
      () => document.getElementById("hlmTradeLimitPrice")?.value === "0.04847",
      null,
      { timeout: 15000 }
    );
    const ov0 = await getJson(base, "/api/research/overlays?symbol=DOGEUSDT&timeframe=5m");
    const prepared = (ov0.overlays || []).find((o) => o?.metadata?.hlm_exit_kind === "long_limit_prepared");
    if (!prepared) throw new Error("no_prepared_overlay");
    log.steps.push({ prepared_price: prepared.price });

    const assigns = [
      ["initial_long_tp", 0.062, null],
      ["hedge_open_50", 0.0512, null],
      ["hedge_close_25", 0.0555, "down"],
      ["re_hedge_50", 0.0508, null],
    ];
    for (const [action, price, dir] of assigns) {
      await drawHlineAtPrice(base, page, pane, price);
      await assignHedgeViaContextMenu(page, pane, price, action, dir);
      await page.evaluate(() => window.__e2eRefreshPaneOverlays());
      await sleep(700);
      log.steps.push({ assign_ui: action, price });
    }

    await sleep(3200);
    const preview = await waitPreviewGet(
      base,
      sym,
      (p) =>
        (p.strategy?.preparation_mode || "") === "full_hedge" &&
        Array.isArray(p.action_lines) &&
        p.action_lines.length === 3,
      45000
    );
    const ovPost = await getJson(base, "/api/research/overlays?symbol=DOGEUSDT&timeframe=5m");
    const tpLine = (ovPost.overlays || []).find((o) => o?.metadata?.hedge_action === "initial_long_tp");
    if (!tpLine) throw new Error("missing_initial_long_tp_overlay");
    log.steps.push({
      mode: preview.strategy.preparation_mode,
      action_lines: preview.action_lines.length,
      initial_long_tp: tpLine.price,
      sync: preview.sync_state?.status,
    });

    await page.locator("#hlmTradeQty").fill("480");
    await page.locator("#hlmTradeQty").blur();
    await page.locator("#hlmTradeLimitPrice").fill("0.04847");
    await page.locator("#hlmTradeLimitPrice").blur();
    await page.locator("#hlmCloseRestOffsetPct").fill("0.35");
    await page.locator("#hlmCloseRestOffsetPct").blur();
    await sleep(2400);

    const patched = await waitPreviewGet(
      base,
      sym,
      (p) =>
        p.strategy?.planned_long_qty === "480" &&
        String(p.strategy?.close_rest_offset_pct || "").startsWith("0.35") &&
        (p.action_lines || []).length === 3,
      35000
    );
    log.steps.push({
      scalar_qty: patched.strategy.planned_long_qty,
      offset: patched.strategy.close_rest_offset_pct,
      limit_ui: await page.inputValue("#hlmTradeLimitPrice"),
    });

    await page.evaluate(() => window.__e2eRefreshPaneOverlays());
    await sleep(400);
    const dragPreview = await waitPreviewGet(base, sym, (p) => (p.action_lines || []).length === 3, 15000);
    const dragIsolation = [];
    for (const line of dragPreview.action_lines) {
      const sid = line.sim_drawing_id;
      const oid = `${sid}:line`;
      const px = Number(line.trigger_price_exchange || line.trigger_price_raw);
      const newPx = px + 0.00012;
      const drag = await pane.evaluate(
        ({ overlayId, p }) => window.chartApi.simulateUserDrawingDragRelease(overlayId, p),
        { overlayId: oid, p: newPx }
      );
      if (!drag || drag.ok === false) throw new Error("ui_drag_fail:" + line.hedge_action + ":" + JSON.stringify(drag));
      await sleep(700);
      const afterPreview = await waitPreviewGet(
        base,
        sym,
        (p) =>
          (p.action_lines || []).some(
            (l) => l.hedge_action === line.hedge_action && Math.abs(Number(l.trigger_price_exchange || l.trigger_price_raw) - newPx) < 0.00002
          ),
        20000
      );
      await assertTradingBoxMatchesPreview(page, afterPreview, line.hedge_action);
      const boxRead = await readTradingBoxPrices(page);
      dragIsolation.push({
        action: line.hedge_action,
        preview: previewLineMap(afterPreview),
        boxes: {
          hedge_open_50: normPx(boxRead.hedge_open_50),
          hedge_close_25: normPx(boxRead.hedge_close_25),
          re_hedge_50: normPx(boxRead.re_hedge_50),
        },
      });
    }
    log.steps.push({ pointer_drags: dragPreview.action_lines.length, trading_box_isolation: dragIsolation });

    await page.reload({ waitUntil: "load" });
    await page.waitForFunction(() => window.HlmHedgeManager, null, { timeout: 20000 });
    await sleep(2000);

    const finalP = await waitPreviewGet(
      base,
      sym,
      (p) => p.strategy?.planned_long_qty === "480" && (p.action_lines || []).length === 3
    );
    const fps = finalP.action_lines.map((l) => l.sim_drawing_id).sort();
    if (new Set(fps).size !== fps.length) throw new Error("duplicate_action_lines");
    if ((finalP.sync_state || {}).status === "STALE") throw new Error("stale_sync_after_reload");

    log.steps.push({ reload_qty: finalP.strategy.planned_long_qty, sync: finalP.sync_state?.status });
    log.tag = "HLM_BASELINE_OPERATOR_SCALAR_SYNC_VERIFIED";
    await browser.close();
    console.log(JSON.stringify(log, null, 2));
    process.exitCode = 0;
  } catch (err) {
    try {
      const dbg = await getJson(base, `/api/research/hlm/live/preview?symbol=DOGEUSDT&finalize=full`);
      log.debug_preview = {
        mode: dbg.preview?.strategy?.preparation_mode,
        action_lines: (dbg.preview?.action_lines || []).length,
        planned_long_qty: dbg.preview?.strategy?.planned_long_qty,
        close_rest_offset_pct: dbg.preview?.strategy?.close_rest_offset_pct,
        initial_long_tp: dbg.preview?.strategy?.initial_long_tp_price,
        sync: dbg.preview?.sync_state?.status,
        reasons: dbg.preview?.sync_state?.reasons,
      };
    } catch (dbgErr) {
      log.debug_preview_error = String(dbgErr);
    }
    log.error = String(err);
    console.error(JSON.stringify(log, null, 2));
    process.exitCode = 1;
  } finally {
    cleanup();
  }
}

main();