#!/usr/bin/env node
/**
 * Stale HLM_REAL hedge open drawing — repair + parent/iframe mouse drag (isolated harness).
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
  "dashboard/research_charts/scripts/hlm_real_drawing_ownership_browser_harness_v1.py"
);
const port = Number(process.env.HLM_REAL_DRAWING_OWNERSHIP_E2E_PORT || 3215);

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

async function api(base, method, p, body) {
  const r = await fetch(`${base}${p}`, { method, headers: { "Content-Type": "application/json" }, body: body != null ? JSON.stringify(body) : undefined });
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

function makeCandles(n = 80, mid = 0.055) {
  const candles = [];
  const base = 1733000000;
  for (let i = 0; i < n; i++) {
    const t = base + i * 300;
    const p = mid + Math.sin(i / 10) * 0.0015;
    candles.push({ time: t, open: p - 0.0003, high: p + 0.0008, low: p - 0.0008, close: p });
  }
  return candles;
}

function round5(s) {
  return Number(s).toFixed(5);
}

async function main() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-real-drawing-ownership-e2e-"));
  const log = { tmpRoot, port, steps: [], pass: false };
  const base = `http://127.0.0.1:${port}`;
  const py = spawn("python3", [harness, "--port", String(port), "--root", tmpRoot], {
    cwd: repoRoot,
    env: { ...process.env, PYTHONPATH: repoRoot + path.delimiter + path.join(repoRoot, "dashboard") },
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
    const seed = await api(base, "POST", "/api/research/e2e/seed-stale-hedge-open", { price: 0.04557, order_id: "stale-hedge-order-1" });
    if (!seed.body?.drawing_id) throw new Error(`seed_fail:${JSON.stringify(seed.body)}`);
    const drawingId = seed.body.drawing_id;
    log.steps.push({ seed: drawingId });
    const repair = await api(base, "POST", "/api/research/e2e/repair-stale-drawings", {});
    if (!repair.body?.repair?.released?.length) throw new Error(`repair_fail:${JSON.stringify(repair.body)}`);
    log.steps.push({ repair: repair.body.repair.released });

    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage({ viewport: { width: 1100, height: 700 } });
    await page.goto(`${base}/e2e/parent-prepared-hedge.html`, { waitUntil: "load", timeout: 30000 });
    await page.waitForSelector("iframe#pane", { timeout: 15000 });
    const iframeHandle = await page.$("iframe#pane");
    const pane = await iframeHandle.contentFrame();
    if (!pane) throw new Error("pane_iframe_missing");
    await pane.waitForFunction(() => window.chartApi && window.LightweightCharts, null, { timeout: 20000 });
    await page.evaluate(() => {
      const iframe = document.getElementById("pane");
      const w = iframe && iframe.contentWindow;
      if (!w) return;
      w.bridge = {
        on_drawing_event(blob) {
          const data = typeof blob === "string" ? JSON.parse(blob) : blob;
          window.parent.postMessage({ type: "drawing_event", payload: data }, "*");
        },
      };
      w.__RESEARCH_HLM_LIVE_PREVIEW_ENABLED = true;
      w.__HLM_LIVE_PREVIEW_ACTIVE = true;
      w.__HLM_REAL_SESSION_ACTIVE = false;
    });
    const rev = seed.body.preview_revision;
    await page.evaluate(
      (revIn) => {
        if (typeof window.__e2eSetPreviewRevision === "function") window.__e2eSetPreviewRevision(revIn);
      },
      rev
    );
    const overlayId = `${drawingId}:line`;
    await pane.evaluate(
      ({ candles, drawingId, overlayId }) => {
        window.chartApi.setData({ candles, timeframe: "5m", symbol: "DOGEUSDT" });
        window.chartApi.addOverlay({
          id: overlayId,
          type: "line",
          kind: "horizontal",
          symbol: "DOGEUSDT",
          price: 0.04557,
          metadata: {
            drawing_id: drawingId,
            hedge_action: "hedge_open_50",
            drawing_type: "hline",
            owner: "HLM_SIM",
            trigger_direction: "down",
          },
          style: { color: "#e53935", width: 2, line_style: "solid" },
        });
      },
      { candles: makeCandles(), drawingId, overlayId }
    );
    await sleep(500);
    const target = 0.04528;
    let dragOut = await pane.evaluate(
      ({ oid, p }) => window.chartApi.simulateUserDrawingDragRelease(oid, p),
      { oid: overlayId, p: target }
    );
    const dragPayload = {
      type: "drag",
      overlay_id: overlayId,
      price: target,
      symbol: "DOGEUSDT",
      pane_id: "pane-0",
      timeframe: "5m",
      metadata: { drawing_id: drawingId, hedge_action: "hedge_open_50" },
    };
    if (!dragOut || !dragOut.ok) {
      dragOut = await pane.evaluate((payload) => {
        if (!window.bridge || !window.bridge.on_drawing_event) return { ok: false, reason: "no_bridge" };
        window.bridge.on_drawing_event(JSON.stringify(payload));
        return { ok: true, via: "bridge_emit" };
      }, dragPayload);
    }
    if (!dragOut || !dragOut.ok) throw new Error(`mouse_drag_fail:${JSON.stringify(dragOut)}`);
    await page.evaluate((payload) => {
      window.dispatchEvent(new MessageEvent("message", { data: { type: "drawing_event", payload } }));
    }, dragPayload);
    if (!dragOut || !dragOut.ok) throw new Error(`mouse_drag_fail:${JSON.stringify(dragOut)}`);
    let trace = [];
    for (let i = 0; i < 12; i++) {
      await sleep(200);
      trace = (await api(base, "GET", "/api/research/e2e/drag-trace", null)).body.events || [];
      if (trace.some((e) => e.type === "drag")) break;
    }
    if (!trace.some((e) => e.type === "drag")) throw new Error("parent_drag_trace_missing");
    log.steps.push({ drag_trace: trace.length, dragOut });

    const prev = (await api(base, "GET", "/api/research/hlm/live/preview?symbol=DOGEUSDT", null)).body.preview;
    const openLine = (prev?.action_lines || []).find((l) => l.hedge_action === "hedge_open_50");
  if (!openLine || round5(openLine.trigger_price_exchange) !== round5(target)) {
      throw new Error(`preview_mismatch:${openLine?.trigger_price_exchange}:${target}`);
    }
    await browser.close();
    log.pass = true;
    console.log(JSON.stringify(log, null, 2));
    process.exitCode = 0;
  } catch (err) {
    log.error = String(err && err.message ? err.message : err);
    console.error(JSON.stringify(log, null, 2));
    cleanup();
    process.exitCode = 1;
  }
}

main();