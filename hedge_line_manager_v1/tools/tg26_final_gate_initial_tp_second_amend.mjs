#!/usr/bin/env node
/** TG26 final gate — Initial LONG TP: confirm first amend, second browser drag + trading-stop. */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../..");
const harness = path.join(repoRoot, "dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py");
const outJson =
  process.env.TG26_GATE_OUT ||
  path.join(
    repoRoot,
    "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG26_INTEGRATED_VERIFICATION_20261220/TG26_FINAL_GATE_INITIAL_TP_SECOND_AMEND.json"
  );
const sym = "DOGEUSDT";
const setupId = process.env.HLM_E2E_REGISTRY_SETUP || "hlm-tg26-final-gate-init";
const port = Number(process.env.TG26_GATE_PORT || 3234);

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

async function postJson(base, p, body) {
  const r = await fetch(`${base}${p}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  return { status: r.status, body: await r.json().catch(() => ({})) };
}

async function getJson(base, p) {
  const r = await fetch(`${base}${p}`);
  return r.json().catch(() => ({}));
}

async function waitHealth(base, timeoutMs = 60000) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    try {
      const r = await fetch(`${base}/api/health`);
      if (r.status === 200 && (await r.json()).ok) return;
    } catch (e) {
      /* retry */
    }
    await sleep(300);
  }
  throw new Error("health_timeout");
}

function makeCandles(n = 90, mid = 0.0495) {
  const candles = [];
  const base = 1733000000;
  for (let i = 0; i < n; i++) {
    const t = base + i * 300;
    const p = mid + Math.sin(i / 12) * 0.0008;
    candles.push({ time: t, open: p - 0.0002, high: p + 0.0012, low: p - 0.0012, close: p });
  }
  return candles;
}

function startHarness() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), `hlm-tg26-gate-init-${port}-`));
  const pyBin =
    process.env.HLM_E2E_PYTHON ||
    (fs.existsSync(path.join(repoRoot, "dashboard/.venv/bin/python3"))
      ? path.join(repoRoot, "dashboard/.venv/bin/python3")
      : "python3");
  const poolsRoot = process.env.POOLS_OB_DELTA_BOT_ROOT || path.join(path.dirname(repoRoot), "pools+ob+delta_bot");
  const pyPath = [path.join(repoRoot, "src"), repoRoot, path.join(repoRoot, "dashboard"), poolsRoot].join(
    path.delimiter
  );
  const py = spawn(pyBin, [harness, "--port", String(port), "--root", tmpRoot], {
    cwd: repoRoot,
    env: {
      ...process.env,
      HLM_E2E_CANONICAL_CHART_LINES: "1",
      HLM_E2E_OPERATOR_WORKFLOW: "1",
      HLM_E2E_REGISTRY_SETUP: setupId,
      HLM_LIVE_PREVIEW_ENABLED: "1",
      HLM_SIM_ENABLED: "1",
      HLM_DEV_MODE: "1",
      HLM_EXIT_ORDERS_DRY: "0",
      PYTHONPATH: pyPath,
      HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
      HLM_HEDGE_EXECUTION_ENABLED: "1",
    },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let pyErr = "";
  py.stderr.on("data", (d) => {
    pyErr += String(d);
  });
  return {
    base: `http://127.0.0.1:${port}`,
    py,
    pyErr: () => pyErr,
    stop: () => {
      try {
        py.kill("SIGTERM");
      } catch (e) {
        /* ignore */
      }
    },
  };
}

async function openOperatorPane(base) {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  await page.goto(`${base}/e2e/operator-workflow`, { waitUntil: "load", timeout: 45000 });
  await page.waitForFunction(() => window.HlmHedgeManager, null, { timeout: 30000 });
  const paneEl = await page.waitForSelector("iframe#pane", { timeout: 20000 });
  const pane = await paneEl.contentFrame();
  if (!pane) throw new Error("pane_missing");
  await pane.waitForFunction(() => window.chartApi && window.bridge, null, { timeout: 25000 });
  await pane.evaluate(
    ({ candles, symbol }) => window.chartApi.setData({ candles, timeframe: "5m", symbol }),
    { candles: makeCandles(), symbol: sym }
  );
  return { browser, page, pane };
}

async function wireSeed(page, pane, base, seedBody) {
  const prev = await getJson(base, `/api/research/hlm/live/preview?symbol=${sym}&finalize=light`);
  const editable = seedBody.preview_strategy_editable || {};
  const liveSid = seedBody.live_setup_id;
  await page.evaluate(
    ({ preview, seed, editable, sym, liveSid }) => {
      window.__HLM_REAL_SESSION_ACTIVE = true;
      window.__HLM_DYNAMIC_EXITS_ARMED = seed.dynamic_exits_armed === true;
      window.__HLM_LIVE_LAST_PREVIEW = preview.preview || preview;
      window.__HLM_INITIAL_LONG_TP_PREVIEW_STRATEGY_EDITABLE = editable.initial_long_tp === true;
      window.__HLM_PREVIEW_STRATEGY_EDITABLE = editable;
      window.__HLM_REAL_SESSION_IDENTITY = { symbol: sym, live_setup_id: liveSid, trade_generation: 26 };
      window.__e2eWirePaneBridge && window.__e2eWirePaneBridge();
      if (window.HlmHedgeManager?.renderLivePreviewState) {
        window.HlmHedgeManager.renderLivePreviewState({
          preview: preview.preview || preview,
          validation: preview.validation || { valid: true },
        });
      }
      if (window.__e2eLiveFlags && (preview.preview || preview).revision) {
        window.__e2eLiveFlags.revision = (preview.preview || preview).revision;
      }
    },
    { preview: prev, seed: seedBody, editable, sym, liveSid }
  );
  const ov = await getJson(base, `/api/research/overlays?symbol=${sym}&timeframe=5m`);
  await pane.evaluate(
    ({ ovs }) => {
      window.chartApi.clearOverlays();
      for (const o of ovs || []) {
        if (o) window.chartApi.addOverlay(o);
      }
    },
    { ovs: ov.overlays || [] }
  );
  await sleep(400);
}

function tpPriceStep(basePrice, steps) {
  const ticks = Math.round(Number(basePrice) * 100000);
  return ((ticks + steps * 5) / 100000).toFixed(5);
}

async function waitInitialTpConfirmed(base, wantPrice, timeoutMs = 30000) {
  const want = String(wantPrice);
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    const leg = await getJson(base, `/api/research/e2e/tg26/initial-long-tp-leg?symbol=${sym}`);
    const st = String(leg.confirmation_status || "");
    const px = String(leg.exchange_confirmed_price || "");
    if (st === "exchange_confirmed" && px === want) {
      return leg;
    }
    await sleep(250);
  }
  throw new Error(`initial_tp_confirm_timeout:want=${want}`);
}

async function browserDragAmend(page, pane, base, tpDid, px) {
  await pane.evaluate(({ oid }) => {
    if (window.chartApi?.simulateHlmExitPointerDown) window.chartApi.simulateHlmExitPointerDown(oid);
  }, { oid: tpDid + ":line" });
  const prev = await getJson(base, `/api/research/hlm/live/preview?symbol=${sym}&finalize=light`);
  const prevDoc = prev.preview || prev;
  const rev = prevDoc.revision;
  await page.evaluate(({ revision }) => {
    if (window.__e2eLiveFlags) window.__e2eLiveFlags.revision = revision;
  }, { revision: rev });
  return postJson(base, "/api/research/e2e/parent-handle-drawing-event", {
    type: "drag",
    symbol: sym,
    overlay_id: tpDid + ":line",
    price: px,
    metadata: { hedge_action: "initial_long_tp", drawing_id: tpDid, sim_drawing_id: tpDid },
    live_preview_flags: { active: true, revision: rev },
  });
}

async function main() {
  const h = startHarness();
  const result = { candidate: "2a8b5ba3", gate: "initial_tp_second_amend", pass: false };
  try {
    await waitHealth(h.base);
    const ts0 = Number((await getJson(h.base, "/api/research/e2e/exchange-stats")).stats?.trading_stop || 0);
    const seed = await postJson(h.base, "/api/research/e2e/seed-tg26-integrated", { phase: "initial_long_tp" });
    if (!seed.body?.ok) throw new Error("seed_failed");
    const { browser, page, pane } = await openOperatorPane(h.base);
    try {
      await wireSeed(page, pane, h.base, seed.body);
      const tpDid = seed.body.initial_tp_drawing_id;
      const baseTp = seed.body.chart_line_unified?.trigger_price_exchange || "0.05019";
      const px1 = tpPriceStep(baseTp, 1);
      const px2 = tpPriceStep(baseTp, 2);
      const first = await browserDragAmend(page, pane, h.base, tpDid, Number(px1));
      if (first.status >= 500 || first.body?.ok === false) {
        throw new Error("first_drag:" + JSON.stringify(first));
      }
      const leg1 = await waitInitialTpConfirmed(h.base, px1);
      result.first_amend = { price: px1, leg: leg1, trading_stop_at: (await getJson(h.base, "/api/research/e2e/exchange-stats")).stats };
      await postJson(h.base, "/api/research/e2e/tg26/flush-initial-long-tp-rest", {
        symbol: sym,
        price: px1,
        clear_applied_exit_revision: true,
      });
      await postJson(h.base, "/api/research/e2e/tg26/prepare-second-initial-tp-amend", {
        symbol: sym,
        next_price: px2,
      });
      await sleep(400);
      const second = await browserDragAmend(page, pane, h.base, tpDid, Number(px2));
      const statsMid = await getJson(h.base, "/api/research/e2e/exchange-stats");
      const op = second.body?.operator || second.body?.cancel_replace_plan?.initial_long_tp_operator;
      result.second_drag_http = {
        status: second.status,
        ok: second.body?.ok,
        reason: op?.reason || second.body?.reason,
        actual_exchange_writes: op?.actual_exchange_writes ?? second.body?.actual_exchange_writes,
        trading_stop: statsMid.stats?.trading_stop,
      };
      if (second.status >= 500 || (second.status >= 400 && second.body?.chart_rollback)) {
        throw new Error("second_drag:" + JSON.stringify(second));
      }
      const leg2 = await waitInitialTpConfirmed(h.base, px2);
      const stats = await getJson(h.base, "/api/research/e2e/exchange-stats");
      const ts1 = Number(stats.stats?.trading_stop || 0);
      if (ts1 - ts0 < 2) throw new Error("trading_stop_delta_insufficient:" + (ts1 - ts0));
      result.second_amend = { price: px2, leg: leg2, trading_stops: stats.trading_stops };
      result.trading_stop_delta = ts1 - ts0;
      result.pass = true;
    } finally {
      await browser.close();
    }
  } catch (err) {
    result.error = String(err);
    result.harness_stderr_tail = h.pyErr().slice(-1500);
  } finally {
    h.stop();
  }
  fs.mkdirSync(path.dirname(outJson), { recursive: true });
  fs.writeFileSync(outJson, JSON.stringify(result, null, 2));
  console.log(JSON.stringify(result, null, 2));
  process.exitCode = result.pass ? 0 : 1;
}

main();