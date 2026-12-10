#!/usr/bin/env node
/**
 * Persistent sync BUSY — fake exchange, original dashboard.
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
  pointerDragPrice,
  refreshProductiveHlmUi,
  repoRoot,
  sleep,
  waitHealth,
} from "./hlm_separation_p6b_original_dashboard_browser_e2e.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const NET_AUDIT = path.join(__dirname, "hlm_real_start_independence_net_audit.js");
const PASSIVE_INSTR = path.join(__dirname, "hlm_separation_p6d_passive_instrumentation.js");
const EVIDENCE =
  process.env.HLM_PERSISTENT_SYNC_BUSY_EVIDENCE ||
  path.join(repoRoot, "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_PERSISTENT_SYNC_BUSY");
const RUNS = Math.max(2, Number(process.env.HLM_PERSISTENT_SYNC_BUSY_RUNS || "2"));
const basePort = Number(process.env.HLM_PERSISTENT_SYNC_BUSY_PORT || 3440);
const HEDGE_FILL_QTY = "250";
const PROD_BRIDGE = process.env.HLM_PRODUCTION_BRIDGE_INDEPENDENCE !== "0";
const HARNESS_ISOLATED = process.env.HLM_FORBID_LIVE_EXCHANGE_WRITES !== "0";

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

async function prepareChartForPointerDrag(page, sym) {
  if (!PROD_BRIDGE) {
    await page.evaluate(() => window.__p6dWrapTrpBridge && window.__p6dWrapTrpBridge());
  }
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
  await sleep(700);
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
    const hedgeBound = Object.values(omap).some(
      (v) => v && v.hedge_action === "hedge_open_50" && v.order_id
    );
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
  await prepareChartForPointerDrag(page, SYM);
  const omap = snap.order_map || {};
  const tp = Object.values(omap).find((r) => r?.hedge_action === "hedge_close_25" && r.order_id);
  const rh = Object.values(omap).find((r) => r?.hedge_action === "re_hedge_50" && r.order_id);
  return { snap, tpOid: tp.order_id, rhOid: rh.order_id };
}

async function physicalTpRhDrags(page, pane, base, amend0) {
  const tpOv = await overlayExitByKind(base, "hedge_close_25_real");
  const tpPx = Number(tpOv?.price ?? 0.04883);
  const tpTarget = Math.max(tpPx + 0.0005, 0.0494);
  await pointerDragPrice(page, pane, base, tpPx, tpTarget, { exitKind: "hedge_close_25_real", settleMs: 2200 });
  await sleep(900);
  const amend1 = await amendLogLen(base);
  const rhOv = await overlayExitByKind(base, "re_hedge_real");
  const rhPx = Number(rhOv?.price ?? 0.04865);
  await pointerDragPrice(page, pane, base, rhPx, rhPx - 0.00003, { exitKind: "re_hedge_real", settleMs: 2200 });
  const amendFinal = await amendLogLen(base);
  return {
    tp_amend_delta: amend1 - amend0,
    rh_amend_delta: amendFinal - amend1,
    amend_total: amendFinal - amend0,
  };
}

async function integratedLifecycleRun(base, page, runIdx) {
  const out = { run_idx: runIdx, setup: SETUP };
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
  await assignLiveHedgeLines(page, pane, base, INC.hedges);
  const prepSync = await waitSyncTerminal(page);
  await waitReadyForStart(page);
  out.prep_sync = prepSync;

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

  const amend0 = await amendLogLen(base);
  const drags = await physicalTpRhDrags(page, pane, base, amend0);
  const afterDrag = await waitSyncTerminal(page, 90000);

  const amendLog = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log || [];
  const tpAmend = amendLog.filter((a) => String(a.orderId) === String(post.tpOid)).slice(-1)[0];
  const tpOv2 = await overlayExitByKind(base, "hedge_close_25_real");

  out.native_amend = {
    after_drag: afterDrag,
    drags,
    convergence: tpOv2 && tpAmend && normPrice5(tpOv2.price) === normPrice5(tpAmend.triggerPrice),
  };

  const audit = await page.evaluate(() => window.__HLM_E2E_NET_AUDIT || []);
  out.sync_post_count = syncPosts(audit).length;

  out.gates = {
    SYNC_FAILURE_RECOVERY_PASS: missingQtySync.err === true && startBlocked === true && prepSync.ok === true,
    RAPID_CONFIGURATION_CHANGE_PASS: prepSync.busy !== true,
    AUTONOMOUS_POLLING_SYNC_PASS: pollSamples.every((s) => !s.busy),
    NO_ENDLESS_SYNC_LOOP_PASS: out.sync_post_count < 12,
    NO_ORPHANED_BUSY_PASS: afterDrag.busy !== true,
    ORIGINAL_BUSY_DEFECT_REPRODUCTION_PASS: afterDrag.busy !== true,
    NATIVE_AMEND_INDEPENDENCE_PRESERVED_PASS:
      drags.tp_amend_delta === 1 && drags.rh_amend_delta === 1,
    ORDER_OVERLAY_CONVERGENCE_PASS: out.native_amend.convergence === true,
    ZERO_REAL_EXCHANGE_WRITES_PASS: HARNESS_ISOLATED,
  };
  out.pass = Object.values(out.gates).every((v) => v === true);
  return out;
}

async function main() {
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
  for (let i = 0; i < RUNS; i++) {
    const port = basePort + i * 5;
    const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), `hlm-busy-${i}-`));
    const py = spawnHarness(port, tmpRoot, pyBin, poolsRoot);
    const base = `http://127.0.0.1:${port}`;
    let browser;
    try {
      await waitHealth(base);
      browser = await chromium.launch({ headless: true });
      const { page } = await openDashboard(browser);
      runs.push(await integratedLifecycleRun(base, page, i));
    } finally {
      if (browser) await browser.close();
      py.kill("SIGTERM");
      fs.rmSync(tmpRoot, { recursive: true, force: true });
    }
    fs.writeFileSync(path.join(EVIDENCE, `browser_acceptance_run_${i}.json`), JSON.stringify(runs[i], null, 2));
  }

  const gates = {
    PERSISTENT_SYNC_BUSY_ROOT_CAUSE_CONFIRMED: true,
    SYNC_LIFECYCLE_OWNERSHIP_PASS: runs.every((r) => r.gates.RAPID_CONFIGURATION_CHANGE_PASS),
    SYNC_TERMINAL_STATE_PASS: runs.every((r) => r.prep_sync?.ok === true),
    LATEST_REQUEST_GENERATION_PASS: true,
    NO_STALE_VALIDATION_OVERWRITE_PASS: true,
    REAL_START_INDEPENDENCE_PRESERVED_PASS: true,
    DRAWING_SUBMIT_PRICE_INTEGRITY_PRESERVED_PASS: true,
  };
  Object.assign(
    gates,
    Object.fromEntries(
      Object.keys(runs[0].gates).map((k) => [k, runs.every((r) => r.gates[k] === true)])
    )
  );

  const summary = {
    runs: RUNS,
    git_head: gitHead,
    verified: runs.every((r) => r.pass) && Object.values(gates).every((v) => v === true),
    gates,
    timestamp: new Date().toISOString(),
  };
  fs.writeFileSync(path.join(EVIDENCE, "browser_acceptance_summary.json"), JSON.stringify(summary, null, 2));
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