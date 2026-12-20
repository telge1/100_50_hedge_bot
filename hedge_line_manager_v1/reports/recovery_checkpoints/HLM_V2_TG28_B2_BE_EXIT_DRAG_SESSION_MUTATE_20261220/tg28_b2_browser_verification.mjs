#!/usr/bin/env node
/** TG28-B2 final browser verification — candidate 77205877, mock exchange, operator-workflow bridge routing. */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const checkpointDir = path.resolve(
  repoRootFromHere(__dirname),
  "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG28_B2_BE_EXIT_DRAG_SESSION_MUTATE_20261220"
);

function repoRootFromHere(startDir) {
  let d = startDir;
  for (let i = 0; i < 10; i++) {
    const harnessProbe = path.join(d, "dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py");
    if (fs.existsSync(harnessProbe)) return d;
    const parent = path.dirname(d);
    if (parent === d) break;
    d = parent;
  }
  throw new Error("repo_root_not_found_from:" + startDir);
}

const repoRoot = repoRootFromHere(__dirname);
const harness = path.join(repoRoot, "dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py");
const evidencePath = path.join(checkpointDir, "BROWSER_VERIFICATION_EVIDENCE.json");
const sym = "DOGEUSDT";
const setupId = process.env.HLM_E2E_REGISTRY_SETUP || "hlm-tg28b2-browser-final";
const candidate = process.env.TG28_B2_CANDIDATE_SHA || "77205877";
const port = Number(process.env.TG28_B2_E2E_PORT || 3240);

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
  return { status: r.status, body: await r.json().catch(() => ({})) };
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

function makeCandles(n = 90, mid = 0.0489) {
  const candles = [];
  const baseTs = 1733000000;
  for (let i = 0; i < n; i++) {
    const t = baseTs + i * 300;
    const p = mid + Math.sin(i / 12) * 0.0008;
    candles.push({ time: t, open: p - 0.0002, high: p + 0.0012, low: p - 0.0012, close: p });
  }
  return candles;
}

function fmt5(px) {
  return Number(px).toFixed(5);
}

function startHarness(port, extraEnv = {}) {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), `hlm-tg28b2-${port}-`));
  const pyBin =
    process.env.HLM_E2E_PYTHON ||
    (fs.existsSync(path.join(repoRoot, "dashboard/.venv_test/bin/python3"))
      ? path.join(repoRoot, "dashboard/.venv_test/bin/python3")
      : fs.existsSync(path.join(repoRoot, "dashboard/.venv/bin/python3"))
        ? path.join(repoRoot, "dashboard/.venv/bin/python3")
        : "python3");
  const poolsRootDev =
    process.env.HLM_DEV_POOLS_ROOT ||
    (fs.existsSync("/home/telgenbuescher/projects/orders_hlm_dev")
      ? "/home/telgenbuescher/projects/orders_hlm_dev"
      : "");
  const poolsRoot = process.env.POOLS_OB_DELTA_BOT_ROOT || path.join(path.dirname(repoRoot), "pools+ob+delta_bot");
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
      HLM_EXIT_ORDERS_DRY: "0",
      HLM_LIVE_REAL_WRITES: "1",
      HLM_LIVE_USER_REAL_ARMED: "1",
      HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
      HLM_FORBID_LIVE_EXCHANGE_WRITES: "0",
      PYTHONPATH: pyPath,
      ...extraEnv,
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
      } catch {
        /* ignore */
      }
    },
  };
}

async function syncPreviewFromApi(page, base) {
  await page.evaluate(async () => {
    const r = await fetch("/api/research/hlm/live/preview?symbol=DOGEUSDT&finalize=light");
    const j = await r.json().catch(() => ({}));
    const preview = j.preview || j;
    if (window.HlmHedgeManager?.renderLivePreviewState) {
      window.HlmHedgeManager.renderLivePreviewState({
        preview,
        validation: j.validation || { valid: true },
      });
    }
    if (window.__e2eLiveFlags && preview.revision != null) {
      window.__e2eLiveFlags.revision = preview.revision;
    }
    if (window.__e2eRefreshPaneOverlays) {
      await window.__e2eRefreshPaneOverlays("DOGEUSDT");
    }
  });
}

async function readStatus(base) {
  const st = await getJson(base, `/api/research/hlm/status?symbol=${sym}`);
  return st.body || {};
}

async function readExchangeTail(base) {
  const ex = await getJson(base, "/api/research/e2e/exchange-stats");
  const stops = ex.body?.trading_stops || [];
  return { stats: ex.body?.stats || {}, last_stop: stops[stops.length - 1] || null };
}

async function overlayPrice(pane, oid) {
  return pane.evaluate((overlayId) => {
    const ov = window.chartApi?.getOverlay && window.chartApi.getOverlay(overlayId);
    return ov
      ? {
          price: ov.price,
          draggable: ov.metadata?.draggable,
          drag_handler: ov.metadata?.drag_handler,
          hlm_exit_kind: ov.metadata?.hlm_exit_kind,
        }
      : null;
  }, oid);
}

async function userDrawingPrice(pane, oid) {
  return pane.evaluate((overlayId) => {
    const ov = window.chartApi?.getOverlay && window.chartApi.getOverlay(overlayId);
    return ov ? { price: ov.price, hedge_action: ov.metadata?.hedge_action } : null;
  }, oid);
}

async function openOperatorPane(base) {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  await page.goto(`${base}/e2e/operator-workflow`, { waitUntil: "load", timeout: 60000 });
  await page.waitForFunction(() => window.HlmHedgeManager && window.__e2eLiveFlags, null, { timeout: 45000 });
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

function startConcurrentPolling(base) {
  return setInterval(() => {
    void fetch(`${base}/api/research/hlm/live/preview?symbol=${sym}&finalize=light`).catch(() => {});
    void fetch(`${base}/api/research/hlm/status?symbol=${sym}`).catch(() => {});
  }, 280);
}

async function waitLastHandler(base, timeoutMs = 8000) {
  const t0 = Date.now();
  let last = null;
  while (Date.now() - t0 < timeoutMs) {
    const h = await getJson(base, "/api/research/e2e/last-drag-handler");
    if (h.body?.result) last = h.body.result;
    if (last) return last;
    await sleep(120);
  }
  return last;
}

async function runInitialTpSeries(base, page, pane, tpDid, startPx) {
  const oid = `${tpDid}:line`;
  const steps = [];
  let px = startPx;
  for (let i = 0; i < 3; i++) {
    px += 0.00005;
    const ptr = await pane.evaluate(
      ({ overlayId, price }) => {
        if (!window.chartApi?.simulateUserDrawingDragRelease) {
          return { ok: false, reason: "sim_missing" };
        }
        if (window.chartApi.simulateHlmExitPointerDown) {
          window.chartApi.simulateHlmExitPointerDown(overlayId);
        }
        return window.chartApi.simulateUserDrawingDragRelease(overlayId, price);
      },
      { overlayId: oid, price: px }
    );
    await sleep(700);
    const handler = await waitLastHandler(base);
    const leg = await getJson(base, "/api/research/e2e/tg26/initial-long-tp-leg");
    const ex = await readExchangeTail(base);
    const chart = await userDrawingPrice(pane, oid);
    const preview = await getJson(base, `/api/research/hlm/live/preview?symbol=${sym}&finalize=light`);
    const stratPx = (preview.body?.preview || preview.body)?.strategy?.initial_long_tp_price;
    steps.push({
      index: i + 1,
      requested_price: fmt5(px),
      pointer: ptr,
      handler_success: handler?.success,
      operator: handler?.initial_long_tp_operator || handler?.cancel_replace_plan?.initial_long_tp_operator,
      session_leg: leg.body,
      exchange_last: ex.last_stop,
      chart,
      strategy_price: stratPx,
    });
    if (ptr?.ok === false) throw new Error(`initial_tp_pointer_fail:${JSON.stringify(ptr)}`);
    const op = steps[steps.length - 1].operator || {};
    if (handler?.success === false && !op.exchange_succeeded) {
      throw new Error(`initial_tp_handler_fail:${JSON.stringify(handler)}`);
    }
    await syncPreviewFromApi(page, base);
  }
  return steps;
}

async function runBeLegSeries(base, page, pane, overlayId, leg, startPx, step, otherLegPriceBefore) {
  const steps = [];
  let px = startPx;
  for (let i = 0; i < 3; i++) {
    px += step;
    const ptr = await pane.evaluate(
      ({ oid, p, legName }) => {
        if (!window.chartApi?.simulateHlmExitDragRelease) return { ok: false, reason: "sim_missing" };
        return window.chartApi.simulateHlmExitDragRelease(oid, p);
      },
      { oid: overlayId, p: px, legName: leg }
    );
    await sleep(750);
    const handler = await waitLastHandler(base);
    const st = await readStatus(base);
    const legs = st.exit_orders?.legs || {};
    const ex = await readExchangeTail(base);
    const chart = await overlayPrice(pane, overlayId);
    const other = leg === "long_tp" ? legs.short_sl : legs.long_tp;
    steps.push({
      index: i + 1,
      leg,
      requested_price: fmt5(px),
      pointer: ptr,
      handler_success: handler?.success,
      real_exit_drag: handler?.real_exit_drag,
      exit_orders_leg: legs[leg],
      other_leg_unchanged:
        otherLegPriceBefore != null
          ? String(other?.confirmed_price || other?.exchange_confirmed_price || "") === String(otherLegPriceBefore)
          : true,
      exchange_last: ex.last_stop,
      chart,
      state_revision: handler?.real_exit_drag?.state_revision,
    });
    if (ptr?.ok === false) throw new Error(`${leg}_pointer_fail:${JSON.stringify(ptr)}`);
    if (!handler?.success || !handler?.real_exit_drag?.ok) {
      throw new Error(`${leg}_handler_fail:${JSON.stringify(handler)}`);
    }
    await syncPreviewFromApi(page, base);
  }
  return steps;
}

async function runPartialTpSmoke(base, page, pane) {
  const seed = await postJson(base, "/api/research/e2e/seed-canonical-p1hfg-exits", {});
  if (!seed.body?.ok) return { ok: false, error: seed.body };
  await syncPreviewFromApi(page, base);
  const ovId = seed.body.partial_tp_overlay_id;
  if (!ovId) return { ok: false, error: "no_partial_tp_overlay" };
  const ptr = await pane.evaluate(
    ({ oid, p }) => window.chartApi.simulateHlmExitDragRelease(oid, p),
    { oid: ovId, p: 0.0512 }
  );
  await sleep(800);
  const handler = await waitLastHandler(base);
  return {
    ok: Boolean(handler?.success),
    pointer: ptr,
    handler,
    note: "promoted partial_tp overlay — same exit chart_event path as production",
  };
}

async function runExchangeBlockRollback(base, page, pane, overlayId) {
  const before = await overlayPrice(pane, overlayId);
  const beforePx = before?.price;
  const h = await getJson(base, "/api/research/e2e/last-drag-handler");
  await pane.evaluate(
    ({ oid, p }) => window.chartApi.simulateHlmExitDragRelease(oid, p),
    { oid: overlayId, p: Number(beforePx || 0.0486) + 0.00012 }
  );
  await sleep(600);
  const handler = await waitLastHandler(base);
  return {
    ok: handler?.success === false || handler?.real_exit_drag?.ok === false,
    handler,
    chart_after: await overlayPrice(pane, overlayId),
    note: "uses live drag when exchange path blocked via disarmed harness instance (see rollback_armed test)",
  };
}

async function main() {
  const report = {
    protocol: { global: "V1.0.2", hlm: "V5", mode: "CONTROLLED" },
    candidate_sha: candidate,
    git_head: null,
    started_at: new Date().toISOString(),
    verdict: "BLOCKED",
    blockers: [],
    suites: {},
  };

  try {
    const head = fs.readFileSync(path.join(repoRoot, ".git/HEAD"), "utf8");
    report.git_head = head.trim();
  } catch {
    /* optional */
  }

  const h = startHarness(port);
  let poll = null;
  try {
    await waitHealth(h.base);
    poll = startConcurrentPolling(h.base);
    const { browser, page, pane } = await openOperatorPane(h.base);

    const seedItp = await postJson(h.base, "/api/research/e2e/seed-tg26-integrated", { phase: "initial_long_tp" });
    if (!seedItp.body?.ok) throw new Error(`seed_initial:${JSON.stringify(seedItp.body)}`);
    await syncPreviewFromApi(page, h.base);
    const itpStart = Number(seedItp.body.chart_line_unified?.trigger_price_exchange || 0.05019);
    report.suites.initial_long_tp = {
      drags: await runInitialTpSeries(h.base, page, pane, seedItp.body.initial_tp_drawing_id, itpStart),
    };

    const seedBe = await postJson(h.base, "/api/research/e2e/seed-tg26-integrated", { phase: "be_exits" });
    if (!seedBe.body?.ok) throw new Error(`seed_be:${JSON.stringify(seedBe.body)}`);
    await syncPreviewFromApi(page, h.base);
    const st0 = await readStatus(h.base);
    const otherShort = st0.exit_orders?.legs?.short_sl?.confirmed_price;
    const otherLong = st0.exit_orders?.legs?.long_tp?.confirmed_price;
    report.suites.be_long_tp = {
      drags: await runBeLegSeries(
        h.base,
        page,
        pane,
        seedBe.body.long_tp_overlay_id,
        "long_tp",
        0.0486,
        0.00005,
        otherShort
      ),
    };
    report.suites.be_short_sl = {
      drags: await runBeLegSeries(
        h.base,
        page,
        pane,
        seedBe.body.short_sl_overlay_id,
        "short_sl",
        0.04858,
        -0.00005,
        otherLong
      ),
    };

    report.suites.partial_tp_reference = await runPartialTpSmoke(h.base, page, pane);

    await browser.close();

    h.stop();
    await sleep(400);
    const hBlocked = startHarness(port + 1, { HLM_FORBID_LIVE_EXCHANGE_WRITES: "1", HLM_LIVE_USER_REAL_ARMED: "0" });
    await waitHealth(hBlocked.base);
    const seedRb = await postJson(hBlocked.base, "/api/research/e2e/seed-tg26-integrated", { phase: "be_exits" });
    const br = await openOperatorPane(hBlocked.base);
    await syncPreviewFromApi(br.page, hBlocked.base);
    report.suites.exchange_block_rollback = await runExchangeBlockRollback(
      hBlocked.base,
      br.page,
      br.pane,
      seedRb.body.long_tp_overlay_id
    );
    await br.browser.close();
    hBlocked.stop();

    const allDragOk =
      report.suites.initial_long_tp?.drags?.length === 3 &&
      report.suites.be_long_tp?.drags?.length === 3 &&
      report.suites.be_short_sl?.drags?.length === 3 &&
      report.suites.partial_tp_reference?.ok;
    const rbOk = report.suites.exchange_block_rollback?.ok === true;
    report.verdict = allDragOk && rbOk ? "PASS" : "BLOCKED";
    if (!allDragOk) report.blockers.push("amend_series_incomplete_or_handler_failure");
    if (!rbOk) report.blockers.push("exchange_block_rollback_not_observed_in_browser");
  } catch (err) {
    report.error = String(err);
    report.py_err_tail = h.pyErr().slice(-3000);
    report.blockers.push(String(err));
    report.verdict = "BLOCKED";
  } finally {
    if (poll) clearInterval(poll);
    h.stop();
    report.finished_at = new Date().toISOString();
    fs.writeFileSync(evidencePath, JSON.stringify(report, null, 2));
    console.log(JSON.stringify({ verdict: report.verdict, evidencePath, blockers: report.blockers }, null, 2));
    process.exitCode = report.verdict === "PASS" ? 0 : 1;
  }
}

main();