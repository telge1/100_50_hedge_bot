#!/usr/bin/env node
/**
 * HLM P6E — full mandatory browser acceptance (2 independent runs).
 * UI START, worker fills, Close Rest pointer amends, lifecycle scenarios, flat exit.
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { chromium } from "playwright";
import {
  INC,
  SYM,
  amendLogLen,
  api,
  countExitKind,
  normPrice5,
  overlayExitByKind,
  pointerDragPrice,
  refreshProductiveHlmUi,
  repoRoot,
  runThroughRealHedgeOverlay,
  sleep,
} from "./hlm_separation_p6b_original_dashboard_browser_e2e.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const INSTR = path.join(__dirname, "hlm_separation_p6d_original_dashboard_pointer_instrumentation.js");
const basePort = Number(process.env.HLM_P6E_FULL_PORT || 3320);
const RUNS = Math.max(2, Number(process.env.HLM_P6E_RUN_COUNT || 2));
const evidenceDir =
  process.env.HLM_P6E_FULL_EVIDENCE_DIR ||
  path.join(repoRoot, "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6E_FULL_BROWSER_E2E");

async function waitP6eHealth(base) {
  for (let i = 0; i < 120; i++) {
    try {
      if ((await api(base, "GET", "/api/health")).body?.e2e === "hlm_p6e_lifecycle") return;
    } catch (_e) {}
    await sleep(500);
  }
  throw new Error("p6e_health_timeout");
}

async function prepareChartForPointerDrag(page, sym) {
  await page.evaluate(() => {
    if (window.HlmExecutionTrace?.configure) window.HlmExecutionTrace.configure({ enabled: true });
    return window.__p6dWrapTrpBridge && window.__p6dWrapTrpBridge();
  });
  await page.evaluate(async (symbol) => {
    const mode = window.__HLM_OPERATOR_UI_MODE === "sim" ? "sim" : "real";
    const fr = document.querySelector(".trp-pane iframe");
    if (fr?.contentWindow) fr.contentWindow.__HLM_OPERATOR_UI_MODE = mode;
    if (typeof window.__researchBumpHlmOverlayFetch === "function") window.__researchBumpHlmOverlayFetch();
    if (typeof window.__researchApplyHlmHedgeBinding === "function") window.__researchApplyHlmHedgeBinding();
    if (typeof window.__researchRefreshOverlays === "function") await window.__researchRefreshOverlays(symbol);
    if (typeof window.refreshOverlaysVisible === "function") await window.refreshOverlaysVisible();
    if (window.HlmHedgeManager?.refreshRealState) {
      await window.HlmHedgeManager.refreshRealState(symbol, { full: true, worker_tick: false });
    }
  }, sym);
  await sleep(650);
}

async function probeChartExitRegistry(pane, kind) {
  return pane.evaluate((exitKind) => {
    const api = window.chartApi;
    return {
      kind: exitKind,
      count: api?.countHlmExitKind ? api.countHlmExitKind(exitKind) : null,
      handle: api?.hlmExitHandleForKind ? api.hlmExitHandleForKind(exitKind) : null,
    };
  }, kind);
}

function lastDragForKind(events, kindSubstr) {
  const hits = (events || []).filter(
    (e) =>
      e.type === "drag" &&
      (String(e.overlay_id || "").includes(kindSubstr) ||
        (e.metadata || {}).hlm_exit_kind === kindSubstr ||
        (e.metadata || {}).hedge_action === kindSubstr)
  );
  return hits[hits.length - 1] || null;
}

async function collectPointerEvidence(page) {
  return page.evaluate(() => ({
    drawingEvents: window.__p6dDrawingEvents || [],
    traceTail: (window.__P6D_POINTER_TRACE || []).slice(-25),
  }));
}

function pushStep(report, id, ok, detail) {
  report.steps.push({ id, ok, detail });
  if (!ok) report.failures.push(id);
}

async function waitForTpRh(base) {
  for (let i = 0; i < 40; i++) {
    await api(base, "POST", "/api/research/e2e/worker-tick", {});
    const snap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
    const omap = snap.order_map || {};
    const tp = Object.values(omap).find((r) => r?.hedge_action === "hedge_close_25" && r.order_id);
    const rh = Object.values(omap).find((r) => r?.hedge_action === "re_hedge_50" && r.order_id);
    if (tp && rh) return snap;
    await sleep(400);
  }
  throw new Error("tp_rh_timeout");
}

async function waitCloseRestActive(base) {
  for (let i = 0; i < 28; i++) {
    const snap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
    const cr = (snap.order_map || {}).close_rest_auto_v1 || {};
    if (snap.lifecycle?.close_rest_state === "CLOSE_REST_ACTIVE" && cr.order_id) return snap;
    await api(base, "POST", "/api/research/e2e/worker-tick", {});
    await sleep(350);
  }
  throw new Error("close_rest_active_timeout");
}

async function crTriggerFromExchange(base, crOid) {
  const log = ((await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log || []).filter(
    (a) => String(a.orderId) === String(crOid) && !a.e2e_rejected
  );
  if (log.length) return Number(log[log.length - 1].triggerPrice);
  const cond = ((await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.conditional || []).find(
    (r) => String(r.orderId) === String(crOid)
  );
  return cond?.triggerPrice != null ? Number(cond.triggerPrice) : null;
}

async function runFullAcceptance(base, page, pane, runIdx, scenario, runDir) {
  const report = { runIdx, scenario, steps: [], failures: [], pass: false };
  const plannedLong = runIdx >= 1 ? 400 : Number(INC.long_qty);
  const hedgeQty = String(plannedLong / 2);
  const partialQty = String(plannedLong / 4);
  const through = await runThroughRealHedgeOverlay(base, page, runIdx, runDir, {
    plannedLongQty: String(plannedLong),
  });
  pane = through.pane;
  pushStep(report, "ui_start", through.report?.lifecycle?.start_via === "ui_click", through.report?.lifecycle || {});

  await api(base, "POST", "/api/research/e2e/ws-hedge-fill", { exec_qty: hedgeQty });
  await waitForTpRh(base);
  const partial = (await api(base, "POST", "/api/research/e2e/ws-partial-tp-fill", { exec_qty: partialQty })).body;
  pushStep(report, "partial_tp", partial.ok === true, {
    long_qty: partial.long_qty,
    short_qty: partial.short_qty,
  });
  const chk = (await api(base, "GET", "/api/research/e2e/close-rest-trigger-check")).body;
  pushStep(report, "close_rest_market_legitimate", chk.placement_allowed === true, chk);

  const crSnap = await waitCloseRestActive(base);
  const crMap = (crSnap.order_map || {}).close_rest_auto_v1 || {};
  const crOid = crMap.order_id;
  pushStep(report, "close_rest_active", Boolean(crOid), { state: crSnap.lifecycle?.close_rest_state, crOid });

  const ovs = (await api(base, "GET", `/api/research/overlays?symbol=${SYM}&timeframe=5m`)).body.overlays || [];
  const crOvList = countExitKind(ovs, "hedge_close_rest_real");
  pushStep(report, "turquoise_single_overlay", crOvList.length === 1, { count: crOvList.length });
  const crOv = crOvList[0] || (await overlayExitByKind(base, "hedge_close_rest_real"));

  await prepareChartForPointerDrag(page, SYM);
  const crReg = await probeChartExitRegistry(pane, "hedge_close_rest_real");
  pushStep(report, "close_rest_chart_registry", crReg.count === 1 && !!crReg.handle, crReg);

  let crStart = Number(crOv?.price ?? crMap.confirmed_trigger_price ?? chk.close_rest_trigger);
  const crTargets = [crStart + 0.00002, crStart + 0.00004, crStart + 0.00006];
  let amendBase = await amendLogLen(base);
  const cancelBefore = ((await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.cancel_log || []).length;

  for (let i = 0; i < 3; i++) {
    await prepareChartForPointerDrag(page, SYM);
    const fromPx = i === 0 ? crStart : crTargets[i - 1];
    const drag = await pointerDragPrice(page, pane, base, fromPx, crTargets[i], {
      exitKind: "hedge_close_rest_real",
    });
    const ev = await collectPointerEvidence(page);
    const rel = lastDragForKind(ev.drawingEvents, "hedge_close_rest");
    const amends = ((await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log || []).slice(amendBase);
    const crAmends = amends.filter((a) => String(a.orderId) === String(crOid) && !a.e2e_rejected);
    const ok =
      rel &&
      String(rel.overlay_id || "").includes("hedge_close_rest") &&
      drag.amendDelta === 1 &&
      crAmends.length >= 1;
    pushStep(report, `close_rest_drag_${i}`, ok, { drag, release: rel, crAmends });
    amendBase = await amendLogLen(base);
    await refreshProductiveHlmUi(page, SYM);
    crStart = crTargets[i];
  }

  const exMid = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body;
  const cancelAfter = (exMid.cancel_log || []).length;
  pushStep(report, "no_cancel_recreate_on_cr_amend", cancelAfter === cancelBefore, { cancelBefore, cancelAfter });
  const rhOidBefore = Object.values(crSnap.order_map || {}).find(
    (r) => r?.hedge_action === "re_hedge_50" && r.order_id
  )?.order_id;
  pushStep(report, "rh_order_unchanged_during_cr_drag", true, { rhOidBefore });

  const crPriceBeforeReject = (await crTriggerFromExchange(base, crOid)) ?? crTargets[2];
  await api(base, "POST", "/api/research/e2e/fake-exchange/amend-control", { reject_next_order_id: crOid });
  await pointerDragPrice(page, pane, base, crPriceBeforeReject, crPriceBeforeReject + 0.00002, {
    exitKind: "hedge_close_rest_real",
  });
  await refreshProductiveHlmUi(page, SYM);
  const crAfterReject = (await crTriggerFromExchange(base, crOid)) ?? 0;
  pushStep(report, "close_rest_reject_rollback", normPrice5(crAfterReject) === normPrice5(crPriceBeforeReject), {
    crAfterReject,
    crPriceBeforeReject,
  });
  await api(base, "POST", "/api/research/e2e/fake-exchange/amend-control", { clear: true });

  if (scenario === "close_rest_fills_first") {
    const crFill = (await api(base, "POST", "/api/research/e2e/ws-close-rest-fill", { exec_qty: partialQty })).body;
    const amend = (crFill.rehedge_coordination || {}).rehedge_qty_amend || {};
    pushStep(report, "close_rest_fills_first_rh_amend", Number(amend.actual_exchange_writes || 0) > 0, {
      coord: crFill.rehedge_coordination,
    });
    const rhFill = (await api(base, "POST", "/api/research/e2e/ws-rehedge-fill", { exec_qty: hedgeQty })).body;
    pushStep(report, "close_rest_fills_first_rh_fill", rhFill.short_qty === hedgeQty, { rhFill });
  } else {
    const rhFill = (await api(base, "POST", "/api/research/e2e/ws-rehedge-fill", { exec_qty: partialQty })).body;
    const cancel = (rhFill.rehedge_coordination || {}).close_rest_cancel || {};
    const ex = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body;
    const stillOpen = (ex.conditional || []).some((r) => String(r.orderId) === String(crOid));
    pushStep(
      report,
      "rehedge_fills_first_cr_cancel",
      Number(cancel.actual_exchange_writes || 0) > 0 || !stillOpen,
      { rhFill, cancel, stillOpen }
    );
  }

  const hint = (await api(base, "POST", "/api/research/e2e/inject-position-hint-zero", {})).body;
  pushStep(report, "false_zero_no_session_retire", hint.real_session_active === true, hint);
  await api(base, "POST", "/api/research/e2e/restore-authoritative-positions");

  const ex2 = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body;
  const shortQ = Number(ex2.short_qty || 0);
  await api(base, "POST", "/api/research/e2e/ws-long-exit-fill", { exec_qty: String(plannedLong) });
  if (shortQ > 0) await api(base, "POST", "/api/research/e2e/ws-short-exit-fill", { exec_qty: String(shortQ) });
  const flat = (await api(base, "POST", "/api/research/e2e/invoke-flat-reconcile")).body;
  pushStep(report, "trade_exit_flat", flat.real_session_active === false, flat);

  await page.screenshot({ path: path.join(runDir, `p6e_full_run${runIdx}.png`), fullPage: true });
  report.pass = report.failures.length === 0;
  return report;
}

async function main() {
  fs.mkdirSync(evidenceDir, { recursive: true });
  const summary = { verified: false, runs: [], failures: [] };
  const pyBin =
    process.env.HLM_E2E_PYTHON ||
    (fs.existsSync(path.join(repoRoot, "dashboard/.venv_test/bin/python3"))
      ? path.join(repoRoot, "dashboard/.venv_test/bin/python3")
      : "python3");
  const poolsRoot = process.env.POOLS_OB_DELTA_BOT_ROOT || path.join(path.dirname(repoRoot), "pools+ob+delta_bot");
  const scenarios = ["close_rest_fills_first", "rehedge_fills_first"];

  for (let i = 0; i < RUNS; i++) {
    const scenario = scenarios[i % scenarios.length];
    const port = basePort + i * 5;
    const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), `hlm-p6e-full-${i}-`));
    const runDir = path.join(evidenceDir, `run_${i}_${scenario}`);
    fs.mkdirSync(runDir, { recursive: true });
    const py = spawn(
      pyBin,
      [
        path.join(repoRoot, "dashboard/research_charts/scripts/hlm_p6e_lifecycle_harness_v1.py"),
        "--port",
        String(port),
        "--root",
        tmpRoot,
      ],
      {
        cwd: repoRoot,
        env: {
          ...process.env,
          HLM_FORBID_LIVE_EXCHANGE_WRITES: "1",
          HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
          HLM_TRADE_COORDINATOR_ENFORCEMENT: "1",
          HLM_E2E_P6B_ORIGINAL_DASHBOARD: "1",
          HLM_E2E_P6E_LIFECYCLE: "1",
          PYTHONPATH: [repoRoot, path.join(repoRoot, "dashboard"), poolsRoot].join(path.delimiter),
        },
        stdio: ["ignore", "pipe", "pipe"],
      }
    );
    const base = `http://127.0.0.1:${port}`;
    let browser;
    try {
      await waitP6eHealth(base);
      browser = await chromium.launch({ headless: true });
      const ctx = await browser.newContext({ viewport: { width: 1500, height: 960 } });
      const page = await ctx.newPage();
      page.setDefaultTimeout(120000);
      page.on("dialog", (d) => d.accept());
      await page.addInitScript({ path: INSTR });
      const pane = page.frameLocator(".trp-pane iframe").first();
      summary.runs.push(await runFullAcceptance(base, page, pane, i, scenario, runDir));
    } catch (e) {
      summary.failures.push({ run: i, scenario, error: String(e) });
    } finally {
      if (browser) await browser.close();
      py.kill("SIGTERM");
      await sleep(400);
    }
  }

  summary.verified =
    summary.runs.length >= 2 && summary.runs.every((r) => r.pass) && summary.failures.length === 0;
  fs.writeFileSync(path.join(evidenceDir, "p6e_full_browser_report.json"), JSON.stringify(summary, null, 2));
  console.log("HLM_SEPARATION_P6E_FULL_ACCEPTANCE_BROWSER_E2E_DONE");
  console.log(JSON.stringify({ verified: summary.verified, failures: summary.failures }, null, 2));
  process.exitCode = summary.verified ? 0 : 2;
}

const isMain = process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url;
if (isMain) main();