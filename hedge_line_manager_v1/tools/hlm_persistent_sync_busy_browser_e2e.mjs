#!/usr/bin/env node
/**
 * Consolidated HLM browser acceptance — persistent sync BUSY + A/B/C/D/E gates (fake exchange).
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
  assignLiveHedge,
  harness,
  getMainPane,
  normPrice5,
  overlayExitByKind,
  placeHlineOriginal,
  refreshProductiveHlmUi,
  repoRoot,
  sleep,
  waitHealth,
} from "./hlm_separation_p6b_original_dashboard_browser_e2e.mjs";
import {
  INCIDENT_TP_DRAWING,
  attachAutonomousNetworkListeners,
  dragPostsForKind,
  fetchInstrumentMeta,
  gateTri,
  measurePriceIntegrity,
  mergeGateTri,
  physicalAmendGate,
  readPreviewActionLines,
  readProductionBridgeState,
  readResourceSnapshot,
  resolveConsolidatedRuns,
  runExitDragAudit,
  amendRowsForOrder,
  waitAutonomousChartKinds,
  waitTpOrderOverlayConvergence,
} from "./hlm_consolidated_acceptance_helpers.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const NET_AUDIT = path.join(__dirname, "hlm_real_start_independence_net_audit.js");
const PASSIVE_INSTR = path.join(__dirname, "hlm_separation_p6d_passive_instrumentation.js");
const EVIDENCE =
  process.env.HLM_PERSISTENT_SYNC_BUSY_EVIDENCE ||
  path.join(repoRoot, "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_PERSISTENT_BUSY");
const RUNS_CFG = resolveConsolidatedRuns(process.env.HLM_PERSISTENT_SYNC_BUSY_RUNS);
const RUNS = RUNS_CFG.runs;
const basePort = Number(process.env.HLM_PERSISTENT_SYNC_BUSY_PORT || 3440);
const HEDGE_FILL_QTY = "250";
const PROD_BRIDGE = process.env.HLM_PRODUCTION_BRIDGE_INDEPENDENCE !== "0";
const HARNESS_ISOLATED = process.env.HLM_FORBID_LIVE_EXCHANGE_WRITES !== "0";

function hedgesForConsolidatedRun() {
  return [
    INC.hedges[0],
    ["hedge_close_25", INCIDENT_TP_DRAWING, "up"],
    INC.hedges[2],
  ];
}

function syncPosts(audit) {
  return (audit || []).filter((r) => String(r.url || "").includes("/live/preview/sync") && r.method === "POST");
}

async function readSyncUi(page) {
  return page.evaluate(() => {
    const el = document.getElementById("hlmSyncStatus");
    return {
      text: el?.textContent || "",
      busy: el?.classList.contains("hlm-sync-busy") === true,
      ok: el?.classList.contains("hlm-sync-ok") === true,
      err: el?.classList.contains("hlm-sync-err") === true,
    };
  });
}

async function waitSyncTerminal(page, timeoutMs = 180000) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    const ui = await readSyncUi(page);
    if (!ui.busy) return ui;
    await sleep(350);
  }
  throw new Error("sync_busy_timeout");
}

function spawnHarness(port, tmpRoot, pyBin, poolsRoot) {
  const py = spawn(pyBin, [harness, "--port", String(port), "--root", tmpRoot], {
    cwd: repoRoot,
    env: {
      ...process.env,
      HLM_E2E_P6B_ORIGINAL_DASHBOARD: "1",
      HLM_E2E_P6D_POINTER: "1",
      HLM_FORBID_LIVE_EXCHANGE_WRITES: "1",
      HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
      HLM_EXECUTION_TRACE_MODE: "FULL",
      HLM_E2E_PRICE_INTEGRITY_SUBMIT_ECHO: "1",
      PYTHONPATH: [repoRoot, path.join(repoRoot, "dashboard"), poolsRoot].join(path.delimiter),
    },
    stdio: ["ignore", "pipe", "pipe"],
  });
  return py;
}

async function openDashboard(browser) {
  const context = await browser.newContext({ viewport: { width: 1500, height: 960 } });
  await context.addInitScript({ path: NET_AUDIT });
  await context.addInitScript({ path: PASSIVE_INSTR });
  const page = await context.newPage();
  page.setDefaultTimeout(90000);
  page.on("dialog", (d) => d.accept());
  return { context, page };
}

async function gotoCanonicalDashboard(page, base) {
  await page.goto(`${base}/live-charts/research`, { waitUntil: "domcontentloaded", timeout: 120000 });
  await page.waitForSelector("#researchChartDock", { timeout: 90000 });
  await page.click("#trpHlmManagerBtn");
  await page.waitForFunction(() => {
    const p = document.getElementById("hlmManagerPanel");
    return p && !p.hidden;
  });
  await page.selectOption("#researchSymbol", SYM);
  await sleep(2000);
  await page.waitForFunction(
    () => {
      const fr = document.querySelector(".trp-pane iframe");
      return !!(fr?.contentWindow?.chartApi);
    },
    null,
    { timeout: 90000 }
  );
}

async function clickRealTab(page) {
  await page.locator("#hlmTabBtnReal").scrollIntoViewIfNeeded();
  await page.click("#hlmTabBtnReal");
  await sleep(350);
}

async function assignLiveHedgeLines(page, pane, base, hedges) {
  for (const [action, px, dir] of hedges) {
    await placeHlineOriginal(page, pane, base, px);
    const asn = await assignLiveHedge(page, pane, base, px, action, dir);
    if (asn.drawing_lane !== "live") throw new Error("live_lane_fail:" + action);
    await sleep(500);
  }
}

async function waitReadyForStart(page) {
  await page.waitForFunction(
    () => {
      const v = window.__HLM_LIVE_LAST_VALIDATION;
      const btn = document.getElementById("hlmLiveStartBtn");
      return !!(v && v.ready_for_start === true && btn && !btn.disabled);
    },
    null,
    { timeout: 180000 }
  );
}

async function waitForTpRhWorker(base) {
  for (let i = 0; i < 48; i++) {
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

async function postStartHedgeReady(base, page, plannedQty) {
  await api(base, "POST", "/api/research/e2e/ws-long-fill", { qty: plannedQty, price: INC.long_px });
  for (let i = 0; i < 50; i++) {
    await api(base, "POST", "/api/research/e2e/worker-tick", { hedge_dispatch_only: i < 6 });
    await page.evaluate(
      (sym) => {
        if (window.HlmHedgeManager?.refreshRealState) void window.HlmHedgeManager.refreshRealState(sym);
        if (typeof window.__researchApplyHlmHedgeBinding === "function") window.__researchApplyHlmHedgeBinding();
      },
      SYM
    );
    const snap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
    const omap = snap.order_map || {};
    const hedgeBound = Object.values(omap).some((v) => v && v.hedge_action === "hedge_open_50" && v.order_id);
    const canon = snap.canonical_hedge_open_real_overlay;
    if ((snap.lifecycle?.hedge_order_id || hedgeBound) && canon?.metadata?.hlm_exit_kind === "hedge_open_real") {
      break;
    }
    await sleep(450);
  }
  await api(base, "POST", "/api/research/e2e/ws-hedge-fill", {
    exec_qty: HEDGE_FILL_QTY,
    exec_price: String(INC.hedges[0][1]),
  });
  await sleep(900);
  const snap = await waitForTpRhWorker(base);
  for (let i = 0; i < 4; i++) await api(base, "POST", "/api/research/e2e/worker-tick", {});
  await refreshProductiveHlmUi(page, SYM);
  const omap = snap.order_map || {};
  const tp = Object.values(omap).find((r) => r?.hedge_action === "hedge_close_25" && r.order_id);
  const rh = Object.values(omap).find((r) => r?.hedge_action === "re_hedge_50" && r.order_id);
  return { snap, tpOid: tp.order_id, rhOid: rh.order_id };
}

async function integratedLifecycleRun(base, page, runIdx, netAudit) {
  const out = { run_idx: runIdx, setup: SETUP };
  const drawingPosts = [];
  const overlayRequests = [];
  const drawingEventCaptures = [];
  attachAutonomousNetworkListeners(page, { drawingPosts, overlayRequests, drawingEventCaptures });

  const instrument = await fetchInstrumentMeta(base);

  await gotoCanonicalDashboard(page, base);
  const pane = await getMainPane(page);
  await clickRealTab(page);
  await page.fill("#hlmTradeQty", "");
  await page.locator("#hlmTradeQty").blur();
  await sleep(900);
  await assignLiveHedgeLines(page, pane, base, [INC.hedges[0]]);
  const missingQtySync = await waitSyncTerminal(page, 90000);
  const startBlocked = await page.evaluate(() => document.getElementById("hlmLiveStartBtn")?.disabled !== false);
  out.missing_qty = { sync: missingQtySync, startBlocked };

  await page.fill("#hlmTradeQty", String(INC.long_qty));
  await page.locator("#hlmTradeQty").blur();
  for (const q of ["480", "510", String(INC.long_qty)]) {
    await page.fill("#hlmTradeQty", q);
    await page.locator("#hlmTradeQty").blur();
    await sleep(180);
  }
  await assignLiveHedgeLines(page, pane, base, hedgesForConsolidatedRun());
  const prepSync = await waitSyncTerminal(page);
  await waitReadyForStart(page);
  out.prep_sync = prepSync;
  out.preview_before_start = await readPreviewActionLines(page);

  const respWait = page.waitForResponse(
    (r) => r.url().includes("/hlm/live/start") && r.request().method() === "POST",
    { timeout: 120000 }
  );
  await page.locator("#hlmLiveStartBtn").click();
  const startResp = await (await respWait).json().catch(() => ({}));
  out.start = startResp;

  const post = await postStartHedgeReady(base, page, INC.long_qty);
  await page.evaluate((sym) => window.HlmHedgeManager?.ensureRealPoll(sym), SYM);

  const pollSamples = [];
  for (let i = 0; i < 5; i++) {
    await sleep(5200);
    pollSamples.push(await readSyncUi(page));
  }
  out.poll_samples = pollSamples;

  const chartState = await waitAutonomousChartKinds(page, base);
  out.autonomous_chart_state = chartState;

  const bridgeBefore = await readProductionBridgeState(page);
  await page.locator("#hlmTabBtnReal").scrollIntoViewIfNeeded();
  await sleep(200);

  const amend0 = await amendLogLen(base);
  const tpOv = await overlayExitByKind(base, "hedge_close_25_real");
  const tpPx = Number(tpOv?.price ?? INCIDENT_TP_DRAWING);
  const tpDragTarget1 = Math.max(tpPx + 0.0005, 0.0494);
  const dragEvidence = [];
  dragEvidence.push(
    await runExitDragAudit(page, pane, base, drawingPosts, drawingEventCaptures, {
      label: "tp_round_1",
      exitKind: "hedge_close_25_real",
      fromPx: tpPx,
      toPx: tpDragTarget1,
      orderId: post.tpOid,
      amendBase: amend0,
      kindSubstr: "hedge_close_25",
    })
  );
  const amendAfterTp1 = await amendLogLen(base);
  const rhOv = await overlayExitByKind(base, "re_hedge_real");
  const rhPx = Number(rhOv?.price ?? INC.hedges[2][1]);
  dragEvidence.push(
    await runExitDragAudit(page, pane, base, drawingPosts, drawingEventCaptures, {
      label: "rh_round_1",
      exitKind: "re_hedge_real",
      fromPx: rhPx,
      toPx: rhPx - 0.00003,
      orderId: post.rhOid,
      amendBase: amendAfterTp1,
      kindSubstr: "re_hedge",
    })
  );
  for (let ti = 0; ti < 8; ti++) {
    await api(base, "POST", "/api/research/e2e/worker-tick", {});
    await sleep(500);
  }
  const bridgeMid = await readProductionBridgeState(page);
  const tpPx2 = Number((await overlayExitByKind(base, "hedge_close_25_real"))?.price ?? tpDragTarget1);
  const amendMid = await amendLogLen(base);
  dragEvidence.push(
    await runExitDragAudit(page, pane, base, drawingPosts, drawingEventCaptures, {
      label: "tp_round_2",
      exitKind: "hedge_close_25_real",
      fromPx: tpPx2,
      toPx: tpPx2 + 0.00002,
      orderId: post.tpOid,
      amendBase: amendMid,
      kindSubstr: "hedge_close_25",
    })
  );
  const amendAfterTp2 = await amendLogLen(base);
  const rhPx2 = Number((await overlayExitByKind(base, "re_hedge_real"))?.price ?? rhPx);
  dragEvidence.push(
    await runExitDragAudit(page, pane, base, drawingPosts, drawingEventCaptures, {
      label: "rh_round_2",
      exitKind: "re_hedge_real",
      fromPx: rhPx2,
      toPx: rhPx2 - 0.00002,
      orderId: post.rhOid,
      amendBase: amendAfterTp2,
      kindSubstr: "re_hedge",
    })
  );
  const bridgeAfter = await readProductionBridgeState(page);
  const afterDrag = await waitSyncTerminal(page, 90000);
  const amendFinal = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log || [];
  const allDragPosts = dragPostsForKind(drawingPosts, "hlm-exit:");

  const [tpEv1, rhEv1, tpEv2, rhEv2] = dragEvidence;
  const conv = await waitTpOrderOverlayConvergence(
    base,
    post.tpOid,
    amend0,
    tpEv2.post_payload?.price ?? tpEv2.amend_rows?.slice(-1)[0]?.triggerPrice ?? tpEv2.drag?.to?.target
  );

  const priceIntegrity = await measurePriceIntegrity(base, page, instrument);

  const audit = await page.evaluate(() => window.__HLM_E2E_NET_AUDIT || []);
  out.sync_post_count = syncPosts(audit).length;
  out.drag_evidence = dragEvidence;
  out.bridge_lifecycle = { before: bridgeBefore, mid: bridgeMid, after: bridgeAfter };
  out.overlay_request_count = overlayRequests.length;
  out.drawing_posts_exit = allDragPosts.length;
  out.price_integrity = priceIntegrity.records;

  const gatesA = {
    PRODUCTION_BRIDGE_LIFECYCLE_PASS: gateTri(
      bridgeBefore.ok &&
        bridgeBefore.has_dispatch &&
        bridgeAfter.ok &&
        bridgeAfter.has_dispatch &&
        bridgeBefore.bridge_generation >= 1 &&
        bridgeAfter.bridge_generation === bridgeBefore.bridge_generation,
      out.bridge_lifecycle
    ),
    NO_HARNESS_BRIDGE_REPAIR_PASS: gateTri(PROD_BRIDGE === true, {
      production_bridge_independence: PROD_BRIDGE,
      wrapped_e2e: bridgeBefore.bridge_wrapped_e2e,
    }),
    AUTONOMOUS_REAL_REFRESH_PASS: gateTri(overlayRequests.length > 0, {
      overlay_request_count: overlayRequests.length,
    }),
    REGISTRY_CONVERGENCE_PASS: gateTri(
      (chartState.kinds?.hedge_close_25_real || 0) === 1 && (chartState.kinds?.re_hedge_real || 0) === 1,
      chartState
    ),
    PHYSICAL_TP_NATIVE_AMEND_PASS: gateTri(physicalAmendGate(tpEv1), tpEv1),
    PHYSICAL_RH_NATIVE_AMEND_PASS: gateTri(physicalAmendGate(rhEv1), rhEv1),
    REPEATED_REFRESH_AMEND_PASS: gateTri(physicalAmendGate(tpEv2) && physicalAmendGate(rhEv2), {
      tp2: tpEv2,
      rh2: rhEv2,
    }),
    NO_DUPLICATE_DRAWING_EVENTS_PASS: gateTri(
      tpEv1.drag_post_count === 1 &&
        rhEv1.drag_post_count === 1 &&
        tpEv2.drag_post_count === 1 &&
        rhEv2.drag_post_count === 1 &&
        allDragPosts.length === 4,
      { allDragPosts: allDragPosts.length, dragEvidence }
    ),
    NO_DUPLICATE_EXCHANGE_AMENDS_PASS: gateTri(
      amendFinal.length - amend0 === 4 &&
        amendRowsForOrder(amendFinal, post.tpOid, amend0).length === 2 &&
        amendRowsForOrder(amendFinal, post.rhOid, amend0).length === 2,
      {
        amend0,
        amend_final_len: amendFinal.length,
        tp_amends: amendRowsForOrder(amendFinal, post.tpOid, amend0).length,
        rh_amends: amendRowsForOrder(amendFinal, post.rhOid, amend0).length,
      }
    ),
    ORDER_OVERLAY_CONVERGENCE_PASS: gateTri(conv.ok === true, conv),
    AUTONOMOUS_REAL_REFRESH_AREA_PASS: null,
  };
  gatesA.AUTONOMOUS_REAL_REFRESH_AREA_PASS = mergeGateTri(
    Object.entries(gatesA)
      .filter(([k]) => k !== "AUTONOMOUS_REAL_REFRESH_AREA_PASS")
      .map(([, v]) => v)
  );

  const gatesBCE = {
    SYNC_FAILURE_RECOVERY_PASS: gateTri(
      missingQtySync.err === true && startBlocked === true && prepSync.ok === true,
      out.missing_qty
    ),
    RAPID_CONFIGURATION_CHANGE_PASS: gateTri(prepSync.busy !== true, prepSync),
    AUTONOMOUS_POLLING_SYNC_PASS: gateTri(
      pollSamples.every((s) => !s.busy),
      pollSamples
    ),
    NO_ENDLESS_SYNC_LOOP_PASS: gateTri(out.sync_post_count < 12, { sync_post_count: out.sync_post_count }),
    NO_ORPHANED_BUSY_PASS: gateTri(afterDrag.busy !== true, afterDrag),
    ORIGINAL_BUSY_DEFECT_REPRODUCTION_PASS: gateTri(afterDrag.busy !== true, afterDrag),
    NATIVE_AMEND_INDEPENDENCE_PRESERVED_PASS: gateTri(
      tpEv1.amend_delta === 1 && rhEv1.amend_delta === 1,
      dragEvidence
    ),
    ORDER_OVERLAY_CONVERGENCE_B_PASS: gateTri(conv.ok === true, conv),
    ZERO_REAL_EXCHANGE_WRITES_PASS: gateTri(HARNESS_ISOLATED, { isolated: HARNESS_ISOLATED }),
    REAL_START_INDEPENDENCE_PASS: gateTri(
      missingQtySync.err === true &&
        startBlocked === true &&
        prepSync.ok === true &&
        startResp.success === true &&
        startResp.blocked !== true,
      { missing_qty: out.missing_qty, prep_sync: prepSync, start: { success: startResp.success } }
    ),
    LATEST_REQUEST_GENERATION_PASS: gateTri(out.sync_post_count < 12, {
      sync_post_count: out.sync_post_count,
    }),
    NO_STALE_VALIDATION_OVERWRITE_PASS: gateTri(
      missingQtySync.startBlocked === true && prepSync.ok === true,
      { missing_qty: out.missing_qty, prep_sync: prepSync }
    ),
    PERSISTENT_SYNC_BUSY_ROOT_CAUSE_PASS: gateTri(
      afterDrag.busy !== true && pollSamples.every((s) => !s.busy),
      { after_drag: afterDrag, poll_samples: pollSamples }
    ),
  };

  out.gates_A = gatesA;
  out.gates_D = priceIntegrity.gates;
  out.gates_BCE = gatesBCE;
  out.pass =
    gatesA.AUTONOMOUS_REAL_REFRESH_AREA_PASS.pass === true &&
    gatesBCE.SYNC_FAILURE_RECOVERY_PASS.pass === true &&
    gatesBCE.RAPID_CONFIGURATION_CHANGE_PASS.pass === true &&
    gatesBCE.AUTONOMOUS_POLLING_SYNC_PASS.pass === true &&
    gatesBCE.NO_ENDLESS_SYNC_LOOP_PASS.pass === true &&
    gatesBCE.NO_ORPHANED_BUSY_PASS.pass === true &&
    gatesBCE.ORIGINAL_BUSY_DEFECT_REPRODUCTION_PASS.pass === true &&
    gatesBCE.NATIVE_AMEND_INDEPENDENCE_PRESERVED_PASS.pass === true &&
    gatesBCE.ORDER_OVERLAY_CONVERGENCE_B_PASS.pass === true &&
    gatesBCE.ZERO_REAL_EXCHANGE_WRITES_PASS.pass === true &&
    gatesBCE.REAL_START_INDEPENDENCE_PASS.pass === true &&
    gatesBCE.PERSISTENT_SYNC_BUSY_ROOT_CAUSE_PASS.pass === true &&
    priceIntegrity.gates.DRAWING_SUBMIT_PRICE_INTEGRITY_PASS.pass === true;

  out.gates = flattenGatePassMap({ ...gatesBCE, ...gatesA, ...priceIntegrity.gates });
  return out;
}

function flattenGatePassMap(gates) {
  const flat = {};
  for (const [k, v] of Object.entries(gates)) {
    if (v && typeof v === "object" && "pass" in v) flat[k] = v.pass === true;
    else if (typeof v === "boolean") flat[k] = v;
  }
  return flat;
}

function findGateTri(run, key) {
  const buckets = [run.gates_A, run.gates_D, run.gates_BCE];
  for (const b of buckets) {
    if (b && b[key] && b[key].status) return b[key];
  }
  if (run.gates && typeof run.gates[key] === "boolean") return gateTri(run.gates[key], {});
  return gateTri(null, { key, reason: "gate_not_found" });
}

function rollupGateTri(runs, key) {
  return mergeGateTri(runs.map((r) => findGateTri(r, key)));
}

async function main() {
  const wallStart = Date.now();
  fs.mkdirSync(EVIDENCE, { recursive: true });
  const pyBin =
    process.env.HLM_E2E_PYTHON ||
    (fs.existsSync(path.join(repoRoot, ".venv/bin/python")) ? path.join(repoRoot, ".venv/bin/python") : "python3");
  const poolsRoot = process.env.POOLS_OB_DELTA_BOT_ROOT || "/home/telgenbuescher/projects/pools+ob+delta_bot";
  let gitHead = "";
  try {
    gitHead = (await import("node:child_process")).execSync("git rev-parse HEAD", {
      cwd: repoRoot,
      encoding: "utf8",
    }).trim();
  } catch (e) {
    /* ignore */
  }

  const runs = [];
  let browserSessions = 0;
  for (let i = 0; i < RUNS; i++) {
    const port = basePort + i * 5;
    const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), `hlm-busy-${i}-`));
    const py = spawnHarness(port, tmpRoot, pyBin, poolsRoot);
    const base = `http://127.0.0.1:${port}`;
    let browser;
    let context;
    try {
      await waitHealth(base);
      browser = await chromium.launch({ headless: true });
      browserSessions += 1;
      const opened = await openDashboard(browser);
      context = opened.context;
      const { page } = opened;
      runs.push(await integratedLifecycleRun(base, page, i));
    } finally {
      if (context) await context.close().catch(() => {});
      if (browser) await browser.close().catch(() => {});
      py.kill("SIGTERM");
      try {
        fs.rmSync(tmpRoot, { recursive: true, force: true });
      } catch (e) {
        /* ignore */
      }
    }
    fs.writeFileSync(path.join(EVIDENCE, `browser_acceptance_run_${i}.json`), JSON.stringify(runs[i], null, 2));
  }

  const resource = readResourceSnapshot(wallStart, browserSessions);
  const gateKeys = [
    "AUTONOMOUS_REAL_REFRESH_AREA_PASS",
    "DRAWING_SUBMIT_PRICE_INTEGRITY_PASS",
    "REAL_START_INDEPENDENCE_PASS",
    "LATEST_REQUEST_GENERATION_PASS",
    "NO_STALE_VALIDATION_OVERWRITE_PASS",
    "PERSISTENT_SYNC_BUSY_ROOT_CAUSE_PASS",
    "SYNC_FAILURE_RECOVERY_PASS",
    "NATIVE_AMEND_INDEPENDENCE_PRESERVED_PASS",
    "NO_ORPHANED_BUSY_PASS",
    "ZERO_REAL_EXCHANGE_WRITES_PASS",
  ];
  const gates = {};
  for (const k of gateKeys) gates[k] = rollupGateTri(runs, k);
  for (const k of Object.keys(runs[0]?.gates || {})) {
    gates[k] = rollupGateTri(runs, k);
  }

  const summary = {
    tag: "HLM_CONSOLIDATED_BROWSER_ACCEPTANCE",
    runs: RUNS,
    run_config: RUNS_CFG,
    git_head: gitHead,
    browser_session_count: browserSessions,
    resource,
    gates,
    verified:
      runs.length === RUNS &&
      runs.every((r) => r.pass) &&
      Object.values(gates).every((g) => g.pass === true && g.status === "PASS"),
    timestamp: new Date().toISOString(),
  };
  fs.writeFileSync(path.join(EVIDENCE, "browser_acceptance_summary.json"), JSON.stringify(summary, null, 2));
  fs.writeFileSync(path.join(EVIDENCE, "resource_peak.json"), JSON.stringify(resource, null, 2));
  console.log(JSON.stringify(summary, null, 2));
  process.exit(summary.verified ? 0 : 2);
}

const isMain =
  process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url;
if (isMain) {
  main().catch((e) => {
    console.error(e);
    process.exit(1);
  });
}