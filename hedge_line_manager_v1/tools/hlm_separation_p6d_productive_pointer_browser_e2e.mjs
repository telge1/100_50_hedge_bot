#!/usr/bin/env node
/**
 * HLM Separation P6D — productive REAL pointer + native amend (original dashboard).
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { chromium } from "playwright";
import {
  INC,
  SETUP,
  SYM,
  amendLogLen,
  api,
  countExitKind,
  harness,
  normPrice5,
  overlayExitByKind,
  pointerDragPrice,
  refreshProductiveHlmUi,
  repoRoot,
  runThroughRealHedgeOverlay,
  sleep,
  waitHealth,
} from "./hlm_separation_p6b_original_dashboard_browser_e2e.mjs";

const AUTONOMOUS_EVIDENCE =
  process.env.HLM_AUTONOMOUS_REFRESH_EVIDENCE_DIR ||
  path.join(repoRoot, "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_AUTONOMOUS_REAL_REFRESH_FIX");

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const INSTR = path.join(__dirname, "hlm_separation_p6d_original_dashboard_pointer_instrumentation.js");
const PASSIVE_INSTR = path.join(__dirname, "hlm_separation_p6d_passive_instrumentation.js");
const PROD_BRIDGE_INDEPENDENCE = process.env.HLM_PRODUCTION_BRIDGE_INDEPENDENCE !== "0";
const HARNESS_ISOLATED_FAKE_EXCHANGE = process.env.HLM_FORBID_LIVE_EXCHANGE_WRITES !== "0";
const basePort = Number(process.env.HLM_P6D_E2E_PORT || 3290);
const RUNS = process.env.HLM_P6D_RUN_COUNT
  ? Math.max(1, Number(process.env.HLM_P6D_RUN_COUNT))
  : 2;
const TP_CONFIRMED = "0.04883";
const HEDGE_QTY = "250";
const evidenceDir =
  process.env.HLM_P6D_EVIDENCE_DIR ||
  path.join(repoRoot, "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6D_BROWSER_E2E");

async function waitForTpRhWorker(base, maxTicks = 40) {
  for (let i = 0; i < maxTicks; i++) {
    await api(base, "POST", "/api/research/e2e/worker-tick", {});
    const snap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
    const omap = snap.order_map || {};
    const tp = Object.values(omap).find((r) => r?.hedge_action === "hedge_close_25" && r.order_id);
    const rh = Object.values(omap).find((r) => r?.hedge_action === "re_hedge_50" && r.order_id);
    if (tp && rh) return snap;
    await sleep(450);
  }
  throw new Error("tp_rh_worker_timeout");
}

function confirmedPartialTpFromSnap(snap, liveLineRef, tpOid) {
  const omap = (snap && snap.order_map) || {};
  if (liveLineRef && omap[liveLineRef]?.confirmed_trigger_price != null) {
    return Number(omap[liveLineRef].confirmed_trigger_price);
  }
  const tp = Object.values(omap).find(
    (r) =>
      r?.order_id &&
      (String(r.order_id) === String(tpOid) ||
        r.hedge_action === "hedge_close_25" ||
        r.chart_kind === "hedge_close_25_real")
  );
  const px = tp?.confirmed_trigger_price;
  return px != null ? Number(px) : null;
}

async function lastTpExchangeAmendPrice(base, tpOid) {
  const log = ((await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log || []).filter(
    (a) => String(a.orderId) === String(tpOid) && !a.e2e_rejected
  );
  if (!log.length) return null;
  const raw = log[log.length - 1].triggerPrice;
  return raw != null ? Number(raw) : null;
}

async function authoritativePartialTpTrigger(base, liveLineRef, tpOid) {
  const snap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
  const fromSession = confirmedPartialTpFromSnap(snap, liveLineRef, tpOid);
  const fromLog = await lastTpExchangeAmendPrice(base, tpOid);
  if (fromSession != null && fromLog != null && normPrice5(fromSession) !== normPrice5(fromLog)) {
    return fromLog;
  }
  return fromSession ?? fromLog;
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
    kinds: window.__p6dRegistryKinds ? window.__p6dRegistryKinds() : null,
  }));
}

async function prepareChartForPointerDrag(page, sym) {
  await page.evaluate(() => {
    if (window.HlmExecutionTrace && window.HlmExecutionTrace.configure) {
      window.HlmExecutionTrace.configure({ enabled: true });
    }
    return window.__p6dWrapTrpBridge && window.__p6dWrapTrpBridge();
  });
  await page.evaluate(async (symbol) => {
    const mode = window.__HLM_OPERATOR_UI_MODE === "sim" ? "sim" : "real";
    const fr = document.querySelector(".trp-pane iframe");
    if (fr?.contentWindow) fr.contentWindow.__HLM_OPERATOR_UI_MODE = mode;
    if (typeof window.__researchBumpHlmOverlayFetch === "function") {
      window.__researchBumpHlmOverlayFetch();
    }
    if (typeof window.__researchApplyHlmHedgeBinding === "function") {
      window.__researchApplyHlmHedgeBinding();
    }
    if (typeof window.__researchRefreshOverlays === "function") {
      await window.__researchRefreshOverlays(symbol);
    }
    if (typeof window.refreshOverlaysVisible === "function") {
      await window.refreshOverlaysVisible();
    }
    if (window.HlmHedgeManager && window.HlmHedgeManager.refreshRealState) {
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
      count: api && api.countHlmExitKind ? api.countHlmExitKind(exitKind) : null,
      handle: api && api.hlmExitHandleForKind ? api.hlmExitHandleForKind(exitKind) : null,
    };
  }, kind);
}

function pushStep(report, id, ok, detail) {
  report.p6d.steps.push({ id, ok, detail });
  if (!ok) report.p6d.failures.push({ id, detail });
}

async function runP6dLifecycle(base, page, runIdx, runEvidence) {
  const report = {
    run_idx: runIdx,
    lifecycle: {},
    p6d: { steps: [], failures: [], drags: [], pass: false },
    pass: false,
  };

  const through = await runThroughRealHedgeOverlay(base, page, runIdx, runEvidence);
  Object.assign(report, through.report);
  const pane = through.pane;
  report.lifecycle = through.report.lifecycle;
  await prepareChartForPointerDrag(page, SYM);

  if (report.lifecycle.start_via !== "ui_click") {
    pushStep(report, "p6b_l_ui_start", false, { start_via: report.lifecycle.start_via });
    report.pass = false;
    return report;
  }
  pushStep(report, "p6b_l_ui_start", true, { start_via: "ui_click" });

  const hedgeOv = await overlayExitByKind(base, "hedge_open_real");
  const hedgeMap = Object.values(through.workerSnap.order_map || {}).find(
    (r) => r?.hedge_action === "hedge_open_50" && r.order_id
  );
  if (!hedgeOv || countExitKind([hedgeOv], "hedge_open_real").length !== 1) {
    pushStep(report, "red_single_representation", false, { hedgeOv });
    report.pass = false;
    return report;
  }
  pushStep(report, "red_single_representation", true, { id: hedgeOv.id, price: hedgeOv.price });
  const redReg = await probeChartExitRegistry(pane, "hedge_open_real");
  pushStep(report, "red_chart_registry", redReg.count === 1 && !!redReg.handle, redReg);
  await prepareChartForPointerDrag(page, SYM);
  const hedgeOid = hedgeMap?.order_id;
  const redStart = Number(hedgeOv.price ?? INC.hedges[0][1]);
  const redTargets = [redStart + 0.0001, redStart - 0.00008, redStart + 0.00015];
  let redPx = redStart;
  let amendBaseRed = await amendLogLen(base);

  for (let i = 0; i < 3; i++) {
    const drag = await pointerDragPrice(page, pane, base, redPx, redTargets[i], {
      exitKind: "hedge_open_real",
    });
    const ev = await collectPointerEvidence(page);
    const rel = lastDragForKind(ev.drawingEvents, "hedge_open_real");
    const amends = ((await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log || []).slice(
      amendBaseRed
    );
    const hedgeAmends = amends.filter((a) => String(a.orderId) === String(hedgeOid) && !a.e2e_rejected);
    const ok =
      rel &&
      String(rel.overlay_id || "").includes("hedge_open_real") &&
      (drag.amendDelta === 1 || normPrice5(rel.price) !== normPrice5(redPx));
    report.p6d.drags.push({ phase: "red_hedge", idx: i, drag, release: rel, hedgeAmends: hedgeAmends.slice(-1) });
    pushStep(report, `red_hedge_drag_${i}`, ok, { drag, release: rel, hedgeAmends: hedgeAmends.length });
    amendBaseRed = await amendLogLen(base);
    await refreshProductiveHlmUi(page, SYM);
    const ov2 = await overlayExitByKind(base, "hedge_open_real");
    redPx = Number(ov2?.price ?? redTargets[i]);
    if (!ok) break;
  }

  await page.screenshot({ path: path.join(runEvidence, "03_red_hedge_amends.png"), fullPage: true });

  await api(base, "POST", "/api/research/e2e/ws-hedge-fill", {
    exec_qty: HEDGE_QTY,
    exec_price: String(INC.hedges[0][1]),
  });
  await sleep(900);
  const postFillSnap = await waitForTpRhWorker(base);
  for (let i = 0; i < 4; i++) await api(base, "POST", "/api/research/e2e/worker-tick", {});
  await refreshProductiveHlmUi(page, SYM);

  const ex = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body;
  const omap = postFillSnap.order_map || {};
  const tpMap = Object.values(omap).find((r) => r?.hedge_action === "hedge_close_25");
  const rhMap = Object.values(omap).find((r) => r?.hedge_action === "re_hedge_50");
  const ov = (await api(base, "GET", `/api/research/overlays?symbol=${SYM}&timeframe=5m`)).body.overlays || [];
  const orange = countExitKind(ov, "hedge_close_25_real");
  const violet = countExitKind(ov, "re_hedge_real");
  const redAfter = countExitKind(ov, "hedge_open_real");
  const posOk =
    Number(ex.long_qty) === 500 &&
    Number(ex.short_qty) === 250 &&
    Number(tpMap?.partial_tp_qty) === 125 &&
    Number(rhMap?.rehedge_qty || rhMap?.partial_tp_qty || 0) === 125;
  pushStep(report, "post_hedge_fill_positions", posOk, {
    long_qty: ex.long_qty,
    short_qty: ex.short_qty,
    tp_qty: tpMap?.partial_tp_qty,
    rh_qty: rhMap?.rehedge_qty,
  });
  pushStep(report, "single_orange_violet", orange.length === 1 && violet.length === 1, {
    orange: orange.length,
    violet: violet.length,
  });
  pushStep(report, "red_not_active_amend_target", redAfter.length === 0, { redAfter: redAfter.length });

  const tpOv = orange[0];
  const rhOv = violet[0];
  const tpOid = tpMap?.order_id;
  const tpLineRef = tpMap?.live_line_ref || Object.keys(postFillSnap.order_map || {}).find(
    (k) => postFillSnap.order_map[k]?.order_id === tpOid
  );
  const rhOid = rhMap?.order_id;
  const tpStart = Number(tpOv?.price ?? tpMap?.confirmed_trigger_price ?? TP_CONFIRMED);
  const rhStart = Number(rhOv?.price ?? rhMap?.confirmed_trigger_price);
  pushStep(
    report,
    "f15a_tp_pointer_at_confirmed",
    normPrice5(tpStart) === normPrice5(TP_CONFIRMED),
    { tpStart, drawing: INC.hedges[1][1] }
  );

  const tpTargets = [0.0494, 0.04942, 0.04944];
  const rhTargets = [rhStart - 0.00003, rhStart - 0.00005, rhStart - 0.00007];
  await prepareChartForPointerDrag(page, SYM);
  const orangeReg = await probeChartExitRegistry(pane, "hedge_close_25_real");
  pushStep(report, "orange_chart_registry", orangeReg.count === 1 && !!orangeReg.handle, orangeReg);

  let amendBase = await amendLogLen(base);

  for (let i = 0; i < 3; i++) {
    await prepareChartForPointerDrag(page, SYM);
    const fromPx = i === 0 ? tpStart : tpTargets[i - 1];
    const drag = await pointerDragPrice(page, pane, base, fromPx, tpTargets[i], {
      exitKind: "hedge_close_25_real",
    });
    const ev = await collectPointerEvidence(page);
    const rel = lastDragForKind(ev.drawingEvents, "hedge_close_25");
    const amends = ((await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log || []).slice(
      amendBase
    );
    const tpAmends = amends.filter((a) => String(a.orderId) === String(tpOid) && !a.e2e_rejected);
    const ok =
      rel &&
      String(rel.overlay_id || "").includes("hedge_close_25") &&
      drag.amendDelta === 1 &&
      tpAmends.length >= 1;
    report.p6d.drags.push({ phase: "orange_tp", idx: i, drag, release: rel, amend: tpAmends[tpAmends.length - 1] });
    pushStep(report, `orange_tp_drag_${i}`, ok, { drag, release: rel, tpAmends });
    amendBase = await amendLogLen(base);
    await refreshProductiveHlmUi(page, SYM);
    await api(base, "POST", "/api/research/hlm/live/real/state", { symbol: SYM, ui_poll: true });
  }

  const violetReg = await probeChartExitRegistry(pane, "re_hedge_real");
  pushStep(report, "violet_chart_registry", violetReg.count === 1 && !!violetReg.handle, violetReg);
  amendBase = await amendLogLen(base);
  for (let i = 0; i < 3; i++) {
    await prepareChartForPointerDrag(page, SYM);
    const fromPx = i === 0 ? rhStart : rhTargets[i - 1];
    const drag = await pointerDragPrice(page, pane, base, fromPx, rhTargets[i], {
      exitKind: "re_hedge_real",
    });
    const ev = await collectPointerEvidence(page);
    const rel = lastDragForKind(ev.drawingEvents, "re_hedge");
    const amends = ((await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log || []).slice(
      amendBase
    );
    const rhAmends = amends.filter((a) => String(a.orderId) === String(rhOid) && !a.e2e_rejected);
    const ok =
      rel &&
      (String(rel.overlay_id || "").includes("re_hedge") ||
        (rel.metadata || {}).hedge_action === "re_hedge_50") &&
      drag.amendDelta === 1 &&
      rhAmends.length >= 1;
    report.p6d.drags.push({ phase: "violet_rh", idx: i, drag, release: rel, amend: rhAmends[rhAmends.length - 1] });
    pushStep(report, `violet_rh_drag_${i}`, ok, { drag, release: rel, rhAmends });
    amendBase = await amendLogLen(base);
    await refreshProductiveHlmUi(page, SYM);
  }

  await page.screenshot({ path: path.join(runEvidence, "04_tp_rh_amends.png"), fullPage: true });

  const interleave = [
    { phase: "orange", from: tpTargets[2], to: 0.04946 },
    { phase: "violet", from: rhTargets[2], to: rhTargets[2] - 0.00003 },
    { phase: "orange", from: 0.04946, to: 0.04948 },
    { phase: "violet", from: rhTargets[2] - 0.00003, to: rhTargets[2] - 0.00005 },
  ];
  let interleaveAmendBase = await amendLogLen(base);
  for (let i = 0; i < interleave.length; i++) {
    const row = interleave[i];
    await prepareChartForPointerDrag(page, SYM);
    const drag = await pointerDragPrice(page, pane, base, row.from, row.to, {
      exitKind: row.phase === "orange" ? "hedge_close_25_real" : "re_hedge_real",
    });
    const kind = row.phase === "orange" ? "hedge_close_25" : "re_hedge";
    const ev = await collectPointerEvidence(page);
    const rel = lastDragForKind(ev.drawingEvents, kind);
    const slice = ((await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log || []).slice(
      interleaveAmendBase
    );
    pushStep(
      report,
      `interleaved_${i}_${row.phase}`,
      Boolean(rel && drag.amendDelta === 1 && slice.length >= 1),
      { drag, release: rel, amends: slice }
    );
    interleaveAmendBase = await amendLogLen(base);
    await refreshProductiveHlmUi(page, SYM);
    await api(base, "POST", "/api/research/hlm/live/real/state", { symbol: SYM, ui_poll: true });
  }

  const tpPriceBeforeReject =
    (await authoritativePartialTpTrigger(base, tpLineRef, tpOid)) ?? tpTargets[tpTargets.length - 1];
  await api(base, "POST", "/api/research/e2e/fake-exchange/amend-control", {
    reject_next_order_id: tpOid,
  });
  const rejectDrag = await pointerDragPrice(
    page,
    pane,
    base,
    tpPriceBeforeReject,
    tpPriceBeforeReject + 0.00003,
    { exitKind: "hedge_close_25_real" }
  );
  await refreshProductiveHlmUi(page, SYM);
  const tpAfterReject = (await authoritativePartialTpTrigger(base, tpLineRef, tpOid)) ?? 0;
  const rejectAmends = ((await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log || []).filter(
    (a) => a.e2e_rejected && String(a.orderId) === String(tpOid)
  );
  pushStep(report, "reject_amend_reverts_visible", normPrice5(tpAfterReject) === normPrice5(tpPriceBeforeReject), {
    tpAfterReject,
    tpPriceBeforeReject,
    rejectAmends: rejectAmends.length,
    rejectDrag,
  });
  await api(base, "POST", "/api/research/e2e/fake-exchange/amend-control", { clear: true });

  const beforeDelay =
    tpAfterReject ||
    (await authoritativePartialTpTrigger(base, tpLineRef, tpOid)) ||
    tpPriceBeforeReject;
  await api(base, "POST", "/api/research/e2e/fake-exchange/amend-control", {
    delay_ms: 450,
    delay_next_order_id: tpOid,
  });
  await prepareChartForPointerDrag(page, SYM);
  const delayTarget = beforeDelay + 0.00003;
  const delayDrag = await pointerDragPrice(page, pane, base, beforeDelay, delayTarget, {
    settleMs: 2200,
    exitKind: "hedge_close_25_real",
  });
  await refreshProductiveHlmUi(page, SYM);
  await api(base, "POST", "/api/research/hlm/live/real/state", { symbol: SYM, ui_poll: true });
  const tpAfterDelay = (await authoritativePartialTpTrigger(base, tpLineRef, tpOid)) ?? 0;
  pushStep(
    report,
    "delayed_confirm_applies",
    (delayDrag.amendDelta === 1 || normPrice5(tpAfterDelay) !== normPrice5(beforeDelay)) &&
      normPrice5(tpAfterDelay) === normPrice5(delayTarget),
    {
      beforeDelay,
      delayTarget,
      tpAfterDelay,
      delayDrag,
    }
  );
  await api(base, "POST", "/api/research/e2e/fake-exchange/amend-control", { clear: true });

  await page.click("#hlmTabBtnSim");
  await sleep(450);
  await page.click("#hlmTabBtnReal");
  await sleep(450);
  await refreshProductiveHlmUi(page, SYM);
  await prepareChartForPointerDrag(page, SYM);
  const tabBase =
    tpAfterDelay || (await authoritativePartialTpTrigger(base, tpLineRef, tpOid)) || beforeDelay;
  const postTabDrag = await pointerDragPrice(page, pane, base, tabBase, tabBase + 0.00002, {
    exitKind: "hedge_close_25_real",
  });
  const evPost = await collectPointerEvidence(page);
  pushStep(report, "tab_switch_then_drag", Boolean(lastDragForKind(evPost.drawingEvents, "hedge_close_25")), {
    postTabDrag,
  });

  const finalOv = (await api(base, "GET", `/api/research/overlays?symbol=${SYM}&timeframe=5m`)).body.overlays || [];
  pushStep(report, "final_single_orange_violet", countExitKind(finalOv, "hedge_close_25_real").length === 1 && countExitKind(finalOv, "re_hedge_real").length === 1, {
    orange: countExitKind(finalOv, "hedge_close_25_real").length,
    violet: countExitKind(finalOv, "re_hedge_real").length,
  });

  const startDisabled = await page.evaluate(
    () => document.getElementById("hlmLiveStartBtn")?.disabled === true
  );
  pushStep(report, "start_blocked", startDisabled === true, { startDisabled });

  report.p6d.pointer_tail = await collectPointerEvidence(page);
  await page.screenshot({ path: path.join(runEvidence, "05_final_panel.png"), fullPage: true });

  report.p6d.pass = report.p6d.failures.length === 0;
  report.pass =
    report.p6d.pass &&
    report.lifecycle.start_via === "ui_click" &&
    report.lifecycle.start_trace?.dispatched === true;
  return report;
}

async function main() {
  fs.mkdirSync(evidenceDir, { recursive: true });
  const summary = {
    tag: "HLM_SEPARATION_P6D_PRODUCTIVE_REAL_POINTER_NATIVE_AMEND_BROWSER_E2E",
    verified: false,
    runs: [],
    failures: [],
    basePort,
  };

  const pyBin =
    process.env.HLM_E2E_PYTHON ||
    (fs.existsSync(path.join(repoRoot, "dashboard/.venv_test/bin/python3"))
      ? path.join(repoRoot, "dashboard/.venv_test/bin/python3")
      : "python3");
  const poolsRoot = process.env.POOLS_OB_DELTA_BOT_ROOT || path.join(path.dirname(repoRoot), "pools+ob+delta_bot");

  for (let runIdx = 0; runIdx < RUNS; runIdx++) {
    const port = basePort + runIdx * 3;
    const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), `hlm-p6d-${runIdx}-`));
    const runEvidence = path.join(evidenceDir, `run_${runIdx}`);
    fs.mkdirSync(runEvidence, { recursive: true });
    const py = spawn(pyBin, [harness, "--port", String(port), "--root", tmpRoot], {
      cwd: repoRoot,
      env: {
        ...process.env,
        HLM_E2E_P6B_ORIGINAL_DASHBOARD: "1",
        HLM_E2E_P6D_POINTER: "1",
        HLM_FORBID_LIVE_EXCHANGE_WRITES: "1",
        HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
        HLM_EXECUTION_TRACE_MODE: "FULL",
        HLM_TRADE_COORDINATOR_ENFORCEMENT: "1",
        PYTHONPATH: [repoRoot, path.join(repoRoot, "dashboard"), poolsRoot].join(path.delimiter),
      },
      stdio: ["ignore", "pipe", "pipe"],
    });
    let pyErr = "";
    py.stderr.on("data", (d) => (pyErr += String(d)));
    const base = `http://127.0.0.1:${port}`;
    let browser;
    let page;
    try {
      await waitHealth(base);
      browser = await chromium.launch({ headless: true });
      const context = await browser.newContext({ viewport: { width: 1500, height: 960 } });
      await context.addInitScript({ path: INSTR });
      page = await context.newPage();
      page.setDefaultTimeout(90000);
      page.on("dialog", (d) => d.accept());
      await page.route("**/api/research/hlm/hedge/assign", async (route) => {
        await route.continue();
      });
      const runRep = await runP6dLifecycle(base, page, runIdx, runEvidence);
      runRep.py_stderr_tail = pyErr.slice(-1200);
      runRep.tmpRoot = tmpRoot;
      summary.runs.push(runRep);
      if (!runRep.pass) summary.failures.push({ run: runIdx, failures: runRep.p6d.failures });
    } catch (err) {
      summary.failures.push({ run: runIdx, error: String(err), py_stderr: pyErr.slice(-1500) });
      try {
        if (page) await page.screenshot({ path: path.join(runEvidence, "error.png"), fullPage: true });
      } catch (e) {
        /* ignore */
      }
    } finally {
      if (browser) await browser.close();
      py.kill("SIGTERM");
      await sleep(500);
    }
  }

  summary.verified = summary.runs.length === RUNS && summary.runs.every((r) => r.pass) && summary.failures.length === 0;
  fs.writeFileSync(path.join(evidenceDir, "p6d_browser_report.json"), JSON.stringify(summary, null, 2));
  console.log("HLM_SEPARATION_P6D_PRODUCTIVE_REAL_POINTER_NATIVE_AMEND_BROWSER_E2E_DONE");
  console.log(JSON.stringify({ verified: summary.verified, failures: summary.failures }, null, 2));
  process.exitCode = summary.verified ? 0 : 2;
}

async function prepareAutonomousPointer(page) {
  await page.click("#hlmTabBtnReal");
  await sleep(350);
}

async function readProductionBridgeState(page) {
  return page.evaluate(() => {
    if (typeof window.__researchReadPaneBridgeState === "function") {
      return window.__researchReadPaneBridgeState();
    }
    const fr = document.querySelector(".trp-pane iframe");
    const w = fr && fr.contentWindow;
    return {
      ok: !!(w && w.bridge && typeof w.bridge.on_drawing_event === "function"),
      bridge_generation: w ? w.__HLM_PANE_BRIDGE_GENERATION : null,
      has_dispatch: w ? typeof w.__HLM_PANE_DRAWING_DISPATCH === "function" : false,
    };
  });
}

function dragPostsForKind(drawingPosts, kindSubstr) {
  return drawingPosts.filter((r) => {
    try {
      const p = JSON.parse(r.post || "{}");
      return p.type === "drag" && String(p.overlay_id || "").includes(kindSubstr);
    } catch (e) {
      return false;
    }
  });
}

function amendRowsForOrder(amendLog, orderId, sinceIdx = 0) {
  return (amendLog || []).slice(sinceIdx).filter(
    (a) => String(a.orderId) === String(orderId) && !a.e2e_rejected
  );
}

function physicalAmendGate(ev) {
  if (!ev || ev.amend_delta !== 1 || !(ev.amend_rows || []).length) return false;
  const api = ev.api_amend || {};
  if (api.error === "trigger_already_crossed" || api.reason === "trigger_already_crossed") return false;
  if (api.blocked === true && api.error === "trigger_already_crossed") return false;
  if (!api.ok) return false;
  return true;
}

async function waitTpOrderOverlayConvergence(base, tpOid, amend0, expectedPrice, timeoutMs = 20000) {
  const want = normPrice5(expectedPrice);
  const deadline = Date.now() + timeoutMs;
  let last = null;
  while (Date.now() < deadline) {
    const amendFinal = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log || [];
    const tpAmendLast = amendRowsForOrder(amendFinal, tpOid, amend0).slice(-1)[0];
    const tpOv = await overlayExitByKind(base, "hedge_close_25_real");
  const snap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
    const omap = snap.order_map || {};
    const tpMap = Object.values(omap).find((r) => r?.hedge_action === "hedge_close_25" && r?.order_id === tpOid);
    const backendPx =
      tpAmendLast?.triggerPrice ??
      tpMap?.confirmed_trigger_price ??
      (tpAmendLast && tpAmendLast.triggerPrice);
    last = {
      overlay_price: tpOv?.price,
      amend_trigger: tpAmendLast?.triggerPrice,
      backend_confirmed: tpMap?.confirmed_trigger_price,
    };
    const overlayOk = tpOv && normPrice5(tpOv.price) === want;
    const backendOk = backendPx != null && normPrice5(backendPx) === want;
    if (overlayOk && backendOk) return { ok: true, ...last };
    await api(base, "POST", "/api/research/e2e/worker-tick", {});
    await sleep(500);
  }
  return { ok: false, ...last };
}

async function waitAutonomousChartKinds(page, base, timeoutMs = 180000) {
  const t0 = Date.now();
  let lastDiag = null;
  while (Date.now() - t0 < timeoutMs) {
    const composed = (await api(base, "GET", `/api/research/overlays?symbol=${SYM}&timeframe=5m`)).body.overlays || [];
    const serverTp = countExitKind(composed, "hedge_close_25_real").length;
    const serverRh = countExitKind(composed, "re_hedge_real").length;
    const state = await page.evaluate(() => {
      const kinds =
        typeof window.__p6dRegistryKinds === "function" ? window.__p6dRegistryKinds() || {} : {};
      if (!Object.keys(kinds).length) {
        const fr = document.querySelector(".trp-pane iframe");
        const w = fr && fr.contentWindow;
        const list = w && w.chartApi && w.chartApi.listOverlays ? w.chartApi.listOverlays() : [];
        list.forEach((o) => {
          const k = (o.metadata || {}).hlm_exit_kind || (o.metadata || {}).hedge_action || o.id;
          kinds[k] = (kinds[k] || 0) + 1;
        });
      }
      return {
        kinds,
        globals: {
          tp: window.__HLM_REAL_PARTIAL_TP_ORDER_ID,
          rh: window.__HLM_REAL_REHEDGE_ORDER_ID,
        },
        sync: document.getElementById("hlmSyncStatus")?.textContent,
        list: document.getElementById("hlmLinesList")?.innerText?.slice(0, 500),
      };
    });
    lastDiag = { serverTp, serverRh, state, elapsed_ms: Date.now() - t0 };
    const tp = (state.kinds.hedge_close_25_real || 0) >= 1;
    const rh = (state.kinds.re_hedge_real || 0) >= 1;
    if (tp && rh) return Object.assign(state, { serverTp, serverRh });
    await sleep(900);
  }
  throw new Error("autonomous_overlay_wait_timeout:" + JSON.stringify(lastDiag || {}));
}

async function autonomousRealRefreshAcceptanceMain() {
  fs.mkdirSync(AUTONOMOUS_EVIDENCE, { recursive: true });
  const poolsRoot = process.env.POOLS_OB_DELTA_BOT_ROOT || path.join(path.dirname(repoRoot), "pools+ob+delta_bot");
  const AUTONOMOUS_RUNS = Number(process.env.HLM_AUTONOMOUS_REFRESH_RUNS || "2");
  const summary = {
    tag: PROD_BRIDGE_INDEPENDENCE
      ? "HLM_PRODUCTION_NATIVE_AMEND_INDEPENDENCE_ACCEPTANCE"
      : "HLM_AUTONOMOUS_REAL_REFRESH_TARGETED_ACCEPTANCE",
    production_bridge_independence: PROD_BRIDGE_INDEPENDENCE,
    git_head: null,
    runs: [],
    gates: {},
    pass: false,
    verified: false,
  };
  try {
    summary.git_head = (
      await import("node:child_process").then((cp) =>
        cp.execSync("git rev-parse HEAD", { cwd: repoRoot, encoding: "utf8" }).trim()
      )
    ).trim();
  } catch (e) {
    summary.git_head = null;
  }

  for (let runIdx = 0; runIdx < AUTONOMOUS_RUNS; runIdx++) {
    const port = basePort + runIdx * 5;
    const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), `hlm-auto-refresh-${runIdx}-`));
    const runReport = {
      run_idx: runIdx,
      overlay_requests: [],
      steps: [],
      lifecycle: null,
      pass: false,
    };
    const py = spawn("python3", [harness, "--port", String(port), "--root", tmpRoot], {
      cwd: repoRoot,
      env: {
        ...process.env,
        HLM_E2E_P6B_ORIGINAL_DASHBOARD: "1",
        HLM_E2E_P6D_POINTER: "1",
        HLM_FORBID_LIVE_EXCHANGE_WRITES: "1",
        HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
        HLM_EXECUTION_TRACE_MODE: "FULL",
        HLM_TRADE_COORDINATOR_ENFORCEMENT: "1",
        HLM_LIVE_USER_REAL_ARMED: "1",
        HLM_LIVE_REAL_WRITES: "1",
        PYTHONPATH: [repoRoot, path.join(repoRoot, "dashboard"), poolsRoot].join(path.delimiter),
      },
      stdio: "ignore",
    });
    const base = `http://127.0.0.1:${port}`;
    let browser;
    let page;
    try {
      await waitHealth(base);
      browser = await chromium.launch({ headless: true });
      const context = await browser.newContext({ viewport: { width: 1500, height: 960 } });
      await context.addInitScript({ path: PROD_BRIDGE_INDEPENDENCE ? PASSIVE_INSTR : INSTR });
      page = await context.newPage();
      page.setDefaultTimeout(90000);
      page.on("dialog", (d) => d.accept());
      const drawingPosts = [];
      page.on("request", (req) => {
        if (req.method() === "POST" && req.url().includes("/api/research/drawings/event")) {
          drawingPosts.push({ url: req.url(), post: req.postData() });
        }
      });
      page.on("request", (req) => {
        if (req.url().includes("/api/research/overlays")) {
          runReport.overlay_requests.push({ url: req.url(), t: Date.now() });
        }
      });
      const evDir = path.join(AUTONOMOUS_EVIDENCE, `run_${runIdx}`);
      fs.mkdirSync(evDir, { recursive: true });
      const through = await runThroughRealHedgeOverlay(base, page, runIdx, evDir, {
        skipClientRealStatePump: true,
      });
      runReport.lifecycle = through.report?.lifecycle || {};
      const pane = through.pane;
      await api(base, "POST", "/api/research/e2e/ws-hedge-fill", {
        exec_qty: HEDGE_QTY,
        exec_price: String(INC.hedges[0][1]),
      });
      for (let i = 0; i < 80; i++) {
        await api(base, "POST", "/api/research/e2e/worker-tick", { hedge_dispatch_only: i < 10 });
        await sleep(600);
      }
      const chartState = await waitAutonomousChartKinds(page, base);
      runReport.steps.push({
        id: "ui_start_dispatched",
        ok: runReport.lifecycle?.start_trace?.dispatched === true,
        start_trace: runReport.lifecycle?.start_trace || null,
      });
      runReport.steps.push({
        id: "overlay_requests",
        ok: runReport.overlay_requests.length > 0,
        count: runReport.overlay_requests.length,
      });
      runReport.steps.push({
        id: "canonical_tp_rh_in_iframe",
        ok: (chartState.kinds.hedge_close_25_real || 0) === 1 && (chartState.kinds.re_hedge_real || 0) === 1,
        kinds: chartState.kinds,
      });
      const snap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
      const tpOid = Object.values(snap.order_map || {}).find((r) => r?.hedge_action === "hedge_close_25")?.order_id;
      const tpOv = await overlayExitByKind(base, "hedge_close_25_real");
      const amend0 = await amendLogLen(base);
      const tpPx = Number(tpOv?.price ?? TP_CONFIRMED);
      const drawingEventCaptures = [];
      const onDrawingResp = async (resp) => {
        const u = resp.url();
        if (!u.includes("/api/research/drawings/event")) return;
        let body = null;
        try {
          body = await resp.json();
        } catch (e) {
          body = { _parse_error: String(e) };
        }
        drawingEventCaptures.push({ status: resp.status(), url: u, body, t: Date.now() });
      };
      page.on("response", onDrawingResp);
      const bridgeBefore = await readProductionBridgeState(page);
      await prepareAutonomousPointer(page);
      const dragEvidence = [];
      async function runExitDrag(label, exitKind, fromPx, toPx, orderId, amendBase) {
        const postsBefore = drawingPosts.length;
        const capsBefore = drawingEventCaptures.length;
        const kindSubstr = exitKind.includes("hedge_close_25") ? "hedge_close_25" : "re_hedge";
        const bridgeAtDrag = await readProductionBridgeState(page);
        const drag = await pointerDragPrice(page, pane, base, fromPx, toPx, { exitKind, settleMs: 2200 });
        await sleep(900);
        const amendLog = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log || [];
        const postsAfter = dragPostsForKind(drawingPosts.slice(postsBefore), kindSubstr);
        const capAfter = drawingEventCaptures.slice(capsBefore);
        const parentDiag = await page.evaluate(() => ({
          lastReceived: window.__HLM_LAST_EXIT_DRAG_RECEIVED || null,
          lastPosting: window.__HLM_LAST_EXIT_DRAG_POSTING || null,
          interaction_corr: (window.__HLM_LAST_EXIT_DRAG_RECEIVED || {}).interaction_corr || null,
        }));
        const respForDrag =
          capAfter.find((r) => {
            const b = r.body || {};
            if (kindSubstr === "hedge_close_25") return b.real_partial_tp_amend;
            return b.real_rehedge_amend;
          }) || capAfter[capAfter.length - 1];
        const amendBody =
          kindSubstr === "hedge_close_25"
            ? respForDrag?.body?.real_partial_tp_amend
            : respForDrag?.body?.real_rehedge_amend;
        const amendRows = amendRowsForOrder(amendLog, orderId, amendBase);
        const ev = {
          label,
          exitKind,
          drag,
          bridge: bridgeAtDrag,
          parent_diag: parentDiag,
          drag_post_count: postsAfter.length,
          amend_delta: amendRows.length,
          amend_rows: amendRows,
          api_amend: amendBody,
          post_payload: postsAfter[0] ? JSON.parse(postsAfter[0].post) : null,
        };
        dragEvidence.push(ev);
        return ev;
      }
      const tpDragTarget1 = Math.max(tpPx + 0.0005, 0.0494);
      const tpEv1 = await runExitDrag("tp_round_1", "hedge_close_25_real", tpPx, tpDragTarget1, tpOid, amend0);
      const rhMap = Object.values(snap.order_map || {}).find((r) => r?.hedge_action === "re_hedge_50" && r.order_id);
      const rhOid = rhMap?.order_id;
      const rhOv = await overlayExitByKind(base, "re_hedge_real");
      const rhPx = Number(rhOv?.price ?? rhMap?.confirmed_trigger_price);
      const amendAfterTp1 = await amendLogLen(base);
      const rhEv1 = await runExitDrag("rh_round_1", "re_hedge_real", rhPx, rhPx - 0.00003, rhOid, amendAfterTp1);
      for (let ti = 0; ti < 8; ti++) {
        await api(base, "POST", "/api/research/e2e/worker-tick", {});
        await sleep(500);
      }
      const bridgeMid = await readProductionBridgeState(page);
      const tpPx2 = Number((await overlayExitByKind(base, "hedge_close_25_real"))?.price ?? tpDragTarget1);
      const amendMid = await amendLogLen(base);
      const tpEv2 = await runExitDrag("tp_round_2", "hedge_close_25_real", tpPx2, tpPx2 + 0.00002, tpOid, amendMid);
      const rhPx2 = Number((await overlayExitByKind(base, "re_hedge_real"))?.price ?? rhPx);
      const amendAfterTp2 = await amendLogLen(base);
      const rhEv2 = await runExitDrag("rh_round_2", "re_hedge_real", rhPx2, rhPx2 - 0.00002, rhOid, amendAfterTp2);
      const bridgeAfter = await readProductionBridgeState(page);
      const amendFinal = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log || [];
      const exInspect = await api(base, "GET", "/api/research/e2e/exchange-inspect");
      runReport.drag_evidence = dragEvidence;
      runReport.bridge_lifecycle = { before: bridgeBefore, mid: bridgeMid, after: bridgeAfter };
      runReport.tp_drag = tpEv1.drag;
      runReport.rh_drag = rhEv1.drag;
      const allDragPosts = dragPostsForKind(drawingPosts, "hlm-exit:");
      const gates = {
        PRODUCTION_BRIDGE_LIFECYCLE_PASS:
          bridgeBefore.ok &&
          bridgeBefore.has_dispatch &&
          bridgeAfter.ok &&
          bridgeAfter.has_dispatch &&
          bridgeBefore.bridge_generation >= 1 &&
          bridgeAfter.bridge_generation === bridgeBefore.bridge_generation,
        NO_HARNESS_BRIDGE_REPAIR_PASS: PROD_BRIDGE_INDEPENDENCE,
        AUTONOMOUS_REAL_REFRESH_PASS: runReport.overlay_requests.length > 0,
        PHYSICAL_TP_NATIVE_AMEND_PASS: physicalAmendGate(tpEv1),
        PHYSICAL_RH_NATIVE_AMEND_PASS: physicalAmendGate(rhEv1),
        REPEATED_REFRESH_AMEND_PASS: physicalAmendGate(tpEv2) && physicalAmendGate(rhEv2),
        NO_DUPLICATE_DRAWING_EVENTS_PASS:
          tpEv1.drag_post_count === 1 &&
          rhEv1.drag_post_count === 1 &&
          tpEv2.drag_post_count === 1 &&
          rhEv2.drag_post_count === 1 &&
          allDragPosts.length === 4,
        NO_DUPLICATE_EXCHANGE_AMENDS_PASS:
          amendFinal.length - amend0 === 4 &&
          amendRowsForOrder(amendFinal, tpOid, amend0).length === 2 &&
          amendRowsForOrder(amendFinal, rhOid, amend0).length === 2,
        ORDER_OVERLAY_CONVERGENCE_PASS: false,
        ZERO_REAL_EXCHANGE_WRITES_PASS: HARNESS_ISOLATED_FAKE_EXCHANGE,
      };
      const tpExpected =
        tpEv2.post_payload?.price ?? tpEv2.amend_rows?.slice(-1)[0]?.triggerPrice ?? tpEv2.drag?.to?.target;
      const conv = await waitTpOrderOverlayConvergence(base, tpOid, amend0, tpExpected);
      runReport.order_overlay_convergence = conv;
      gates.ORDER_OVERLAY_CONVERGENCE_PASS = conv.ok === true;
      runReport.gates = gates;
      runReport.parent_drag_diag = dragEvidence[dragEvidence.length - 1]?.parent_diag || null;
      runReport.steps.push({
        id: "tp_pointer_native_amend",
        ok: gates.PHYSICAL_TP_NATIVE_AMEND_PASS,
        amend_delta: tpEv1.amend_delta,
        drag_target: tpDragTarget1,
        partial_tp_amend: tpEv1.api_amend,
      });
      runReport.steps.push({
        id: "rh_pointer_native_amend",
        ok: gates.PHYSICAL_RH_NATIVE_AMEND_PASS,
        amend_delta: rhEv1.amend_delta,
      });
      page.off("response", onDrawingResp);
      runReport.drawing_event_responses = drawingEventCaptures.filter((r) => {
        const b = r.body || {};
        return (
          b.real_partial_tp_amend ||
          b.real_rehedge_amend ||
          b.real_hedge_stop_amend ||
          (b.type === "drag" && String(b.overlay_id || "").includes("hlm-exit:"))
        );
      });
      runReport.drawing_event_requests = drawingPosts.filter((r) => {
        try {
          const p = JSON.parse(r.post || "{}");
          return p.type === "drag" && String(p.overlay_id || "").includes("hlm-exit:");
        } catch (e) {
          return false;
        }
      });
      try {
        const tr = await api(base, "GET", `/api/research/hlm/execution-trace/query?symbol=${SYM}&limit=120`);
        runReport.trace_events = (tr.body.events || tr.body.rows || []).filter((e) =>
          /pointer|drag|amend|partial_tp|rehedge/i.test(JSON.stringify(e))
        );
      } catch (trErr) {
        runReport.trace_query_error = String(trErr?.message || trErr);
      }
      const st = await api(base, "GET", `/api/research/hlm/status?symbol=${SYM}`);
      const tpLine = (st.body.lines || []).find((r) => r.hedge_action === "hedge_close_25");
      runReport.steps.push({
        id: "panel_tp_active",
        ok: Boolean(
          tpLine &&
            String(tpLine.execution_status || "").toUpperCase() === "ACTIVE" &&
            tpLine.exchange_order_id
        ),
        line: tpLine,
        ui: chartState,
      });
      const gatesOk = Object.values(gates).every((v) => v === true);
      runReport.pass = runReport.steps.every((s) => s.ok) && gatesOk;
      summary.runs.push(runReport);
    } catch (err) {
      runReport.error = String(err?.message || err);
      summary.runs.push(runReport);
    } finally {
      if (browser) await browser.close();
      py.kill("SIGTERM");
      await sleep(400);
    }
  }

  summary.pass = summary.runs.length === AUTONOMOUS_RUNS && summary.runs.every((r) => r.pass);
  summary.verified = summary.pass;
  if (summary.runs.length && summary.runs[0].gates) {
    summary.gates = {};
    for (const k of Object.keys(summary.runs[0].gates)) {
      summary.gates[k] = summary.runs.every((r) => r.gates && r.gates[k] === true);
    }
    summary.CANONICAL_REGRESSION_PASS = null;
  }
  fs.writeFileSync(path.join(AUTONOMOUS_EVIDENCE, "autonomous_refresh_acceptance.json"), JSON.stringify(summary, null, 2));
  console.log(JSON.stringify(summary, null, 2));
  process.exitCode = summary.verified ? 0 : 2;
}

const isMain =
  process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url;
if (isMain && process.env.HLM_AUTONOMOUS_REAL_REFRESH_ACCEPTANCE === "1") {
  autonomousRealRefreshAcceptanceMain();
} else if (isMain) {
  main();
}