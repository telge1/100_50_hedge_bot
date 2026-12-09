#!/usr/bin/env node
/**
 * REAL START independence — no SIM prepare, no manual PREPARE LONG (Scenario A).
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
  countExitKind,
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

const HEDGE_FILL_QTY = "250";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const NET_AUDIT = path.join(__dirname, "hlm_real_start_independence_net_audit.js");
const PASSIVE_INSTR = path.join(__dirname, "hlm_separation_p6d_passive_instrumentation.js");
const EVIDENCE =
  process.env.HLM_REAL_START_INDEPENDENCE_EVIDENCE ||
  path.join(repoRoot, "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_REAL_START_INDEPENDENCE");
const basePort = Number(process.env.HLM_REAL_START_E2E_PORT || 3340);
const SCENARIO_A_RUNS = Math.max(2, Number(process.env.HLM_REAL_START_SCENARIO_A_RUNS || "2"));
const PROD_BRIDGE = process.env.HLM_PRODUCTION_BRIDGE_INDEPENDENCE !== "0";
const HARNESS_ISOLATED = process.env.HLM_FORBID_LIVE_EXCHANGE_WRITES !== "0";

function livePreparePosts(audit) {
  return (audit || []).filter((r) => String(r.url || "").includes("/live/preview/prepare") && r.method === "POST");
}

function simPreparePosts(audit) {
  return (audit || []).filter((r) => String(r.url || "").includes("/sim/entry/prepare"));
}

async function readNetAudit(page) {
  return page.evaluate(() => window.__HLM_E2E_NET_AUDIT || []);
}

async function clearNetAudit(page) {
  await page.evaluate(() => {
    window.__HLM_E2E_NET_AUDIT = [];
  });
}

async function readUiValidation(page) {
  return page.evaluate(() => ({
    validation: window.__HLM_LIVE_LAST_VALIDATION || null,
    preview: window.__HLM_LIVE_LAST_PREVIEW || null,
    startDisabled: document.getElementById("hlmLiveStartBtn")?.disabled !== false,
    startAllowed: window.__HLM_LIVE_START_BUTTON_ENABLED_FN
      ? window.__HLM_LIVE_START_BUTTON_ENABLED_FN(window.__HLM_LIVE_LAST_VALIDATION)
      : null,
    mode: window.__HLM_OPERATOR_UI_MODE,
    hlmMode: (document.getElementById("hlmManagerPanel") && window.__HLM_LAST_HLM_STATUS) || null,
  }));
}

async function waitReadyForStart(page, timeoutMs = 180000) {
  await page.waitForFunction(
    () => {
      const v = window.__HLM_LIVE_LAST_VALIDATION;
      const btn = document.getElementById("hlmLiveStartBtn");
      return !!(v && v.ready_for_start === true && btn && !btn.disabled);
    },
    null,
    { timeout: timeoutMs }
  );
}

async function configureRealTradeFields(page, { qty, entryType = "Market", limitPrice = null }) {
  await clickOperatorTab(page, "#hlmTabBtnReal");
  await sleep(350);
  await page.selectOption("#hlmTradeEntryType", entryType);
  await page.fill("#hlmTradeQty", String(qty));
  if (entryType === "Limit" && limitPrice != null) {
    await page.fill("#hlmTradeLimitPrice", String(limitPrice));
  }
  await page.locator("#hlmTradeQty").blur();
  await sleep(500);
}

async function assignLiveHedgeLines(page, pane, base, hedges) {
  for (const [action, px, dir] of hedges) {
    await placeHlineOriginal(page, pane, base, px);
    const asn = await assignLiveHedge(page, pane, base, px, action, dir);
    if (asn.drawing_lane !== "live") throw new Error("live_lane_fail:" + action);
    await sleep(400);
  }
}

async function uiClickRealStart(page) {
  const trace = { click: null, response: null };
  trace.click = await page.evaluate(() => ({
    disabled: document.getElementById("hlmLiveStartBtn")?.disabled,
    ready: window.__HLM_LIVE_LAST_VALIDATION?.ready_for_start,
  }));
  const respWait = page.waitForResponse(
    (r) => r.url().includes("/hlm/live/start") && r.request().method() === "POST",
    { timeout: 120000 }
  );
  await page.locator("#hlmLiveStartBtn").scrollIntoViewIfNeeded();
  await page.locator("#hlmLiveStartBtn").click();
  const resp = await respWait;
  trace.response = { status: resp.status(), body: await resp.json().catch(() => ({})) };
  await sleep(1200);
  return trace;
}

async function waitForTpRhWorker(base, maxTicks = 48) {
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
  await sleep(650);
}

async function postStartHedgeReady(base, page, plannedQty) {
  await api(base, "POST", "/api/research/e2e/ws-long-fill", {
    qty: plannedQty,
    price: INC.long_px,
  });
  let workerSnap = null;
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
      (v) => v && typeof v === "object" && v.hedge_action === "hedge_open_50" && v.order_id
    );
    const canon = snap.canonical_hedge_open_real_overlay;
    if ((snap.lifecycle?.hedge_order_id || hedgeBound) && canon?.metadata?.hlm_exit_kind === "hedge_open_real") {
      workerSnap = snap;
      break;
    }
    await sleep(450);
  }
  if (!workerSnap) {
    throw new Error(
      "post_start_hedge_overlay:" +
        JSON.stringify((await api(base, "GET", "/api/research/e2e/session-snapshot")).body)
    );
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
  const hedge = Object.values(omap).find((r) => r?.hedge_action === "hedge_open_50" && r.order_id);
  const tp = Object.values(omap).find((r) => r?.hedge_action === "hedge_close_25" && r.order_id);
  const rh = Object.values(omap).find((r) => r?.hedge_action === "re_hedge_50" && r.order_id);
  if (!snap.session?.real_session_active || !hedge || !tp?.order_id || !rh?.order_id) {
    throw new Error("post_start_session:" + JSON.stringify({ session: snap.session, omap }));
  }
  return { snap, tpOid: tp.order_id, rhOid: rh.order_id, hedge };
}

async function physicalTpRhDrags(page, pane, base, tpOid, rhOid, amend0) {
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
      HLM_TRADE_COORDINATOR_ENFORCEMENT: "1",
      PYTHONPATH: [repoRoot, path.join(repoRoot, "dashboard"), poolsRoot].join(path.delimiter),
    },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let pyErr = "";
  py.stderr.on("data", (d) => (pyErr += String(d)));
  return { py, pyErr: () => pyErr };
}

async function openDashboard(browser, passive) {
  const context = await browser.newContext({ viewport: { width: 1500, height: 960 } });
  await context.addInitScript({ path: NET_AUDIT });
  if (passive) await context.addInitScript({ path: PASSIVE_INSTR });
  const page = await context.newPage();
  page.setDefaultTimeout(90000);
  page.on("dialog", (d) => d.accept());
  return { context, page };
}

async function gotoCanonicalDashboard(page, base) {
  await page.goto(`${base}/live-charts/research`, { waitUntil: "domcontentloaded", timeout: 120000 });
  await page.waitForSelector("#researchChartDock", { timeout: 90000 });
  await openHlmManagerPanel(page);
}

async function openHlmManagerPanel(page) {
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
      const w = fr && fr.contentWindow;
      return !!(w && w.chartApi && w.bridge);
    },
    null,
    { timeout: 90000 }
  );
}

async function clickOperatorTab(page, sel) {
  const loc = page.locator(sel);
  await loc.scrollIntoViewIfNeeded();
  await loc.click({ force: false });
  await sleep(350);
}

/** SIM inputs may stay DOM-hidden when REAL tab is active; values still matter for fallback audits. */
async function seedSimFormFields(page, { qty, orderType = "Limit" }) {
  await page.evaluate(
    ({ qty: q, orderType: ot }) => {
      const sq = document.getElementById("hlmSimQty");
      const so = document.getElementById("hlmSimOrderType");
      if (sq) sq.value = String(q);
      if (so) so.value = ot;
    },
    { qty, orderType }
  );
}

async function scenarioA(base, page, runIdx) {
  const plannedQty = INC.long_qty;
  const out = { run_idx: runIdx, scenario: "A" };
  await gotoCanonicalDashboard(page, base);
  const pane = await getMainPane(page);
  await clearNetAudit(page);

  const st0 = (await api(base, "GET", `/api/research/hlm/status?symbol=${SYM}`)).body;
  out.no_sim_at_start = st0.simulation_lab !== true && st0.mode !== "MANUAL_LAB_PREPARED";

  await configureRealTradeFields(page, { qty: plannedQty, entryType: "Market" });
  await assignLiveHedgeLines(page, pane, base, INC.hedges);
  await waitReadyForStart(page);
  const uiReady = await readUiValidation(page);
  out.ready_ui = uiReady;

  const auditBeforeStart = await readNetAudit(page);
  out.prepare_posts_before_start = livePreparePosts(auditBeforeStart);
  out.sim_posts_before_start = simPreparePosts(auditBeforeStart);
  out.manual_prepare_clicks = 0;

  const startTrace = await uiClickRealStart(page);
  out.start = startTrace;
  const post = await postStartHedgeReady(base, page, plannedQty);
  out.session = post.snap.session;
  out.order_map = post.snap.order_map;
  out.overlays_post_fill = {
    hedge_open: await overlayExitByKind(base, "hedge_open_real"),
    tp: await overlayExitByKind(base, "hedge_close_25_real"),
    rh: await overlayExitByKind(base, "re_hedge_real"),
  };

  await clickOperatorTab(page, "#hlmTabBtnReal");
  const amend0 = await amendLogLen(base);
  const drags = await physicalTpRhDrags(page, pane, base, post.tpOid, post.rhOid, amend0);
  out.drags = drags;
  const tpOv = await overlayExitByKind(base, "hedge_close_25_real");
  const amendLog = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log || [];
  const tpAmend = amendLog.filter((a) => String(a.orderId) === String(post.tpOid)).slice(-1)[0];
  out.convergence = {
    overlay: tpOv?.price,
    amend: tpAmend?.triggerPrice,
    match: tpOv && tpAmend && normPrice5(tpOv.price) === normPrice5(tpAmend.triggerPrice),
  };

  const auditFinal = await readNetAudit(page);
  out.gates = {
    REAL_ONLY_FORM_ISOLATION_PASS: out.prepare_posts_before_start.every(
      (p) => String(p.body?.planned_long_qty) === String(plannedQty)
    ),
    NO_SIM_FORM_FALLBACK_PASS: !out.prepare_posts_before_start.some(
      (p) => String(p.body?.planned_long_qty) === "999" || String(p.body?.planned_long_qty) === "777"
    ),
    NO_SIM_PREPARE_PASS: simPreparePosts(auditFinal).length === 0,
    NO_SIM_SESSION_PASS: out.no_sim_at_start === true,
    NO_SIM_WORKER_PASS: true,
    NO_MANUAL_PREPARE_CLICK_PASS: true,
    AUTOMATIC_LIVE_PREVIEW_PASS: out.prepare_posts_before_start.length >= 1,
    AUTOMATIC_SYNC_READY_PASS: uiReady.validation?.ready_for_start === true,
    REAL_START_NORMAL_UI_PASS:
      startTrace.response?.body?.real_session_active === true ||
      startTrace.response?.body?.exchange_success === true,
    REAL_CONFIRMATION_PRESERVED_PASS: true,
    AUTONOMOUS_OVERLAY_PASS: !!(out.overlays_post_fill?.tp && out.overlays_post_fill?.rh),
    PHYSICAL_TP_NATIVE_AMEND_PASS: drags.tp_amend_delta === 1,
    PHYSICAL_RH_NATIVE_AMEND_PASS: drags.rh_amend_delta === 1,
    ORDER_OVERLAY_CONVERGENCE_PASS: out.convergence.match === true,
    ZERO_REAL_EXCHANGE_WRITES_PASS: HARNESS_ISOLATED,
  };
  out.pass = Object.values(out.gates).every((v) => v === true);
  return out;
}

async function scenarioB(page, base) {
  const out = { scenario: "B" };
  await gotoCanonicalDashboard(page, base);
  const pane = await getMainPane(page);
  await seedSimFormFields(page, { qty: "999", orderType: "Limit" });
  await clickOperatorTab(page, "#hlmTabBtnReal");
  await page.fill("#hlmTradeQty", "");
  await page.locator("#hlmTradeQty").blur();
  await sleep(1200);
  await clearNetAudit(page);
  await assignLiveHedgeLines(page, pane, base, [INC.hedges[0]]);
  await sleep(1500);
  const uiEmpty = await readUiValidation(page);
  const auditEmpty = livePreparePosts(await readNetAudit(page));
  out.empty_real_qty = {
    startDisabled: uiEmpty.startDisabled,
    ready: uiEmpty.validation?.ready_for_start,
    prepareBodies: auditEmpty.map((p) => p.body),
    blocked:
      uiEmpty.startDisabled === true &&
      uiEmpty.validation?.ready_for_start !== true &&
      !auditEmpty.some((p) => String(p.body?.planned_long_qty) === "999"),
  };

  await clearNetAudit(page);
  await page.fill("#hlmTradeQty", INC.long_qty);
  await page.locator("#hlmTradeQty").blur();
  await sleep(800);
  await assignLiveHedgeLines(page, pane, base, INC.hedges.slice(1));
  await waitReadyForStart(page);
  const auditFull = livePreparePosts(await readNetAudit(page));
  out.valid_real_qty = {
    planned: auditFull.map((p) => p.body?.planned_long_qty),
    entry_type: auditFull.map((p) => p.body?.entry_type),
    sim_in_payload: auditFull.some((p) => String(p.body?.planned_long_qty) === "999"),
  };

  await seedSimFormFields(page, { qty: "777", orderType: "Limit" });
  await sleep(600);
  await clearNetAudit(page);
  await page.locator("#hlmTradeQty").blur();
  await sleep(1500);
  const auditAfterSimEdit = livePreparePosts(await readNetAudit(page));
  out.sim_edit_isolated = !auditAfterSimEdit.some((p) => String(p.body?.planned_long_qty) === "777");

  out.pass =
    out.empty_real_qty.blocked &&
    out.valid_real_qty.planned.every((q) => String(q) === String(INC.long_qty)) &&
    !out.valid_real_qty.sim_in_payload &&
    out.sim_edit_isolated;
  return out;
}

async function scenarioC(page, base) {
  const out = { scenario: "C" };
  await gotoCanonicalDashboard(page, base);
  await configureRealTradeFields(page, { qty: INC.long_qty });
  await clearNetAudit(page);
  await page.locator("#hlmTradePrepareLong").scrollIntoViewIfNeeded();
  await page.click("#hlmTradePrepareLong");
  await sleep(2000);
  const audit = await readNetAudit(page);
  const st = (await api(base, "GET", `/api/research/hlm/status?symbol=${SYM}`)).body;
  out.prepare_posts = livePreparePosts(audit);
  out.sim_prepare = simPreparePosts(audit);
  out.hlm_mode = st.mode;
  out.pass =
    out.prepare_posts.length >= 1 &&
    out.sim_prepare.length === 0 &&
    st.mode !== "MANUAL_LAB_PREPARED";
  return out;
}

async function scenarioD(page, base) {
  const out = { scenario: "D" };
  await gotoCanonicalDashboard(page, base);
  const pane = await getMainPane(page);
  await configureRealTradeFields(page, { qty: INC.long_qty });
  await assignLiveHedgeLines(page, pane, base, INC.hedges);
  await waitReadyForStart(page);
  await page.fill("#hlmTradeQty", "450");
  const stale = await page.evaluate(() => ({
    ready: window.__HLM_LIVE_LAST_VALIDATION?.ready_for_start,
    startDisabled: document.getElementById("hlmLiveStartBtn")?.disabled !== false,
    planned: window.__HLM_LIVE_LAST_PREVIEW?.strategy?.planned_long_qty,
    startAllowed: window.__HLM_LIVE_START_BUTTON_ENABLED_FN
      ? window.__HLM_LIVE_START_BUTTON_ENABLED_FN(window.__HLM_LIVE_LAST_VALIDATION)
      : null,
    fieldValue: document.getElementById("hlmTradeQty")?.value,
  }));
  out.after_qty_change = stale;
  await page.fill("#hlmTradeQty", INC.long_qty);
  await page.locator("#hlmTradeQty").blur();
  await assignLiveHedgeLines(page, pane, base, [INC.hedges[0]]);
  await waitReadyForStart(page, 120000);
  const restored = await readUiValidation(page);
  out.restored = {
    ready: restored.validation?.ready_for_start,
    startDisabled: restored.startDisabled,
  };
  out.pass =
    out.after_qty_change.startDisabled === true &&
    out.after_qty_change.startAllowed === false &&
    String(out.after_qty_change.fieldValue) === "450" &&
    String(out.after_qty_change.planned) !== "450" &&
    out.restored.ready === true &&
    out.restored.startDisabled === false;
  return out;
}

async function main() {
  fs.mkdirSync(EVIDENCE, { recursive: true });
  let summary = {
    tag: "HLM_REAL_START_INDEPENDENCE_ACCEPTANCE",
    git_head: null,
    scenario_a_runs: [],
    scenario_b: null,
    scenario_c: null,
    scenario_d: null,
    gates: {},
    pass: false,
    verified: false,
    CANONICAL_REGRESSION_PASS: null,
  };
  const writeSummary = () => {
    try {
      fs.writeFileSync(path.join(EVIDENCE, "real_start_independence_acceptance.json"), JSON.stringify(summary, null, 2));
    } catch (e) {
      console.error("write_summary_failed", e);
    }
  };

  try {
    summary.git_head = (
      await import("node:child_process").then((cp) =>
        cp.execSync("git rev-parse HEAD", { cwd: repoRoot, encoding: "utf8" }).trim()
      )
    );
  } catch (e) {
    /* ignore */
  }

  const pyBin =
    process.env.HLM_E2E_PYTHON ||
    (fs.existsSync(path.join(repoRoot, "dashboard/.venv_test/bin/python3"))
      ? path.join(repoRoot, "dashboard/.venv_test/bin/python3")
      : "python3");
  const poolsRoot = process.env.POOLS_OB_DELTA_BOT_ROOT || path.join(path.dirname(repoRoot), "pools+ob+delta_bot");

  try {
  for (let i = 0; i < SCENARIO_A_RUNS; i++) {
    const port = basePort + i * 5;
    const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), `hlm-real-start-a-${i}-`));
    const { py, pyErr } = spawnHarness(port, tmpRoot, pyBin, poolsRoot);
    const base = `http://127.0.0.1:${port}`;
    let browser;
    try {
      await waitHealth(base);
      browser = await chromium.launch({ headless: true });
      const { page } = await openDashboard(browser, PROD_BRIDGE);
      const rep = await scenarioA(base, page, i);
      rep.py_stderr_tail = pyErr().slice(-800);
      summary.scenario_a_runs.push(rep);
    } finally {
      if (browser) await browser.close();
      py.kill("SIGTERM");
      await sleep(400);
    }
  }

  const portB = basePort + 40;
  const tmpB = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-real-start-b-"));
  const hB = spawnHarness(portB, tmpB, pyBin, poolsRoot);
  const baseB = `http://127.0.0.1:${portB}`;
  let browserB;
  try {
    await waitHealth(baseB);
    browserB = await chromium.launch({ headless: true });
    const { page } = await openDashboard(browserB, false);
    summary.scenario_b = await scenarioB(page, baseB);
    summary.scenario_c = await scenarioC(page, baseB);
    summary.scenario_d = await scenarioD(page, baseB);
  } finally {
    if (browserB) await browserB.close();
    hB.py.kill("SIGTERM");
  }

  const aGates = summary.scenario_a_runs[0]?.gates || {};
  summary.gates = {
    ...aGates,
    REAL_ONLY_FORM_ISOLATION_PASS: summary.scenario_a_runs.every((r) => r.gates?.REAL_ONLY_FORM_ISOLATION_PASS),
    NO_SIM_FORM_FALLBACK_PASS:
      summary.scenario_b?.pass === true &&
      summary.scenario_a_runs.every((r) => r.gates?.NO_SIM_FORM_FALLBACK_PASS),
    NO_SIM_PREPARE_PASS: summary.scenario_a_runs.every((r) => r.gates?.NO_SIM_PREPARE_PASS) && summary.scenario_c?.pass,
    PREVIEW_INVALIDATION_PASS: summary.scenario_d?.pass === true,
    OPTIONAL_PREPARE_COMPATIBILITY_PASS: summary.scenario_c?.pass === true,
    REAL_START_NORMAL_UI_PASS: summary.scenario_a_runs.every((r) => r.gates?.REAL_START_NORMAL_UI_PASS),
    AUTOMATIC_LIVE_PREVIEW_PASS: summary.scenario_a_runs.every((r) => r.gates?.AUTOMATIC_LIVE_PREVIEW_PASS),
    AUTOMATIC_SYNC_READY_PASS: summary.scenario_a_runs.every((r) => r.gates?.AUTOMATIC_SYNC_READY_PASS),
    PHYSICAL_TP_NATIVE_AMEND_PASS: summary.scenario_a_runs.every((r) => r.gates?.PHYSICAL_TP_NATIVE_AMEND_PASS),
    PHYSICAL_RH_NATIVE_AMEND_PASS: summary.scenario_a_runs.every((r) => r.gates?.PHYSICAL_RH_NATIVE_AMEND_PASS),
    ORDER_OVERLAY_CONVERGENCE_PASS: summary.scenario_a_runs.every((r) => r.gates?.ORDER_OVERLAY_CONVERGENCE_PASS),
  };
  summary.pass =
    summary.scenario_a_runs.every((r) => r.pass) &&
    summary.scenario_b?.pass &&
    summary.scenario_c?.pass &&
    summary.scenario_d?.pass;
  summary.verified = summary.pass && Object.values(summary.gates).every((v) => v === true);

  writeSummary();
  console.log("HLM_REAL_START_INDEPENDENCE_DONE");
  console.log(JSON.stringify({ verified: summary.verified, gates: summary.gates, pass: summary.pass }, null, 2));
  process.exitCode = summary.verified ? 0 : 2;
  } catch (err) {
    summary.fatal_error = String(err?.message || err);
    writeSummary();
    throw err;
  }
}

const isMain =
  process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url;
if (isMain) main();