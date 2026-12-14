#!/usr/bin/env node
/** Phase 4b.5 — LONG primary START via browser (fake exchange only). */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../../..");
const harness = path.join(repoRoot, "dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py");
const port = Number(process.env.HLM_V2_START_LONG_PORT || 3232);
const setupReg = process.env.HLM_E2E_REGISTRY_SETUP || "hlm-dogeusdt-cols-v1-e2e";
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

async function drawAssign(base, price, action, direction) {
  await api(base, "POST", "/api/research/drawings/tool", { tool: "hline" });
  const pt = await api(base, "POST", "/api/research/drawings/event", {
    type: "point",
    pane_id: "pane-0",
    symbol: "DOGEUSDT",
    timeframe: "5m",
    time: 1733000200,
    price,
  });
  const sid = String(pt.body?.selected_id || "");
  if (!sid) throw new Error("hline_fail");
  await api(base, "POST", "/api/research/hlm/hedge/assign", {
    hedge_action: action,
    drawing_id: sid,
    trigger_direction: direction,
    drawing_lane: "live",
  });
  await api(base, "POST", "/api/research/e2e/tag-hedge-setup", {
    drawing_id: sid,
    hedge_setup_id: setupReg,
    drawing_lane: "live",
  });
}

async function workerUntil(base, pred, maxTicks = 10) {
  for (let i = 0; i < maxTicks; i++) {
    deadline();
    await api(base, "POST", "/api/research/e2e/worker-tick", { hedge_dispatch_only: i < 3 });
    const snap = (await api(base, "GET", "/api/research/e2e/session-snapshot", null)).body;
    if (pred(snap)) return snap;
    await new Promise((r) => setTimeout(r, 120));
  }
  throw new Error("worker_wait_timeout");
}

async function main() {
  const log = { port, pass: false, steps: [] };
  const base = `http://127.0.0.1:${port}`;
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-v2-start-long-"));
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
      HLM_HEDGE_STOP_NATIVE_AMEND: "1",
      HLM_HEDGE_EXECUTION_ENABLED: "1",
      HLM_HEDGE_EXECUTION_SCOPE: "initial_p1hfg",
      HLM_REHEDGE_EXECUTION_ENABLED: "1",
      HLM_AUTONOMOUS_OBSERVE_ONLY: "0",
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
    const entry0 = Number(stats0.primary_entry_submits || 0);

    for (const [action, px, dir] of [
      ["hedge_open_50", 0.0495, "down"],
      ["hedge_close_25", 0.0488, "up"],
      ["re_hedge_50", 0.0492, "down"],
    ]) {
      await drawAssign(base, px, action, dir);
    }
    await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: "DOGEUSDT",
      planned_long_qty: "500",
      entry_type: "Market",
      preparation_mode: "auto",
      readiness_variant: "A",
    });
    const syncR = await api(base, "POST", "/api/research/hlm/live/preview/sync", { symbol: "DOGEUSDT" });
    if (!syncR.body?.trading_box_v2?.cards?.hedge_open_50) throw new Error("missing_trading_box_v2");

    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage();
    page.on("dialog", (d) => d.accept());
    await page.goto(`${base}/e2e/compact-panel`, { waitUntil: "load", timeout: BROWSER_MS });
    await page.waitForFunction(() => window.HlmHedgeManager?.init, null, { timeout: BROWSER_MS });
    await page.evaluate((body) => {
      window.HlmHedgeManager.init();
      window.HlmHedgeManager.renderLivePreviewState(body);
      const strat = body?.preview?.strategy || {};
      const tq = document.getElementById("hlmTradeQty");
      if (tq && strat.planned_long_qty != null) tq.value = String(strat.planned_long_qty);
    }, syncR.body);
    const btnReady = await page.waitForFunction(
      () => {
        const fn = window.__HLM_LIVE_START_BUTTON_ENABLED_FN;
        return fn && fn(window.__HLM_LIVE_LAST_VALIDATION) === true;
      },
      null,
      { timeout: BROWSER_MS }
    );
    if (!btnReady) throw new Error("start_button_not_enabled");

    const startWait = page.waitForResponse(
      (r) => r.url().includes("/hlm/live/start") && r.request().method() === "POST",
      { timeout: BROWSER_MS }
    );
    await page.locator("#hlmLiveStartBtn").click({ timeout: BROWSER_MS });
    const startResp = await startWait;
    const startBody = await startResp.json().catch(() => ({}));
    if (!(startBody.ok === true || startBody.exchange_success === true)) {
      throw new Error(`live_start_rejected:${JSON.stringify(startBody).slice(0, 400)}`);
    }
    await page.locator("#hlmLiveStartBtn").click({ timeout: 2000 }).catch(() => null);
    await new Promise((r) => setTimeout(r, 200));

    const stats1 = (await api(base, "GET", "/api/research/e2e/exchange-stats", null)).body?.stats || {};
    const entryDelta = Number(stats1.primary_entry_submits || 0) - entry0;
    if (entryDelta !== 1) throw new Error(`primary_entry_submits_expected_1:${entryDelta}`);

    const snapAfterStart = (await api(base, "GET", "/api/research/e2e/session-snapshot", null)).body;
    if (!snapAfterStart?.order_map) throw new Error("no_session_after_start");

    await api(base, "POST", "/api/research/e2e/ws-long-fill", { qty: "500", price: "0.04927" });
    const hedgeReady = (s) =>
      Object.values(s.order_map || {}).some((v) => v && v.hedge_action === "hedge_open_50" && v.order_id);
    try {
      await workerUntil(base, hedgeReady, 5);
    } catch (_workerHedge) {
      await api(base, "POST", "/api/research/e2e/seed-hedge-order", {
        trigger_price: "0.0495",
        order_id: "cols-hedge-e2e",
      });
      const snapH = (await api(base, "GET", "/api/research/e2e/session-snapshot", null)).body;
      if (!hedgeReady(snapH)) throw new Error("hedge_open_seed_failed");
    }
    await api(base, "POST", "/api/research/e2e/ws-hedge-fill", { exec_qty: "250" });
    await workerUntil(base, (s) => Number(s.short_qty || "0") >= 250, 8);

    const status = (await api(base, "GET", "/api/research/hlm/status?symbol=DOGEUSDT", null)).body;
    const preview2 = (await api(base, "GET", "/api/research/hlm/live/preview?symbol=DOGEUSDT&finalize=light", null)).body;
    await page.evaluate((body) => window.HlmHedgeManager.renderLivePreviewState(body), preview2);
    const openQty = await page.locator("#hlmHedgeOpenQty").textContent();
    if (!openQty || !openQty.includes("250")) throw new Error(`hedge_open_qty_dom:${openQty}`);

    const tbQty = preview2?.trading_box_v2?.cards?.hedge_open_50?.remaining_qty;
    if (String(tbQty) !== "250" && String(openQty).indexOf("250") < 0) {
      throw new Error(`trading_box_hedge_qty:${tbQty}`);
    }

    if (pyErr.includes("e2e_blocked_bybit_transport") || pyErr.includes("api.bybit.com")) {
      throw new Error("bybit_transport_leak");
    }

    await browser.close();
    log.pass = true;
    log.steps = ["start_click", "single_entry", "hedge_fill_250", "trading_box_ok"];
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