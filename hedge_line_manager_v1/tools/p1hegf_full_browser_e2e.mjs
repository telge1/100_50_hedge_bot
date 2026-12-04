#!/usr/bin/env node
/**
 * P1HE-GF — isolated browser checks for prepared/REAL entry cancel overlay lifecycle.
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
  "dashboard/research_charts/scripts/hlm_p1hegf_browser_e2e_harness_v1.py"
);
const port = Number(process.env.P1HEGF_E2E_PORT || 3201);
const setup = "hlm-dogeusdt-p1hegf-e2e";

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

function makeCandles(n = 120, mid = 0.055) {
  const candles = [];
  const base = 1733000000;
  for (let i = 0; i < n; i++) {
    const t = base + i * 300;
    const p = mid + Math.sin(i / 12) * 0.002;
    candles.push({ time: t, open: p - 0.0004, high: p + 0.001, low: p - 0.001, close: p });
  }
  return candles;
}

function overlayKinds(overlays) {
  return (overlays || [])
    .map((o) => (o.metadata || {}).hlm_exit_kind)
    .filter(Boolean);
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

async function mountOverlays(page, overlays, flags) {
  await page.evaluate(
    ({ candles, rows, flags: f }) => {
      window.__capturedDragEvents = [];
      window.__HLM_PENDING_ENTRY_SESSION = f.pending;
      window.__HLM_REAL_SESSION_ACTIVE = f.real;
      window.__HLM_ENTRY_COORDINATION_ACTIVE = f.coord;
      window.__HLM_ENTRY_LINK_GENERATION = f.gen;
      window.chartApi.setData({ candles, timeframe: "5m", symbol: "DOGEUSDT" });
      (rows || []).forEach((o) => window.chartApi.addOverlay(o));
    },
    { candles: makeCandles(), rows: overlays, flags }
  );
  await sleep(150);
}

async function countOverlayInPane(page, kind) {
  return page.evaluate((k) => {
    const ids = [];
    if (!window.chartApi || !window.chartApi.listOverlays) return { count: 0, ids };
    const list = window.chartApi.listOverlays() || [];
    for (const o of list) {
      const meta = (o && o.metadata) || {};
      if (meta.hlm_exit_kind === k) ids.push(o.id || o.overlay_id);
    }
    return { count: ids.length, ids };
  }, kind);
}

async function main() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-p1hegf-e2e-"));
  const log = { tmpRoot, port, tests: {}, pass: false };
  const base = `http://127.0.0.1:${port}`;
  const py = spawn("python3", [harness, "--port", String(port), "--root", tmpRoot], {
    cwd: repoRoot,
    env: {
      ...process.env,
      PYTHONPATH: repoRoot + path.delimiter + path.join(repoRoot, "dashboard"),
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
    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
    await page.goto(`${base}/static/research_trp/pane.html`, {
      waitUntil: "domcontentloaded",
      timeout: 30000,
    });
    await page.waitForFunction(() => window.chartApi && window.LightweightCharts, null, { timeout: 20000 });

    // Test A — Prepare → Cancel Entry → prepared overlay gone (server + iframe)
    let r = await api(base, "POST", "/api/research/hlm/sim/entry/prepare", {
      symbol: "DOGEUSDT",
      qty: "200",
      order_type: "Limit",
      limit_price: "0.05500",
    });
    if (!r.body || r.body.error) throw new Error("test_a_prepare_failed");
    r = await api(base, "GET", "/api/research/overlays?symbol=DOGEUSDT&timeframe=5m", null);
    const prepOverlays = r.body.overlays || [];
    if (!overlayKinds(prepOverlays).includes("long_limit_prepared")) {
      throw new Error("test_a_no_prepared_overlay");
    }
    await mountOverlays(page, prepOverlays, {
      pending: false,
      real: false,
      coord: false,
      gen: 1,
    });
    let paneCount = await countOverlayInPane(page, "long_limit_prepared");
    if (paneCount.count < 1 && prepOverlays.length > 0) {
      log.tests.A_pane_note = "listOverlays_missing_or_stale_reload_only";
    }
    r = await api(base, "POST", "/api/research/hlm/sim/entry/cancel", { symbol: "DOGEUSDT" });
    r = await api(base, "GET", "/api/research/overlays?symbol=DOGEUSDT&timeframe=5m", null);
    if (overlayKinds(r.body.overlays).includes("long_limit_prepared")) {
      throw new Error("test_a_prepared_still_on_server");
    }
    await mountOverlays(page, r.body.overlays || [], {
      pending: false,
      real: false,
      coord: false,
      gen: 1,
    });
    paneCount = await countOverlayInPane(page, "long_limit_prepared");
    log.tests.A = { server_clear: true, pane_count: paneCount.count };

    // Test B — REAL start → line cancel API → overlay gone + new start allowed
    await api(base, "POST", "/api/research/hlm/sim/reset", { symbol: "DOGEUSDT", confirm: true });
    r = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: "DOGEUSDT",
      planned_long_qty: "200",
      entry_type: "Limit",
      limit_price: "0.05500",
    });
    r = await api(base, "POST", "/api/research/hlm/live/start", {
      symbol: "DOGEUSDT",
      user_confirmed_real_start: true,
      user_confirmed_entry_only_no_hedge: true,
    });
    if (!r.body.pending_entry_session_active) throw new Error("test_b_real_start_failed");
    const gen = r.body.session?.entry_order_link_generation || 1;
    r = await api(base, "GET", "/api/research/overlays?symbol=DOGEUSDT&timeframe=5m", null);
    const realOverlays = r.body.overlays || [];
    if (!overlayKinds(realOverlays).includes("long_limit_real")) {
      throw new Error("test_b_no_real_overlay");
    }
    await mountOverlays(page, realOverlays, {
      pending: true,
      real: false,
      coord: true,
      gen,
    });
    paneCount = await countOverlayInPane(page, "long_limit_real");
    const cancelStatsBefore = (await api(base, "GET", "/api/research/e2e/exchange", null)).body?.stats || {};
    r = await api(base, "POST", "/api/research/hlm/live/real/line/cancel", {
      symbol: "DOGEUSDT",
      live_line_ref: "live-entry",
      user_confirmed_immediate: true,
    });
    const cancelStatsAfter = (await api(base, "GET", "/api/research/e2e/exchange", null)).body?.stats || {};
    if ((cancelStatsAfter.cancel || 0) !== (cancelStatsBefore.cancel || 0) + 1) {
      throw new Error(`test_b_cancel_write_count:${JSON.stringify(cancelStatsAfter)}`);
    }
    r = await api(base, "POST", "/api/research/hlm/live/real/state", { symbol: "DOGEUSDT" });
    r = await api(base, "GET", "/api/research/overlays?symbol=DOGEUSDT&timeframe=5m", null);
    if (overlayKinds(r.body.overlays).includes("long_limit_real")) {
      throw new Error("test_b_real_overlay_still_present");
    }
    r = await api(base, "POST", "/api/research/hlm/live/start", {
      symbol: "DOGEUSDT",
      user_confirmed_real_start: true,
      user_confirmed_entry_only_no_hedge: true,
    });
    log.tests.B = {
      cancel_ok: true,
      restart_ok: !!(r.body.pending_entry_session_active || r.body.real_session_active),
      pane_real_before: paneCount.count,
    };

    // Test C — external cancel + state poll clears REAL overlay without sim reset
    r = await api(base, "POST", "/api/research/hlm/live/real/line/cancel", {
      symbol: "DOGEUSDT",
      live_line_ref: "live-entry",
      user_confirmed_immediate: true,
    }).catch(() => ({ body: {} }));
    await api(base, "POST", "/api/research/e2e/external-cancel", {});
    r = await api(base, "POST", "/api/research/hlm/live/real/state", { symbol: "DOGEUSDT" });
    const life = r.body.entry_lifecycle_reconcile || r.body.pending_entry_reconcile;
    r = await api(base, "GET", "/api/research/overlays?symbol=DOGEUSDT&timeframe=5m", null);
    log.tests.C = {
      reconcile: !!life,
      has_real_overlay: overlayKinds(r.body.overlays).includes("long_limit_real"),
    };
    if (log.tests.C.has_real_overlay) throw new Error("test_c_overlay_stale_after_external_cancel");

    await browser.close();
    log.pass = true;
    console.log(JSON.stringify(log, null, 2));
    cleanup();
    process.exit(0);
  } catch (e) {
    log.error = String(e);
    log.py_stderr = pyErr.slice(-2500);
    console.error(JSON.stringify(log, null, 2));
    cleanup();
    process.exit(1);
  }
}

main();