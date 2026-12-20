#!/usr/bin/env node
/** One-shot Initial LONG TP amendment capture — tg26 operator path, no manual preview sync. */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const repoRoot = "/home/telgenbuescher/projects/spread_recovery_hedge_short_dev";
const harness = path.join(repoRoot, "dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py");
const outPath = path.join(
  repoRoot,
  "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG28_B2_BE_EXIT_DRAG_SESSION_MUTATE_20261220/TG28_INITIAL_TP_AMEND_CAPTURE_fac2d8ab_20261220.json"
);
const sym = "DOGEUSDT";
const setupId = process.env.HLM_E2E_REGISTRY_SETUP || "hlm-tg26-integrated-e2e";
const port = Number(process.env.TG28_INITIAL_TP_PORT || 3251);

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

function fmt5(px) {
  return Number(px).toFixed(5);
}

async function postJson(base, p, body) {
  const r = await fetch(`${base}${p}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  const text = await r.text();
  let bodyJson = {};
  try {
    bodyJson = JSON.parse(text);
  } catch {
    bodyJson = { _raw: text.slice(0, 4000) };
  }
  return { status: r.status, body: bodyJson, url: p };
}

async function getJson(base, p) {
  const r = await fetch(`${base}${p}`);
  return r.json().catch(() => ({}));
}

async function waitHealth(base, timeoutMs = 90000) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    try {
      const r = await fetch(`${base}/api/health`);
      if (r.status === 200 && (await r.json()).ok) return;
    } catch {
      /* retry */
    }
    await sleep(300);
  }
  throw new Error("health_timeout");
}

function makeCandles(n = 90, mid = 0.0495) {
  const candles = [];
  const baseTs = 1733000000;
  for (let i = 0; i < n; i++) {
    const t = baseTs + i * 300;
    const p = mid + Math.sin(i / 12) * 0.0008;
    candles.push({ time: t, open: p - 0.0002, high: p + 0.0012, low: p - 0.0012, close: p });
  }
  return candles;
}

function startHarness(port) {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), `hlm-tg28-itp-${port}-`));
  const pyBin = path.join(repoRoot, "dashboard/.venv_test/bin/python3");
  const poolsRootDev = "/home/telgenbuescher/projects/orders_hlm_dev";
  const poolsRoot = path.join(path.dirname(repoRoot), "pools+ob+delta_bot");
  const pyPath = [path.join(repoRoot, "src"), repoRoot, path.join(repoRoot, "dashboard"), poolsRoot].join(
    path.delimiter
  );
  const harnessEnv = { ...process.env };
  delete harnessEnv.HLM_V2_BYBIT_REST_PORT;
  const py = spawn(pyBin, [harness, "--port", String(port), "--root", tmpRoot], {
    cwd: repoRoot,
    env: {
      ...harnessEnv,
      HLM_E2E_CANONICAL_CHART_LINES: "1",
      HLM_E2E_OPERATOR_WORKFLOW: "1",
      HLM_E2E_REGISTRY_SETUP: setupId,
      HLM_LIVE_PREVIEW_ENABLED: "1",
      HLM_SIM_ENABLED: "1",
      HLM_DEV_MODE: "1",
      HLM_DEV_POOLS_ROOT: poolsRootDev,
      HLM_LIVE_READINESS_MOCK: "1",
      HLM_EXIT_ORDERS_DRY: "0",
      HLM_LIVE_REAL_WRITES: "1",
      HLM_LIVE_USER_REAL_ARMED: "1",
      HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
      HLM_FORBID_LIVE_EXCHANGE_WRITES: "0",
      HLM_HEDGE_EXECUTION_ENABLED: "1",
      PYTHONPATH: pyPath,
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
    tmpRoot,
    pyErr: () => pyErr,
    stop: () => {
      try {
        py.kill("SIGTERM");
      } catch {
        /* ignore */
      }
    },
  };
}

async function openOperatorPane(base) {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  await page.goto(`${base}/e2e/operator-workflow`, { waitUntil: "load", timeout: 60000 });
  await page.waitForFunction(() => window.HlmHedgeManager, null, { timeout: 45000 });
  const paneEl = await page.waitForSelector("iframe#pane", { timeout: 25000 });
  const pane = await paneEl.contentFrame();
  if (!pane) throw new Error("pane_missing");
  await pane.waitForFunction(() => window.chartApi && window.bridge, null, { timeout: 30000 });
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

async function chartLinePrice(pane, did) {
  return pane.evaluate((overlayId) => {
    const ov = window.chartApi?.getOverlay && window.chartApi.getOverlay(overlayId);
    return ov ? { price: ov.price, hedge_action: ov.metadata?.hedge_action } : null;
  }, `${did}:line`);
}

async function waitLifecycleSettle(base, beforeHandlerCount, beforeTs, timeoutMs = 12000) {
  const t0 = Date.now();
  let last = null;
  while (Date.now() - t0 < timeoutMs) {
    const ex = await getJson(base, "/api/research/e2e/exchange-stats");
    const ts = Number(ex.stats?.trading_stop || 0);
    const handler = await getJson(base, "/api/research/e2e/last-drag-handler");
    if (handler.result) last = handler.result;
    if (ts > beforeTs || (last && last.success !== undefined)) {
      await sleep(500);
      const ex2 = await getJson(base, "/api/research/e2e/exchange-stats");
      const ts2 = Number(ex2.stats?.trading_stop || 0);
      if (ts2 === ts) return { settled: true, trading_stop: ts2, handler: last };
    }
    await sleep(150);
  }
  const ex = await getJson(base, "/api/research/e2e/exchange-stats");
  const handler = await getJson(base, "/api/research/e2e/last-drag-handler");
  return {
    settled: false,
    trading_stop: Number(ex.stats?.trading_stop || 0),
    handler: handler.result || last,
  };
}

async function main() {
  const report = {
    protocol: { global: "V1.0.2", hlm: "V5", mode: "CONTROLLED" },
    candidate_code: "fac2d8ab09c1d54aef54e8c658c21c5b4f381c1e",
    evidence_baseline: "e6c3b530",
    path: "tg26 parent-handle-drawing-event (operator-workflow)",
    no_manual_preview_sync: true,
    drags: [],
    trading_stop_total_delta: null,
    verdict: "BLOCKED",
    pass_criteria:
      "three distinct mock trading_stop amendments; fourth repeat drag trigger_unchanged duplicate skip",
  };
  const amendTargets = [0.05024, 0.05029, 0.05034, 0.05034];

  const h = startHarness(port);
  try {
    await waitHealth(h.base);
    const ex0 = await getJson(h.base, "/api/research/e2e/exchange-stats");
    const ts0 = Number(ex0.stats?.trading_stop || 0);
    const stops0 = ex0.trading_stops || [];

    const seed = await postJson(h.base, "/api/research/e2e/seed-tg26-integrated", { phase: "initial_long_tp" });
    if (!seed.body?.ok) throw new Error("seed_failed:" + JSON.stringify(seed.body));

    const { browser, page, pane } = await openOperatorPane(h.base);
    try {
      await wireSeed(page, pane, h.base, seed.body);
      const tpDid = seed.body.initial_tp_drawing_id;

      let prevConfirmed =
        (await getJson(h.base, "/api/research/e2e/tg26/initial-long-tp-leg")).exchange_confirmed_price ||
        fmt5(Number(seed.body.chart_line_unified?.trigger_price_exchange || 0.05019));

      for (let i = 0; i < amendTargets.length; i++) {
        const px = amendTargets[i];
        const step = { index: i + 1, duplicate_repeat: i === 3 };
        step.previous_confirmed_price = String(prevConfirmed);
        step.requested_price_raw = px;
        step.requested_price_rounded = fmt5(px);

        await pane.evaluate(({ oid }) => {
          if (window.chartApi?.simulateHlmExitPointerDown) window.chartApi.simulateHlmExitPointerDown(oid);
        }, { oid: tpDid + ":line", p: px });

        const prev = await getJson(h.base, `/api/research/hlm/live/preview?symbol=${sym}&finalize=light`);
        const prevDoc = prev.preview || prev;
        const rev = prevDoc.revision ?? seed.body.preview_revision;
        await page.evaluate(
          ({ revision }) => {
            if (window.__e2eLiveFlags) window.__e2eLiveFlags.revision = revision;
          },
          { revision: rev }
        );

        const exBefore = await getJson(h.base, "/api/research/e2e/exchange-stats");
        const tsBefore = Number(exBefore.stats?.trading_stop || 0);
        const stopsBeforeLen = (exBefore.trading_stops || []).length;

        const postBody = {
          type: "drag",
          symbol: sym,
          overlay_id: tpDid + ":line",
          price: px,
          metadata: { hedge_action: "initial_long_tp", drawing_id: tpDid, sim_drawing_id: tpDid },
          live_preview_flags: { active: true, revision: rev },
        };
        step.post_request = postBody;
        const server = await postJson(h.base, "/api/research/e2e/parent-handle-drawing-event", postBody);
        step.post_response_status = server.status;
        step.post_response_body = server.body;

        const op =
          server.body?.initial_long_tp_operator ||
          server.body?.cancel_replace_plan?.initial_long_tp_operator ||
          server.body?.cancel_replace_plan ||
          {};
        step.amendment_routing = {
          hedge_action: "initial_long_tp",
          handler_success: server.body?.success ?? server.body?.ok,
          operator: op,
          skipped: Boolean(op.skipped || server.body?.cancel_replace_plan?.skipped),
          reason: op.reason || server.body?.reason,
          actual_exchange_writes: op.actual_exchange_writes ?? server.body?.cancel_replace_plan?.actual_exchange_writes,
          exchange_succeeded: op.exchange_succeeded ?? server.body?.cancel_replace_plan?.exchange_succeeded,
        };

        const settle = await waitLifecycleSettle(h.base, 0, tsBefore);
        const exAfter = await getJson(h.base, "/api/research/e2e/exchange-stats");
        const newStops = (exAfter.trading_stops || []).slice(stopsBeforeLen);
        step.mock_exchange = {
          trading_stop_count_before: tsBefore,
          trading_stop_count_after: Number(exAfter.stats?.trading_stop || 0),
          trading_stop_delta_this_step: Number(exAfter.stats?.trading_stop || 0) - tsBefore,
          new_trading_stop_rows: newStops,
          lifecycle_settled: settle.settled,
        };

        const leg = await getJson(h.base, "/api/research/e2e/tg26/initial-long-tp-leg");
        step.persisted = {
          confirmation_status: leg.confirmation_status,
          exchange_confirmed_price: leg.exchange_confirmed_price,
          requested_normalized_price: leg.requested_normalized_price,
          applied_exit_revision: leg.applied_exit_revision,
        };
        const status = await getJson(h.base, `/api/research/hlm/status?symbol=${sym}`);
        const legStatus = status.exit_orders?.legs?.long_tp || {};
        step.persisted.order_id =
          legStatus.exchange_order_id || legStatus.order_id || legStatus.confirmed_order_id || null;

        step.final_chart = await chartLinePrice(pane, tpDid);
        step.confirmed_exchange_price =
          step.mock_exchange.new_trading_stop_rows.slice(-1)[0]?.takeProfit ||
          leg.exchange_confirmed_price ||
          null;

        const isDup = step.duplicate_repeat === true;
        step.pass_amendment = isDup
          ? step.amendment_routing.reason === "trigger_unchanged" &&
            step.mock_exchange.trading_stop_delta_this_step === 0
          : step.mock_exchange.trading_stop_delta_this_step >= 1 &&
            String(step.confirmed_exchange_price) === step.requested_price_rounded;

        prevConfirmed = leg.exchange_confirmed_price || step.confirmed_exchange_price || prevConfirmed;
        report.drags.push(step);
        await sleep(300);
      }
    } finally {
      await browser.close();
    }

    const exF = await getJson(h.base, "/api/research/e2e/exchange-stats");
    report.trading_stop_total_delta = Number(exF.stats?.trading_stop || 0) - ts0;
    report.distinct_amendment_steps = report.drags.filter(
      (d) => d.mock_exchange.trading_stop_delta_this_step >= 1
    ).length;
    const amendDrags = report.drags.filter((d) => !d.duplicate_repeat);
    const dupDrag = report.drags.find((d) => d.duplicate_repeat);
    report.verdict =
      report.distinct_amendment_steps === 3 &&
      amendDrags.every((d) => d.pass_amendment) &&
      dupDrag?.pass_amendment === true
        ? "PASS"
        : "BLOCKED";
    report.accepted_drags_legacy_metric = report.drags.filter(
      (d) => d.post_response_status < 400 && d.post_response_body?.ok !== false
    ).length;
  } catch (err) {
    report.error = String(err);
    report.py_err_tail = h.pyErr().slice(-2500);
    report.verdict = "BLOCKED";
  } finally {
    h.stop();
    fs.writeFileSync(outPath, JSON.stringify(report, null, 2));
    console.log(JSON.stringify({ verdict: report.verdict, outPath, drags: report.drags?.length }, null, 2));
    process.exitCode = report.verdict === "PASS" ? 0 : 1;
  }
}

main();