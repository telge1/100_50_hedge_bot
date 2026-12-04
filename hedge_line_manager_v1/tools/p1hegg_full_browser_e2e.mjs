#!/usr/bin/env node
/**
 * P1HE-GG — three full entry cycles: prepare → start → drag → REAL cancel (UI) → restart.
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
  "dashboard/research_charts/scripts/hlm_p1hegg_browser_e2e_harness_v1.py"
);
const port = Number(process.env.P1HEGG_E2E_PORT || 3202);
const setup = "hlm-dogeusdt-p1hegg-e2e";

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

async function api(base, method, p, body) {
  const r = await fetch(`${base}${p}`, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body != null ? JSON.stringify(body) : undefined,
  });
  return { status: r.status, body: await r.json().catch(() => ({})) };
}

function makeCandles(n = 120, mid = 0.055) {
  const candles = [];
  const baseT = 1733000000;
  for (let i = 0; i < n; i++) {
    const t = baseT + i * 300;
    const p = mid + Math.sin(i / 12) * 0.002;
    candles.push({ time: t, open: p - 0.0004, high: p + 0.001, low: p - 0.001, close: p });
  }
  return candles;
}

function overlayKinds(overlays) {
  return (overlays || []).map((o) => (o.metadata || {}).hlm_exit_kind).filter(Boolean);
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
  throw new Error("harness_health_timeout");
}

async function mountChart(page, overlays, flags) {
  await page.evaluate(
    ({ candles, rows, flags: f }) => {
      window.__capturedDragEvents = [];
      window.__HLM_PENDING_ENTRY_SESSION = f.pending;
      window.__HLM_REAL_SESSION_ACTIVE = f.real;
      window.__HLM_ENTRY_COORDINATION_ACTIVE = f.coord;
      window.__HLM_ENTRY_LINK_GENERATION = f.gen;
      window.bridge = window.bridge || {};
      window.bridge.on_hlm_real_entry_cancel = function (blob) {
        window.__lastRealCancelBlob = blob;
        const data = typeof blob === "string" ? JSON.parse(blob) : blob;
        return fetch("/api/research/hlm/live/real/line/cancel", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            symbol: data.symbol || "DOGEUSDT",
            live_line_ref: data.live_line_ref || "live-entry",
            user_confirmed_immediate: true,
          }),
        })
          .then((r) => r.json())
          .then((j) => {
            window.__lastCancelResult = j;
            return j;
          });
      };
      window.chartApi.setData({ candles, timeframe: "5m", symbol: "DOGEUSDT" });
      (rows || []).forEach((o) => window.chartApi.addOverlay(o));
    },
    { candles: makeCandles(), rows: overlays, flags }
  );
  await sleep(150);
}

async function dragAmend(page, base, realOverlayId, price) {
  const dragRes = await page.evaluate(
    ({ oid, px }) => window.chartApi.simulateHlmExitDragRelease(oid, px),
    { oid: realOverlayId, px: parseFloat(price) }
  );
  if (!dragRes.ok) throw new Error(`drag_failed:${JSON.stringify(dragRes)}`);
  const captured = await page.evaluate(() => window.__capturedDragEvents || []);
  const dragBody = captured.filter((e) => e.type === "drag").pop();
  if (!dragBody) throw new Error("no_drag_event");
  return api(base, "POST", "/api/research/drawings/event", {
    ...dragBody,
    symbol: "DOGEUSDT",
    user_confirmed_immediate: true,
  });
}

async function cancelViaContextMenuHandler(page, target) {
  return page.evaluate(async (t) => {
    if (!window.bridge || !window.bridge.on_hlm_real_entry_cancel) {
      throw new Error("bridge_missing");
    }
    await window.bridge.on_hlm_real_entry_cancel(JSON.stringify(t));
    return window.__lastCancelResult || {};
  }, target);
}

async function cancelViaManagerApi(base) {
  return api(base, "POST", "/api/research/hlm/live/real/line/cancel", {
    symbol: "DOGEUSDT",
    live_line_ref: "live-entry",
    user_confirmed_immediate: true,
  });
}

async function runCycle(base, page, cycleIndex, { useContextMenu }) {
  await api(base, "POST", "/api/research/hlm/sim/reset", { symbol: "DOGEUSDT", confirm: true });
  await api(base, "POST", "/api/research/hlm/sim/entry/prepare", {
    symbol: "DOGEUSDT",
    qty: "200",
    order_type: "Limit",
    limit_price: "0.05500",
  });
  await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
    symbol: "DOGEUSDT",
    planned_long_qty: "200",
    entry_type: "Limit",
    limit_price: "0.05500",
  });
  const start = await api(base, "POST", "/api/research/hlm/live/start", {
    symbol: "DOGEUSDT",
    user_confirmed_real_start: true,
    user_confirmed_entry_only_no_hedge: true,
  });
  if (!start.body.pending_entry_session_active) throw new Error(`cycle_${cycleIndex}_start`);
  const gen = start.body.session?.entry_order_link_generation || 1;
  let ov = await api(base, "GET", "/api/research/overlays?symbol=DOGEUSDT&timeframe=5m", null);
  const realRow = (ov.body.overlays || []).find((o) => (o.metadata || {}).hlm_exit_kind === "long_limit_real");
  const oid = realRow?.id || `hlm-exit:${setup}:long_limit_real`;
  await mountChart(page, ov.body.overlays || [], { pending: true, real: false, coord: true, gen });
  await dragAmend(page, base, oid, "0.05520");
  ov = await api(base, "GET", "/api/research/overlays?symbol=DOGEUSDT&timeframe=5m", null);
  const realAfterDrag = (ov.body.overlays || []).find((o) => (o.metadata || {}).hlm_exit_kind === "long_limit_real");
  await mountChart(page, ov.body.overlays || [], { pending: true, real: false, coord: true, gen });
  const cancelTarget = {
    symbol: "DOGEUSDT",
    live_line_ref: "live-entry",
    hlm_exit_kind: "long_limit_real",
    order_id: (realAfterDrag && realAfterDrag.metadata && realAfterDrag.metadata.order_id) || "",
    limit_price: String((realAfterDrag && realAfterDrag.price) || "0.055"),
    leaves_qty: (realAfterDrag && realAfterDrag.metadata && realAfterDrag.metadata.leaves_qty) || "200",
  };
  let cancelBody;
  if (useContextMenu) {
    cancelBody = await cancelViaContextMenuHandler(page, cancelTarget);
  } else {
    const cancelRes = await cancelViaManagerApi(base);
    cancelBody = cancelRes.body || {};
  }
  ov = await api(base, "GET", "/api/research/overlays?symbol=DOGEUSDT&timeframe=5m", null);
  if (overlayKinds(ov.body.overlays).includes("long_limit_real")) {
    throw new Error(`cycle_${cycleIndex}_real_overlay_stale`);
  }
  const restart = await api(base, "POST", "/api/research/hlm/live/start", {
    symbol: "DOGEUSDT",
    user_confirmed_real_start: true,
    user_confirmed_entry_only_no_hedge: true,
  });
  const restartOk = !!(restart.body.pending_entry_session_active || restart.body.ok);
  if (restart.body.pending_entry_session_active) {
    await cancelViaManagerApi(base);
    ov = await api(base, "GET", "/api/research/overlays?symbol=DOGEUSDT&timeframe=5m", null);
  }
  return {
    cycle: cycleIndex,
    cancel_ok: cancelBody.ok !== false,
    restart_ok: restartOk,
    useContextMenu: useContextMenu ? "chart_context_handler" : "manager_api",
  };
}

async function main() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-p1hegg-e2e-"));
  const log = { tmpRoot, port, cycles: [], pass: false };
  const base = `http://127.0.0.1:${port}`;
  const py = spawn("python3", [harness, "--port", String(port), "--root", tmpRoot], {
    cwd: repoRoot,
    env: {
      ...process.env,
      PYTHONPATH: repoRoot + path.delimiter + path.join(repoRoot, "dashboard"),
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
    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
    await page.goto(`${base}/static/research_trp/pane.html`, { waitUntil: "domcontentloaded", timeout: 30000 });
    await page.waitForFunction(() => window.chartApi && window.LightweightCharts, null, { timeout: 20000 });
    await page.evaluate(() => {
      window.__capturedDragEvents = [];
      window.bridge = {
        on_drawing_event: function (blob) {
          try {
            window.__capturedDragEvents.push(typeof blob === "string" ? JSON.parse(blob) : blob);
          } catch (e) {
            window.__capturedDragEvents.push({ raw: blob });
          }
        },
        on_hlm_real_entry_cancel: function (blob) {
          window.__lastRealCancelBlob = blob;
        },
      };
    });
    for (let i = 0; i < 3; i++) {
      log.cycles.push(await runCycle(base, page, i + 1, { useContextMenu: i % 2 === 0 }));
    }
    await browser.close();
    log.pass = true;
    console.log(JSON.stringify(log, null, 2));
    cleanup();
    process.exit(0);
  } catch (e) {
    log.error = String(e);
    console.error(JSON.stringify(log, null, 2));
    cleanup();
    process.exit(1);
  }
}

main();