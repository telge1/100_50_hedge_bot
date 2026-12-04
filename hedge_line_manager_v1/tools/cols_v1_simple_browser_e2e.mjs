#!/usr/bin/env node
/**
 * COLS V1 — isolated verification (fake exchange harness).
 * 1) Rapid hline + immediate assign (API mirrors parent persist/assign path)
 * 2) Prepared hedge open + TP preview drags (API + chart pane drags)
 * 3) Native triggerPrice amend — one amend, same order id, no cancel/create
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
const port = Number(process.env.COLS_V1_E2E_PORT || 3200);
const setup = "hlm-dogeusdt-cols-v1-e2e";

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
      if (r.status === 200) {
        const j = await r.json();
        if (j.ok) return j;
      }
    } catch (e) {
      /* retry */
    }
    await sleep(250);
  }
  throw new Error("harness_health_timeout");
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

async function main() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-cols-v1-e2e-"));
  const log = { tmpRoot, port, steps: [], pass: false };
  const base = `http://127.0.0.1:${port}`;
  const py = spawn(
    "python3",
    [harness, "--port", String(port), "--root", tmpRoot],
    {
      cwd: repoRoot,
      env: {
        ...process.env,
        PYTHONPATH: repoRoot + path.delimiter + path.join(repoRoot, "dashboard"),
        HLM_HEDGE_STOP_NATIVE_AMEND: "1",
        HLM_FORBID_LIVE_EXCHANGE_WRITES: "1",
      },
      stdio: ["ignore", "pipe", "pipe"],
    }
  );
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
    log.steps.push({ health: true });

    const prices = [0.0551, 0.05525, 0.0554];
    const actions = ["hedge_open_50", "hedge_close_25", "hedge_open_50"];
    const drawingIds = [];
    for (let i = 0; i < 3; i++) {
      await api(base, "POST", "/api/research/drawings/tool", { tool: "hline" });
      const pointR = await api(base, "POST", "/api/research/drawings/event", {
        type: "point",
        pane_id: "pane-0",
        symbol: "DOGEUSDT",
        timeframe: "5m",
        time: 1733000000 + i * 60,
        price: prices[i],
      });
      if (!pointR.body?.selected_id) throw new Error(`hline_persist_fail_${i}:${JSON.stringify(pointR.body)}`);
      const sid = String(pointR.body.selected_id);
      drawingIds.push(sid);
      const assignR = await api(base, "POST", "/api/research/hlm/hedge/assign", {
        hedge_action: actions[i],
        drawing_id: sid,
        trigger_direction: actions[i] === "hedge_close_25" ? "up" : "down",
      });
      if (assignR.body?.success === false && !assignR.body?.hlm) {
        throw new Error(`assign_fail_${i}:${JSON.stringify(assignR.body)}`);
      }
    }
    await api(base, "POST", "/api/research/drawings/tool", { tool: "hline" });
    const extra = await api(base, "POST", "/api/research/drawings/event", {
      type: "point",
      pane_id: "pane-0",
      symbol: "DOGEUSDT",
      timeframe: "5m",
      time: 1733001000,
      price: 0.05555,
    });
    if (!extra.body?.selected_id || drawingIds.includes(String(extra.body.selected_id))) {
      throw new Error("extra_hline_id_fail");
    }
    log.steps.push({ hline_immediate_assign: true, drawingIds, extra_line: extra.body.selected_id });

    let r = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: "DOGEUSDT",
      planned_long_qty: "200",
    });
    if (!r.body?.preview) throw new Error("preview_prepare_failed");
    const line = (r.body.preview.action_lines || [])[0];
    if (!line?.live_line_ref) throw new Error("no_action_line");
    const dragPrices = ["0.05120", "0.05135", "0.05150"];
    for (const px of dragPrices) {
      r = await api(base, "POST", "/api/research/hlm/live/preview/drag", {
        symbol: "DOGEUSDT",
        overlay_id: line.overlay_id || `hlm-line:${line.live_line_ref}`,
        trigger_price: px,
        live_line_ref: line.live_line_ref,
      });
      if (r.body?.ok === false && r.body?.success === false) {
        throw new Error(`preview_drag_open_fail:${px}:${JSON.stringify(r.body)}`);
      }
    }
    log.steps.push({ prepared_hedge_open_drags: dragPrices.length });

    const tpLine =
      (r.body?.preview?.action_lines || []).find((l) => l.hedge_action === "hedge_close_25") ||
      (r.body.preview?.action_lines || [])[1];
    if (tpLine) {
      const tpPrices = ["0.05810", "0.05825", "0.05840"];
      for (const px of tpPrices) {
        r = await api(base, "POST", "/api/research/hlm/live/preview/drag", {
          symbol: "DOGEUSDT",
          overlay_id: tpLine.overlay_id || `hlm-line:${tpLine.live_line_ref}`,
          trigger_price: px,
          live_line_ref: tpLine.live_line_ref,
        });
        if (r.body?.ok === false && r.body?.success === false) {
          throw new Error(`preview_drag_tp_fail:${px}`);
        }
      }
      log.steps.push({ prepared_tp_drags: tpPrices.length });
    }

    const seedR = await api(base, "POST", "/api/research/e2e/seed-hedge-order", {
      order_id: "cols-hedge-1",
      trigger_price: "0.05000",
      live_line_ref: line.live_line_ref,
    });
    if (!seedR.body?.ok) throw new Error(`seed_hedge_fail:${JSON.stringify(seedR.body)}`);
    const stats0 = await api(base, "GET", "/api/research/e2e/exchange-stats", null);
    r = await api(base, "POST", "/api/research/hlm/live/real/hedge/stop/amend", {
      symbol: "DOGEUSDT",
      trigger_price: "0.05050",
      order_id: "cols-hedge-1",
      live_line_ref: line.live_line_ref,
    });
    if (!r.body?.ok || (r.body?.actual_exchange_writes || 0) < 1) {
      throw new Error(`native_amend_fail:${JSON.stringify(r.body)}`);
    }
    const stats1 = await api(base, "GET", "/api/research/e2e/exchange-stats", null);
    const s0 = stats0.body?.stats || {};
    const s1 = stats1.body?.stats || {};
    if ((s1.amend || 0) - (s0.amend || 0) !== 1) throw new Error(`native_amend_count:${JSON.stringify({ s0, s1 })}`);
    if ((s1.cancel || 0) > (s0.cancel || 0)) throw new Error("native_amend_caused_cancel");
    if ((s1.create_posts || 0) > (s0.create_posts || 0)) throw new Error("native_amend_caused_create");
    const open = stats1.body?.open || [];
    const row = open.find((x) => x.orderId === "cols-hedge-1");
    if (!row || String(row.triggerPrice) !== "0.05050") throw new Error(`trigger_not_updated:${JSON.stringify(row)}`);
    log.steps.push({ native_trigger_amend: true, order_id: "cols-hedge-1" });

    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage({ viewport: { width: 1100, height: 640 } });
    const paneUrl = `${base}/static/research_trp/pane.html`;
    await page.goto(paneUrl, { waitUntil: "load", timeout: 30000 });
    await page.waitForFunction(() => window.chartApi && window.LightweightCharts, null, { timeout: 20000 });
    const overlay = {
      id: `hlm-exit:${setup}:hedge_open_real`,
      type: "line",
      kind: "horizontal",
      symbol: "DOGEUSDT",
      price: 0.0548,
      style: { color: "#e53935", width: 2, line_style: "dashed" },
      metadata: {
        hlm_system: true,
        hlm_exit_kind: "hedge_open_real",
        hedge_action: "hedge_open_50",
        draggable: true,
        live_line_ref: line.live_line_ref,
      },
    };
    await page.evaluate(
      ({ candles, ov }) => {
        window.__HLM_PENDING_ENTRY_SESSION = false;
        window.__HLM_REAL_SESSION_ACTIVE = false;
        window.__HLM_ENTRY_COORDINATION_ACTIVE = false;
        window.__capturedDragEvents = [];
        window.bridge = {
          on_drawing_event(blob) {
            try {
              window.__capturedDragEvents.push(typeof blob === "string" ? JSON.parse(blob) : blob);
            } catch (e) {
              window.__capturedDragEvents.push({ raw: blob });
            }
          },
        };
        window.chartApi.setData({ candles, timeframe: "5m", symbol: "DOGEUSDT" });
        window.chartApi.addOverlay(ov);
      },
      { candles: makeCandles(), ov: overlay }
    );
    await sleep(300);
    const dragPx = [0.0549, 0.055, 0.0551];
    for (const px of dragPx) {
      const ok = await page.evaluate(
        ({ oid, p }) => {
          const fn = window.chartApi.simulateHlmExitDragRelease;
          return fn ? fn(oid, p) : { ok: false };
        },
        { oid: overlay.id, p: px }
      );
      if (!ok || ok.ok === false) throw new Error(`browser_prepared_drag_fail:${px}:${JSON.stringify(ok)}`);
    }
    const captured = await page.evaluate(() => window.__capturedDragEvents || []);
    if (!captured.some((e) => e.type === "drag")) {
      throw new Error(`browser_no_drag_events:${JSON.stringify(captured)}`);
    }
    await browser.close();
    log.steps.push({ browser_prepared_drag_releases: dragPx.length, drag_events: captured.length });

    log.pass = true;
    console.log(JSON.stringify(log, null, 2));
    process.exitCode = 0;
  } catch (err) {
    log.error = String(err);
    log.pyErrTail = pyErr.slice(-2000);
    console.error(JSON.stringify(log, null, 2));
    process.exitCode = 1;
  } finally {
    cleanup();
  }
}

main();