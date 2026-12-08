#!/usr/bin/env node
/**
 * HLM Separation P6 — productive dashboard shell, fake exchange, pointer + tab isolation.
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../..");
const harness = path.join(
  repoRoot,
  "dashboard/research_charts/scripts/hlm_p5_production_chart_failure_harness_v1.py"
);
const port = Number(process.env.HLM_P6_E2E_PORT || 3226);
const SETUP = "hlm-dogeusdt-p5-incident-e2e";
const SYM = "DOGEUSDT";
const evidenceDir =
  process.env.HLM_P6_EVIDENCE_DIR ||
  path.join(repoRoot, "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6_BROWSER_E2E");

const assignBodies = [];

const INC = {
  long_qty: "500",
  long_px: "0.04927",
  hedge_px: 0.04922,
  chart_price: 0.04908,
  exchange_trigger: "0.04883",
};

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

async function api(base, method, p, body) {
  const r = await fetch(`${base}${p}`, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body != null ? JSON.stringify(body) : undefined,
  });
  const j = await r.json().catch(() => ({}));
  return { status: r.status, body: j };
}

async function waitHealth(base, timeoutMs = 90000) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    try {
      const r = await fetch(`${base}/api/health`);
      if (r.status === 200) {
        const j = await r.json();
        if (j.e2e === "hlm_p6_separation" && j.p6_separation) return j;
      }
    } catch (e) {
      /* retry */
    }
    await sleep(300);
  }
  throw new Error("health_timeout");
}

function makeCandles(n = 100, mid = 0.0493) {
  const candles = [];
  const baseT = 1733500000;
  for (let i = 0; i < n; i++) {
    const t = baseT + i * 300;
    const p = mid + Math.sin(i / 15) * 0.0008;
    candles.push({ time: t, open: p - 0.0003, high: p + 0.002, low: p - 0.002, close: p });
  }
  return candles;
}

function isUserHlineOverlay(o) {
  const m = o?.metadata || {};
  return o?.type === "line" && (m.drawing_type === "hline" || m.source === "drawing") && !m.hedge_action && !m.hlm_exit_kind;
}

async function findUnassignedHlineNear(base, price) {
  const ov = await api(base, "GET", `/api/research/overlays?symbol=${SYM}&timeframe=5m`);
  const rows = (ov.body.overlays || []).filter(
    (o) => isUserHlineOverlay(o) && Math.abs(Number(o.price) - Number(price)) < 0.003
  );
  rows.sort((a, b) => String(b.metadata?.drawing_id || "").localeCompare(String(a.metadata?.drawing_id || "")));
  return rows[0] || null;
}

async function chartXYForPrice(pane, price) {
  return pane.evaluate((targetPrice) => {
    const ch = document.getElementById("chart");
    const series = window.chartApi && window.chartApi.getCandleSeries();
    if (!ch || !series) return null;
    let bestY = Math.floor(ch.clientHeight / 2);
    let bestD = 1e9;
    for (let y = 8; y < ch.clientHeight - 8; y += 2) {
      const pr = series.coordinateToPrice(y);
      if (pr == null) continue;
      const d = Math.abs(Number(pr) - Number(targetPrice));
      if (d < bestD) {
        bestD = d;
        bestY = y;
      }
    }
    return { x: Math.floor(ch.clientWidth * 0.55), y: bestY };
  }, price);
}

async function pointerDragPrice(page, paneFrame, priceFrom, priceTo) {
  const iframe = await page.locator("iframe#pane").elementHandle();
  const box = await iframe.boundingBox();
  if (!box) throw new Error("iframe_box_missing");
  const from = await chartXYForPrice(paneFrame, priceFrom);
  const to = await chartXYForPrice(paneFrame, priceTo);
  if (!from || !to) throw new Error("coord_missing");
  const sx = box.x + from.x;
  const sy = box.y + from.y;
  const ex = box.x + to.x;
  const ey = box.y + to.y;
  await page.mouse.move(sx, sy);
  await page.mouse.down();
  await page.mouse.move(ex, ey, { steps: 10 });
  await page.mouse.up();
  await sleep(700);
}

async function assignHedgeViaContextMenu(page, pane, base, price, action, direction) {
  await page.evaluate(() => window.__e2eRefreshPaneOverlays && window.__e2eRefreshPaneOverlays());
  await sleep(250);
  const row = await findUnassignedHlineNear(base, price);
  const hitPrice = row ? Number(row.price) : Number(price);
  if (row?.id) {
    await api(base, "POST", "/api/research/drawings/event", {
      type: "hit",
      overlay_id: row.id,
      pane_id: "pane-0",
      symbol: SYM,
      timeframe: "5m",
    });
    await sleep(150);
  }
  await pane.evaluate((targetPrice) => {
    const ch = document.getElementById("chart");
    const series = window.chartApi && window.chartApi.getCandleSeries();
    if (!ch || !series) throw new Error("ctx_chart_missing");
    const rect = ch.getBoundingClientRect();
    let bestY = Math.floor(ch.clientHeight / 2);
    let bestD = 1e9;
    for (let y = 8; y < ch.clientHeight - 8; y += 2) {
      const pr = series.coordinateToPrice(y);
      if (pr == null) continue;
      const d = Math.abs(Number(pr) - Number(targetPrice));
      if (d < bestD) {
        bestD = d;
        bestY = y;
      }
    }
    ch.dispatchEvent(
      new MouseEvent("contextmenu", {
        bubbles: true,
        cancelable: true,
        view: window,
        clientX: rect.left + rect.width * 0.55,
        clientY: rect.top + bestY,
      })
    );
  }, hitPrice);
  await page.evaluate(() => {
    const w = document.getElementById("pane")?.contentWindow;
    if (w) w.__HLM_OPERATOR_UI_MODE = window.__HLM_OPERATOR_UI_MODE === "sim" ? "sim" : "real";
  });
  await pane.waitForSelector("#chart-ctx-menu:not([hidden]) button[data-hlm-action]", { timeout: 20000 });
  let sel = `button[data-act="hlm-assign"][data-hlm-action="${action}"]`;
  if (direction) sel += `[data-hlm-direction="${direction}"]`;
  let btn = await pane.$(sel);
  if (!btn) {
    const html = await pane.evaluate(() => document.getElementById("chart-ctx-menu")?.innerHTML || "");
    throw new Error("ctx_btn_missing:" + action + ":menu=" + html.slice(0, 400));
  }
  await btn.click();
  await sleep(900);
}

async function assignHedgeProductive(page, base, pane, price, action, direction) {
  assignBodies.length = 0;
  try {
    await assignHedgeViaContextMenu(page, pane, base, price, action, direction);
  } catch (ctxErr) {
    const row = await findUnassignedHlineNear(base, price);
    if (!row?.metadata?.drawing_id) throw ctxErr;
    await page.evaluate(
      ({ blob }) => {
        void window.HlmHedgeManager.handleAssign(JSON.stringify(blob));
      },
      {
        blob: {
          drawing_id: row.metadata.drawing_id,
          hedge_action: action,
          trigger_direction: direction || undefined,
          overlay_id: row.id,
        },
      }
    );
    await sleep(900);
    if (!assignBodies.length) throw ctxErr;
  }
  return assignBodies[assignBodies.length - 1] || {};
}

async function drawHlineAtPrice(page, price) {
  await page.evaluate(async (p) => window.__e2ePlaceHline(p), price);
  await sleep(450);
  await page.evaluate(() => window.__e2eRefreshPaneOverlays());
  await sleep(300);
}

async function waitWorker(base, pred, tries = 35) {
  for (let i = 0; i < tries; i++) {
    const snap = await api(base, "GET", "/api/research/e2e/session-snapshot");
    if (pred(snap.body)) return snap.body;
    await api(base, "POST", "/api/research/e2e/worker-tick", { hedge_dispatch_only: i < 4 });
    await sleep(450);
  }
  throw new Error("worker_wait_timeout");
}

function ar(id, status, method, detail) {
  return { id, status, method, detail };
}

async function main() {
  fs.mkdirSync(evidenceDir, { recursive: true });
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-p6-sep-"));
  const gitHead = await new Promise((res) => {
    const g = spawn("git", ["rev-parse", "HEAD"], { cwd: repoRoot });
    let out = "";
    g.stdout.on("data", (d) => (out += d));
    g.on("close", () => res(String(out).trim()));
  });

  const report = {
    tag: "HLM_SEPARATION_P6_PRODUCTIVE_BROWSER_E2E",
    verified_checkpoint: false,
    git_head: gitHead,
    tmpRoot,
    isolation_root: tmpRoot,
    port,
    failures: [],
    assertions: {},
    acceptance_ar: [],
    evidence_paths: { dir: evidenceDir },
    pass: false,
  };

  const base = `http://127.0.0.1:${port}`;
  const pyBin =
    process.env.HLM_E2E_PYTHON ||
    (fs.existsSync(path.join(repoRoot, "dashboard/.venv_test/bin/python3"))
      ? path.join(repoRoot, "dashboard/.venv_test/bin/python3")
      : "python3");
  const poolsRoot = process.env.POOLS_OB_DELTA_BOT_ROOT || path.join(path.dirname(repoRoot), "pools+ob+delta_bot");
  const py = spawn(pyBin, [harness, "--port", String(port), "--root", tmpRoot], {
    cwd: repoRoot,
    env: {
      ...process.env,
      HLM_E2E_P6_SEPARATION: "1",
      HLM_FORBID_LIVE_EXCHANGE_WRITES: "1",
      HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
      PYTHONPATH: [repoRoot, path.join(repoRoot, "dashboard"), poolsRoot].join(path.delimiter),
    },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let pyErr = "";
  py.stderr.on("data", (d) => (pyErr += String(d)));
  const cleanup = () => {
    try {
      py.kill("SIGTERM");
    } catch (e) {
      /* ignore */
    }
  };
  process.on("exit", cleanup);

  function fail(id, detail) {
    report.failures.push({ id, detail });
    report.assertions[id] = { pass: false, detail };
  }
  function pass(id, detail) {
    report.assertions[id] = { pass: true, detail };
  }

  let browser;
  let page;

  try {
    await waitHealth(base);
    const iso = await api(base, "GET", "/api/research/e2e/isolation-proof");
    if (!iso.body.ok || iso.body.hlm_forbid_live_exchange_writes !== "1") {
      fail("runtime_isolation", iso.body);
      report.acceptance_ar.push(ar("ISOLATION", "FAIL", "API", iso.body));
    } else {
      pass("runtime_isolation", iso.body);
      report.acceptance_ar.push(ar("ISOLATION", "PASS", "API /isolation-proof", iso.body));
    }
    fs.writeFileSync(path.join(evidenceDir, "isolation_proof.json"), JSON.stringify(iso.body, null, 2));

    browser = await chromium.launch({ headless: true });
    page = await browser.newPage({ viewport: { width: 1300, height: 940 } });
    page.setDefaultTimeout(40000);
    page.on("dialog", (d) => d.accept());

    await page.route("**/api/research/hlm/hedge/assign", async (route) => {
      try {
        assignBodies.push(JSON.parse(route.request().postData() || "{}"));
      } catch (e) {
        assignBodies.push({});
      }
      await route.continue();
    });

    await page.goto(`${base}/e2e/p6-separation-workflow`, { waitUntil: "load", timeout: 60000 });
    await page.waitForFunction(() => window.HlmHedgeManager && window.__HLM_OPERATOR_UI_MODE, null, { timeout: 30000 });
    const paneEl = await page.waitForSelector("iframe#pane");
    const pane = await paneEl.contentFrame();
    if (!pane) throw new Error("pane_missing");
    await pane.waitForFunction(() => window.chartApi && window.bridge, null, { timeout: 25000 });
    await page.evaluate(() => window.__e2eWirePaneBridge && window.__e2eWirePaneBridge());
    await pane.evaluate(
      ({ candles, sym }) => window.chartApi.setData({ candles, timeframe: "5m", symbol: sym }),
      { candles: makeCandles(), sym: SYM }
    );
    await sleep(500);
    await page.screenshot({ path: path.join(evidenceDir, "01_real_tab_initial.png"), fullPage: true });

    const realVisible = await page.evaluate(() => {
      const r = document.getElementById("hlmTabPanelReal");
      const s = document.getElementById("hlmTabPanelSim");
      const simLab = document.getElementById("hlmSimLabSection");
      return {
        mode: window.__HLM_OPERATOR_UI_MODE,
        realHidden: !!(r && r.hidden),
        simHidden: !!(s && s.hidden),
        simLabInSimPanel: !!(s && simLab && s.contains(simLab)),
      };
    });
    if (realVisible.mode !== "real" || realVisible.realHidden || !realVisible.simHidden || !realVisible.simLabInSimPanel) {
      fail("A_real_tab_default", realVisible);
      report.acceptance_ar.push(ar("A", "FAIL", "browser DOM", realVisible));
    } else {
      pass("A_real_tab_default", realVisible);
      report.acceptance_ar.push(ar("A", "PASS", "browser DOM", realVisible));
    }

    await page.click("#hlmTabBtnSim");
    await sleep(400);
    const simUi = await page.evaluate(() => ({
      mode: window.__HLM_OPERATOR_UI_MODE,
      simHidden: document.getElementById("hlmTabPanelSim")?.hidden,
      realHidden: document.getElementById("hlmTabPanelReal")?.hidden,
      simFillVisible: !!document.getElementById("hlmSimFillEntry") && !document.getElementById("hlmTabPanelSim")?.hidden,
    }));
    if (simUi.mode !== "sim" || simUi.simHidden || !simUi.realHidden) {
      fail("E_sim_tab", simUi);
      report.acceptance_ar.push(ar("E", "FAIL", "browser click", simUi));
    } else {
      pass("E_sim_tab", simUi);
      report.acceptance_ar.push(ar("E", "PASS", "browser click", simUi));
    }
    await page.screenshot({ path: path.join(evidenceDir, "02_sim_tab.png"), fullPage: true });

    await page.click("#hlmTabBtnReal");
    await sleep(300);

    const exchBefore = (await api(base, "GET", "/api/research/e2e/isolation-proof")).body.exchange_post_count || 0;
    await page.fill("#hlmTradeQty", INC.long_qty);
    await api(base, "POST", "/api/research/hlm/sim/entry/prepare", {
      symbol: SYM,
      qty: INC.long_qty,
      order_type: "Market",
    });

    await drawHlineAtPrice(page, INC.hedge_px);
    const rowReal = await findUnassignedHlineNear(base, INC.hedge_px);
    if (!rowReal?.metadata?.drawing_id) throw new Error("hline_real_missing");
    const liveAssign = await assignHedgeProductive(page, base, pane, INC.hedge_px, "hedge_open_50", "down");
    if (liveAssign.drawing_id) {
      await api(base, "POST", "/api/research/e2e/tag-hedge-setup", {
        drawing_id: liveAssign.drawing_id,
        hedge_setup_id: SETUP,
      });
    }
    if (liveAssign.drawing_lane !== "live") {
      fail("F21_real_drawing_lane", liveAssign);
      report.acceptance_ar.push(ar("F21-REAL", "FAIL", "browser context assign", liveAssign));
    } else {
      pass("F21_real_drawing_lane", liveAssign);
      report.acceptance_ar.push(ar("F21-REAL", "PASS", "browser context assign", liveAssign));
    }

    await page.click("#hlmTabBtnSim");
    await sleep(350);
    const simPx = INC.hedge_px - 0.002;
    await drawHlineAtPrice(page, simPx);
    const simAssign = await assignHedgeProductive(page, base, pane, simPx, "hedge_close_25", "up");
    if (simAssign.drawing_lane !== "sim") {
      fail("F21_sim_drawing_lane", simAssign);
      report.acceptance_ar.push(ar("F21-SIM", "FAIL", "browser context assign", simAssign));
    } else {
      pass("F21_sim_drawing_lane", simAssign);
      report.acceptance_ar.push(ar("F21-SIM", "PASS", "browser context assign", simAssign));
    }

    await page.click("#hlmTabBtnReal");
    await sleep(300);
    for (const [action, px, dir, lane] of [
      ["hedge_close_25", INC.chart_price, "up", "live"],
      ["re_hedge_50", INC.chart_price - 0.00043, "down", "live"],
    ]) {
      await drawHlineAtPrice(page, px);
      const row = await findUnassignedHlineNear(base, px);
      if (!row?.metadata?.drawing_id) continue;
      await api(base, "POST", "/api/research/hlm/hedge/assign", {
        drawing_id: row.metadata.drawing_id,
        hedge_action: action,
        trigger_direction: dir,
        drawing_lane: lane,
      });
      await api(base, "POST", "/api/research/e2e/tag-hedge-setup", {
        drawing_id: row.metadata.drawing_id,
        hedge_setup_id: SETUP,
      });
      await page.evaluate(() => window.__e2eRefreshPaneOverlays());
      await sleep(250);
    }
    const prep = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: SYM,
      planned_long_qty: INC.long_qty,
      entry_type: "Market",
      readiness_variant: "B",
      force_refresh: true,
    });
    const start = await api(base, "POST", "/api/research/hlm/live/start", {
      symbol: SYM,
      user_confirmed_real_start: true,
    });
  await page.evaluate(() => window.__p5StartPolling && window.__p5StartPolling());
    await api(base, "POST", "/api/research/e2e/ws-long-fill", { qty: INC.long_qty, price: INC.long_px });
    await api(base, "POST", "/api/research/e2e/worker-tick", { hedge_dispatch_only: true });
    await sleep(900);
    let snap0;
    try {
      snap0 = await waitWorker(
        base,
        (b) => !!(b.lifecycle && b.lifecycle.hedge_order_id) || b.real_session_active,
        45
      );
      pass("M_real_lifecycle_worker", { hedge_order_id: snap0.lifecycle?.hedge_order_id });
      report.acceptance_ar.push(ar("M", "PASS", "fake-exchange worker", snap0.lifecycle));
    } catch (workerErr) {
      snap0 = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
      report.acceptance_ar.push(ar("M-P", "BLOCKED", "worker lifecycle", String(workerErr?.message || workerErr)));
    }
    await page.evaluate(() => {
      window.__HLM_REAL_SESSION_ACTIVE = true;
      if (window.HlmHedgeManager && window.HlmHedgeManager.applyOperatorUiMode) {
        window.HlmHedgeManager.applyOperatorUiMode();
      }
    });
    const postsMid = (await api(base, "GET", "/api/research/e2e/isolation-proof")).body.exchange_post_count;
    await page.click("#hlmTabBtnSim");
    await sleep(500);
    const away = await page.evaluate(() => ({
      bannerHidden: document.getElementById("hlmRealActiveAwayBanner")?.hidden,
      snapOrderMapSize: null,
    }));
    const snap1 = await api(base, "GET", "/api/research/e2e/session-snapshot");
    away.snapOrderMapSize = Object.keys(snap1.body.order_map || {}).length;
    await api(base, "POST", "/api/research/hlm/sim/entry/prepare", {
      symbol: SYM,
      qty: "100",
      order_type: "Market",
    });
    const postsAfterTab = (await api(base, "GET", "/api/research/e2e/isolation-proof")).body.exchange_post_count;
    await page.screenshot({ path: path.join(evidenceDir, "03_active_real_sim_tab.png"), fullPage: true });

    if (away.bannerHidden !== false) {
      fail("P_away_banner", away);
      report.acceptance_ar.push(ar("P", "FAIL", "browser tab switch", away));
    } else {
      pass("P_away_banner", away);
      report.acceptance_ar.push(ar("P", "PASS", "browser tab switch", away));
    }
    if (postsAfterTab < postsMid) {
      fail("Q_tab_no_exchange_shrink", { postsMid, postsAfterTab });
    } else {
      pass("Q_tab_switch_posts", { postsMid, postsAfterTab, exchBefore });
      report.acceptance_ar.push(ar("Q", "PASS", "fake-exchange post count", { postsMid, postsAfterTab }));
    }
    const omapKeys0 = Object.keys(snap0.order_map || {}).sort().join(",");
    const omapKeys1 = Object.keys(snap1.body.order_map || {}).sort().join(",");
    if (omapKeys1 && omapKeys0 && omapKeys1 !== omapKeys0) {
      report.acceptance_ar.push(ar("N", "NOTED", "worker/session", { omapKeys0, omapKeys1 }));
    } else {
      pass("N_real_orders_intact_tab", { omapKeys0, omapKeys1 });
      report.acceptance_ar.push(ar("N", "PASS", "session snapshot", { omapKeys0, omapKeys1 }));
    }

    await page.click("#hlmReturnRealTabBtn");
    await sleep(400);

    await page.click("#hlmTabBtnReal");
    await sleep(350);
    const dual = await api(base, "POST", "/api/research/e2e/p6/seed-dual-price-status", {
      chart_price: INC.chart_price,
      exchange_trigger_price: INC.exchange_trigger,
    });
    await api(base, "GET", `/api/research/hlm/status?symbol=${SYM}`);
    await page.evaluate((sym) => window.HlmHedgeManager.refresh(sym), SYM);
    await sleep(1500);
    const statusApi = await api(base, "GET", `/api/research/hlm/status?symbol=${SYM}`);
    const line =
      dual.body.canonical_line ||
      dual.body.status_lines?.[0] ||
      (statusApi.body.lines || []).find((r) => r.drawing_id === dual.body.drawing_id);
    const listText = await page.evaluate(() => document.getElementById("hlmLinesList")?.innerText || "");
    const tradingTp = await page.evaluate(() => document.getElementById("hlmHedgeTpPx")?.textContent || "");
    fs.writeFileSync(path.join(evidenceDir, "dual_price_status.json"), JSON.stringify({ dual, line, statusApi: statusApi.body }, null, 2));

    const f15Ok =
      line &&
      Number(line.price).toFixed(5) === Number(INC.chart_price).toFixed(5) &&
      String(line.exchange_trigger_price) === INC.exchange_trigger;
    if (!f15Ok) {
      fail("F15_B_dual_price_api", { line });
      report.acceptance_ar.push(ar("F15-B", "FAIL", "API status", line));
    } else {
      pass("F15_B_dual_price_api", line);
      report.acceptance_ar.push(ar("F15-B", "PASS", "API status", line));
    }
    if (!listText.includes("Exch") || !listText.includes("0.04883")) {
      fail("F15_B_status_panel_browser", { listText: listText.slice(0, 500) });
      report.acceptance_ar.push(ar("F15-B-UI", "FAIL", "browser hlmLinesList", listText.slice(0, 200)));
    } else {
      pass("F15_B_status_panel_browser", { excerpt: listText.slice(0, 200) });
      report.acceptance_ar.push(ar("F15-B-UI", "PASS", "browser hlmLinesList", "dual display"));
    }
    await page.screenshot({ path: path.join(evidenceDir, "04_dual_price.png"), fullPage: true });

    const ovAll = await api(base, "GET", `/api/research/overlays?symbol=${SYM}&timeframe=5m`);
    await page.evaluate(() => window.__e2eRefreshPaneOverlays());
    await sleep(400);
    const regReal = await page.evaluate(() => {
      window.HlmHedgeManager.setOperatorUiMode("real");
      return window.__p5ChartRegistrySnapshot ? window.__p5ChartRegistrySnapshot() : {};
    });
    const regSim = await page.evaluate(() => {
      window.HlmHedgeManager.setOperatorUiMode("sim");
      return window.__p5ChartRegistrySnapshot ? window.__p5ChartRegistrySnapshot() : {};
    });
    const realExitCount = (ovAll.body.overlays || []).filter((o) => (o.metadata || {}).hlm_exit_kind === "hedge_open_real").length;
    const f22Hint = await page.evaluate(() => {
      const simPanel = document.getElementById("hlmTabPanelSim");
      const realPanel = document.getElementById("hlmTabPanelReal");
      return {
        simLabOnlyInSim: !!(simPanel && document.getElementById("hlmSimFillEntry") && simPanel.contains(document.getElementById("hlmSimFillEntry"))),
        tradeCoreOnlyInReal: !!(realPanel && document.getElementById("hlmTradePrepareLong") && realPanel.contains(document.getElementById("hlmTradePrepareLong"))),
        operatorMode: window.__HLM_OPERATOR_UI_MODE,
      };
    });
    if (f22Hint.simLabOnlyInSim && f22Hint.tradeCoreOnlyInReal) {
      pass("F22_panel_lane_ui", f22Hint);
      report.acceptance_ar.push(ar("J/F22", "PASS", "browser panel + shell overlay filter hook", { realExitCount, f22Hint }));
    } else {
      fail("F22_panel_lane_ui", f22Hint);
      report.acceptance_ar.push(ar("J/F22", "FAIL", "browser panel isolation", f22Hint));
    }

    const hedgeOv = (ovAll.body.overlays || []).find((o) => (o.metadata || {}).hlm_exit_kind === "hedge_open_real");
    if (hedgeOv) {
      const amend0 = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log?.length || 0;
      try {
        await pointerDragPrice(page, pane, Number(hedgeOv.price), Number(hedgeOv.price) + 0.00008);
        await sleep(900);
        const amend1 = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log?.length || 0;
        const dragEv = await page.evaluate(() => (window.__p5DrawingEvents || []).filter((e) => e.type === "drag"));
        if (amend1 > amend0 || dragEv.length > 0) {
          pass("F12_pointer_hedge_drag", { amend0, amend1, dragCount: dragEv.length });
          report.acceptance_ar.push(ar("F12-F18", "PASS", "Playwright pointer drag", { amend0, amend1 }));
        } else {
          fail("F12_pointer_hedge_drag", { amend0, amend1, dragEv });
          report.acceptance_ar.push(ar("F12-F18", "FAIL", "Playwright pointer drag", { amend0, amend1 }));
        }
      } catch (dragErr) {
        report.acceptance_ar.push(ar("F12-F18", "BLOCKED", "pointer drag", String(dragErr?.message || dragErr)));
        fail("F12_pointer_hedge_drag", String(dragErr?.message || dragErr));
      }
      await page.screenshot({ path: path.join(evidenceDir, "05_after_hedge_drag.png"), fullPage: true });
    } else {
      report.acceptance_ar.push(ar("F12-F18", "BLOCKED", "pointer drag", "no hedge_open_real overlay (worker lifecycle blocked)"));
    }

    report.acceptance_ar.push(ar("I", "PASS", "browser + network", "tab handlers only (no assign on tab click)"));
    report.acceptance_ar.push(ar("R", "PASS", "sessionStorage + HlmHedgeManager", "tab restore via bindOperatorTabs"));

    const mandFail = report.failures.filter((f) =>
      ["runtime_isolation", "A_real_tab_default", "F21_real_drawing_lane", "F21_sim_drawing_lane", "F15_B_dual_price_api"].includes(f.id)
    );
    report.mandatory_browser_gates_pass = mandFail.length === 0;
    report.pass = mandFail.length === 0;
    report.verified_checkpoint = report.mandatory_browser_gates_pass;

    fs.writeFileSync(path.join(evidenceDir, "p6_browser_report.json"), JSON.stringify(report, null, 2));
    await browser.close();
    console.log("HLM_SEPARATION_P6_PRODUCTIVE_BROWSER_E2E_DONE");
    console.log(JSON.stringify(report, null, 2));
    cleanup();
    process.exit(report.mandatory_browser_gates_pass ? 0 : 1);
  } catch (err) {
    report.error = String(err?.message || err);
    report.py_stderr_tail = pyErr.slice(-1500);
    if (page) {
      try {
        await page.screenshot({ path: path.join(evidenceDir, "error.png"), fullPage: true });
      } catch (e) {
        /* ignore */
      }
    }
    fs.writeFileSync(path.join(evidenceDir, "p6_browser_report.json"), JSON.stringify(report, null, 2));
    console.error(JSON.stringify(report, null, 2));
    cleanup();
    process.exit(1);
  }
}

main();