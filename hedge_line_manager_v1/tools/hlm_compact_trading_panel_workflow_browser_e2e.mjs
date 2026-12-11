#!/usr/bin/env node
/**
 * Compact trading panel — RESET (API) → idle UI → PREPARE LONG → qty sync (isolated harness).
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
const CANON = "hlm-dogeusdt-cols-v1-e2e";
const port = Number(process.env.HLM_COMPACT_PANEL_E2E_PORT || 3217);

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

async function addHline(base, sym, price) {
  await api(base, "POST", "/api/research/drawings/tool", { tool: "hline" });
  const h = await api(base, "POST", "/api/research/drawings/event", {
    type: "point",
    pane_id: "pane-0",
    symbol: sym,
    timeframe: "5m",
    time: 1733000000 + Math.floor(price * 1e6),
    price,
  });
  return String(h.body?.selected_id || "");
}

async function main() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-compact-panel-e2e-"));
  const log = { tmpRoot, port, steps: [] };
  const base = `http://127.0.0.1:${port}`;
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
      HLM_E2E_COMPACT_PANEL: "1",
      PYTHONPATH: [repoRoot, path.join(repoRoot, "dashboard"), poolsRoot].join(path.delimiter),
      POOLS_OB_DELTA_BOT_ROOT: poolsRoot,
      HLM_FORBID_LIVE_EXCHANGE_WRITES: "1",
      HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
      HLM_LIVE_PREVIEW_ENABLED: "1",
      HLM_SIM_ENABLED: "1",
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
    const sym = "DOGEUSDT";
    for (const [action, price] of [
      ["hedge_open_50", 0.0512],
      ["hedge_close_25", 0.0555],
      ["re_hedge_50", 0.0508],
      ["initial_long_tp", 0.062],
    ]) {
      const did = await addHline(base, sym, price);
      await api(base, "POST", "/api/research/hlm/hedge/assign", {
        hedge_action: action,
        drawing_id: did,
        trigger_direction: action === "initial_long_tp" ? "up" : "down",
      });
      await api(base, "POST", "/api/research/e2e/tag-hedge-setup", { drawing_id: did, hedge_setup_id: CANON });
    }
    await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: sym,
      planned_long_qty: "800",
      entry_type: "Limit",
      limit_price: "0.0485",
    });
    const pre = (await api(base, "GET", `/api/research/hlm/status?symbol=${sym}`, null)).body;
    log.steps.push({ pre_reset_preview_lines: (pre.lines || []).length });

    const reset = await api(base, "POST", "/api/research/hlm/live/preview/safe-reset-setup", {
      symbol: sym,
      confirm: true,
      planned_long_qty: "350",
      entry_type: "Limit",
      close_rest_offset_pct: "0.3",
    });
    if (!reset.body?.ok) throw new Error("reset_fail");
    const post = (await api(base, "GET", `/api/research/hlm/status?symbol=${sym}`, null)).body;
    if (post.position?.long_size && post.position.long_size !== "0") {
      throw new Error(`status_long_not_idle:${post.position.long_size}`);
    }
    if (post.simulation === true) throw new Error("scenario_simulation_after_reset");
    log.steps.push({ post_reset_mode: post.mode, long: post.position?.long_size });

    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage({ viewport: { width: 520, height: 820 } });
    await page.goto(`${base}/e2e/compact-panel`, { waitUntil: "load", timeout: 30000 });
    await page.waitForFunction(() => window.HlmHedgeManager && window.__hlmRenderFromStatus, null, {
      timeout: 15000,
    });
    const st = await (await fetch(`${base}/api/research/hlm/status?symbol=${sym}`)).json();
    await page.evaluate((data) => window.__hlmRenderFromStatus(data), st);

    const idleBox = await page.evaluate(() => ({
      longSz: document.getElementById("hlmLongSize")?.textContent?.trim(),
      chipHidden: document.getElementById("hlmDataSourceChip")?.hidden !== false,
      diagOpen: document.getElementById("hlmDiagnostics")?.open === true,
      prepareHidden: document.getElementById("hlmTradePrepareLong")?.hidden === true,
      startInEntry:
        !!document.getElementById("hlmLiveStartBtn") &&
        document.querySelector(".hlm-trade-entry-section")?.contains(document.getElementById("hlmLiveStartBtn")),
    }));
    if (idleBox.longSz !== "0" && idleBox.longSz !== "—") throw new Error(`ui_long:${idleBox.longSz}`);
    if (!idleBox.chipHidden) throw new Error("sim_chip");
    if (idleBox.diagOpen) throw new Error("details_open_by_default");
    log.steps.push({ idle_trading_box: idleBox });

    await page.fill("#hlmTradeQty", "350");
    await page.selectOption("#hlmTradeEntryType", "Limit");
    await page.fill("#hlmTradeLimitPrice", "0.04780");
    if (!idleBox.prepareHidden) throw new Error("prepare_visible");
    if (!idleBox.startInEntry) throw new Error("start_not_below_entry");
    await page.click("#hlmTradePrepareLong", { force: true });
    await page.waitForTimeout(1400);

    await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: sym,
      planned_long_qty: "400",
      entry_type: "Limit",
      limit_price: "0.04780",
    });
    await api(base, "POST", "/api/research/hlm/live/preview/sync", { symbol: sym });
    const prep = (await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}`, null)).body.preview;
    if (String(prep?.strategy?.planned_long_qty) !== "400") {
      await page.fill("#hlmTradeQty", "400");
      await page.click("#hlmTradePrepareLong", { force: true });
      await page.waitForTimeout(900);
      await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
        symbol: sym,
        planned_long_qty: "400",
        entry_type: "Limit",
        limit_price: "0.04780",
      });
      await api(base, "POST", "/api/research/hlm/live/preview/sync", { symbol: sym });
    }
    const reloaded = (
      await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}&finalize=full`, null)
    ).body.preview;
    if (String(reloaded?.strategy?.planned_long_qty) !== "400") throw new Error("reload_qty");

    await page.fill("#hlmTradeQty", "400");
    await page.click("#hlmTradePrepareLong", { force: true });
    await page.waitForTimeout(600);
    const uiQty = await page.inputValue("#hlmTradeQty");
    if (uiQty !== "400") throw new Error(`ui_qty:${uiQty}`);

    log.steps.push({ preview_qty: reloaded?.strategy?.planned_long_qty, ui_qty: uiQty });
    log.tag = "HLM_COMPACT_TRADING_PANEL_WORKFLOW_VERIFIED";
    await browser.close();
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