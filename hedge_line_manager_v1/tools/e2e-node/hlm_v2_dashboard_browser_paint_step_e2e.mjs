#!/usr/bin/env node
/**
 * Targeted step: compact-panel trading_box_v2 DOM paint (Phase 4b.4).
 * Env: HLM_V2_E2E_STEP_ONLY=1 — max ~60s; browser ops 15s each.
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../../..");
const harness = path.join(
  repoRoot,
  "dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py"
);
const port = Number(process.env.HLM_V2_DASHBOARD_E2E_PORT || 3225);
const BROWSER_MS = 15_000;
const TEST_DEADLINE_MS = 60_000;

const t0 = Date.now();
function elapsed() {
  return Math.round(Date.now() - t0);
}
function step(name, extra = {}) {
  const row = { step: name, elapsed_ms: elapsed(), ...extra };
  console.error(JSON.stringify(row));
  return row;
}

function deadline() {
  if (Date.now() - t0 > TEST_DEADLINE_MS) {
    throw new Error(`test_deadline_${TEST_DEADLINE_MS}ms`);
  }
}

async function api(base, method, p, body) {
  deadline();
  const r = await fetch(`${base}${p}`, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body != null ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(10_000),
  });
  const j = await r.json().catch(() => ({}));
  return { status: r.status, body: j };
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
  throw new Error("harness_health_timeout");
}

async function drawAssign(base, price, action, direction) {
  await api(base, "POST", "/api/research/drawings/tool", { tool: "hline" });
  const pt = await api(base, "POST", "/api/research/drawings/event", {
    type: "point",
    pane_id: "pane-0",
    symbol: "DOGEUSDT",
    timeframe: "5m",
    time: 1733000100,
    price,
  });
  const sid = String(pt.body?.selected_id || "");
  if (!sid) throw new Error(`hline_fail:${JSON.stringify(pt.body)}`);
  await api(base, "POST", "/api/research/hlm/hedge/assign", {
    hedge_action: action,
    drawing_id: sid,
    trigger_direction: direction,
    drawing_lane: "live",
  });
}

async function main() {
  const log = { port, steps: [], pass: false };
  const base = `http://127.0.0.1:${port}`;
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-v2-paint-step-"));
  log.tmpRoot = tmpRoot;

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
      HLM_LIVE_PREVIEW_ENABLED: "1",
      HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION: "1",
      HLM_LIVE_READINESS_MOCK: "1",
      HLM_FORBID_LIVE_EXCHANGE_WRITES: "1",
      HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
      HLM_E2E_COMPACT_PANEL: "1",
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
    log.steps.push(step("health_ok"));

    await drawAssign(base, 0.0495, "hedge_open_50", "down");
    await drawAssign(base, 0.0488, "hedge_close_25", "up");
    log.steps.push(step("lines_assigned"));

    const prep = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: "DOGEUSDT",
      planned_long_qty: "400",
      close_rest_offset_pct: "0.3",
      preparation_mode: "auto",
    });
    if (!prep.body?.trading_box_v2?.cards?.hedge_open_50?.trigger_price) {
      throw new Error(`prepare_missing_open_card:${JSON.stringify(prep.body?.trading_box_v2).slice(0, 400)}`);
    }
    log.steps.push(step("prepare_ok", { open: prep.body.trading_box_v2.cards.hedge_open_50.trigger_price }));

    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage({ viewport: { width: 900, height: 720 } });
    log.steps.push(step("browser_launched"));

    await page.goto(`${base}/e2e/compact-panel`, { waitUntil: "load", timeout: BROWSER_MS });
    log.steps.push(step("compact_panel_loaded"));

    await page.waitForFunction(
      () =>
        window.__HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION === true &&
        window.HlmHedgeManager?.renderLivePreviewState,
      null,
      { timeout: BROWSER_MS }
    );
    log.steps.push(step("hlm_manager_ready"));

    const previewR = await api(base, "GET", "/api/research/hlm/live/preview?symbol=DOGEUSDT&finalize=light", null);
    const apiOpen = previewR.body?.trading_box_v2?.cards?.hedge_open_50?.trigger_price;
    if (!apiOpen) throw new Error("live_get_missing_open_trigger");

    const paintDiag = await page.evaluate((body) => {
      const before = document.getElementById("hlmHedgeOpenPx")?.textContent;
      window.HlmHedgeManager.init();
      window.HlmHedgeManager.renderLivePreviewState(body);
      const after = document.getElementById("hlmHedgeOpenPx")?.textContent;
      return {
        before,
        after,
        lastTb: window.__HLM_LAST_TRADING_BOX_V2?.cards?.hedge_open_50?.trigger_price ?? null,
        v2: window.__HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION === true,
        livePreview: window.__RESEARCH_HLM_LIVE_PREVIEW_ENABLED === true,
        hasSection: !!document.getElementById("hlmLivePreviewSection"),
      };
    }, previewR.body);
    log.steps.push(step("paint_render", paintDiag));

    const domOpen = await page.locator("#hlmHedgeOpenPx").textContent({ timeout: BROWSER_MS });
    const tail = String(apiOpen).slice(-4);
    if (!domOpen || domOpen.indexOf(tail) < 0) {
      throw new Error(`dom_open_mismatch:${domOpen} vs ${apiOpen} diag=${JSON.stringify(paintDiag)}`);
    }
    log.steps.push(step("dom_open_match", { domOpen, apiOpen }));

    await browser.close();
    log.pass = true;
    log.steps.push(step("done"));
    console.log(JSON.stringify(log));
    process.exitCode = 0;
  } catch (err) {
    log.pass = false;
    log.error = String(err);
    log.steps.push(step("failed", { error: String(err) }));
    console.error(JSON.stringify(log));
    process.exitCode = 1;
  } finally {
    cleanup();
  }
}

main();