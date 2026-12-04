#!/usr/bin/env node
/**
 * P1HE-GE full browser E2E — three REAL amends via pointer/drag simulation only.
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
  "dashboard/research_charts/scripts/hlm_p1hegb_browser_e2e_harness_v1.py"
);
const port = Number(process.env.P1HEGE_E2E_PORT || 3199);
const setup = "hlm-dogeusdt-p1hege-e2e";

function mergeHlmEntryOverlayExclusivity(serverMerged, flags) {
  const base = (serverMerged || []).slice();
  const pending =
    flags.pendingSession === true ||
    flags.realSession === true ||
    flags.coordination === true;
  const hasReal = base.some((o) => (o.metadata || {}).hlm_exit_kind === "long_limit_real");
  const wantGen = flags.entryGeneration;
  return base.filter((o) => {
    const kind = (o.metadata || {}).hlm_exit_kind;
    if (kind === "long_limit_prepared" && (pending || hasReal)) return false;
    if (kind === "long_limit_real" && wantGen != null) {
      const og = o.metadata && o.metadata.entry_order_link_generation;
      if (og != null && Number(og) !== Number(wantGen)) return false;
    }
    return true;
  });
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

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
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

async function browserDragAmend(page, base, { realOverlayId, price, amendIndex }) {
  const dragRes = await page.evaluate(
    ({ oid, px }) => window.chartApi.simulateHlmExitDragRelease(oid, px),
    { oid: realOverlayId, px: parseFloat(price) }
  );
  if (!dragRes.ok) throw new Error(`browser_drag_${amendIndex}:${JSON.stringify(dragRes)}`);
  const captured = await page.evaluate(() => window.__capturedDragEvents || []);
  const dragBody = captured.filter((e) => e.type === "drag").pop();
  if (!dragBody) throw new Error(`no_drag_event_${amendIndex}`);
  const r = await api(base, "POST", "/api/research/drawings/event", {
    ...dragBody,
    symbol: "DOGEUSDT",
    user_confirmed_immediate: true,
    correlation_id: `p1hege-drag-${amendIndex}`,
  });
  const timing = r.body?.http_request_timing || r.body?.entry_amend_timing;
  return { dragBody, response: r.body, timing };
}

async function main() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-p1hege-e2e-"));
  const log = { tmpRoot, port, steps: [], pass: false, browser_drags: [] };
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
    let r = await api(base, "POST", "/api/research/hlm/sim/entry/prepare", {
      symbol: "DOGEUSDT",
      qty: "200",
      order_type: "Limit",
      limit_price: "0.05500",
    });
    if (!r.body || r.body.error) throw new Error("sim_prepare_failed");
    r = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: "DOGEUSDT",
      planned_long_qty: "200",
      entry_type: "Limit",
      limit_price: "0.05500",
    });
    if (!r.body?.preview) throw new Error("preview_prepare_failed");
    r = await api(base, "POST", "/api/research/hlm/live/start", {
      symbol: "DOGEUSDT",
      user_confirmed_real_start: true,
      user_confirmed_entry_only_no_hedge: true,
    });
    if (!r.body?.pending_entry_session_active) throw new Error("real_start_failed");
    const gen = r.body.session?.entry_order_link_generation || r.body.entry_coordination?.entry_order_link_generation || 1;
    const coord = r.body.entry_coordination || {};
    log.steps.push({ real_start: true, gen, coord });

    r = await api(base, "GET", `/api/research/overlays?symbol=DOGEUSDT&timeframe=5m`, null);
    const merged0 = mergeHlmEntryOverlayExclusivity((r.body && r.body.overlays) || [], {
      pendingSession: true,
      entryGeneration: gen,
    });
    if (merged0.some((o) => (o.metadata || {}).hlm_exit_kind === "long_limit_prepared")) {
      throw new Error("prepared_still_present_after_real_start");
    }
    const realRow = merged0.find((o) => (o.metadata || {}).hlm_exit_kind === "long_limit_real");
    const realOverlayId = realRow?.id || `hlm-exit:${setup}:long_limit_real`;

    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
    await page.goto(`${base}/static/research_trp/pane.html`, { waitUntil: "domcontentloaded", timeout: 30000 });
    await page.waitForFunction(() => window.chartApi && window.LightweightCharts, null, { timeout: 20000 });

    await page.evaluate(
      ({ candles, overlays, flags }) => {
        window.__capturedDragEvents = [];
        window.__HLM_PENDING_ENTRY_SESSION = flags.pending;
        window.__HLM_REAL_SESSION_ACTIVE = flags.real;
        window.__HLM_ENTRY_COORDINATION_ACTIVE = flags.coord;
        window.__HLM_ENTRY_LINK_GENERATION = flags.gen;
        window.__HLM_ENTRY_COORDINATION_REVISION = flags.rev;
        window.bridge = {
          on_drawing_event: function (blob) {
            try {
              window.__capturedDragEvents.push(typeof blob === "string" ? JSON.parse(blob) : blob);
            } catch (e) {
              window.__capturedDragEvents.push({ raw: blob });
            }
          },
        };
        window.chartApi.setData({ candles, timeframe: "5m", symbol: "DOGEUSDT" });
        overlays.forEach((o) => window.chartApi.addOverlay(o));
      },
      {
        candles: makeCandles(),
        overlays: merged0,
        flags: {
          pending: true,
          real: false,
          coord: true,
          gen,
          rev: coord.entry_coordination_revision || `g${gen}`,
        },
      }
    );
    await sleep(200);

    const amendPrices = ["0.05520", "0.05530", "0.05540"];
    for (let i = 0; i < 3; i++) {
      const out = await browserDragAmend(page, base, {
        realOverlayId,
        price: amendPrices[i],
        amendIndex: i + 1,
      });
      log.browser_drags.push({
        index: i + 1,
        price: amendPrices[i],
        ok: out.response?.success || out.response?.real_entry_amend?.ok,
        http_wall_ms: out.timing?.wall_ms,
        amend_marks: out.response?.entry_amend_timing?.marks_ms,
      });
      if (!out.response?.real_entry_amend?.ok && !out.response?.success) {
        throw new Error(`browser_amend_${i + 1}:${JSON.stringify(out.response)}`);
      }
    }

    const staleDown = await page.evaluate(
      (oid) => window.chartApi.simulateHlmExitPointerDown(oid),
      `hlm-exit:${setup}:long_limit_prepared`
    );
    if (staleDown.drag_started) throw new Error("prepared_drag_should_block_in_iframe");

    const stats = (await api(base, "GET", "/api/research/e2e/exchange", null)).body?.stats || {};
    if (stats.place_limit !== 1 || stats.amend !== 3) {
      throw new Error(`exchange_counts:${JSON.stringify(stats)}`);
    }
    const oid = (await api(base, "GET", "/api/research/e2e/exchange", null)).body?.order?.orderId;
    log.steps.push({ exchange_order_id_stable: oid, stats });

    await browser.close();
    log.pass = true;
    console.log(JSON.stringify(log, null, 2));
    cleanup();
    process.exit(0);
  } catch (e) {
    log.error = String(e);
    log.py_stderr = pyErr.slice(-2000);
    console.error(JSON.stringify(log, null, 2));
    cleanup();
    process.exit(1);
  }
}

main();