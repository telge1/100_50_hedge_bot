#!/usr/bin/env node
/**
 * HLM Separation P6C — authoritative REAL chart + status price display (original dashboard).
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
  countExitKind,
  harness,
  normPrice5,
  refreshProductiveHlmUi,
  repoRoot,
  runThroughRealHedgeOverlay,
  sleep,
  waitHealth,
} from "./hlm_separation_p6b_original_dashboard_browser_e2e.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const basePort = Number(process.env.HLM_P6C_E2E_PORT || 3270);
const RUNS = Math.max(2, Number(process.env.HLM_P6C_RUN_COUNT || "2"));
const evidenceDir =
  process.env.HLM_P6C_EVIDENCE_DIR ||
  path.join(repoRoot, "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6C_BROWSER_E2E");

const PRICE = {
  tp_drawing: INC.hedges[1][1],
  tp_confirmed: "0.04883",
  rh_drawing: INC.hedges[2][1],
  hedge_qty: "250",
  long_qty: INC.long_qty,
};

async function collectDomPanel(page) {
  return page.evaluate(() => {
    const list = document.getElementById("hlmLinesList");
    const lines = list ? [...list.querySelectorAll("li.hlm-line-row")] : [];
    const rowTexts = lines.map((li) => {
      const price = li.querySelector(".hlm-line-price");
      const label = li.querySelector(".hlm-line-label");
      const st = li.querySelector(".hlm-line-st");
      return {
        text: li.innerText,
        price: price?.textContent?.trim() || "",
        label: label?.textContent?.trim() || "",
        status: st?.textContent?.trim() || "",
        drawingId: li.dataset.drawingId || "",
      };
    });
    return {
      listText: list?.innerText?.trim() || "",
      rows: rowTexts,
      longSize: document.getElementById("hlmLongSize")?.innerText?.trim() || "",
      shortSize: document.getElementById("hlmShortSize")?.innerText?.trim() || "",
      panelMode: document.getElementById("hlmPanelMode")?.innerText?.trim() || "",
      startDisabled: document.getElementById("hlmLiveStartBtn")?.disabled === true,
      tradeBox: document.getElementById("hlmTradeBox")?.innerText?.slice(0, 600) || "",
    };
  });
}

async function collectPriceEvidence(page, base) {
  const st = (await api(base, "GET", `/api/research/hlm/status?symbol=${SYM}`)).body;
  const snap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
  const ov = (await api(base, "GET", `/api/research/overlays?symbol=${SYM}&timeframe=5m`)).body.overlays || [];
  const ex = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body;
  const dom = await collectDomPanel(page);
  const tpLine = (st.lines || []).find((r) => r.hedge_action === "hedge_close_25");
  const rhLine = (st.lines || []).find((r) => r.hedge_action === "re_hedge_50");
  const tpOv = countExitKind(ov, "hedge_close_25_real")[0];
  const rhOv = countExitKind(ov, "re_hedge_real")[0];
  const omap = snap.order_map || {};
  const tpMap = Object.values(omap).find((r) => r?.hedge_action === "hedge_close_25");
  const rhMap = Object.values(omap).find((r) => r?.hedge_action === "re_hedge_50");
  return {
    status: {
      mode: st.mode,
      tpLine,
      rhLine,
      position: st.position,
    },
    order_map: { tp: tpMap, rh: rhMap },
    overlays: {
      tp_price: tpOv?.price,
      tp_axis: tpOv?.metadata?.axis_price_label,
      rh_price: rhOv?.price,
      rh_axis: rhOv?.metadata?.axis_price_label,
      orange_count: countExitKind(ov, "hedge_close_25_real").length,
      violet_count: countExitKind(ov, "re_hedge_real").length,
    },
    exchange_conditional: ex.conditional || [],
    dom,
  };
}

async function waitForTpRhWorker(base, maxTicks = 35) {
  for (let i = 0; i < maxTicks; i++) {
    await api(base, "POST", "/api/research/e2e/worker-tick", {});
    const snap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
    const omap = snap.order_map || {};
    const tp = Object.values(omap).find((r) => r?.hedge_action === "hedge_close_25" && r.order_id);
    const rh = Object.values(omap).find((r) => r?.hedge_action === "re_hedge_50" && r.order_id);
    if (tp && rh) return snap;
    await sleep(500);
  }
  const last = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
  throw new Error("tp_rh_worker_timeout:" + JSON.stringify({ order_map: last.order_map, lifecycle: last.lifecycle }));
}

async function runP6cLifecycle(base, page, runIdx, runEvidence) {
  const { report, pane } = await runThroughRealHedgeOverlay(base, page, runIdx, runEvidence);
  report.p6c = { worker_phases: {}, price: {}, polls: [], pass: false };

  const postsBeforeFill = (await api(base, "GET", "/api/research/e2e/isolation-proof")).body.exchange_post_count;

  await api(base, "POST", "/api/research/e2e/ws-hedge-fill", {
    exec_qty: PRICE.hedge_qty,
    exec_price: String(INC.hedges[0][1]),
  });
  report.p6c.worker_phases.hedge_fill = true;
  await sleep(900);

  const postFillSnap = await waitForTpRhWorker(base);
  report.p6c.worker_phases.tp_rh_bound = true;
  report.p6c.worker_phases.order_map = postFillSnap.order_map;

  await sleep(700);
  for (let i = 0; i < 4; i++) await api(base, "POST", "/api/research/e2e/worker-tick", {});

  await refreshProductiveHlmUi(page, SYM);
  await page.screenshot({ path: path.join(runEvidence, "03_post_hedge_fill_panel.png"), fullPage: true });

  let evidence = await collectPriceEvidence(page, base);
  report.p6c.price.initial = evidence;

  const tpConfirmed = String(
    evidence.order_map.tp?.confirmed_trigger_price || evidence.status.tpLine?.exchange_trigger_price || ""
  );
  const tpChartOverlay = evidence.overlays.tp_price ?? evidence.overlays.tp_axis;
  const tpDrawing = evidence.status.tpLine?.price ?? PRICE.tp_drawing;

  report.p6c.price.tp = {
    drawing: tpDrawing,
    confirmed: tpConfirmed,
    chart_overlay: tpChartOverlay,
    dom_row: evidence.dom.rows.find((r) => r.text.includes("25") || r.text.includes("Close")) || null,
  };

  const domPriceBlob = [
    evidence.dom.listText,
    ...evidence.dom.rows.map((r) => [r.text, r.price, r.label, r.status].join(" ")),
  ].join("\n");
  const pricesDiffer = (a, b) => normPrice5(a) !== normPrice5(b);
  const domDualOk =
    domPriceBlob.includes("Exch") &&
    normPrice5(tpConfirmed) === normPrice5(PRICE.tp_confirmed) &&
    domPriceBlob.includes(normPrice5(PRICE.tp_confirmed));
  const apiDualOk =
    evidence.status.tpLine &&
    normPrice5(tpConfirmed) === normPrice5(PRICE.tp_confirmed) &&
    normPrice5(evidence.status.tpLine.exchange_trigger_price) === normPrice5(PRICE.tp_confirmed) &&
    pricesDiffer(evidence.status.tpLine.price, evidence.status.tpLine.exchange_trigger_price);
  const chartUsesConfirmed =
    tpChartOverlay != null && normPrice5(tpChartOverlay) === normPrice5(PRICE.tp_confirmed) &&
    normPrice5(tpChartOverlay) !== normPrice5(PRICE.tp_drawing);

  report.p6c.f15b = {
    api_dual_price: apiDualOk,
    dom_dual_price: domDualOk,
    dom_list_nonempty: evidence.dom.rows.length > 0,
  };
  report.p6c.f15a = {
    chart_overlay_confirmed_not_drawing: chartUsesConfirmed,
    orange_line_count: evidence.overlays.orange_count,
    violet_line_count: evidence.overlays.violet_count,
  };

  const posOk =
    Number(evidence.dom.longSize) > 0 &&
    Number(evidence.dom.shortSize) > 0 &&
    Number(evidence.status.position?.long_size) > 0 &&
    Number(evidence.status.position?.short_size) > 0;

  report.p6c.position = {
    dom: { long: evidence.dom.longSize, short: evidence.dom.shortSize },
    api: evidence.status.position,
    ok: posOk,
  };

  report.p6c.start_locked = evidence.dom.startDisabled === true;

  for (let p = 0; p < 5; p++) {
    await refreshProductiveHlmUi(page, SYM);
    const poll = await collectPriceEvidence(page, base);
    report.p6c.polls.push({
      idx: p,
      tp_overlay: poll.overlays.tp_price,
      tp_confirmed: poll.order_map.tp?.confirmed_trigger_price,
      dom_list_len: poll.dom.rows.length,
      orange: poll.overlays.orange_count,
      violet: poll.overlays.violet_count,
    });
    await sleep(350);
  }

  const postsAfter = (await api(base, "GET", "/api/research/e2e/isolation-proof")).body.exchange_post_count;
  await page.click("#hlmTabBtnSim");
  await sleep(450);
  await page.click("#hlmTabBtnReal");
  await sleep(450);
  await refreshProductiveHlmUi(page, SYM);
  const afterTab = await collectPriceEvidence(page, base);
  report.p6c.tab_switch = {
    postsBeforeFill,
    postsAfter,
    dom_after_return: afterTab.dom.listText.slice(0, 400),
    tp_confirmed_stable: normPrice5(afterTab.order_map.tp?.confirmed_trigger_price) === normPrice5(PRICE.tp_confirmed),
  };

  await page.screenshot({ path: path.join(runEvidence, "04_price_panel_final.png"), fullPage: true });

  const pollsStable = report.p6c.polls.every(
    (p) => p.orange === 1 && p.violet === 1 && normPrice5(p.tp_overlay) === normPrice5(PRICE.tp_confirmed)
  );

  report.pass =
    report.lifecycle.start_via === "ui_click" &&
    report.p6c.f15b.api_dual_price &&
    report.p6c.f15b.dom_dual_price &&
    report.p6c.f15b.dom_list_nonempty &&
    report.p6c.f15a.chart_overlay_confirmed_not_drawing &&
    report.p6c.f15a.orange_line_count === 1 &&
    report.p6c.f15a.violet_line_count === 1 &&
    report.p6c.position.ok &&
    report.p6c.start_locked &&
    pollsStable &&
    postsAfter >= postsBeforeFill;

  report.p6c.pass = report.pass;
  return report;
}

async function main() {
  fs.mkdirSync(evidenceDir, { recursive: true });
  const summary = {
    tag: "HLM_SEPARATION_P6C_AUTHORITATIVE_REAL_PRICE_BROWSER_E2E",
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
    const port = basePort + runIdx * 2;
    const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), `hlm-p6c-${runIdx}-`));
    const runEvidence = path.join(evidenceDir, `run_${runIdx}`);
    fs.mkdirSync(runEvidence, { recursive: true });
    const py = spawn(pyBin, [harness, "--port", String(port), "--root", tmpRoot], {
      cwd: repoRoot,
      env: {
        ...process.env,
        HLM_E2E_P6B_ORIGINAL_DASHBOARD: "1",
        HLM_FORBID_LIVE_EXCHANGE_WRITES: "1",
        HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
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
      page = await browser.newPage({ viewport: { width: 1500, height: 960 } });
      page.setDefaultTimeout(55000);
      page.on("dialog", (d) => d.accept());
      const assignBodies = [];
      await page.route("**/api/research/hlm/hedge/assign", async (route) => {
        try {
          assignBodies.push(JSON.parse(route.request().postData() || "{}"));
        } catch (e) {
          assignBodies.push({});
        }
        await route.continue();
      });
      const runRep = await runP6cLifecycle(base, page, runIdx, runEvidence);
      runRep.py_stderr_tail = pyErr.slice(-800);
      runRep.tmpRoot = tmpRoot;
      summary.runs.push(runRep);
      if (!runRep.pass) summary.failures.push({ run: runIdx, report: runRep });
    } catch (err) {
      summary.failures.push({ run: runIdx, error: String(err), py_stderr: pyErr.slice(-1200) });
      try {
        if (page) await page.screenshot({ path: path.join(runEvidence, "error.png"), fullPage: true });
      } catch (e) {
        /* ignore */
      }
    } finally {
      if (browser) await browser.close();
      py.kill("SIGTERM");
      await sleep(400);
    }
  }

  summary.verified = summary.runs.length === RUNS && summary.runs.every((r) => r.pass) && summary.failures.length === 0;
  fs.writeFileSync(path.join(evidenceDir, "p6c_browser_report.json"), JSON.stringify(summary, null, 2));
  console.log("HLM_SEPARATION_P6C_AUTHORITATIVE_REAL_PRICE_BROWSER_E2E_DONE");
  console.log(JSON.stringify(summary, null, 2));
  process.exitCode = summary.verified ? 0 : 2;
}

const isMain =
  process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url;
if (isMain) main();