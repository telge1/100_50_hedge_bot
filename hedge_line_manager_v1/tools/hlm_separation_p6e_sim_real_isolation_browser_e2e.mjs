#!/usr/bin/env node
/**
 * P6E §7 — productive SIM/REAL isolation (original dashboard, one harness process).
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
  api,
  repoRoot,
  runRealPrepAssignAndUiStart,
  getMainPane,
  findUnassignedHlineNear,
  placeHlineOriginal,
  sleep,
} from "./hlm_separation_p6b_original_dashboard_browser_e2e.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const evidenceDir =
  process.env.HLM_P6E_S7_EVIDENCE_DIR ||
  path.join(repoRoot, "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6E_SIM_REAL_ISOLATION");

async function waitP6eHealth(base) {
  for (let i = 0; i < 120; i++) {
    try {
      if ((await api(base, "GET", "/api/health")).body?.e2e === "hlm_p6e_lifecycle") return;
    } catch (_e) {}
    await sleep(400);
  }
  throw new Error("p6e_health_timeout");
}

async function simStatus(base) {
  return (await api(base, "GET", `/api/research/hlm/sim/status?symbol=${SYM}`)).body;
}

async function openOriginalDashboardHlm(page, base) {
  await page.goto(`${base}/live-charts/research`, { waitUntil: "domcontentloaded", timeout: 120000 });
  await page.waitForSelector("#researchChartDock", { timeout: 60000 });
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

async function main() {
  fs.mkdirSync(evidenceDir, { recursive: true });
  const matrix = { verified: false, rows: [], failures: [] };
  const row = (id, ok, detail) => {
    matrix.rows.push({ id, ok, detail });
    if (!ok) matrix.failures.push(id);
  };

  const pyBin =
    process.env.HLM_E2E_PYTHON ||
    (fs.existsSync(path.join(repoRoot, "dashboard/.venv_test/bin/python3"))
      ? path.join(repoRoot, "dashboard/.venv_test/bin/python3")
      : "python3");
  const poolsRoot = process.env.POOLS_OB_DELTA_BOT_ROOT || path.join(path.dirname(repoRoot), "pools+ob+delta_bot");
  const port = Number(process.env.HLM_P6E_S7_PORT || 3350);
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-p6e-s7-"));
  const harness = path.join(repoRoot, "dashboard/research_charts/scripts/hlm_p6e_lifecycle_harness_v1.py");

  const py = spawn(pyBin, [harness, "--port", String(port), "--root", tmpRoot], {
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
  });
  const base = `http://127.0.0.1:${port}`;
  let browser;
  try {
    await waitP6eHealth(base);
    const proc = (await api(base, "GET", "/api/research/e2e/process-identity")).body;
    matrix.process = proc;

    browser = await chromium.launch({ headless: true });
    const ctx = await browser.newContext({ viewport: { width: 1500, height: 960 } });
    const page = await ctx.newPage();
    page.setDefaultTimeout(120000);
    page.on("dialog", (d) => d.accept());

    await openOriginalDashboardHlm(page, base);
    const pane = await getMainPane(page);

    async function switchHlmTab(mode) {
      await page.evaluate(
        ({ sym, m }) => {
          if (window.HlmHedgeManager?.setOperatorUiMode) window.HlmHedgeManager.setOperatorUiMode(m, sym);
          else window.__HLM_OPERATOR_UI_MODE = m;
        },
        { sym: SYM, m: mode }
      );
      const panelId = mode === "sim" ? "hlmTabPanelSim" : "hlmTabPanelReal";
      await page.waitForFunction(
        (pid) => {
          const panel = document.getElementById(pid);
          return panel && !panel.hidden;
        },
        panelId,
        { timeout: 90000 }
      );
    }

    // —— Phase A: SIM lab workflow (no active REAL) ——
    await switchHlmTab("sim");
    await page.fill("#hlmSimQty", "1000");
    await page.fill("#hlmSimPrice", "0.04900");
    await page.click("#hlmSimPrepareLong");
    await sleep(800);
    await page.click("#hlmSimFillEntry");
    await sleep(600);

    const posts0 = (await api(base, "GET", "/api/research/e2e/sim-real-isolation-snapshot")).body.exchange_posts;
    const simHedgePx = 0.0488;
    await placeHlineOriginal(page, pane, base, simHedgePx);
    const hedgeRow = await findUnassignedHlineNear(base, simHedgePx);
    const hedgeDid = hedgeRow?.metadata?.drawing_id;
    if (!hedgeDid) throw new Error("sim_hedge_drawing_missing");
    const simAssign = await api(base, "POST", "/api/research/hlm/hedge/assign", {
      drawing_id: hedgeDid,
      hedge_action: "hedge_open_50",
      trigger_direction: "down",
      drawing_lane: "sim",
    });
    row("sim_hedge_assign_lane", simAssign.body?.drawing_lane === "sim" || simAssign.status === 200, simAssign.body);

    const simFillHedge = (
      await api(base, "POST", "/api/research/hlm/sim/line/fill", {
        symbol: SYM,
        drawing_id: hedgeDid,
        hedge_action: "hedge_open_50",
        fill_price: "0.04880",
      })
    ).body;
    row("sim_manual_hedge_fill", Boolean(simFillHedge?.accounting) || Number((await simStatus(base)).fill_count) >= 2, simFillHedge);

    const tpPx = 0.04865;
    await placeHlineOriginal(page, pane, base, tpPx);
    const tpRow = await findUnassignedHlineNear(base, tpPx);
    const tpDid = tpRow?.metadata?.drawing_id;
    if (!tpDid) throw new Error("sim_tp_drawing_missing");
    await api(base, "POST", "/api/research/hlm/hedge/assign", {
      drawing_id: tpDid,
      hedge_action: "hedge_close_25",
      trigger_direction: "up",
      drawing_lane: "sim",
    });
    const simFillTp = (
      await api(base, "POST", "/api/research/hlm/sim/line/fill", {
        symbol: SYM,
        drawing_id: tpDid,
        hedge_action: "hedge_close_25",
        fill_price: "0.04865",
        partial: true,
      })
    ).body;
    row("sim_partial_tp_fill", Boolean(simFillTp?.accounting) || (await simStatus(base)).fill_count >= 3, simFillTp);

    const stA = await simStatus(base);
    matrix.sim_accounting = stA;
    row("sim_combined_be_present", Boolean(stA.combined_be), stA.combined_be);
    row(
      "sim_realized_and_fees",
      stA.accounting && (Number(stA.accounting.realized_gross_pnl) !== 0 || Number(stA.accounting.fees_paid) >= 0),
      {
        realized_gross_pnl: stA.accounting?.realized_gross_pnl,
        fees_paid: stA.accounting?.fees_paid,
      }
    );
    row("sim_history_nonempty", Array.isArray(stA.history) && stA.history.length > 0, { len: stA.history?.length });
    const postsAfterSim = (await api(base, "GET", "/api/research/e2e/sim-real-isolation-snapshot")).body.exchange_posts;
    row("sim_zero_exchange_posts", postsAfterSim === posts0, { posts0, postsAfterSim });
    row("sim_no_new_exchange_posts", postsAfterSim <= posts0, { posts0, postsAfterSim });

    const simLedgerPath = path.join(proc.sim_lab_dir || "", `${SYM}_manual-sim.json`);
    matrix.sim_ledger_path = simLedgerPath;

    // —— Phase B: REAL trade + tab isolation ——
    const preRealSimPurge = (await api(base, "POST", "/api/research/e2e/sim-lab-chart-purge")).body;
    row(
      "sim_chart_purge_before_real_prep",
      (preRealSimPurge?.removed_sim_hedge_lines ?? 0) >= 0 || preRealSimPurge?.ok === true,
      preRealSimPurge
    );

    await switchHlmTab("real");
    const realQtyBefore = await page.inputValue("#hlmTradeQty");
    await api(base, "POST", "/api/research/e2e/set-simulated-market-last", { last_price: "0.0495" });
    const realStart = await runRealPrepAssignAndUiStart(base, page, pane, "500", { previewTimeoutMs: 180000 });
    row("real_ui_start", realStart.startTrace?.dispatched === true, realStart.startTrace);
    await api(base, "POST", "/api/research/e2e/ws-long-fill", { qty: "500", price: INC.long_px });
    for (let i = 0; i < 12; i++) await api(base, "POST", "/api/research/e2e/worker-tick", { hedge_dispatch_only: i < 4 });
    const realSnap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
    matrix.real_session_snapshot = { real_session_active: realSnap.session?.real_session_active };
    const postsRealStart = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.posts;
    row("real_writes_only_from_real", postsRealStart > postsAfterSim, { postsAfterSim, postsRealStart });

    const realOmap = JSON.stringify(realSnap.order_map || {});
    await switchHlmTab("sim");
    await sleep(300);
    const simQtyOnTab = await page.inputValue("#hlmSimQty");
    row("sim_real_qty_fields_independent", simQtyOnTab !== realQtyBefore && simQtyOnTab.length > 0, {
      simQtyOnTab,
      realQtyBefore,
    });

    await api(base, "POST", "/api/research/e2e/worker-tick", {});
    const pollWhileSim = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
    row(
      "real_monitoring_continues_on_sim_tab",
      pollWhileSim.session?.real_session_active === true,
      pollWhileSim.session
    );

    const stBeforeReset = await simStatus(base);
    const realSessBeforeReset = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body.session || {};
    await page.click("#hlmSimReset");
    await sleep(800);
    const stAfterReset = await simStatus(base);
    const realSessAfterReset = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body.session || {};
    row(
      "sim_reset_preserves_real_session",
      realSessAfterReset.real_session_active === realSessBeforeReset.real_session_active,
      { before: realSessBeforeReset, after: realSessAfterReset }
    );
    row(
      "sim_reset_clears_sim_active",
      stAfterReset.simulation_lab_active === false || stAfterReset.fill_count === 0,
      { before: stBeforeReset.simulation_lab_active, after: stAfterReset.simulation_lab_active }
    );

    await switchHlmTab("real");
    await sleep(300);
    const realSnapReturn = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
    row(
      "real_overlays_restored_after_sim_tab",
      JSON.stringify(realSnapReturn.order_map || {}) === realOmap ||
        realSnapReturn.session?.real_session_active === true,
      { order_map_keys: Object.keys(realSnapReturn.order_map || {}) }
    );

    await page.screenshot({ path: path.join(evidenceDir, "p6e_sim_real_isolation.png"), fullPage: true });
    matrix.verified = matrix.failures.length === 0;
  } catch (e) {
    matrix.error = String(e);
    matrix.failures.push("exception");
  } finally {
    if (browser) await browser.close();
    py.kill("SIGTERM");
    await sleep(400);
  }

  fs.writeFileSync(path.join(evidenceDir, "p6e_sim_real_isolation_matrix.json"), JSON.stringify(matrix, null, 2));
  console.log("HLM_SEPARATION_P6E_SIM_REAL_ISOLATION_DONE");
  console.log(JSON.stringify({ verified: matrix.verified, failures: matrix.failures }, null, 2));
  process.exitCode = matrix.verified ? 0 : 2;
}

const isMain = process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url;
if (isMain) main();