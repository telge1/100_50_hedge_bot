#!/usr/bin/env node
/**
 * PREPARE LONG from empty setup — visible prepared overlay (operator reproduction).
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
const port = Number(process.env.HLM_PREPARE_LONG_E2E_PORT || 3219);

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

async function main() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-prepare-long-e2e-"));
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
      HLM_E2E_REGISTRY_SETUP: "hlm-prepare-long-empty-e2e",
      PYTHONPATH: [repoRoot, path.join(repoRoot, "dashboard"), poolsRoot].join(path.delimiter),
      POOLS_OB_DELTA_BOT_ROOT: poolsRoot,
      HLM_FORBID_LIVE_EXCHANGE_WRITES: "1",
      HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
      HLM_LIVE_PREVIEW_ENABLED: "1",
      HLM_SIM_ENABLED: "1",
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
    const sym = "DOGEUSDT";
    const reset = await api(base, "POST", "/api/research/hlm/live/preview/safe-reset-setup", {
      symbol: sym,
      confirm: true,
      planned_long_qty: "500",
      entry_type: "Limit",
      close_rest_offset_pct: "0.3",
    });
    if (!reset.body?.ok) throw new Error("reset_fail");
    log.steps.push({ reset: true });

    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage({ viewport: { width: 520, height: 820 } });
    await page.goto(`${base}/e2e/compact-panel`, { waitUntil: "load", timeout: 30000 });
    await page.waitForFunction(() => window.HlmHedgeManager && window.__HLM_TRADE_ENTRY_BOUND === true, null, {
      timeout: 20000,
    });
    const idleStatus = await (await fetch(`${base}/api/research/hlm/status?symbol=${sym}`)).json();
    await page.evaluate((data) => window.__hlmRenderFromStatus(data), idleStatus);

    await page.fill("#hlmTradeQty", "500");
    await page.selectOption("#hlmTradeEntryType", "Limit");
    await page.fill("#hlmTradeLimitPrice", "0.048475");
    await page.click("#hlmTradePrepareLong");
    await page.waitForFunction(
      () => {
        const err = document.getElementById("hlmTradePrepareLongErr");
        const limit = document.getElementById("hlmTradeLimitPrice")?.value;
        if (err && err.hidden === false && String(err.textContent || "").trim()) return true;
        return limit === "0.04847";
      },
      null,
      { timeout: 12000 }
    );

    const ui = await page.evaluate(() => ({
      err: document.getElementById("hlmTradePrepareLongErr")?.textContent?.trim(),
      errHidden: document.getElementById("hlmTradePrepareLongErr")?.hidden,
      limit: document.getElementById("hlmTradeLimitPrice")?.value,
    }));
    if (ui.errHidden === false && ui.err && /fehl|fail|error|not found|http/i.test(ui.err)) {
      throw new Error("prepare_err:" + ui.err);
    }
    if (ui.limit !== "0.04847") throw new Error("limit_not_tick_rounded:" + ui.limit);
    log.steps.push({ ui_feedback: ui });

    const ov = await api(base, "GET", "/api/research/overlays?symbol=DOGEUSDT&timeframe=5m", null);
    const overlays = ov.body?.overlays || [];
    const prepared = overlays.find(
      (o) => o && o.metadata && o.metadata.hlm_exit_kind === "long_limit_prepared"
    );
    if (!prepared) throw new Error("no_long_limit_prepared_overlay");
    if (Number(prepared.price) !== 0.04847) throw new Error("overlay_price:" + prepared.price);

    const hlmStatus = (await api(base, "GET", `/api/research/hlm/status?symbol=${sym}`, null)).body;
    if (hlmStatus.mode !== "MANUAL_LAB_PREPARED") throw new Error("mode:" + hlmStatus.mode);
    log.steps.push({ overlay_price: prepared.price, mode: hlmStatus.mode });

    log.tag = "HLM_PREPARE_LONG_FROM_EMPTY_SETUP_BROWSER_VERIFIED";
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