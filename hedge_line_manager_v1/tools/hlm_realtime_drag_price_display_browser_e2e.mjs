#!/usr/bin/env node
/**
 * Realtime trading-box price during pointer drag (no release = no POST).
 * Uses chart pointer simulation + parent HlmHedgeManager box.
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
  "dashboard/research_charts/scripts/hlm_realtime_drag_price_display_browser_harness_v1.py"
);
const port = Number(process.env.HLM_REALTIME_DRAG_E2E_PORT || 3216);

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
      if (r.status === 200 && (await r.json()).e2e === "hlm_realtime_drag_price_display") return;
    } catch (e) {
      /* retry */
    }
    await sleep(250);
  }
  throw new Error("health_timeout");
}

function makeCandles() {
  const base = 0.045;
  const out = [];
  let t = 1796460000;
  for (let i = 0; i < 80; i++) {
    out.push({
      time: t,
      open: base,
      high: base + 0.0005,
      low: base - 0.0005,
      close: base + (i % 3) * 0.0001,
    });
    t += 300;
  }
  return out;
}

function round5(s) {
  return Number(s).toFixed(5);
}

async function main() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-rt-drag-e2e-"));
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
      PYTHONPATH: [repoRoot, path.join(repoRoot, "dashboard")].join(path.delimiter),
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
    const seed = await api(base, "POST", "/api/research/e2e/seed-prepared-hedge", {
      hedge_open: 0.04485,
      hedge_tp: 0.04408,
      limit_price: "0.0452",
    });
    if (!seed.body?.open_drawing_id) throw new Error(`seed_fail:${JSON.stringify(seed.body)}`);
    const drawingId = seed.body.open_drawing_id;
    const hedgeSetupId = seed.body.hedge_setup_id || "hlm-dogeusdt-realtime-drag-e2e";
    const rev = seed.body.preview_revision;
    log.steps.push({ seed: drawingId, rev });

    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage({ viewport: { width: 1100, height: 760 } });
    await page.goto(`${base}/e2e/realtime-drag-parent.html`, { waitUntil: "load", timeout: 30000 });
    await page.waitForSelector("iframe#pane", { timeout: 15000 });
    await page.evaluate(
      (revIn) => {
        if (typeof window.__e2eSetPreviewRevision === "function") window.__e2eSetPreviewRevision(revIn);
        const open = document.getElementById("hlmHedgeOpenPx");
        if (open) open.textContent = "0.04485";
      },
      rev
    );
    const pane = await (await page.$("iframe#pane")).contentFrame();
    if (!pane) throw new Error("pane_missing");
    await pane.waitForFunction(() => window.chartApi && window.bridge, null, { timeout: 20000 });
    const overlayId = `${drawingId}:line`;
    const movePx = 0.0451;
    await pane.evaluate(
      ({ candles, drawingId, overlayId, openPx, hedgeSetupId }) => {
        window.chartApi.setData({ candles, timeframe: "5m", symbol: "DOGEUSDT" });
        window.chartApi.addOverlay({
          id: overlayId,
          type: "line",
          kind: "horizontal",
          symbol: "DOGEUSDT",
          price: openPx,
          metadata: {
            drawing_id: drawingId,
            hedge_setup_id: hedgeSetupId,
            hedge_schema_version: 1,
            hedge_action: "hedge_open_50",
            trigger_direction: "down",
            owner: "HLM_SIM",
          },
          style: { color: "#e53935", width: 2, line_style: "solid" },
        });
      },
      {
        candles: makeCandles(),
        drawingId,
        overlayId,
        openPx: 0.04485,
        hedgeSetupId,
      }
    );
    await sleep(400);
    const moveOut = await pane.evaluate(
      ({ oid, p }) => window.chartApi.simulateUserDrawingDragMove(oid, p),
      { oid: overlayId, p: movePx }
    );
    if (!moveOut?.ok) throw new Error(`move_fail:${JSON.stringify(moveOut)}`);
    await sleep(200);
    const boxDuring = await page.evaluate(() => document.getElementById("hlmHedgeOpenPx")?.textContent);
    if (round5(boxDuring) !== round5(movePx)) {
      throw new Error(`box_not_live:${boxDuring}:${movePx}`);
    }
    log.steps.push({ movePx, boxDuring });

    await pane.evaluate(
      ({ oid, p }) => window.chartApi.simulateUserDrawingDragRelease(oid, p),
      { oid: overlayId, p: movePx }
    );
    for (let i = 0; i < 25; i++) {
      await sleep(200);
      const ok = await page.evaluate(() => window.__e2eLastDragOk === true);
      if (ok) break;
    }
    const boxAfter = await page.evaluate(() => document.getElementById("hlmHedgeOpenPx")?.textContent);
  if (round5(boxAfter) !== round5(movePx)) throw new Error(`box_after_release:${boxAfter}`);
    log.steps.push({ boxAfter });

    const badPx = 0.046;
    await pane.evaluate(
      ({ oid, p }) => window.chartApi.simulateUserDrawingDragRelease(oid, p),
      { oid: overlayId, p: badPx }
    );
    for (let i = 0; i < 15; i++) {
      await sleep(200);
      const msg = await page.evaluate(() => window.__e2eLastDragReject || "");
      if (msg) break;
    }
    const reject = await page.evaluate(() => ({
      msg: window.__e2eLastDragReject || "",
      box: document.getElementById("hlmHedgeOpenPx")?.textContent,
      ops: document.getElementById("hlmOpsBlockers")?.textContent,
    }));
    if (!reject.msg || reject.msg.indexOf("Last Price") < 0) {
      throw new Error(`reject_message_missing:${JSON.stringify(reject)}`);
    }
    if (round5(reject.box) !== round5(movePx)) {
      throw new Error(`rollback_box_mismatch:${reject.box}:${movePx}`);
    }
    log.steps.push({ reject });

    await browser.close();
    log.pass = true;
    console.log(JSON.stringify(log, null, 2));
    cleanup();
    process.exit(0);
  } catch (err) {
    log.error = String(err && err.message ? err.message : err);
    console.error(JSON.stringify(log, null, 2));
    cleanup();
    process.exit(1);
  }
}

main();