#!/usr/bin/env node
/**
 * Phase 4b.4 — V2 dashboard browser integration (fake exchange harness).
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
const port = Number(process.env.HLM_V2_DASHBOARD_E2E_PORT || 3224);
const setup = "hlm-dogeusdt-cols-v1-e2e";
const liveSetup = `${setup}-live`;
const BROWSER_MS = 15_000;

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

async function drawAssign(base, price, action, direction) {
  await api(base, "POST", "/api/research/drawings/tool", { tool: "hline" });
  const pt = await api(base, "POST", "/api/research/drawings/event", {
    type: "point",
    pane_id: "pane-0",
    symbol: "DOGEUSDT",
    timeframe: "5m",
    time: 1733000000 + Math.floor(price * 1e6) % 50000,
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

async function prepareWithCloseRest(base, opts) {
  const r = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
    symbol: "DOGEUSDT",
    planned_long_qty: opts.qty || "400",
    entry_type: opts.entryType || "Market",
    limit_price: opts.limitPrice,
    close_rest_offset_pct: opts.closeRest || "0.3",
    primary_side: opts.primarySide,
    trade_direction: opts.tradeDirection,
    preparation_mode: "auto",
  });
  const box = r.body?.trading_box_v2;
  const cr = box?.cards?.hedge_close_rest;
  const openCard = box?.cards?.hedge_open_50;
  if (!openCard?.trigger_price) {
    const sync = await api(base, "POST", "/api/research/hlm/live/preview/sync", { symbol: "DOGEUSDT" });
    const box2 = sync.body?.trading_box_v2;
    if (box2?.cards?.hedge_open_50) {
      return {
        prepare: { ...r.body, preview: sync.body.preview, trading_box_v2: box2 },
        crCard: box2.cards.hedge_close_rest,
      };
    }
    throw new Error(`missing_trading_box_v2:${JSON.stringify(r.body).slice(0, 1200)}`);
  }
  return { prepare: r.body, crCard: cr };
}

function expectedCloseRestTrigger(hedgeOpenPx, offsetPct) {
  const open = Number(hedgeOpenPx);
  const off = Number(String(offsetPct).replace("+", ""));
  if (!Number.isFinite(open) || !Number.isFinite(off)) return null;
  return (open * (1 + off / 100)).toFixed(5);
}

async function main() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-v2-dash-e2e-"));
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
      PYTHONPATH: repoRoot + path.delimiter + path.join(repoRoot, "dashboard"),
      HLM_LIVE_PREVIEW_ENABLED: "1",
      HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION: "1",
      HLM_HEDGE_STOP_NATIVE_AMEND: "1",
      HLM_FORBID_LIVE_EXCHANGE_WRITES: "1",
      HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
      HLM_E2E_COMPACT_PANEL: "1",
      HLM_E2E_SAFE_RESET: "1",
      HLM_LIVE_READINESS_MOCK: "1",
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

    for (const [action, px, dir] of [
      ["hedge_open_50", 0.0495, "down"],
      ["hedge_close_25", 0.0488, "up"],
      ["re_hedge_50", 0.0492, "down"],
    ]) {
      await drawAssign(base, px, action, dir);
    }
    log.steps.push({ lines_assigned: 3 });

    const shortSel = await prepareWithCloseRest(base, {
      primarySide: "short",
      tradeDirection: "SHORT",
      closeRest: "+0.3",
    });
    const sOpen = shortSel.prepare.trading_box_v2.cards.hedge_open_50.trigger_price;
    const sExp = expectedCloseRestTrigger(sOpen, "+0.3");
    const sTr =
      shortSel.crCard?.trigger_price || shortSel.prepare.close_rest_offset?.trigger_preview;
    if (String(sTr) !== sExp) {
      throw new Error(`short_close_rest:${sTr}!=${sExp}`);
    }
    log.steps.push({ short_selection_prepare: true });

    await api(base, "POST", "/api/research/hlm/live/preview/safe-reset-setup", {
      symbol: "DOGEUSDT",
      confirm: true,
      planned_long_qty: "400",
      entry_type: "Market",
      close_rest_offset_pct: "0.3",
    });
    for (const [action, px, dir] of [
      ["hedge_open_50", 0.0495, "down"],
      ["hedge_close_25", 0.0488, "up"],
      ["re_hedge_50", 0.0492, "down"],
    ]) {
      await drawAssign(base, px, action, dir);
    }

    for (const off of ["+0.3", "-0.3"]) {
      const { prepare, crCard } = await prepareWithCloseRest(base, { closeRest: off, qty: "400" });
      const openPx = prepare.trading_box_v2.cards.hedge_open_50.trigger_price;
      const exp = expectedCloseRestTrigger(openPx, off);
      const tr =
        (crCard && crCard.trigger_price) ||
        prepare.close_rest_offset?.trigger_preview ||
        prepare.trading_box_v2?.cards?.hedge_close_rest?.trigger_price;
      if (String(tr) !== exp) {
        throw new Error(`close_rest_signed_v2_long:${off}:${tr}!=${exp}`);
      }
    }
    log.steps.push({ signed_v2_close_rest_long: true });

    const limitPrep = await prepareWithCloseRest(base, {
      entryType: "Limit",
      limitPrice: "0.05600",
      closeRest: "0.3",
    });
    if (limitPrep.prepare.preview?.strategy?.entry_type !== "Limit") throw new Error("limit_prepare_failed");
    log.steps.push({ limit_entry_prepare: true });

    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage({ viewport: { width: 900, height: 720 } });
    await page.goto(`${base}/e2e/compact-panel`, { waitUntil: "load", timeout: BROWSER_MS });
    await page.waitForFunction(
      () =>
        window.__HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION === true &&
        window.HlmHedgeManager &&
        typeof window.HlmHedgeManager.renderLivePreviewState === "function",
      null,
      { timeout: BROWSER_MS }
    );

    await api(base, "POST", "/api/research/hlm/live/preview/sync", { symbol: "DOGEUSDT" });
    const previewR = await api(base, "GET", "/api/research/hlm/live/preview?symbol=DOGEUSDT&finalize=light", null);
    if (!previewR.body?.trading_box_v2?.cards?.hedge_open_50) {
      throw new Error("live_get_missing_trading_box_v2");
    }
    await page.evaluate(
      (body) => window.HlmHedgeManager.renderLivePreviewState(body, { skip_revision_accept: true }),
      previewR.body
    );

    const domOpen = await page.locator("#hlmHedgeOpenPx").textContent();
    const apiOpen = previewR.body.trading_box_v2.cards.hedge_open_50.trigger_price;
    if (!domOpen || domOpen.indexOf(String(apiOpen).slice(-4)) < 0) {
      throw new Error(`dom_open_mismatch:${domOpen} vs ${apiOpen}`);
    }
    const domCr = await page.locator("#hlmCloseRestPx").textContent();
    const apiCr =
      previewR.body.trading_box_v2.cards.hedge_close_rest?.trigger_price ||
      previewR.body.close_rest_offset?.trigger_preview;
    if (!apiCr || !domCr || domCr.indexOf(String(apiCr).slice(-4)) < 0) {
      throw new Error(`dom_close_rest_mismatch:${domCr} vs ${apiCr}`);
    }
    log.steps.push({ compact_panel_trading_box_v2_paint: true });

    const line =
      (previewR.body.preview?.action_lines || []).find((l) => l.hedge_action === "hedge_open_50") ||
      (previewR.body.preview?.action_lines || [])[0];
    const dragR = await api(base, "POST", "/api/research/hlm/live/preview/drag", {
      symbol: "DOGEUSDT",
      overlay_id: line.overlay_id || `hlm-line:${line.live_line_ref}`,
      trigger_price: "0.04980",
      live_line_ref: line.live_line_ref,
      revision: previewR.body.preview?.revision,
    });
    if (!dragR.body?.trading_box_v2) throw new Error("drag_missing_trading_box_v2");
    await page.evaluate((body) => window.HlmHedgeManager.renderLivePreviewState(body), dragR.body);
    log.steps.push({ prepared_drag_trading_box_v2: true });

    const resetR = await api(base, "POST", "/api/research/hlm/live/preview/safe-reset-setup", {
      symbol: "DOGEUSDT",
      confirm: true,
      planned_long_qty: "400",
      entry_type: "Market",
      close_rest_offset_pct: "0.3",
    });
    if (!resetR.body?.chart_reset_v2) throw new Error("reset_missing_chart_reset_v2");
    const wm = Number(resetR.body.chart_reset_v2.client_revision_watermark);
    const staleOk = await page.evaluate(
      ({ wm, staleBody }) => {
        window.__HLM_V2_CLIENT_REVISION_WATERMARK = wm;
        return window.__HLM_PREVIEW_CLIENT_LIFECYCLE.livePreviewResponseStale("DOGEUSDT", staleBody);
      },
      {
        wm,
        staleBody: {
          preview: { revision: wm - 1, preview_id: "stale-test", symbol: "DOGEUSDT" },
          preview_revision: wm - 1,
        },
      }
    );
    if (!staleOk) throw new Error("stale_preview_not_rejected");
    log.steps.push({ reset_watermark_stale_guard: true });

    await drawAssign(base, 0.0496, "hedge_open_50", "down");
    const prep2 = await prepareWithCloseRest(base, { qty: "200" });
    log.steps.push({ new_setup_after_reset: !!prep2.prepare.preview });

    const statusR = await api(base, "GET", "/api/research/hlm/status?symbol=DOGEUSDT", null);
    if (!statusR.body?.operator_panel_v2) throw new Error("status_missing_operator_panel_v2");
    log.steps.push({ operator_panel_v2_status: true });

    const hedgeLine =
      (prep2.prepare.preview?.action_lines || []).find((l) => l.hedge_action === "hedge_open_50") ||
      prep2.prepare.preview?.action_lines?.[0];
    const seedR = await api(base, "POST", "/api/research/e2e/seed-hedge-order", {
      order_id: "v2-dash-hedge-1",
      trigger_price: "0.04970",
      live_line_ref: hedgeLine.live_line_ref,
      sim_drawing_id: hedgeLine.sim_drawing_id || "",
    });
    if (!seedR.body?.ok) throw new Error(`seed_fail:${JSON.stringify(seedR.body)}`);
    const stats0 = await api(base, "GET", "/api/research/e2e/exchange-stats", null);

    const amendR = await api(base, "POST", "/api/research/hlm/live/real/hedge/stop/amend", {
      symbol: "DOGEUSDT",
      order_id: "v2-dash-hedge-1",
      trigger_price: "0.04985",
      live_line_ref: hedgeLine.live_line_ref,
      sim_drawing_id: hedgeLine.sim_drawing_id || undefined,
    });
    if (amendR.body?.ok === false && amendR.status >= 400) {
      throw new Error(`hedge_stop_amend_fail:${JSON.stringify(amendR.body)}`);
    }
    await sleep(300);
    const stats1 = await api(base, "GET", "/api/research/e2e/exchange-stats", null);
    const s0 = stats0.body?.stats || {};
    const s1 = stats1.body?.stats || {};
    const amendDelta = (s1.amend || 0) - (s0.amend || 0);
    const writes = Number(amendR.body?.actual_exchange_writes || 0);
    const createDelta = (s1.create_posts || 0) - (s0.create_posts || 0);
    if (amendDelta !== 1 && writes < 1) throw new Error(`expected_one_amend:${amendDelta}:${writes}`);
    if (createDelta !== 0) throw new Error(`unexpected_create:${createDelta}`);
    log.steps.push({ active_line_single_amend: true });

    await browser.close();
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