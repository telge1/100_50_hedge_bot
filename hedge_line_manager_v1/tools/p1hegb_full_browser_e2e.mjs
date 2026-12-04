#!/usr/bin/env node
/**
 * P1HE-GB full browser E2E (isolated temp state + fake exchange harness).
 * Usage: node hedge_line_manager_v1/tools/p1hegb_full_browser_e2e.mjs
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
const port = Number(process.env.P1HEGB_E2E_PORT || 3198);
const setup = "hlm-dogeusdt-p1hegb-e2e";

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

async function main() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-p1hegb-e2e-"));
  const log = { tmpRoot, port, steps: [], pass: false };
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
    log.steps.push({ health: true });

    let r = await api(base, "POST", "/api/research/hlm/sim/entry/prepare", {
      symbol: "DOGEUSDT",
      qty: "200",
      order_type: "Limit",
      limit_price: "0.05500",
    });
    if (!r.body || r.body.error) throw new Error("sim_prepare_failed");
    log.steps.push({ sim_prepare: true, price: "0.05500" });

    r = await api(base, "POST", "/api/research/drawings/event", {
      type: "drag",
      symbol: "DOGEUSDT",
      overlay_id: `hlm-exit:${setup}:long_limit_prepared`,
      price: "0.05510",
    });
    if (r.body && r.body.error === "stale_prepared_overlay_after_real_start") {
      throw new Error("unexpected_stale_prepared_pre_real");
    }
    log.steps.push({ prepared_drag_api: true, price: "0.05510" });

    r = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: "DOGEUSDT",
      planned_long_qty: "200",
      entry_type: "Limit",
      limit_price: "0.05510",
    });
  const preview = r.body && r.body.preview;
    if (!preview || preview.strategy?.preparation_mode !== "entry_only") {
      throw new Error("live_preview_prepare_failed");
    }
    log.steps.push({ live_preview: true, revision: preview.revision });

    if (!r.body.ready_for_start && !(r.body.validation && r.body.validation.ready_for_start)) {
      throw new Error(`live_prepare_not_ready:${JSON.stringify(r.body.validation)}`);
    }
    log.steps.push({ live_validate: true, ready: true });

    r = await api(base, "POST", "/api/research/hlm/live/start", {
      symbol: "DOGEUSDT",
      user_confirmed_real_start: true,
      user_confirmed_entry_only_no_hedge: true,
    });
    if (!r.body || !r.body.pending_entry_session_active) {
      throw new Error(`real_start_failed:${JSON.stringify(r.body)}`);
    }
    r = await api(base, "GET", "/api/research/e2e/exchange", null);
    if (!r.body?.order?.orderId) {
      throw new Error(`real_start_no_open_order:${JSON.stringify(r.body)}`);
    }
    log.steps.push({ exchange_order_open: r.body.order.orderId });
    const gen = r.body.session?.entry_order_link_generation || 1;
    log.steps.push({ real_start: true, generation: gen });

    r = await api(base, "GET", `/api/research/overlays?symbol=DOGEUSDT&timeframe=5m`, null);
    const ovs0 = (r.body && r.body.overlays) || [];
    const kinds0 = ovs0.map((o) => (o.metadata || {}).hlm_exit_kind);
    const merged0 = mergeHlmEntryOverlayExclusivity(ovs0, {
      pendingSession: true,
      entryGeneration: gen,
    });
    const mk0 = merged0.map((o) => (o.metadata || {}).hlm_exit_kind);
    if (mk0.includes("long_limit_prepared") || !mk0.includes("long_limit_real")) {
      throw new Error(`overlay_exclusivity_fail:${mk0.join(",")}`);
    }
    const realRow = merged0.find((o) => (o.metadata || {}).hlm_exit_kind === "long_limit_real");
    const realOverlayId = realRow?.id || `hlm-exit:${setup}:long_limit_real`;
    log.steps.push({ overlays_one_real: true, id: realOverlayId });

    const amendPrices = ["0.05520", "0.05530", "0.05540"];
    for (let i = 0; i < 2; i++) {
      r = await api(base, "POST", "/api/research/hlm/live/real/entry/amend", {
        symbol: "DOGEUSDT",
        price: amendPrices[i],
        user_confirmed_immediate: true,
      });
      if (!r.body || r.body.ok === false) throw new Error(`amend_api_${i}:${JSON.stringify(r.body)}`);
    }
    log.steps.push({ api_amends: 2 });

    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
    const paneUrl = `${base}/static/research_trp/pane.html`;
    await page.goto(paneUrl, { waitUntil: "domcontentloaded", timeout: 30000 });
    await page.waitForFunction(() => window.chartApi && window.LightweightCharts, null, { timeout: 20000 });

    await page.evaluate(
      ({ candles, overlays, flags }) => {
        window.__capturedDragEvents = [];
        window.__HLM_PENDING_ENTRY_SESSION = flags.pending;
        window.__HLM_REAL_SESSION_ACTIVE = flags.real;
        window.__HLM_ENTRY_COORDINATION_ACTIVE = false;
        window.__HLM_ENTRY_LINK_GENERATION = flags.gen;
        window.__researchHlmEntryDragFrontendAudit = async (row) => {
          window.__lastFrontendAudit = row;
        };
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
        flags: { pending: true, real: false, gen },
      }
    );
    await sleep(200);

    let summary = await page.evaluate(() => window.chartApi.hlmExitOverlaySummary());
    const draggableReal = summary.filter((x) => x.kind === "long_limit_real");
    if (draggableReal.length !== 1) throw new Error(`chart_real_lines:${JSON.stringify(summary)}`);

    const drag3 = await page.evaluate(
      ({ oid, px }) => window.chartApi.simulateHlmExitDragRelease(oid, px),
      { oid: realOverlayId, px: parseFloat(amendPrices[2]) }
    );
    if (!drag3.ok) throw new Error(`browser_drag_amend_fail:${JSON.stringify(drag3)}`);
    const captured = await page.evaluate(() => window.__capturedDragEvents || []);
    if (!captured.some((e) => e.type === "drag" && String(e.overlay_id || "").indexOf("long_limit_real") >= 0)) {
      throw new Error("no_drag_event_emitted");
    }
    const dragBody = captured.find((e) => e.type === "drag");
    r = await api(base, "POST", "/api/research/drawings/event", {
      ...dragBody,
      symbol: "DOGEUSDT",
      user_confirmed_immediate: true,
    });
    log.steps.push({ browser_drag_amend: true, captured: dragBody?.price });

    await page.evaluate((stale) => window.chartApi.addOverlay(stale), {
      id: `hlm-exit:${setup}:long_limit_prepared`,
      type: "line",
      kind: "horizontal",
      symbol: "DOGEUSDT",
      price: 0.0545,
      style: { color: "#1b5e20", width: 2, line_style: "dashed" },
      metadata: {
        hlm_system: true,
        hlm_exit_kind: "long_limit_prepared",
        draggable: true,
      },
    });
    const staleDown = await page.evaluate(
      (oid) => window.chartApi.simulateHlmExitPointerDown(oid),
      `hlm-exit:${setup}:long_limit_prepared`
    );
    if (staleDown.drag_started) throw new Error("stale_prepared_should_not_drag");
    const audit = await page.evaluate(() => window.__lastFrontendAudit);
    if (!audit || audit.phase !== "pointer_down_blocked_local") {
      throw new Error(`stale_prepared_audit_missing:${JSON.stringify(audit)}`);
    }
    log.steps.push({ stale_prepared_blocked: true });

    const lateMerged = mergeHlmEntryOverlayExclusivity(
      [
        { id: "p", metadata: { hlm_exit_kind: "long_limit_prepared" } },
        ...merged0,
      ],
      { pendingSession: true, entryGeneration: gen }
    );
    if (lateMerged.some((o) => (o.metadata || {}).hlm_exit_kind === "long_limit_prepared")) {
      throw new Error("late_prepared_merge_fail");
    }
    log.steps.push({ late_prepared_stripped: true });

    r = await api(base, "POST", "/api/research/hlm/entry/drag/frontend-audit", {
      symbol: "DOGEUSDT",
      phase: "e2e_probe",
      will_dispatch: false,
      overlay_role: "long_limit_real",
    });
    if (!r.body || !r.body.ok) throw new Error("frontend_audit_route_fail");
    log.steps.push({ frontend_audit: true });

    await page.reload({ waitUntil: "domcontentloaded" });
    await page.waitForFunction(() => window.chartApi, null, { timeout: 15000 });
    r = await api(base, "GET", `/api/research/e2e/exchange`, null);
    const exPrice = r.body?.order?.price;
    r = await api(base, "GET", `/api/research/overlays?symbol=DOGEUSDT&timeframe=5m`, null);
    const realO = ((r.body && r.body.overlays) || []).find(
      (o) => (o.metadata || {}).hlm_exit_kind === "long_limit_real"
    );
    const chartPx = realO?.price != null ? String(realO.price) : null;
    if (exPrice && chartPx && exPrice !== chartPx) {
      throw new Error(`price_mismatch chart=${chartPx} exchange=${exPrice}`);
    }
    log.steps.push({ refresh_price_match: true, exPrice, chartPx });

    const stats = (await api(base, "GET", "/api/research/e2e/exchange", null)).body?.stats || {};
    if (stats.cancel > 0 || stats.create_posts > 0) {
      throw new Error(`extra_exchange_ops:${JSON.stringify(stats)}`);
    }
    if (stats.place_limit !== 1 || stats.amend < 3) {
      throw new Error(`exchange_counts:${JSON.stringify(stats)}`);
    }
    log.steps.push({ exchange_stats: stats });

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