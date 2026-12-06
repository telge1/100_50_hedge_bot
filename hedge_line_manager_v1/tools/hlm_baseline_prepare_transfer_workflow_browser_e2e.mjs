#!/usr/bin/env node
/**
 * Baseline prepare transfer — full operator chain (RESET → PREPARE → assigns → qty/drag → reload).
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
const CANON = "hlm-baseline-transfer-browser-e2e";
const port = Number(process.env.HLM_BASELINE_TRANSFER_E2E_PORT || 3222);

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

async function waitPreview(base, sym, pred, timeoutMs = 20000) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    const st = (await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}&finalize=light`, null)).body;
    const p = st.preview || st;
    if (p && pred(p)) return p;
    await sleep(400);
  }
  throw new Error("preview_wait_timeout");
}

async function main() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-baseline-transfer-e2e-"));
  const log = { tmpRoot, port, steps: [] };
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
      HLM_E2E_COMPACT_PANEL: "1",
      HLM_E2E_REGISTRY_SETUP: CANON,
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
    const page = await browser.newPage({ viewport: { width: 520, height: 900 } });
    page.setDefaultTimeout(25000);
    page.on("dialog", (d) => d.accept());

    await page.goto(`${base}/e2e/compact-panel`, { waitUntil: "load", timeout: 30000 });
    await page.waitForFunction(
      () => window.HlmHedgeManager && window.__HLM_TRADE_ENTRY_BOUND === true,
      null,
      { timeout: 20000 }
    );

    const reset = await api(base, "POST", "/api/research/hlm/live/preview/safe-reset-setup", {
      symbol: sym,
      confirm: true,
      planned_long_qty: "500",
      entry_type: "Limit",
      close_rest_offset_pct: "0.3",
    });
    if (!reset.body?.ok) throw new Error("reset_fail");
    const st0 = (await api(base, "GET", `/api/research/hlm/status?symbol=${sym}`, null)).body;
    await page.evaluate((data) => window.__hlmRenderFromStatus(data), st0);
    log.steps.push({ reset: true });

    await page.selectOption("#hlmTradeEntryType", "Limit");
    await page.fill("#hlmTradeQty", "500");
    await page.fill("#hlmTradeLimitPrice", "0.048475");
    await page.click("#hlmTradePrepareLong");
    await page.waitForTimeout(2000);

    const ov = await api(base, "GET", "/api/research/overlays?symbol=DOGEUSDT&timeframe=5m", null);
    const prepared = (ov.body?.overlays || []).find(
      (o) => o?.metadata?.hlm_exit_kind === "long_limit_prepared"
    );
    if (!prepared) throw new Error("no_prepared_overlay");
    log.steps.push({ prepared_price: prepared.price });

    const assigns = [
      ["initial_long_tp", 0.062, "up"],
      ["hedge_open_50", 0.0512, "down"],
      ["hedge_close_25", 0.0555, "down"],
      ["re_hedge_50", 0.0508, "down"],
    ];
    const drawingIds = [];
    for (const [action, price, dir] of assigns) {
      const did = await addHline(base, sym, price);
      drawingIds.push(did);
      await api(base, "POST", "/api/research/hlm/hedge/assign", {
        hedge_action: action,
        drawing_id: did,
        trigger_direction: dir,
      });
      await api(base, "POST", "/api/research/e2e/tag-hedge-setup", { drawing_id: did, hedge_setup_id: CANON });
      await sleep(300);
    }
    log.steps.push({ assigned: drawingIds.length });

    const structural = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: sym,
      planned_long_qty: "500",
      entry_type: "Limit",
      limit_price: "0.04847",
      close_rest_offset_pct: "0.3",
      force_refresh: false,
    });
    if (!structural.body?.preview) throw new Error("structural_prepare_fail");
    await page.fill("#hlmTradeQty", "500");
    await page.dispatchEvent("#hlmTradeQty", "change");
    await sleep(1500);

    const preview = await waitPreview(
      base,
      sym,
      (p) =>
        (p.strategy?.preparation_mode || "") === "full_hedge" &&
        Array.isArray(p.action_lines) &&
        p.action_lines.length === 3
    );
    if (!preview.strategy?.initial_long_tp_price) throw new Error("missing_initial_long_tp");
    log.steps.push({
      mode: preview.strategy.preparation_mode,
      action_lines: preview.action_lines.length,
      initial_long_tp: preview.strategy.initial_long_tp_price,
    });

    for (const line of preview.action_lines) {
      const px = Number(line.trigger_price_exchange || line.trigger_price_raw);
      const newPx = px + 0.0001;
      const drag = await api(base, "POST", "/api/research/hlm/live/preview/drag", {
        symbol: sym,
        live_line_ref: line.live_line_ref,
        price: newPx,
        hedge_action: line.hedge_action,
      });
      if (drag.status !== 200 || drag.body?.ok === false) {
        throw new Error("drag_fail:" + line.hedge_action + ":" + JSON.stringify(drag.body).slice(0, 120));
      }
    }
    log.steps.push({ drags: preview.action_lines.length });

    await page.fill("#hlmTradeQty", "480");
    await page.dispatchEvent("#hlmTradeQty", "change");
    await sleep(900);
    await page.fill("#hlmCloseRestOffsetPct", "0.35");
    await page.dispatchEvent("#hlmCloseRestOffsetPct", "change");
    await sleep(1200);

    const prepPatch = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: sym,
      planned_long_qty: "480",
      entry_type: "Limit",
      limit_price: "0.04847",
      close_rest_offset_pct: "0.35",
      force_refresh: false,
    });
    if (prepPatch.body?.preview?.strategy?.planned_long_qty !== "480") throw new Error("qty_patch_fail");

    await page.reload({ waitUntil: "load" });
    await page.waitForFunction(() => window.HlmHedgeManager, null, { timeout: 15000 });
    await sleep(1500);

    const finalP = await waitPreview(
      base,
      sym,
      (p) => p.strategy?.planned_long_qty === "480" && p.action_lines?.length === 3
    );
    const fps = finalP.action_lines.map((l) => l.sim_drawing_id).sort();
    if (new Set(fps).size !== fps.length) throw new Error("duplicate_action_lines");
    if ((finalP.sync_state || {}).status === "STALE") throw new Error("stale_sync");

    log.steps.push({ reload_qty: finalP.strategy.planned_long_qty, sync: finalP.sync_state?.status });
    log.tag = "HLM_BASELINE_PREPARE_TRANSFER_BROWSER_VERIFIED";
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