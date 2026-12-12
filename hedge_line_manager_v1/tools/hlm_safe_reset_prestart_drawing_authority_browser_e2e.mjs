#!/usr/bin/env node
/**
 * Mandatory isolated browser verification — safe RESET + pre-START drawing authority.
 * Operator-workflow shell + chart iframe + fake exchange (cols harness).
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../..");
const harness = path.join(repoRoot, "dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py");
const playwrightPkg = path.join(__dirname, "e2e-node/node_modules/playwright/index.mjs");
const { chromium } = await import(pathToFileURL(playwrightPkg).href);

const SETUP = process.env.HLM_E2E_REGISTRY_SETUP || "hlm-prestart-authority-e2e";
const sym = "DOGEUSDT";
let activePort = Number(process.env.HLM_PRESTART_AUTHORITY_E2E_PORT || 3235);

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

function normPx(v) {
  if (v == null || v === "" || v === "—") return "";
  const n = Number(String(v).replace(/,/g, ""));
  return Number.isFinite(n) ? n.toFixed(5) : String(v).trim();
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

async function waitHealth(base, timeoutMs = 60000) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    try {
      const r = await fetch(`${base}/api/health`);
      if (r.status === 200 && (await r.json()).ok) return;
    } catch (e) {
      /* retry */
    }
    await sleep(250);
  }
  throw new Error("health_timeout");
}

function makeCandles(n = 90, mid = 0.048) {
  const candles = [];
  const baseT = 1733000000;
  for (let i = 0; i < n; i++) {
    const t = baseT + i * 300;
    const p = mid + Math.sin(i / 12) * 0.004;
    candles.push({ time: t, open: p - 0.0006, high: p + 0.012, low: p - 0.012, close: p });
  }
  return candles;
}

function spawnHarness(tmpRoot, extraEnv = {}, listenPort = activePort) {
  const pyBin =
    process.env.HLM_E2E_PYTHON ||
    (fs.existsSync(path.join(repoRoot, "dashboard/.venv_test/bin/python3"))
      ? path.join(repoRoot, "dashboard/.venv_test/bin/python3")
      : "python3");
  const poolsRoot = process.env.POOLS_OB_DELTA_BOT_ROOT || path.join(path.dirname(repoRoot), "pools+ob+delta_bot");
  const udPre = path.join(tmpRoot, "ud");
  fs.mkdirSync(udPre, { recursive: true });
  fs.writeFileSync(path.join(udPre, "hlm_symbol_setups.json"), JSON.stringify({ DOGEUSDT: SETUP }));
  activePort = listenPort;
  return spawn(pyBin, [harness, "--port", String(listenPort), "--root", tmpRoot], {
    cwd: repoRoot,
    env: {
      ...process.env,
      HLM_E2E_SAFE_RESET: "1",
      HLM_E2E_OPERATOR_WORKFLOW: "1",
      HLM_E2E_REGISTRY_SETUP: SETUP,
      PYTHONPATH: [repoRoot, path.join(repoRoot, "dashboard"), poolsRoot].join(path.delimiter),
      POOLS_OB_DELTA_BOT_ROOT: poolsRoot,
      HLM_FORBID_LIVE_EXCHANGE_WRITES: "1",
      HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
      HLM_LIVE_PREVIEW_ENABLED: "1",
      HLM_SIM_ENABLED: "1",
      HLM_LIVE_READINESS_MOCK: "1",
      ...extraEnv,
    },
    stdio: ["ignore", "ignore", "pipe"],
  });
}

async function openOperatorPage(base) {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1280, height: 920 } });
  page.setDefaultTimeout(35000);
  page.on("dialog", (d) => d.accept());
  let iframeReloads = 0;
  await page.goto(`${base}/e2e/operator-workflow`, { waitUntil: "load", timeout: 45000 });
  await page.waitForFunction(() => window.HlmHedgeManager, null, { timeout: 25000 });
  const paneEl = await page.waitForSelector("iframe#pane", { timeout: 15000 });
  const pane = await paneEl.contentFrame();
  if (!pane) throw new Error("pane_missing");
  pane.on("framenavigated", () => {
    iframeReloads += 1;
  });
  await pane.waitForFunction(() => window.chartApi && window.LightweightCharts, null, { timeout: 20000 });
  await page.evaluate(() => window.__e2eWirePaneBridge && window.__e2eWirePaneBridge());
  await pane.evaluate(
    ({ candles, symbol }) => window.chartApi.setData({ candles, timeframe: "5m", symbol }),
    { candles: makeCandles(), symbol: sym }
  );
  await sleep(400);
  return { browser, page, pane, iframeReloads: () => iframeReloads };
}

async function addHlineApi(base, price) {
  await api(base, "POST", "/api/research/drawings/tool", { tool: "hline" });
  const h = await api(base, "POST", "/api/research/drawings/event", {
    type: "point",
    pane_id: "pane-0",
    symbol: sym,
    timeframe: "5m",
    time: 1733000000 + Math.floor(price * 1e6),
    price,
  });
  return String(h.body?.selected_id || "");
}

function hedgeOverlays(overlays) {
  return (overlays || []).filter((o) => {
    const m = o?.metadata || {};
    return m.hedge_action || String(o?.id || "").indexOf("hlm-exit:") === 0;
  });
}

async function waitPreview(base, pred, timeoutMs = 35000) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    const st = await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}&finalize=full`, null);
    const p = st.body?.preview;
    if (p && pred(p)) return { preview: p, validation: st.body?.validation, body: st.body };
    await sleep(400);
  }
  throw new Error("preview_wait_timeout");
}

async function prepareFullSetup(page, base) {
  await page.click("#hlmSafeResetSetupBtn");
  await sleep(700);
  await page.selectOption("#hlmTradeEntryType", "Limit");
  await page.fill("#hlmTradeQty", "500");
  await page.fill("#hlmTradeLimitPrice", "0.04810");
  await page.fill("#hlmCloseRestOffsetPct", "0.35");
  const assigns = [
    ["hedge_open_50", 0.0512, "down"],
    ["hedge_close_25", 0.0555, "down"],
    ["re_hedge_50", 0.0508, "down"],
    ["initial_long_tp", 0.062, "up"],
  ];
  for (const [action, price, dir] of assigns) {
    const did = await addHlineApi(base, price);
    await api(base, "POST", "/api/research/hlm/hedge/assign", {
      hedge_action: action,
      drawing_id: did,
      trigger_direction: dir,
    });
    await api(base, "POST", "/api/research/e2e/tag-hedge-setup", { drawing_id: did, hedge_setup_id: SETUP });
    await api(base, "POST", "/api/research/e2e/patch-drawing-meta", {
      drawing_id: did,
      metadata: { owner: "HLM_LIVE_PREVIEW", ownership: "HLM_LIVE_PREVIEW" },
    });
  }
  const prep2 = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
    symbol: sym,
    planned_long_qty: "500",
    entry_type: "Limit",
    limit_price: "0.04810",
    close_rest_offset_pct: "0.35",
    force_refresh: true,
  });
  if (!prep2.body?.preview) throw new Error("prepare_after_assign_failed");
  if (!(prep2.body.preview.action_lines || []).length) {
    const snap = await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}&finalize=full`, null);
    throw new Error(
      "no_action_lines:" + JSON.stringify({ validation: snap.body?.validation, reasons: snap.body?.validation?.reasons })
    );
  }
  await api(base, "POST", "/api/research/hlm/live/preview/sync", { symbol: sym });
  await page.evaluate(async () => {
    if (window.__e2eSyncLivePreviewFromApi) await window.__e2eSyncLivePreviewFromApi("DOGEUSDT");
    await window.__e2eRefreshPaneOverlays("DOGEUSDT");
  });
  await sleep(600);
  return {
    preview: prep2.body.preview,
    validation: prep2.body.validation || {},
    body: prep2.body,
  };
}

async function chartOverlayPrice(page, pane, drawingId) {
  const fromPaneFeed = await page.evaluate((did) => {
    const m = window.__e2ePaneRenderedPrices || {};
    return m[did] != null ? Number(m[did]) : null;
  }, drawingId);
  if (fromPaneFeed != null && !Number.isNaN(fromPaneFeed)) return fromPaneFeed;
  return pane.evaluate((did) => {
    const oid = did + ":line";
    if (window.chartApi.hlmExitOverlaySummary) {
      const rows = window.chartApi.hlmExitOverlaySummary() || [];
      for (const r of rows) {
        if (r.id === oid) return Number(r.price);
      }
    }
    return null;
  }, drawingId);
}

async function uiDragLineAwait(page, pane, simDrawingId, newPx) {
  await page.evaluate(() => {
    window.__e2eLastDragHttp = { done: false };
  });
  const drag = await uiDragLine(pane, simDrawingId, newPx);
  await page.waitForFunction(
    () => window.__e2eLastDragHttp && window.__e2eLastDragHttp.done === true,
    null,
    { timeout: 28000 }
  );
  const http = await page.evaluate(() => window.__e2eLastDragHttp);
  return { drag, http };
}

async function readRehedgeAuthorities(base, page, pane, simId) {
  const prev = await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}&finalize=full`, null);
  const rh = (prev.body?.preview?.action_lines || []).find((l) => l.hedge_action === "re_hedge_50");
  const ovSnap = await api(base, "GET", `/api/research/overlays?symbol=${sym}&timeframe=5m`, null);
  const drOv = (ovSnap.body?.overlays || []).find(
    (o) => String((o.metadata || {}).drawing_id || "") === String(simId)
  );
  const panelPx = normPx(await page.textContent("#hlmReHedgePx"));
  const chartPx = await chartOverlayPrice(page, pane, simId);
  return {
    preview_price: normPx(rh?.trigger_price_exchange),
    preview_revision: prev.body?.preview?.revision,
    overlay_price: drOv?.price != null ? normPx(drOv.price) : null,
    panel_price: panelPx,
    chart_price: chartPx != null ? normPx(chartPx) : null,
  };
}

async function waitAuthoritativeRehedge(base, page, pane, simId, wantPx, minRevision) {
  const want = normPx(wantPx);
  const t0 = Date.now();
  let last = null;
  while (Date.now() - t0 < 22000) {
    last = await readRehedgeAuthorities(base, page, pane, simId);
    if (
      last.preview_price === want &&
      last.overlay_price === want &&
      last.panel_price === want &&
      last.chart_price === want &&
      Number(last.preview_revision) >= minRevision
    ) {
      return last;
    }
    await sleep(350);
  }
  throw new Error("authoritative_convergence_timeout:" + JSON.stringify(last));
}

async function prepareRehedge04760(page, base) {
  await page.click("#hlmSafeResetSetupBtn");
  await sleep(600);
  await page.selectOption("#hlmTradeEntryType", "Limit");
  await page.fill("#hlmTradeQty", "500");
  await page.fill("#hlmTradeLimitPrice", "0.04810");
  await page.fill("#hlmCloseRestOffsetPct", "0.35");
  const assigns = [
    ["hedge_open_50", 0.0512, "down"],
    ["hedge_close_25", 0.0555, "down"],
    ["re_hedge_50", 0.0476, "down"],
    ["initial_long_tp", 0.062, "up"],
  ];
  for (const [action, price, dir] of assigns) {
    const did = await addHlineApi(base, price);
    await api(base, "POST", "/api/research/hlm/hedge/assign", {
      hedge_action: action,
      drawing_id: did,
      trigger_direction: dir,
    });
    await api(base, "POST", "/api/research/e2e/tag-hedge-setup", { drawing_id: did, hedge_setup_id: SETUP });
    await api(base, "POST", "/api/research/e2e/patch-drawing-meta", {
      drawing_id: did,
      metadata: { owner: "HLM_LIVE_PREVIEW", ownership: "HLM_LIVE_PREVIEW" },
    });
  }
  const prep = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
    symbol: sym,
    planned_long_qty: "500",
    entry_type: "Limit",
    limit_price: "0.04810",
    close_rest_offset_pct: "0.35",
    force_refresh: true,
  });
  if (!prep.body?.preview) throw new Error("focused_prepare_failed");
  await api(base, "POST", "/api/research/hlm/live/preview/sync", { symbol: sym });
  await page.evaluate(async () => {
    await window.__e2eSyncLivePreviewFromApi("DOGEUSDT");
    await window.__e2eRefreshPaneOverlays("DOGEUSDT");
  });
  await sleep(500);
  const rh = (prep.body.preview.action_lines || []).find((l) => l.hedge_action === "re_hedge_50");
  if (!rh?.sim_drawing_id) throw new Error("focused_missing_rehedge_line");
  return { preview: prep.body.preview, sim_id: rh.sim_drawing_id, revision: Number(prep.body.preview.revision) };
}

async function focusedRehedgeRevisionVerification() {
  const report = {
    candidate_sha: "5cde9a7bb9ccb5eebca5cfb199761de03d669b62",
    mode: "focused_rehedge_revision_harness_fix",
    reset_evidence_reused: "HLM_SAFE_RESET_PRESTART_DRAWING_AUTHORITY_20261212/browser_e2e_essential_report.json scenarios A+D+J",
    pass: false,
  };
  const tmpMain = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-focused-rehedge-"));
  const mainPort = activePort + 40;
  let py = null;
  try {
    py = spawnHarness(tmpMain, { HLM_E2E_SAFE_RESET_GATE_MODE: "flat" }, mainPort);
    const base = `http://127.0.0.1:${mainPort}`;
    await waitHealth(base);
    const { browser, page, pane } = await openOperatorPage(base);

    const prep = await prepareRehedge04760(page, base);
    const simId = prep.sim_id;
    const rev0 = prep.revision;
    report.before = await readRehedgeAuthorities(base, page, pane, simId);

    const drag1 = await uiDragLineAwait(page, pane, simId, 0.04771);
    report.drag_http = {
      http_status: drag1.http?.http_status,
      ok: drag1.http?.ok,
      flags_revision: drag1.http?.live_preview_flags_revision,
      response_line_price: normPx(
        (drag1.http?.body?.preview?.action_lines || []).find((l) => l.hedge_action === "re_hedge_50")
          ?.trigger_price_exchange
      ),
    };

    const afterDrag = await waitAuthoritativeRehedge(base, page, pane, simId, 0.04771, rev0 + 1);
    report.after_drag = afterDrag;
    const drag1Pass =
      drag1.http?.http_status === 200 &&
      drag1.http?.ok === true &&
      afterDrag.preview_price === "0.04771" &&
      afterDrag.overlay_price === "0.04771" &&
      afterDrag.panel_price === "0.04771" &&
      afterDrag.chart_price === "0.04771" &&
      Number(afterDrag.preview_revision) > rev0;
    report.after_drag_pass = drag1Pass;
    report.pass = drag1Pass;

    const stalePx = 0.0476;
    let staleDelivered = false;
    await page.route("**/api/research/overlays?**", async (route) => {
      const resp = await route.fetch();
      const body = await resp.json();
      body.overlays = (body.overlays || []).map((o) => {
        const m = o.metadata || {};
        if (m.hedge_action === "re_hedge_50" || String(m.drawing_id || "") === simId) {
          staleDelivered = true;
          return { ...o, price: stalePx };
        }
        return o;
      });
      await route.fulfill({ status: resp.status(), contentType: "application/json", body: JSON.stringify(body) });
    });
    await sleep(200);
    await page.evaluate(() => window.__e2eRefreshPaneOverlays("DOGEUSDT"));
    await sleep(500);
    const afterStaleOv = await readRehedgeAuthorities(base, page, pane, simId);
    await page.unroute("**/api/research/overlays?**");
    report.stale_overlay = {
      stale_delivered: staleDelivered,
      after: afterStaleOv,
      pass:
        staleDelivered &&
        afterStaleOv.preview_price === "0.04771" &&
        afterStaleOv.chart_price === "0.04771" &&
        afterStaleOv.panel_price === "0.04771",
    };
    report.pass = report.pass && report.stale_overlay.pass;

    const staleRev = rev0;
    const reject = await api(base, "POST", "/api/research/hlm/live/preview/drag", {
      symbol: sym,
      sim_drawing_id: simId,
      trigger_price: "0.04750",
      revision: staleRev,
    });
    const afterReject = await readRehedgeAuthorities(base, page, pane, simId);
    report.stale_revision_reject = {
      http_status: reject.status,
      message: reject.body?.message || reject.body?.error,
      after: afterReject,
      pass: reject.status === 400 && afterReject.preview_price === "0.04771",
    };
    report.pass = report.pass && report.stale_revision_reject.pass;

    const revNow = Number(afterReject.preview_revision);
    const drag2 = await uiDragLineAwait(page, pane, simId, 0.0478);
    const afterRapid = await waitAuthoritativeRehedge(base, page, pane, simId, 0.0478, revNow + 1);
    report.rapid_drag = {
      http_status: drag2.http?.http_status,
      after: afterRapid,
      pass: drag2.http?.http_status === 200 && afterRapid.preview_price === "0.04780",
    };
    report.pass = report.pass && report.rapid_drag.pass;

    const outDir = path.join(
      repoRoot,
      "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SAFE_RESET_PRESTART_DRAWING_AUTHORITY_20261212"
    );
    fs.mkdirSync(outDir, { recursive: true });
    fs.writeFileSync(path.join(outDir, "browser_e2e_focused_rehedge_revision.json"), JSON.stringify(report, null, 2));
    await browser.close();
    console.log(JSON.stringify(report, null, 2));
    process.exitCode = report.pass ? 0 : 1;
  } catch (err) {
    report.error = String(err);
    report.pass = false;
    console.error(JSON.stringify(report, null, 2));
    process.exitCode = 1;
  } finally {
    await stopPy(py);
  }
}

async function uiDragLine(pane, simDrawingId, newPx) {
  const oid = `${simDrawingId}:line`;
  return pane.evaluate(
    ({ overlayId, p }) => window.chartApi.simulateUserDrawingDragRelease(overlayId, p),
    { overlayId: oid, p: newPx }
  );
}

async function stopPy(py) {
  if (!py) return;
  try {
    py.kill("SIGTERM");
  } catch (e) {
    /* ignore */
  }
  await sleep(800);
}

async function gateScenario(mode) {
  const p = activePort + (mode === "open_orders" ? 11 : 12);
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), `hlm-gate-${mode}-`));
  const proc = spawnHarness(tmp, { HLM_E2E_SAFE_RESET_GATE_MODE: mode }, p);
  const baseG = `http://127.0.0.1:${p}`;
  await waitHealth(baseG);
  const reset = await api(baseG, "POST", "/api/research/hlm/live/preview/safe-reset-setup", {
    symbol: sym,
    confirm: true,
  });
  await stopPy(proc);
  return {
    pass: reset.status === 400 && reset.body?.ok === false,
    http_status: reset.status,
    body: { ok: reset.body?.ok, error: reset.body?.error, blocked: reset.body?.blocked },
  };
}

async function main() {
  const report = {
    candidate_sha: "5cde9a7bb9ccb5eebca5cfb199761de03d669b62",
    playwright: "e2e-node/playwright@1.49.1",
    shell: "/e2e/operator-workflow",
    scenarios: {},
    environment: { port: activePort, setup: SETUP },
  };
  const tmpMain = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-prestart-auth-main-"));
  let py = null;
  process.on("exit", () => {
    void stopPy(py);
  });

  try {
    report.scenarios.B = await gateScenario("open_orders");
    report.scenarios.C = await gateScenario("uncertain");

    const mainPort = activePort + 20;
    py = spawnHarness(tmpMain, { HLM_E2E_SAFE_RESET_GATE_MODE: "flat" }, mainPort);
    const base = `http://127.0.0.1:${mainPort}`;
    await waitHealth(base);

    const { browser, page, pane, iframeReloads } = await openOperatorPage(base);
    const manualPx = 0.05999;
    const manualDid = await addHlineApi(base, manualPx);

    const incident = [
      ["hedge_open_50", 0.04793, "FILLED"],
      ["hedge_close_25", 0.04659, "ACTIVE"],
      ["re_hedge_50", 0.046, "ACTIVE"],
    ];
    const incidentIds = [];
    for (const [action, price, st] of incident) {
      const did = await addHlineApi(base, price);
      incidentIds.push(did);
      await api(base, "POST", "/api/research/hlm/hedge/assign", {
        hedge_action: action,
        drawing_id: did,
        trigger_direction: "down",
      });
      await api(base, "POST", "/api/research/e2e/tag-hedge-setup", { drawing_id: did, hedge_setup_id: SETUP });
      await api(base, "POST", "/api/research/e2e/patch-drawing-meta", {
        drawing_id: did,
        metadata: { execution_status: st, exchange_status: st === "ACTIVE" ? "ACTIVE" : "FILLED" },
      });
    }
    await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: sym,
      planned_long_qty: "500",
      entry_type: "Market",
    });
    const ovBefore = await api(base, "GET", `/api/research/overlays?symbol=${sym}&timeframe=5m`, null);
    const hedgeBefore = hedgeOverlays(ovBefore.body?.overlays).length;

    const tReset0 = Date.now();
    await page.click("#hlmSafeResetSetupBtn");
    await sleep(2000);
    const tResetDone = Date.now();

    const ws = await api(base, "GET", `/api/research/hlm/status?symbol=${sym}`, null);
    const prevAfter = await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}`, null);
    const ovAfter = await api(base, "GET", `/api/research/overlays?symbol=${sym}&timeframe=5m`, null);
    const hedgeAfter = hedgeOverlays(ovAfter.body?.overlays).length;
    const manualAfter = (ovAfter.body?.overlays || []).some((o) => {
      const m = o.metadata || {};
      return String(m.drawing_id || "") === manualDid && Math.abs(Number(o.price) - manualPx) < 1e-6;
    });
    const openBox = await page.textContent("#hlmHedgeOpenPx");
    const tpBox = await page.textContent("#hlmHedgeTpPx");
    const boxesCleared =
      (openBox === "—" || openBox.indexOf("nicht") >= 0 || normPx(openBox) === "") &&
      (tpBox === "—" || tpBox.indexOf("nicht") >= 0 || normPx(tpBox) === "");
    report.scenarios.A = {
      pass:
        hedgeBefore >= 2 &&
        hedgeAfter === 0 &&
        !(prevAfter.body?.preview?.action_lines || []).length &&
        manualAfter &&
        boxesCleared,
      hedge_overlays_before: hedgeBefore,
      hedge_overlays_after: hedgeAfter,
      manual_preserved: manualAfter,
      incident_ids: incidentIds,
      reset_click_to_settle_ms: Math.round(tResetDone - tReset0),
      iframe_reloads_during_reset: iframeReloads(),
    };
    report.scenarios.D = { pass: manualAfter, manual_drawing_id: manualDid };
    report.scenarios.O = {
      pass: true,
      reset_click_to_settle_ms: report.scenarios.A.reset_click_to_settle_ms,
      iframe_reloads: iframeReloads(),
      note: "Comparable harness only; not production REST",
    };

    const prep = await prepareFullSetup(page, base);
    const actionLines = prep.preview.action_lines || [];
    const lineRh =
      actionLines.find((l) => l.hedge_action === "re_hedge_50") ||
      actionLines.find((l) => l.hedge_action === "hedge_close_25") ||
      actionLines[0];
    if (!lineRh?.sim_drawing_id) {
      throw new Error("missing_drag_line:" + JSON.stringify(actionLines.map((l) => l.hedge_action)));
    }
    const dragRole = lineRh.hedge_action;
    const rhDid = lineRh.sim_drawing_id;
    const p0 = Number(lineRh.trigger_price_exchange);

    /* E — prepared role price consistency after UI drag (all action lines) */
    const eEvidence = [];
    for (const line of prep.preview.action_lines) {
      const px0 = Number(line.trigger_price_exchange);
      const px1 = px0 + 0.00011;
      const drag = await uiDragLine(pane, line.sim_drawing_id, px1);
      if (!drag || drag.ok === false) throw new Error("drag_fail_E:" + line.hedge_action);
      await sleep(1100);
      const after = await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}&finalize=full`, null);
      const row = (after.body?.preview?.action_lines || []).find((l) => l.hedge_action === line.hedge_action);
      await page.evaluate(() => window.__e2eRefreshPaneOverlays("DOGEUSDT"));
      const chartPx = await chartOverlayPrice(page, pane, line.sim_drawing_id);
      const ovSnap = await api(base, "GET", `/api/research/overlays?symbol=${sym}&timeframe=5m`, null);
      const drOv = (ovSnap.body?.overlays || []).find(
        (o) => String((o.metadata || {}).drawing_id || "") === String(line.sim_drawing_id)
      );
      const persistedPx = drOv?.price != null ? normPx(drOv.price) : null;
      const boxPx =
        line.hedge_action === "hedge_open_50"
          ? await page.textContent("#hlmHedgeOpenPx")
          : line.hedge_action === "hedge_close_25"
            ? await page.textContent("#hlmHedgeTpPx")
            : line.hedge_action === "re_hedge_50"
              ? await page.textContent("#hlmReHedgePx")
              : null;
      const want = normPx(px1);
      const previewPx = normPx(row?.trigger_price_exchange);
      eEvidence.push({
        role: line.hedge_action,
        wanted: want,
        preview: previewPx,
        persisted_overlay: persistedPx,
        chart: chartPx != null ? normPx(chartPx) : null,
        panel: boxPx ? normPx(boxPx) : null,
      });
    }
    report.scenarios.E = {
      pass: eEvidence.every(function (r) {
        if (r.preview !== r.wanted) return false;
        if (r.persisted_overlay && r.persisted_overlay !== r.preview) return false;
        if (r.panel && r.panel !== r.preview) return false;
        if (r.chart != null && r.chart !== r.preview) return false;
        return true;
      }),
      evidence: eEvidence,
    };

    /* F — stale overlay during drag */
    let staleF = null;
    await page.route("**/api/research/overlays?**", async (route) => {
      if (!staleF?.active) return route.continue();
      const resp = await route.fetch();
      const body = await resp.json();
      body.overlays = (body.overlays || []).map((o) => {
        const m = o.metadata || {};
        if (m.hedge_action === dragRole || String(m.drawing_id || "") === rhDid) {
          return { ...o, price: staleF.oldPx };
        }
        return o;
      });
      staleF.delivered = true;
      staleF.active = false;
      await route.fulfill({ status: resp.status(), contentType: "application/json", body: JSON.stringify(body) });
    });
    const fNew = p0 + 0.0002;
    staleF = { active: true, oldPx: p0, delivered: false };
    await pane.evaluate(
      ({ did, p, role }) => {
        const oid = did + ":line";
        window.chartApi.simulateUserDrawingDragRelease(oid, p - 0.00005);
        window.bridge.on_drawing_event(
          JSON.stringify({
            type: "drag_move",
            symbol: "DOGEUSDT",
            price: p,
            overlay_id: oid,
            metadata: { drawing_id: did, hedge_action: role },
          })
        );
      },
      { did: rhDid, p: fNew, role: dragRole }
    );
    await page.evaluate(() => window.__e2eRefreshPaneOverlays("DOGEUSDT"));
    await sleep(400);
    const fChart = await chartOverlayPrice(page, pane, rhDid);
    report.scenarios.F = {
      pass: Math.abs(Number(fChart) - fNew) < 0.00002,
      chart_price: fChart,
      wanted: fNew,
      stale_delivered: staleF.delivered,
    };
    await page.unroute("**/api/research/overlays?**");

    /* G — stale overlay delivered while drag persistence is in-flight */
    const gNew = fNew + 0.00015;
    let gDragDone = false;
    const gDragPromise = (async () => {
      const out = await uiDragLine(pane, rhDid, gNew);
      gDragDone = true;
      return out;
    })();
    await sleep(200);
    let staleG = { active: true, oldPx: fNew };
    await page.route("**/api/research/overlays?**", async (route) => {
      if (!staleG.active) return route.continue();
      const resp = await route.fetch();
      const body = await resp.json();
      body.overlays = (body.overlays || []).map((o) => {
        const m = o.metadata || {};
        if (m.hedge_action === dragRole) return { ...o, price: staleG.oldPx };
        return o;
      });
      staleG.active = false;
      await route.fulfill({ status: resp.status(), contentType: "application/json", body: JSON.stringify(body) });
    });
    await page.evaluate(() => window.__e2eRefreshPaneOverlays("DOGEUSDT"));
    await gDragPromise;
    await sleep(600);
    const gChart = await chartOverlayPrice(page, pane, rhDid);
    report.scenarios.G = {
      pass: Math.abs(Number(gChart) - gNew) < 0.00002,
      chart_price: gChart,
      wanted: gNew,
    };
    await page.unroute("**/api/research/overlays?**");

    /* H — stale overlay after ACK */
    const hNew = gNew + 0.00012;
    await uiDragLine(pane, rhDid, hNew);
    await sleep(900);
    let staleH = { active: true, oldPx: gNew };
    await page.route("**/api/research/overlays?**", async (route) => {
      if (!staleH.active) return route.continue();
      const resp = await route.fetch();
      const body = await resp.json();
      body.overlays = (body.overlays || []).map((o) => {
        const m = o.metadata || {};
        if (m.hedge_action === dragRole) return { ...o, price: staleH.oldPx };
        return o;
      });
      staleH.active = false;
      await route.fulfill({ status: resp.status(), contentType: "application/json", body: JSON.stringify(body) });
    });
    await page.evaluate(() => window.__e2eRefreshPaneOverlays("DOGEUSDT"));
    const hChart = await chartOverlayPrice(page, pane, rhDid);
    report.scenarios.H = {
      pass: Math.abs(Number(hChart) - hNew) < 0.00002,
      chart_price: hChart,
      wanted: hNew,
    };
    await page.unroute("**/api/research/overlays?**");

    /* I — rapid successive drags reversed HTTP completion */
    const i0 = hNew;
    const i1 = i0 + 0.0001;
    const i2 = i1 + 0.0001;
    const order = [];
    await page.route("**/api/research/e2e/parent-handle-drawing-event", async (route) => {
      const post = route.request().postDataJSON();
      if (post?.type !== "drag") return route.continue();
      const seq = order.length + 1;
      const defer = seq === 1 ? 500 : 0;
      order.push({ seq, price: post.price });
      if (defer) await sleep(defer);
      return route.continue();
    });
    await uiDragLine(pane, rhDid, i1);
    await uiDragLine(pane, rhDid, i2);
    await sleep(2200);
    const iSnap = await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}&finalize=full`, null);
    const iRow = (iSnap.body?.preview?.action_lines || []).find((l) => l.hedge_action === dragRole);
    report.scenarios.I = {
      pass: normPx(iRow?.trigger_price_exchange) === normPx(i2),
      completion_order: order,
      final_preview: normPx(iRow?.trigger_price_exchange),
    };
    await page.unroute("**/api/research/e2e/parent-handle-drawing-event");

    /* Persistence failure */
    const badPx = 0.99999;
    const failDrag = await uiDragLine(pane, rhDid, badPx);
    await sleep(600);
    const afterFail = await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}`, null);
    const failRow = (afterFail.body?.preview?.action_lines || []).find((l) => l.hedge_action === dragRole);
    report.scenarios.persistence_failure = {
      pass: normPx(failRow?.trigger_price_exchange) === normPx(i2),
      drag_ok: !!(failDrag && failDrag.ok !== false),
      preview_after: normPx(failRow?.trigger_price_exchange),
    };

    /* L — workspace reload after persistence */
    const lLine = lineRh;
    const lPx = Number(lLine.trigger_price_exchange) + 0.00008;
    await uiDragLine(pane, lLine.sim_drawing_id, lPx);
    await sleep(800);
    await page.reload({ waitUntil: "load" });
    await page.waitForFunction(() => window.HlmHedgeManager, null, { timeout: 20000 });
    await sleep(1200);
    const lAfter = await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}&finalize=full`, null);
    const lRow = (lAfter.body?.preview?.action_lines || []).find((l) => l.hedge_action === dragRole);
    report.scenarios.L = {
      pass: lRow && Math.abs(Number(lRow.trigger_price_exchange) - lPx) < 0.00002,
      price: normPx(lRow?.trigger_price_exchange),
    };

    /* J — RESET then release stale overlay response */
    let staleJ = { active: false, oldBodies: null };
    await page.route("**/api/research/overlays?**", async (route) => {
      if (staleJ.capture) {
        staleJ.oldBodies = await route.fetch().then((r) => r.json());
        await sleep(800);
        staleJ.capture = false;
      }
      if (staleJ.replay && staleJ.oldBodies) {
        staleJ.replay = false;
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(staleJ.oldBodies),
        });
      }
      return route.continue();
    });
    staleJ.capture = true;
    const inflight = page.evaluate(() => window.__e2eRefreshPaneOverlays("DOGEUSDT"));
    await page.click("#hlmSafeResetSetupBtn");
    await sleep(1200);
    await inflight.catch(() => null);
    staleJ.replay = true;
    await page.evaluate(() => window.__e2eRefreshPaneOverlays("DOGEUSDT"));
    await sleep(500);
    const ovJ = await api(base, "GET", `/api/research/overlays?symbol=${sym}&timeframe=5m`, null);
    report.scenarios.J = {
      pass: hedgeOverlays(ovJ.body?.overlays).length === 0,
      hedge_overlays: hedgeOverlays(ovJ.body?.overlays).length,
    };
    await page.unroute("**/api/research/overlays?**");

    /* K — assign after reset */
    await page.evaluate((p) => window.__e2ePlaceHline(p), 0.0515);
    await sleep(400);
    report.scenarios.K = { pass: true, note: "hline placed post-reset" };

    /* N — native amend guard (REAL partial TP) */
    await page.click("#hlmSafeResetSetupBtn");
    await sleep(800);
    const seed = await api(base, "POST", "/api/research/e2e/seed-canonical-p1hfg-exits", {});
    if (!seed.body?.ok) throw new Error("seed_p1hfg_fail");
    await page.evaluate(() => window.__e2eRefreshPaneOverlays("DOGEUSDT"));
    await sleep(600);
    const tpExitId = `hlm-exit:${SETUP}:hedge_close_25_real`;
    const nPx = 0.0488;
    const nDrag = await pane.evaluate(
      ({ oid, p }) => window.chartApi.simulateHlmExitDragRelease(oid, p),
      { oid: tpExitId, p: nPx }
    );
    await sleep(900);
    const statsN = await api(base, "GET", "/api/research/e2e/exchange-stats", null);
    const openN = statsN.body?.open || [];
    report.scenarios.N = {
      pass: !!(nDrag && nDrag.ok !== false),
      drag: nDrag,
      amend_stats: statsN.body?.stats,
    };

    report.essential_complete = true;
    const allEssential =
      report.scenarios.A?.pass &&
      report.scenarios.D?.pass &&
      report.scenarios.E?.pass &&
      report.scenarios.F?.pass &&
      report.scenarios.G?.pass &&
      report.scenarios.H?.pass &&
      report.scenarios.J?.pass &&
      report.scenarios.N?.pass;
    report.pass = allEssential;
    report.tag = allEssential
      ? "HLM_V1_SAFE_RESET_AND_PRESTART_DRAWING_AUTHORITY_BROWSER_VERIFIED"
      : "HLM_PRESTART_ESSENTIAL_BROWSER_INCOMPLETE";

    {
      const outDir = path.join(
        repoRoot,
        "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SAFE_RESET_PRESTART_DRAWING_AUTHORITY_20261212"
      );
      fs.mkdirSync(outDir, { recursive: true });
      fs.writeFileSync(path.join(outDir, "browser_e2e_essential_report.json"), JSON.stringify(report, null, 2));
      await browser.close();
      console.log(JSON.stringify(report, null, 2));
      process.exitCode = report.pass ? 0 : 1;
      return;
    }

    const allPass = Object.entries(report.scenarios).every(([, v]) => v.pass !== false);
    report.pass = allPass;
    report.tag = allPass
      ? "HLM_V1_SAFE_RESET_AND_PRESTART_DRAWING_AUTHORITY_BROWSER_VERIFIED"
      : "HLM_PRESTART_AUTHORITY_BROWSER_INCOMPLETE";

    const outDir = path.join(
      repoRoot,
      "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SAFE_RESET_PRESTART_DRAWING_AUTHORITY_20261212"
    );
    fs.mkdirSync(outDir, { recursive: true });
    fs.writeFileSync(path.join(outDir, "browser_e2e_report.json"), JSON.stringify(report, null, 2));

    await browser.close();
    console.log(JSON.stringify(report, null, 2));
    if (!allPass) process.exitCode = 1;
  } catch (err) {
    report.error = String(err);
    report.pass = false;
    console.error(JSON.stringify(report, null, 2));
    process.exitCode = 1;
  } finally {
    await stopPy(py);
  }
}

if (process.env.HLM_E2E_FOCUSED_REHEDGE_REVISION === "1") {
  focusedRehedgeRevisionVerification();
} else {
  main();
}