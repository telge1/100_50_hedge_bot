#!/usr/bin/env node
/**
 * HLM P6E — UI START lifecycle + Close Rest / Re-Hedge scenarios (fake exchange).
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
  countExitKind,
  harness,
  repoRoot,
  runThroughRealHedgeOverlay,
  sleep,
} from "./hlm_separation_p6b_original_dashboard_browser_e2e.mjs";

async function waitP6eHealth(base) {
  for (let i = 0; i < 120; i++) {
    try {
      const h = (await api(base, "GET", "/api/health")).body;
      if (h?.e2e === "hlm_p6e_lifecycle") return;
    } catch (_e) {
      /* harness still starting */
    }
    await sleep(500);
  }
  throw new Error("p6e_health_timeout");
}

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const basePort = Number(process.env.HLM_P6E_E2E_PORT || 3310);
const evidenceDir =
  process.env.HLM_P6E_EVIDENCE_DIR ||
  path.join(repoRoot, "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6E_BROWSER_E2E");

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
  for (let i = 0; i < 25; i++) {
    const snap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
    const lc = snap.lifecycle || {};
    const cr = (snap.order_map || {}).close_rest_auto_v1 || {};
    if (lc.close_rest_state === "CLOSE_REST_ACTIVE" && cr.order_id) return snap;
    await api(base, "POST", "/api/research/e2e/worker-tick", {});
    await sleep(350);
  }
  throw new Error("close_rest_active_timeout");
}

async function runLifecycle(base, page, scenario, runIdx, runDir) {
  const report = { runIdx, scenario, steps: [], pass: false, failures: [] };
  const push = (name, ok, detail = {}) => {
    report.steps.push({ name, ok, ...detail });
    if (!ok) report.failures.push(name);
  };

  const through = await runThroughRealHedgeOverlay(base, page, runIdx, runDir);
  push("ui_start_long_hedge", through.report?.lifecycle?.start_via === "ui_click", through.report?.lifecycle || {});
  await api(base, "POST", "/api/research/e2e/ws-hedge-fill", { exec_qty: INC.long_qty === "500" ? "250" : "250" });
  await waitForTpRh(base);
  const partial = (await api(base, "POST", "/api/research/e2e/ws-partial-tp-fill", { exec_qty: "125" })).body;
  push("partial_tp_fill", partial.ok === true, { short_qty: partial.short_qty, long_qty: partial.long_qty });
  const postTp = await waitCloseRestActive(base);
  push("close_rest_active", true, { state: postTp.lifecycle?.close_rest_state });

  const ovs = (await api(base, "GET", `/api/research/overlays?symbol=${SYM}&timeframe=5m`)).body.overlays || [];
  push(
    "single_tp_rh_overlays",
    countExitKind(ovs, "hedge_close_25_real").length === 1 && countExitKind(ovs, "re_hedge_real").length === 1,
    { orange: countExitKind(ovs, "hedge_close_25_real").length, violet: countExitKind(ovs, "re_hedge_real").length }
  );

  if (scenario === "B") {
    const cr = (await api(base, "POST", "/api/research/e2e/ws-close-rest-fill", { exec_qty: "125" })).body;
    const amend = (cr.rehedge_coordination || {}).rehedge_qty_amend || {};
    push("scenario_b_cr_fill_rh_amend", Number(amend.actual_exchange_writes || 0) > 0, { coord: cr.rehedge_coordination });
    const rh = (await api(base, "POST", "/api/research/e2e/ws-rehedge-fill", { exec_qty: "250" })).body;
    push("scenario_b_rh_fill", rh.short_qty === "250", { rh });
  } else {
    const rh = (await api(base, "POST", "/api/research/e2e/ws-rehedge-fill", { exec_qty: "125" })).body;
    const cancel = (rh.rehedge_coordination || {}).close_rest_cancel || {};
    const ex = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body;
    const crOid = (postTp.order_map || {})["close_rest_auto_v1"]?.order_id;
    const stillOpen = (ex.conditional || []).some((r) => String(r.orderId) === String(crOid));
    push(
      "scenario_a_rh_before_cr_cancel",
      rh.short_qty === "250" && (Number(cancel.actual_exchange_writes || 0) > 0 || !stillOpen),
      { rh, cancel, stillOpen }
    );
  }

  await page.screenshot({ path: path.join(runDir, `p6e_${scenario}_final.png`), fullPage: true });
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
  const scenarios = ["B", "A"];

  for (let i = 0; i < scenarios.length; i++) {
    const scenario = scenarios[i];
    const port = basePort + i * 3;
    const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), `hlm-p6e-${scenario}-`));
    const runDir = path.join(evidenceDir, `run_${scenario}`);
    fs.mkdirSync(runDir, { recursive: true });
    const py = spawn(
      pyBin,
      [path.join(repoRoot, "dashboard/research_charts/scripts/hlm_p6e_lifecycle_harness_v1.py"), "--port", String(port), "--root", tmpRoot],
      {
        cwd: repoRoot,
        env: {
          ...process.env,
          HLM_FORBID_LIVE_EXCHANGE_WRITES: "1",
          HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
          HLM_TRADE_COORDINATOR_ENFORCEMENT: "1",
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
      summary.runs.push(await runLifecycle(base, page, scenario, i, runDir));
    } catch (e) {
      summary.failures.push({ scenario, error: String(e) });
    } finally {
      if (browser) await browser.close();
      py.kill("SIGTERM");
      await sleep(400);
    }
  }

  summary.verified = summary.runs.length === 2 && summary.runs.every((r) => r.pass) && summary.failures.length === 0;
  fs.writeFileSync(path.join(evidenceDir, "p6e_browser_report.json"), JSON.stringify(summary, null, 2));
  console.log("HLM_SEPARATION_P6E_COMPLETE_TRADE_LIFECYCLE_BROWSER_E2E_DONE");
  console.log(JSON.stringify({ verified: summary.verified, failures: summary.failures }, null, 2));
  process.exitCode = summary.verified ? 0 : 2;
}

const isMain = process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url;
if (isMain) main();