#!/usr/bin/env node
/**
 * Simple trading panel — automatic LIVE prepare+sync (no manual Übernehmen/Prüfen).
 * Isolated fake exchange harness; no REAL orders.
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../..");
const harness = path.join(
  repoRoot,
  "dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py"
);
const port = Number(process.env.HLM_SIMPLE_PANEL_E2E_PORT || 3210);
const screenshotPath =
  process.env.HLM_SIMPLE_PANEL_SCREENSHOT ||
  path.join(repoRoot, "hedge_line_manager_v1/reports/HLM_SIMPLE_TRADING_PANEL_UI.png");

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

async function api(base, method, p, body) {
  const r = await fetch(`${base}${p}`, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body != null ? JSON.stringify(body) : undefined,
  });
  const j = await r.json().catch(() => ({}));
  return { status: r.status, body: j };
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

function linePrice(prev, action) {
  const row = (prev.action_lines || []).find((l) => l.hedge_action === action);
  return row && row.trigger_price_exchange ? String(row.trigger_price_exchange) : null;
}

async function main() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-simple-panel-e2e-"));
  const log = { tmpRoot, port, steps: [], pass: false };
  const base = `http://127.0.0.1:${port}`;
  const pyBin =
    process.env.HLM_E2E_PYTHON ||
    (fs.existsSync(path.join(repoRoot, "dashboard/.venv_test/bin/python3"))
      ? path.join(repoRoot, "dashboard/.venv_test/bin/python3")
      : "python3");
  const py = spawn(pyBin, [harness, "--port", String(port), "--root", tmpRoot], {
    cwd: repoRoot,
    env: {
      ...process.env,
      PYTHONPATH: repoRoot + path.delimiter + path.join(repoRoot, "dashboard"),
      HLM_HEDGE_STOP_NATIVE_AMEND: "1",
      HLM_FORBID_LIVE_EXCHANGE_WRITES: "1",
      HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
    },
    stdio: ["ignore", "pipe", "pipe"],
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
    log.steps.push({ health: true });

    let r = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: "DOGEUSDT",
      planned_long_qty: "200",
      entry_type: "Limit",
      limit_price: "0.04800",
    });
    if (!r.body?.preview) throw new Error(`prepare_fail:${JSON.stringify(r.body)}`);

    r = await api(base, "POST", "/api/research/hlm/live/preview/sync", { symbol: "DOGEUSDT" });
    if (!r.body?.ok) throw new Error(`sync_fail:${JSON.stringify(r.body)}`);
    log.steps.push({ auto_prepare_sync: true });

    await api(base, "POST", "/api/research/drawings/tool", { tool: "hline" });
    const h1 = await api(base, "POST", "/api/research/drawings/event", {
      type: "point",
      pane_id: "pane-0",
      symbol: "DOGEUSDT",
      timeframe: "5m",
      time: 1733000000,
      price: 0.0512,
    });
  const dOpen = String(h1.body?.selected_id || "");
    await api(base, "POST", "/api/research/hlm/hedge/assign", {
      hedge_action: "hedge_open_50",
      drawing_id: dOpen,
      trigger_direction: "down",
      drawing_lane: "live",
    });
    r = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: "DOGEUSDT",
      planned_long_qty: "200",
      entry_type: "Limit",
      limit_price: "0.04800",
    });
    await api(base, "POST", "/api/research/hlm/live/preview/sync", { symbol: "DOGEUSDT" });
    let prep = (await api(base, "GET", "/api/research/hlm/live/preview?symbol=DOGEUSDT", null)).body.preview;

    const dragOpen = await api(base, "POST", "/api/research/hlm/live/preview/drag", {
      symbol: "DOGEUSDT",
      trigger_price: "0.05135",
      live_line_ref: (prep.action_lines || []).find((l) => l.hedge_action === "hedge_open_50")?.live_line_ref,
      sim_drawing_id: dOpen,
    });
    if (!dragOpen.body?.ok) throw new Error(`drag_open_fail:${JSON.stringify(dragOpen.body)}`);

    await api(base, "POST", "/api/research/drawings/tool", { tool: "hline" });
    const h2 = await api(base, "POST", "/api/research/drawings/event", {
      type: "point",
      pane_id: "pane-0",
      symbol: "DOGEUSDT",
      timeframe: "5m",
      time: 1733000300,
      price: 0.058,
    });
    const dTp = String(h2.body?.selected_id || "");
    await api(base, "POST", "/api/research/hlm/hedge/assign", {
      hedge_action: "hedge_close_25",
      drawing_id: dTp,
      trigger_direction: "down",
      drawing_lane: "live",
    });
    await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: "DOGEUSDT",
      planned_long_qty: "200",
      entry_type: "Limit",
      limit_price: "0.04800",
    });
    prep = (await api(base, "GET", "/api/research/hlm/live/preview?symbol=DOGEUSDT", null)).body.preview;
    const dragTp = await api(base, "POST", "/api/research/hlm/live/preview/drag", {
      symbol: "DOGEUSDT",
      trigger_price: "0.05550",
      live_line_ref: (prep.action_lines || []).find((l) => l.hedge_action === "hedge_close_25")?.live_line_ref,
      sim_drawing_id: dTp,
    });
    if (!dragTp.body?.ok) throw new Error(`drag_tp_fail:${JSON.stringify(dragTp.body)}`);

    r = await api(base, "POST", "/api/research/hlm/live/preview/sync", { symbol: "DOGEUSDT" });
    const p2 = r.body.preview;
    const open2 = linePrice(p2, "hedge_open_50");
    const tp2 = linePrice(p2, "hedge_close_25");
    if (open2 !== "0.05135" || String(tp2) !== "0.0555") {
      throw new Error(`price_mismatch:${open2}:${tp2}`);
    }
    log.steps.push({ prices_after_drag: { open: open2, tp: tp2 } });

    r = await api(base, "GET", "/api/research/hlm/live/preview?symbol=DOGEUSDT&finalize=full", null);
    const reloaded = r.body.preview;
    if (linePrice(reloaded, "hedge_open_50") !== open2 || linePrice(reloaded, "hedge_close_25") !== tp2) {
      throw new Error("reload_price_mismatch");
    }
    log.steps.push({ reload_ok: true });

    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage({ viewport: { width: 900, height: 520 } });
    await page.goto(`${base}/static/research_trp/pane.html`, { waitUntil: "load" });
    await page.waitForFunction(() => window.chartApi && window.LightweightCharts, null, { timeout: 20000 });
    await page.screenshot({ path: screenshotPath, fullPage: false });
    await browser.close();
    log.screenshot = screenshotPath;

    log.pass = true;
    log.tag = "HLM_SIMPLE_TRADING_PANEL_AUTOMATIC_LIVE_SYNC_PASS";
    console.log(JSON.stringify(log, null, 2));
    process.exitCode = 0;
  } catch (err) {
    log.error = String(err);
    console.error(JSON.stringify(log, null, 2));
    process.exitCode = 1;
  } finally {
    cleanup();
  }
}

main();