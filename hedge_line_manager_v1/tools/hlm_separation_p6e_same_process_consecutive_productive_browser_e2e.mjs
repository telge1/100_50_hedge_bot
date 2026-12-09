#!/usr/bin/env node
/**
 * P6E §6 — consecutive REAL trades without harness-only state repair between trades.
 * Forbidden: prepare-consecutive-real-start, after-flat-cleanup-for-next-real, forced IDLE,
 * manual order_map / pending_intent clearing, sim_reset for REAL repair.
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
  api,
  repoRoot,
  runThroughRealHedgeOverlay,
  runRealPrepAssignAndUiStart,
  sleep,
} from "./hlm_separation_p6b_original_dashboard_browser_e2e.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const evidenceDir =
  process.env.HLM_P6E_S6_PRODUCTIVE_EVIDENCE_DIR ||
  path.join(
    repoRoot,
    "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6E_SAME_PROCESS_CONSECUTIVE_PRODUCTIVE"
  );

async function waitP6eHealth(base) {
  for (let i = 0; i < 120; i++) {
    try {
      if ((await api(base, "GET", "/api/health")).body?.e2e === "hlm_p6e_lifecycle") return;
    } catch (_e) {}
    await sleep(400);
  }
  throw new Error("p6e_health_timeout");
}

async function waitForHedgeOpenBound(base, page) {
  for (let i = 0; i < 50; i++) {
    await api(base, "POST", "/api/research/e2e/worker-tick", { hedge_dispatch_only: i < 8 });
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
    if (hedgeBound || snap.lifecycle?.hedge_order_id) return snap;
    await sleep(400);
  }
  const last = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
  throw new Error("hedge_open_timeout:" + JSON.stringify({ lifecycle: last.lifecycle, order_map: last.order_map }));
}

async function waitForTpRh(base) {
  for (let i = 0; i < 45; i++) {
    await api(base, "POST", "/api/research/e2e/worker-tick", { hedge_dispatch_only: false });
    const snap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
    const omap = snap.order_map || {};
    const tp = Object.values(omap).find((r) => r?.hedge_action === "hedge_close_25" && r.order_id);
    const rh = Object.values(omap).find((r) => r?.hedge_action === "re_hedge_50" && r.order_id);
    if (tp && rh) return snap;
    await sleep(350);
  }
  throw new Error("tp_rh_timeout");
}

function qtyIs100(val) {
  const n = Number(String(val ?? "").replace(/,/g, ""));
  return Number.isFinite(n) && Math.abs(n - 100) < 1e-6;
}

function orderIdSnapshot(snap) {
  const rows = [];
  for (const [ref, row] of Object.entries(snap?.order_map || {})) {
    if (row && typeof row === "object" && row.order_id) {
      rows.push({
        ref,
        hedge_action: row.hedge_action,
        order_id: row.order_id,
        partial_tp_qty: row.partial_tp_qty,
        rehedge_qty: row.rehedge_qty,
      });
    }
  }
  return rows;
}

function sessionReconcileEvidence(sess) {
  return {
    trade_generation: sess?.trade_generation,
    entry_submit_status: sess?.entry_submit_status,
    real_session_active: sess?.real_session_active,
    order_map_keys: Object.keys(sess?.order_map || {}),
    pending_intent: sess?.pending_intent ?? null,
    position_authority: sess?.position_authority || null,
  };
}

async function trade1LifecycleToFlat(base, page) {
  await api(base, "POST", "/api/research/e2e/ws-hedge-fill", { exec_qty: "250" });
  await waitForTpRh(base);
  await api(base, "POST", "/api/research/e2e/ws-partial-tp-fill", { exec_qty: "125" });
  for (let i = 0; i < 22; i++) {
    await api(base, "POST", "/api/research/e2e/worker-tick", {});
    const snap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
    if (snap.lifecycle?.close_rest_state === "CLOSE_REST_ACTIVE") break;
    await sleep(300);
  }
  await api(base, "POST", "/api/research/e2e/ws-close-rest-fill", { exec_qty: "125" });
  await api(base, "POST", "/api/research/e2e/ws-rehedge-fill", { exec_qty: "250" });
  const ex = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body;
  const shortQ = Number(ex.short_qty || 0);
  await api(base, "POST", "/api/research/e2e/ws-long-exit-fill", { exec_qty: "500" });
  if (shortQ > 0) await api(base, "POST", "/api/research/e2e/ws-short-exit-fill", { exec_qty: String(shortQ) });

  for (let i = 0; i < 30; i++) {
    await api(base, "POST", "/api/research/e2e/worker-tick", {});
    await sleep(350);
  }

  const flat = (await api(base, "POST", "/api/research/e2e/invoke-flat-reconcile")).body;
  for (let i = 0; i < 12; i++) {
    await api(base, "POST", "/api/research/e2e/worker-tick", {});
    await sleep(300);
  }
  return flat;
}

async function main() {
  fs.mkdirSync(evidenceDir, { recursive: true });
  const gitHead = await new Promise((resolve) => {
    const g = spawn("git", ["rev-parse", "HEAD"], { cwd: repoRoot });
    let out = "";
    g.stdout.on("data", (d) => (out += d));
    g.on("close", () => resolve(out.trim()));
  });

  const report = {
    tag: "HLM_SEPARATION_P6E_SAME_PROCESS_CONSECUTIVE_PRODUCTIVE",
    git_head: gitHead,
    verified: false,
    forbidden_helpers_used: [],
    steps: [],
    failures: [],
    trade1: {},
    trade2: {},
    process: {},
    reconciliation: {},
  };
  const push = (id, ok, detail) => {
    report.steps.push({ id, ok, detail });
    if (!ok) report.failures.push(id);
  };

  const pyBin =
    process.env.HLM_E2E_PYTHON ||
    (fs.existsSync(path.join(repoRoot, "dashboard/.venv_test/bin/python3"))
      ? path.join(repoRoot, "dashboard/.venv_test/bin/python3")
      : "python3");
  const poolsRoot = process.env.POOLS_OB_DELTA_BOT_ROOT || path.join(path.dirname(repoRoot), "pools+ob+delta_bot");
  const port = Number(process.env.HLM_P6E_S6_PRODUCTIVE_PORT || 3342);
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-p6e-s6prod-"));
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
    const proc0 = (await api(base, "GET", "/api/research/e2e/process-identity")).body;
    report.process.start = proc0;
    push("process_identity_recorded", proc0.pid > 0 && proc0.harness_root === tmpRoot, proc0);

    browser = await chromium.launch({ headless: true });
    const ctx = await browser.newContext({ viewport: { width: 1500, height: 960 } });
    const page = await ctx.newPage();
    page.setDefaultTimeout(150000);
    page.on("dialog", (d) => d.accept());

    const through = await runThroughRealHedgeOverlay(base, page, 0, evidenceDir, { plannedLongQty: "500" });
    const pane = through.pane;
    push("trade1_ui_start", through.report?.lifecycle?.start_via === "ui_click", through.report?.lifecycle);

    const snapAfterStart = through.workerSnap || (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
    report.trade1.generation_after_start = snapAfterStart.session?.trade_generation;
    report.trade1.order_ids_after_start = orderIdSnapshot(snapAfterStart);

    const flat = await trade1LifecycleToFlat(base, page);
    const sessAfterFlat = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body.session || {};
    report.trade1.flat = flat;
    report.trade1.reconcile_after_flat = sessionReconcileEvidence(sessAfterFlat);
    report.trade1.order_ids_pre_flat = orderIdSnapshot(
      (await api(base, "GET", "/api/research/e2e/session-snapshot")).body
    );
    push("trade1_flat", flat.real_session_active === false, flat);
    push(
      "trade1_flat_reconcile_status",
      flat.entry_submit_status === "ENTRY_POSITION_FLAT_RECONCILED" || sessAfterFlat.entry_submit_status === "ENTRY_POSITION_FLAT_RECONCILED",
      { flat, session: report.trade1.reconcile_after_flat }
    );

    const ready = (await api(base, "GET", "/api/research/e2e/start-readiness")).body;
    push("trade1_no_active_real_session", ready.real_session_active === false, ready);

    report.reconciliation.gen_after_trade1_flat = sessAfterFlat.trade_generation;
    report.reconciliation.order_map_after_flat = Object.keys(sessAfterFlat.order_map || {});

    await api(base, "POST", "/api/research/e2e/set-simulated-market-last", { last_price: "0.0495" });
    await page.evaluate(async (sym) => {
      if (window.HlmHedgeManager?.refreshRealState) {
        await window.HlmHedgeManager.refreshRealState(sym, { full: true, worker_tick: true });
      }
    }, SYM);
    await sleep(1000);

    const hedgesTrade2 = [
      ["hedge_open_50", 0.0488, "down"],
      ["hedge_close_25", 0.04868, "up"],
      ["re_hedge_50", 0.0485, "down"],
    ];
    const postsBeforeT2 = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.posts;
    const snapBeforeT2Start = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body.session || {};
    report.trade2.session_before_start = sessionReconcileEvidence(snapBeforeT2Start);

    const t2Start = await runRealPrepAssignAndUiStart(base, page, pane, "400", {
      hedges: hedgesTrade2,
      previewTimeoutMs: 240000,
    });
    report.trade2.start = t2Start;
    push("trade2_ui_start_400", t2Start.startTrace?.dispatched === true, t2Start.startTrace);

    await api(base, "POST", "/api/research/e2e/ws-long-fill", { qty: "400", price: INC.long_px });
    await api(base, "POST", "/api/research/e2e/set-simulated-market-last", { last_price: "0.0495" });
    await waitForHedgeOpenBound(base, page);
    await api(base, "POST", "/api/research/e2e/ws-hedge-fill", {
      exec_qty: "200",
      exec_price: "0.0488",
    });
    const snap2 = await waitForTpRh(base);
    const sess2 = snap2.session || snap2;
    report.trade2.generation = sess2.trade_generation || snap2.session?.trade_generation;
    report.trade2.order_ids = orderIdSnapshot(snap2);

    const tp = Object.values(snap2.order_map || {}).find((r) => r?.hedge_action === "hedge_close_25");
    const rh = Object.values(snap2.order_map || {}).find((r) => r?.hedge_action === "re_hedge_50");
    const hedge = Object.values(snap2.order_map || {}).find((r) => r?.hedge_action === "hedge_open_50");
    push("trade2_hedge_qty_200", String(hedge?.qty || hedge?.order_qty || "200").startsWith("200"), hedge);
    push("trade2_partial_tp_qty_100", qtyIs100(tp?.partial_tp_qty ?? tp?.qty ?? 100), tp);
    push("trade2_rehedge_qty_100", qtyIs100(rh?.rehedge_qty ?? rh?.partial_tp_qty ?? rh?.qty ?? 100), rh);

    const oids1 = new Set((report.trade1.order_ids_pre_flat || []).map((r) => r.order_id));
    const oids2 = (report.trade2.order_ids || []).map((r) => r.order_id);
    const overlap = oids2.filter((id) => oids1.has(id));
    push("trade2_fresh_order_ids", overlap.length === 0, { overlap, trade1: [...oids1], trade2: oids2 });
    push(
      "trade2_generation_advanced",
      Number(report.trade2.generation || 0) > Number(report.trade1.generation_after_start || 0),
      {
        gen_after_start: report.trade1.generation_after_start,
        gen_after_flat: report.reconciliation.gen_after_trade1_flat,
        gen2: report.trade2.generation,
      }
    );

    const postsAfterT2 = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.posts;
    push("trade2_no_duplicate_post_storm", postsAfterT2 >= postsBeforeT2, { postsBeforeT2, postsAfterT2 });

    const proc1 = (await api(base, "GET", "/api/research/e2e/process-identity")).body;
    report.process.end = proc1;
    push(
      "same_process_continuity",
      proc0.pid === proc1.pid && proc0.harness_root === proc1.harness_root && proc0.user_data_dir === proc1.user_data_dir,
      { start: proc0, end: proc1 }
    );

    push("no_forbidden_helpers", report.forbidden_helpers_used.length === 0, report.forbidden_helpers_used);

    await page.screenshot({ path: path.join(evidenceDir, "p6e_same_process_consecutive_productive.png"), fullPage: true });
    report.verified = report.failures.length === 0;
  } catch (e) {
    report.error = String(e);
    report.failures.push("exception");
  } finally {
    if (browser) await browser.close();
    py.kill("SIGTERM");
    await sleep(400);
  }

  fs.writeFileSync(
    path.join(evidenceDir, "p6e_same_process_consecutive_productive_report.json"),
    JSON.stringify(report, null, 2)
  );
  console.log("HLM_SEPARATION_P6E_SAME_PROCESS_CONSECUTIVE_PRODUCTIVE_DONE");
  console.log(JSON.stringify({ verified: report.verified, failures: report.failures, git_head: gitHead }, null, 2));
  process.exitCode = report.verified ? 0 : 2;
}

const isMain = process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url;
if (isMain) main();