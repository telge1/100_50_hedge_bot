#!/usr/bin/env node
/** Phase 4b.5 — SHORT mirror: UI prepare + REAL START remains blocked (isolated). */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../../..");
const harness = path.join(repoRoot, "dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py");
const port = Number(process.env.HLM_V2_START_SHORT_PORT || 3233);
const BROWSER_MS = 15_000;
const DEADLINE_MS = 60_000;
const t0 = Date.now();
const deadline = () => {
  if (Date.now() - t0 > DEADLINE_MS) throw new Error("deadline_exceeded");
};

async function api(base, method, p, body) {
  deadline();
  const r = await fetch(`${base}${p}`, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body != null ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(10_000),
  });
  return { status: r.status, body: await r.json().catch(() => ({})) };
}

async function waitHealth(base) {
  const end = Date.now() + 20_000;
  while (Date.now() < end) {
    deadline();
    try {
      const r = await fetch(`${base}/api/health`, { signal: AbortSignal.timeout(3000) });
      if (r.status === 200 && (await r.json()).ok) return;
    } catch (e) {
      /* retry */
    }
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error("health_timeout");
}

async function main() {
  const log = { port, pass: false, steps: [] };
  const base = `http://127.0.0.1:${port}`;
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-v2-start-short-"));
  const pyBin = process.env.HLM_E2E_PYTHON || "python3";
  const py = spawn(pyBin, [harness, "--port", String(port), "--root", tmpRoot], {
    cwd: repoRoot,
    env: {
      ...process.env,
      PYTHONPATH: repoRoot + path.delimiter + path.join(repoRoot, "dashboard"),
      HLM_LIVE_PREVIEW_ENABLED: "1",
      HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION: "1",
      HLM_V2_E2E_TRANSPORT_GUARD: "1",
      HLM_LIVE_READINESS_MOCK: "1",
      HLM_E2E_COMPACT_PANEL: "1",
      HLM_E2E_REAL_START: "1",
      HLM_LIVE_USER_REAL_ARMED: "1",
      HLM_LIVE_REAL_WRITES: "1",
      HLM_FORBID_LIVE_EXCHANGE_WRITES: "0",
      HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
    },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let pyErr = "";
  py.stderr.on("data", (d) => {
    pyErr += String(d);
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
    const stats0 = (await api(base, "GET", "/api/research/e2e/exchange-stats", null)).body?.stats || {};

    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage();
    await page.goto(`${base}/e2e/compact-panel`, { waitUntil: "load", timeout: BROWSER_MS });
    await page.locator("#hlmTradeDirShort").click({ timeout: BROWSER_MS });
    await page.waitForFunction(() => window.HlmHedgeManager?.init, null, { timeout: BROWSER_MS });
    await page.evaluate(() => window.HlmHedgeManager.init());

    const prep = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: "DOGEUSDT",
      planned_long_qty: "500",
      primary_side: "short",
      trade_direction: "SHORT",
      preparation_mode: "auto",
    });
    if (!prep.body?.trading_box_v2?.cards) throw new Error("short_prepare_missing_tb");
    const syncR = await api(base, "POST", "/api/research/hlm/live/preview/sync", { symbol: "DOGEUSDT" });
    await page.evaluate((body) => {
      window.HlmHedgeManager.renderLivePreviewState(body);
    }, syncR.body);

    const startState = await page.evaluate(() => {
      const fn = window.__HLM_LIVE_START_BUTTON_ENABLED_FN;
      const val = window.__HLM_LIVE_LAST_VALIDATION || {};
      return {
        enabled: !!(fn && fn(val)),
        blockers: val.exchange_blockers || [],
        ready: val.ready_for_start,
        dir: typeof window.__hlmGetTradeDirection === "function" ? window.__hlmGetTradeDirection("DOGEUSDT") : null,
      };
    });
    if (startState.enabled) throw new Error(`short_start_must_stay_disabled:${JSON.stringify(startState)}`);

    const forced = await api(base, "POST", "/api/research/hlm/live/start", {
      symbol: "DOGEUSDT",
      user_confirmed_real_start: true,
      primary_side: "short",
    });
    const blocked =
      forced.body?.ok === false ||
      forced.body?.blocked === true ||
      (forced.body?.exchange_blockers || []).includes("SHORT_PRIMARY_NOT_IMPLEMENTED") ||
      String(forced.body?.reason || "").includes("SHORT");
    if (!blocked && forced.body?.real_session_active) {
      throw new Error(`short_real_start_must_not_arm:${JSON.stringify(forced.body)}`);
    }

    const stats1 = (await api(base, "GET", "/api/research/e2e/exchange-stats", null)).body?.stats || {};
    if (Number(stats1.primary_entry_submits || 0) > Number(stats0.primary_entry_submits || 0)) {
      throw new Error("short_path_submitted_entry");
    }

    if (pyErr.includes("e2e_blocked_bybit_transport") || pyErr.includes("api.bybit.com")) {
      throw new Error("bybit_transport_leak");
    }

    await browser.close();
    log.pass = true;
    log.steps = ["short_ui_prepare", "start_disabled", "api_start_blocked", "zero_entry_submits"];
    console.log(JSON.stringify(log));
  } catch (err) {
    log.pass = false;
    log.error = String(err);
    log.pyErrTail = pyErr.slice(-1500);
    console.error(JSON.stringify(log));
    process.exitCode = 1;
  } finally {
    cleanup();
  }
}

main();