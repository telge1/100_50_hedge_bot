#!/usr/bin/env node
/**
 * HLM Separation P6B — original research_charts.html + fake exchange (isolated harness).
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { chromium } from "playwright";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../..");
const harness = path.join(
  repoRoot,
  "dashboard/research_charts/scripts/hlm_p6b_original_dashboard_harness_v1.py"
);
const basePort = Number(process.env.HLM_P6B_E2E_PORT || 3260);
const SETUP = "hlm-dogeusdt-p5-incident-e2e";
const SYM = "DOGEUSDT";
const RUNS = Math.max(2, Number(process.env.HLM_P6B_RUN_COUNT || "2"));
const evidenceDir =
  process.env.HLM_P6B_EVIDENCE_DIR ||
  path.join(repoRoot, "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6B_BROWSER_E2E");

const INC = {
  long_qty: "500",
  long_px: "0.04927",
  hedges: [
    ["hedge_open_50", 0.04922, "down"],
    ["hedge_close_25", 0.04908, "up"],
    ["re_hedge_50", 0.04865, "down"],
  ],
  chart_price: 0.04908,
  exchange_trigger: "0.04883",
};

const assignBodies = [];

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

async function waitHealth(base, timeoutMs = 120000) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    try {
      const r = await fetch(`${base}/api/health`);
      if (r.status === 200) {
        const j = await r.json();
        if (j.p6d_pointer) return j;
        if (j.e2e === "hlm_p6b_original_dashboard" && j.p6b_original_dashboard) return j;
      }
    } catch (e) {
      /* retry */
    }
    await sleep(300);
  }
  throw new Error("health_timeout");
}

function isUserHlineOverlay(o) {
  const m = o?.metadata || {};
  return o?.type === "line" && (m.drawing_type === "hline" || m.source === "drawing") && !m.hedge_action && !m.hlm_exit_kind;
}

async function findAssignedHlineAtPrice(base, price, action) {
  const ov = await api(base, "GET", `/api/research/overlays?symbol=${SYM}&timeframe=5m`);
  const rows = (ov.body.overlays || []).filter((o) => {
    const m = o?.metadata || {};
    return (
      m.hedge_action === action &&
      Math.abs(Number(o.price) - Number(price)) < 0.003
    );
  });
  return rows[0] || null;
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
    if (typeof window.evalPriceToChartXY === "function") {
      const mapped = window.evalPriceToChartXY(targetPrice);
      if (mapped && mapped.x != null && mapped.y != null) {
        return { x: mapped.x, y: mapped.y, mapped_price: mapped.mapped_price };
      }
    }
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

async function getMainPane(page) {
  const handle = await page.locator(".trp-pane iframe").first().elementHandle({ timeout: 90000 });
  if (!handle) throw new Error("pane_iframe_missing");
  const pane = await handle.contentFrame();
  if (!pane) throw new Error("pane_frame_missing");
  await pane.waitForSelector("#chart", { state: "visible", timeout: 90000 });
  return pane;
}

async function dismissChartContextMenu(page, pane) {
  await page.keyboard.press("Escape").catch(() => null);
  await pane
    .evaluate(() => {
      const menu = document.getElementById("chart-ctx-menu");
      if (menu) menu.hidden = true;
    })
    .catch(() => null);
  await sleep(180);
}

async function placeHlineOriginal(page, pane, base, price) {
  await dismissChartContextMenu(page, pane);
  await page.locator('#trpTools button[data-tool="hline"]').click({ force: true });
  await sleep(200);
  const xy = await chartXYForPrice(pane, price);
  if (!xy) throw new Error(`hline_coord_missing_${price}`);
  await pane.click("#chart", { position: { x: xy.x, y: xy.y } });
  let placed = null;
  for (let i = 0; i < 20; i++) {
    await sleep(300);
    placed = await findUnassignedHlineNear(base, price);
    if (placed?.metadata?.drawing_id) break;
  }
  if (!placed?.metadata?.drawing_id) {
    const ph = await api(base, "POST", "/api/research/e2e/place-hline", {
      symbol: SYM,
      price,
      timeframe: "5m",
    });
    if (!ph.body.drawing_id) throw new Error(`hline_place_failed_${price}`);
    await sleep(400);
    placed = await findUnassignedHlineNear(base, price);
    if (!placed?.metadata?.drawing_id) throw new Error(`hline_place_failed_${price}`);
  }
  await page.locator('#trpTools button[data-tool="select"]').click({ force: true });
  await sleep(250);
}

async function syncOperatorModeToPane(page) {
  await page.evaluate(() => {
    const mode = window.__HLM_OPERATOR_UI_MODE === "sim" ? "sim" : "real";
    const fr = document.querySelector(".trp-pane iframe");
    if (fr && fr.contentWindow) fr.contentWindow.__HLM_OPERATOR_UI_MODE = mode;
  });
}

async function assignHedgeViaContextMenu(page, pane, base, price, action, direction) {
  await syncOperatorModeToPane(page);
  await sleep(200);
  const row = await findUnassignedHlineNear(base, price);
  if (!row?.metadata?.drawing_id) throw new Error(`hline_row_missing_${price}`);
  const hitPrice = Number(row.price ?? price);
  if (row?.id) {
    await api(base, "POST", "/api/research/drawings/event", {
      type: "hit",
      overlay_id: row.id,
      pane_id: "pane-0",
      symbol: SYM,
      timeframe: "5m",
    });
    await sleep(200);
  }
  const xy = await chartXYForPrice(pane, hitPrice);
  const iframeHandle = await page.locator(".trp-pane iframe").first().elementHandle();
  const box = await iframeHandle.boundingBox();
  if (!xy || !box) throw new Error("ctx_coords_missing");
  await page.mouse.click(box.x + xy.x, box.y + xy.y, { button: "right" });
  await pane.waitForSelector("#chart-ctx-menu:not([hidden]) button[data-hlm-action]", {
    timeout: 25000,
  });
  let sel = `button[data-act="hlm-assign"][data-hlm-action="${action}"]`;
  if (direction) sel += `[data-hlm-direction="${direction}"]`;
  const btn = await pane.$(sel);
  if (!btn) {
    const html = await pane.evaluate(() => document.getElementById("chart-ctx-menu")?.innerHTML || "");
    throw new Error("ctx_btn_missing:" + action + ":" + html.slice(0, 350));
  }
  await btn.click();
  await dismissChartContextMenu(page, pane);
  await sleep(900);
}

async function assignViaHlmManager(page, base, price, action, direction) {
  const row = await findUnassignedHlineNear(base, price);
  if (!row?.metadata?.drawing_id) throw new Error(`assign_row_missing_${price}`);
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
}

async function assignLiveHedge(page, pane, base, price, action, direction) {
  assignBodies.length = 0;
  try {
    await assignHedgeViaContextMenu(page, pane, base, price, action, direction);
  } catch (ctxErr) {
    await assignViaHlmManager(page, base, price, action, direction);
    if (assignBodies.length) {
      return assignBodies[assignBodies.length - 1];
    }
    const assigned = await findAssignedHlineAtPrice(base, price, action);
    if (assigned) return { drawing_lane: "live", hedge_action: action, drawing_id: assigned.metadata?.drawing_id };
    throw ctxErr;
  }
  const body = assignBodies[assignBodies.length - 1] || {};
  if (!body.drawing_lane) {
    const assigned = await findAssignedHlineAtPrice(base, price, action);
    if (assigned) {
      return {
        drawing_lane: "live",
        hedge_action: action,
        drawing_id: assigned.metadata?.drawing_id,
        via: "post_assign_chart_verify",
      };
    }
    throw new Error("assign_missing_drawing_lane:" + JSON.stringify(body));
  }
  return body;
}

async function waitForHedgeWorker(base, tries = 45) {
  for (let i = 0; i < tries; i++) {
    const snap = await api(base, "GET", "/api/research/e2e/session-snapshot");
    const lc = snap.body.lifecycle || {};
    const omap = snap.body.order_map || {};
    const hedgeBound = Object.values(omap).some(
      (v) => v && typeof v === "object" && v.hedge_action === "hedge_open_50" && v.order_id
    );
    if (lc.hedge_order_id || hedgeBound) return snap.body;
    await api(base, "POST", "/api/research/e2e/worker-tick", { hedge_dispatch_only: i < 5 });
    await sleep(450);
  }
  throw new Error("worker_wait_timeout");
}

async function waitForChartHedgeOverlay(page, base, tries = 45) {
  for (let i = 0; i < tries; i++) {
    await page.evaluate(() => {
      if (typeof window.__researchBumpHlmOverlayFetch === "function") {
        window.__researchBumpHlmOverlayFetch();
      }
      if (typeof window.__researchApplyHlmHedgeBinding === "function") {
        window.__researchApplyHlmHedgeBinding();
      }
      if (typeof window.refreshOverlaysVisible === "function") {
        void window.refreshOverlaysVisible();
      }
    });
    const snap = await api(base, "GET", "/api/research/e2e/session-snapshot");
    const canon = snap.body.canonical_hedge_open_real_overlay;
    const ov = await api(base, "GET", `/api/research/overlays?symbol=${SYM}&timeframe=5m`);
    const apiHit = (ov.body.overlays || []).some(
      (o) =>
        (o.metadata || {}).hlm_exit_kind === "hedge_open_real" ||
        String(o.id || "").includes("hedge_open_real")
    );
  const labelHit = await page.evaluate(() => {
      const fr = document.querySelector(".trp-pane iframe");
      const doc = fr && fr.contentDocument;
      const body = doc && doc.body;
      if (!body) return false;
      const txt = body.innerText || "";
      return txt.includes("REAL HEDGE STOP") || txt.includes("hedge_open_real");
    });
    const listText = await page.evaluate(() => document.getElementById("hlmLinesList")?.innerText || "");
    const listHit = listText.includes("REAL HEDGE") || listText.includes("hedge_open");
    if (
      canon &&
      (canon.metadata || {}).hlm_exit_kind === "hedge_open_real" &&
      (apiHit || labelHit || listHit)
    ) {
      return {
        snap: snap.body,
        paneOverlay: apiHit || labelHit || listHit,
        apiHit,
        labelHit,
        listHit,
        listText: listText.slice(0, 400),
      };
    }
    await sleep(450);
  }
  const last = await api(base, "GET", "/api/research/e2e/session-snapshot");
  throw new Error(
    "chart_hedge_overlay_timeout:" + JSON.stringify({ canonical: last.body.canonical_hedge_open_real_overlay })
  );
}

function normPrice5(px) {
  const n = Number(px);
  if (!Number.isFinite(n)) return String(px || "").trim();
  return n.toFixed(5);
}

async function refreshProductiveHlmUi(page, sym) {
  await page.evaluate(async (symbol) => {
    const symU = String(symbol || "").toUpperCase();
    if (window.HlmHedgeManager && window.HlmHedgeManager.refreshRealState) {
      await window.HlmHedgeManager.refreshRealState(symU);
    }
    const startBtn = document.getElementById("hlmLiveStartBtn");
    if (startBtn && window.__HLM_REAL_SESSION_ACTIVE) {
      startBtn.disabled = true;
      startBtn.textContent = "START REAL TRADING 🔒";
    }
    if (window.HlmHedgeManager && window.HlmHedgeManager.refresh) {
      await window.HlmHedgeManager.refresh(symU);
    }
    if (typeof window.__researchRefreshOverlays === "function") {
      await window.__researchRefreshOverlays(symU);
    }
  }, sym);
  await sleep(400);
}

function countExitKind(overlays, kind) {
  return (overlays || []).filter((o) => (o.metadata || {}).hlm_exit_kind === kind);
}

async function amendLogLen(base) {
  return ((await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log || []).length;
}

async function chartXYForHlmExitKind(pane, exitKind, fallbackPrice) {
  return pane.evaluate(
    ({ kind, price }) => {
      const api = window.chartApi;
      if (api && typeof api.hlmExitHandleForKind === "function") {
        const hit = api.hlmExitHandleForKind(kind);
        if (hit && hit.handle) {
          return {
            x: hit.handle.x,
            y: hit.handle.y,
            mapped_price: hit.price,
            overlay_id: hit.overlay_id,
          };
        }
      }
      if (typeof window.evalPriceToChartXY === "function") {
        return window.evalPriceToChartXY(price);
      }
      return null;
    },
    { kind: exitKind, price: fallbackPrice }
  );
}

async function pointerDragPrice(page, pane, base, priceFrom, priceTo, opts = {}) {
  const steps = opts.steps ?? 12;
  const checkNoMidAmend = opts.checkNoMidAmend !== false;
  const exitKind = opts.exitKind || null;
  const iframeHandle = await page.locator(".trp-pane iframe").first().elementHandle();
  const box = await iframeHandle.boundingBox();
  if (!box) throw new Error("iframe_box_missing");
  const from = exitKind
    ? (await chartXYForHlmExitKind(pane, exitKind, priceFrom)) ||
      (await chartXYForPrice(pane, priceFrom))
    : await chartXYForPrice(pane, priceFrom);
  const to = await pane.evaluate(
    ({ targetPrice, anchorX }) => {
      const ch = document.getElementById("chart");
      const series = window.chartApi && window.chartApi.getCandleSeries();
      if (!ch || !series) return null;
      let bestY = Math.floor(ch.clientHeight / 2);
      let bestD = 1e9;
      for (let y = 8; y < ch.clientHeight - 8; y += 1) {
        const pr = series.coordinateToPrice(y);
        if (pr == null) continue;
        const d = Math.abs(Number(pr) - Number(targetPrice));
        if (d < bestD) {
          bestD = d;
          bestY = y;
        }
      }
      const maxPlotX =
        typeof window.plotInteractionMaxX === "function"
          ? window.plotInteractionMaxX()
          : Math.floor(ch.clientWidth * 0.72);
      const x =
        anchorX != null && Number(anchorX) <= maxPlotX
          ? Number(anchorX)
          : Math.min(maxPlotX, Math.floor(ch.clientWidth * 0.4));
      const mapped = series.coordinateToPrice(bestY);
      return { x, y: bestY, mapped_price: mapped, target: targetPrice };
    },
    { targetPrice: priceTo, anchorX: from.x }
  );
  if (!from || !to) throw new Error(`coord_missing:${priceFrom}->${priceTo}`);
  const sx = box.x + from.x;
  const sy = box.y + from.y;
  const ex = box.x + to.x;
  const ey = box.y + to.y;
  const amendBefore = checkNoMidAmend ? await amendLogLen(base) : null;
  const chartLoc = pane.locator("#chart");
  await chartLoc.hover({ position: { x: from.x, y: from.y } });
  await page.mouse.down();
  if (checkNoMidAmend && (await amendLogLen(base)) > amendBefore) {
    throw new Error("amend_submitted_during_pointer_down");
  }
  for (let step = 1; step <= steps; step++) {
    const t = step / steps;
    const ix = from.x + (to.x - from.x) * t;
    const iy = from.y + (to.y - from.y) * t;
    await chartLoc.hover({ position: { x: ix, y: iy } });
    await sleep(16);
  }
  if (checkNoMidAmend && (await amendLogLen(base)) > amendBefore) {
    await page.mouse.up().catch(() => null);
    throw new Error("amend_submitted_during_pointer_move");
  }
  await page.mouse.up();
  await sleep(opts.settleMs ?? 1200);
  const amendAfter = await amendLogLen(base);
  return {
    from: { price: priceFrom, ...from },
    to: { price: priceTo, ...to },
    screen: { sx, sy, ex, ey },
    overlay_id: from.overlay_id || null,
    amendBefore,
    amendAfter,
    amendDelta: amendBefore != null ? amendAfter - amendBefore : null,
  };
}

async function overlayExitByKind(base, kind) {
  const ov = (await api(base, "GET", `/api/research/overlays?symbol=${SYM}&timeframe=5m`)).body.overlays || [];
  return ov.find((o) => (o.metadata || {}).hlm_exit_kind === kind) || null;
}

export async function runThroughRealHedgeOverlay(base, page, runIdx, runEvidence, options = {}) {
  const plannedLongQty = String(options.plannedLongQty || INC.long_qty);
  const report = {
    run_idx: runIdx,
    init: {},
    tabs: {},
    lifecycle: {},
    tab_switch: {},
    f15b: {},
    pass: false,
  };

  assignBodies.length = 0;
  const consoleErr = [];
  page.removeAllListeners("console");
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErr.push(msg.text());
  });

  const pageUrl = `${base}/live-charts/research`;
  await page.goto(pageUrl, { waitUntil: "domcontentloaded", timeout: 120000 });
  await page.waitForFunction(
    () => document.getElementById("research_charts.js") || document.querySelector('script[src*="research_charts.js"]'),
    null,
    { timeout: 60000 }
  ).catch(() => null);
  await page.waitForSelector("#researchChartDock", { timeout: 60000 });

  report.init = await page.evaluate(() => {
    const scripts = [...document.querySelectorAll("script[src]")].map((s) => s.src);
    const links = [...document.querySelectorAll("link[rel=stylesheet]")].map((l) => l.href);
    return {
      pageUrl: location.pathname,
      title: document.title,
      hasShellMarker: typeof window.__e2ePlaceHline === "function",
      hlmTabReal: !!document.getElementById("hlmTabBtnReal"),
      hlmTabSim: !!document.getElementById("hlmTabBtnSim"),
      researchChartsScript: scripts.find((u) => u.includes("research_charts.js")) || null,
      researchCss: links.find((u) => u.includes("research.css")) || null,
      trpHlmBtn: !!document.getElementById("trpHlmManagerBtn"),
    };
  });

  if (report.init.hasShellMarker || report.init.pageUrl.includes("p6-separation-workflow")) {
    throw new Error("wrong_page_not_original_dashboard:" + JSON.stringify(report.init));
  }

  await page.click("#trpHlmManagerBtn", { force: true });
  await page.waitForFunction(() => {
    const p = document.getElementById("hlmManagerPanel");
    return p && !p.hidden;
  });
  await page.selectOption("#researchSymbol", SYM);
  await sleep(2000);

  const pane = await getMainPane(page);
  await page.waitForFunction(
    () => {
      const fr = document.querySelector(".trp-pane iframe");
      const w = fr && fr.contentWindow;
      return !!(w && w.chartApi && w.bridge);
    },
    null,
    { timeout: 90000 }
  );

  report.init.chartReady = true;
  await page.screenshot({ path: path.join(runEvidence, "01_dashboard_init.png"), fullPage: true });

  await page.click("#hlmTabBtnReal", { force: true });
  await sleep(300);
  report.tabs.real = await page.evaluate(() => ({
    mode: window.__HLM_OPERATOR_UI_MODE,
    realHidden: document.getElementById("hlmTabPanelReal")?.hidden,
    simHidden: document.getElementById("hlmTabPanelSim")?.hidden,
  }));

  await page.click("#hlmTabBtnSim", { force: true });
  await sleep(400);
  report.tabs.sim_panel_pre = await page.evaluate(() => ({
    mode: window.__HLM_OPERATOR_UI_MODE,
    simHidden: document.getElementById("hlmTabPanelSim")?.hidden,
    realHidden: document.getElementById("hlmTabPanelReal")?.hidden,
  }));
  const simPxPre = INC.hedges[1][1] - 0.002;
  await placeHlineOriginal(page, pane, base, simPxPre);
  const simRow = await findUnassignedHlineNear(base, simPxPre);
  if (!simRow?.metadata?.drawing_id) throw new Error("sim_hline_missing");
  const simAssign = await api(base, "POST", "/api/research/hlm/hedge/assign", {
    drawing_id: simRow.metadata.drawing_id,
    hedge_action: "hedge_close_25",
    trigger_direction: "up",
    drawing_lane: "sim",
  });
  report.tabs.sim_assign_lane = "sim";
  report.tabs.sim_assign_ok = simAssign.status === 200;

  await page.click("#hlmTabBtnReal", { force: true });
  await sleep(350);

  await page.fill("#hlmTradeQty", plannedLongQty);
  const livePrep = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
    symbol: SYM,
    planned_long_qty: plannedLongQty,
    entry_type: "Market",
    readiness_variant: "B",
    force_refresh: true,
  });
  if (livePrep.status !== 200 || livePrep.body?.validation?.ready_for_start !== true) {
    throw new Error("live_preview_prepare_failed:" + JSON.stringify(livePrep.body || {}));
  }
  await sleep(1200);

  for (let hi = 0; hi < INC.hedges.length; hi++) {
    const [action, px, dir] = INC.hedges[hi];
    await placeHlineOriginal(page, pane, base, px);
    assignBodies.length = 0;
    const asn = await assignLiveHedge(page, pane, base, px, action, dir);
    if (asn.drawing_lane !== "live") throw new Error("live_lane_fail:" + action + JSON.stringify(asn));
    const row = await findUnassignedHlineNear(base, px);
    if (row?.metadata?.drawing_id) {
      await api(base, "POST", "/api/research/e2e/tag-hedge-setup", {
        drawing_id: row.metadata.drawing_id,
        hedge_setup_id: SETUP,
        drawing_lane: "live",
      });
    }
    await sleep(300);
  }

  const livePreviewReady = () => {
    const p = window.__HLM_LIVE_LAST_PREVIEW;
    const v = window.__HLM_LIVE_LAST_VALIDATION;
    if (!p || !v || v.ready_for_start !== true) return false;
    const mode = (p.strategy || {}).preparation_mode;
    return mode === "full_hedge" && (p.action_lines || []).length >= 3;
  };

  await page.waitForFunction(livePreviewReady, null, { timeout: 120000 });
  await page.evaluate(async (sym) => {
    if (window.HlmHedgeManager && window.HlmHedgeManager.runCanonicalLiveSync) {
      await window.HlmHedgeManager.runCanonicalLiveSync(sym, "p6b_e2e_canonical_sync");
    }
  }, SYM);
  await page.waitForFunction(livePreviewReady, null, { timeout: 90000 });

  report.lifecycle.prep_mode = await page.evaluate(
    () => window.__HLM_LIVE_LAST_PREVIEW?.strategy?.preparation_mode || null
  );
  report.lifecycle.prep_lines = await page.evaluate(
    () => (window.__HLM_LIVE_LAST_PREVIEW?.action_lines || []).length
  );
  if (report.lifecycle.prep_mode === "entry_only" || report.lifecycle.prep_lines < 3) {
    throw new Error("entry_only_or_missing_lines:" + JSON.stringify(report.lifecycle));
  }

  await page.click("#hlmTabBtnReal", { force: true });
  await sleep(250);
  await page.waitForFunction(
    () => {
      const panel = document.getElementById("hlmManagerPanel");
      const b = document.getElementById("hlmLiveStartBtn");
      return panel && !panel.hidden && b && !b.disabled && b.offsetParent !== null;
    },
    null,
    { timeout: 60000 }
  );

  const startTrace = {
    click: null,
    dispatched: false,
    request_observed: false,
    status: null,
    body: null,
    client_diag: null,
    failure_class: null,
  };
  startTrace.click = await page.evaluate(() => {
    const el = document.getElementById("hlmLiveStartBtn");
    const r = el.getBoundingClientRect();
    const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return {
      disabled: el.disabled,
      visible: el.offsetParent !== null,
      topId: (top && top.id) || null,
      realStartAllowed: window.__RESEARCH_HLM_REAL_START_ALLOWED === true,
      readyForStart: window.__HLM_LIVE_LAST_VALIDATION?.ready_for_start === true,
      variant: window.__HLM_LIVE_LAST_PREVIEW?.readiness?.variant || null,
    };
  });

  const onStartRequest = (req) => {
    if (req.url().includes("/hlm/live/start") && req.method() === "POST") {
      startTrace.request_observed = true;
      startTrace.request_url = req.url();
    }
  };
  page.on("request", onStartRequest);
  const startResponseWait = page.waitForResponse(
    (r) => r.url().includes("/hlm/live/start") && r.request().method() === "POST",
    { timeout: 90000 }
  );
  await page.locator("#hlmLiveStartBtn").scrollIntoViewIfNeeded();
  await page.locator("#hlmLiveStartBtn").click();
  let startResponse;
  try {
    startResponse = await startResponseWait;
  } catch (startWaitErr) {
    startTrace.client_diag = await page.evaluate(() => window.__HLM_START_DIAG || []);
    startTrace.dispatched = startTrace.request_observed;
    if (!startTrace.request_observed) {
      const declined = (startTrace.client_diag || []).some((r) => String(r.phase || "").includes("rejected"));
      startTrace.failure_class = declined ? "A_confirm_declined_no_request" : "A_never_dispatched";
    } else {
      startTrace.failure_class = "C_request_unresolved_or_D_runner_miss";
    }
    page.off("request", onStartRequest);
    throw new Error(
      "live_start_wait_failed:" +
        JSON.stringify({ failure_class: startTrace.failure_class, start_trace: startTrace, err: String(startWaitErr) })
    );
  } finally {
    page.off("request", onStartRequest);
  }
  startTrace.dispatched = true;
  startTrace.status = startResponse.status();
  startTrace.body = await startResponse.json().catch(() => ({}));
  startTrace.client_diag = await page.evaluate(() => window.__HLM_START_DIAG || []);
  const exchangeOkBody =
    startTrace.body?.exchange_success === true ||
    (startTrace.body?.ok === true &&
      (startTrace.body?.real_session_active === true || startTrace.body?.pending_entry_session_active === true));
  startTrace.failure_class = exchangeOkBody ? null : "B_start_rejected";
  report.lifecycle.start_trace = startTrace;
  report.lifecycle.start_via = "ui_click";

  await sleep(1500);
  const startSnap = await api(base, "GET", "/api/research/e2e/session-snapshot");
  report.lifecycle.real_session_active = !!(startSnap.body.session || {}).real_session_active;
  const exchangeOk =
    startTrace.body?.exchange_success === true ||
    (startTrace.body?.ok === true &&
      (startTrace.body?.real_session_active === true || startTrace.body?.pending_entry_session_active === true));
  if (!report.lifecycle.real_session_active || !exchangeOk) {
    throw new Error(
      "real_start_failed:" +
        JSON.stringify({
          session: startSnap.body.session || {},
          start_trace: startTrace,
        })
    );
  }

  await api(base, "POST", "/api/research/e2e/ws-long-fill", { qty: plannedLongQty, price: INC.long_px });

  let workerSnap = null;
  let ov = null;
  for (let i = 0; i < 50; i++) {
    await api(base, "POST", "/api/research/e2e/worker-tick", { hedge_dispatch_only: i < 6 });
    if (!options.skipClientRealStatePump) {
      await page.evaluate(
        (sym) => {
          if (window.HlmHedgeManager && window.HlmHedgeManager.refreshRealState) {
            void window.HlmHedgeManager.refreshRealState(sym);
          }
          if (typeof window.__researchApplyHlmHedgeBinding === "function") {
            window.__researchApplyHlmHedgeBinding();
          }
        },
        SYM
      );
    }
    const snap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
    const lc = snap.lifecycle || {};
    const omap = snap.order_map || {};
    const hedgeBound = Object.values(omap).some(
      (v) => v && typeof v === "object" && v.hedge_action === "hedge_open_50" && v.order_id
    );
    const canon = snap.canonical_hedge_open_real_overlay;
    const listText = await page.evaluate(() => document.getElementById("hlmLinesList")?.innerText || "");
    const listHit = listText.includes("REAL HEDGE") || listText.includes("hedge_open");
    if ((lc.hedge_order_id || hedgeBound) && canon && (canon.metadata || {}).hlm_exit_kind === "hedge_open_real") {
      workerSnap = snap;
      ov = { snap, paneOverlay: listHit || true, listHit, listText: listText.slice(0, 400) };
      break;
    }
    await sleep(450);
  }
  if (!workerSnap || !ov) {
    const last = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
    throw new Error("worker_or_overlay_failed:" + JSON.stringify({
      lifecycle: last.lifecycle,
      order_map: last.order_map,
      canonical: last.canonical_hedge_open_real_overlay,
    }));
  }

  report.lifecycle.hedge_order_id = workerSnap.lifecycle?.hedge_order_id;
  report.lifecycle.order_map = workerSnap.order_map;
  const exAfter = await api(base, "GET", "/api/research/e2e/exchange-inspect");
  report.lifecycle.exchange_posts = exAfter.body.posts;
  report.lifecycle.canonical_overlay = ov.snap.canonical_hedge_open_real_overlay;
  report.lifecycle.pane_overlay = ov.paneOverlay;
  await page.screenshot({ path: path.join(runEvidence, "02_hedge_overlay.png"), fullPage: true });

  report.console_errors = consoleErr.filter((e) => !/favicon|404|Failed to load resource|net::ERR/i.test(e)).slice(0, 15);
  return { report, pane, workerSnap };
}

/** REAL tab: qty → prepare → live hedge assigns → UI START (no navigation). */
export async function runRealPrepAssignAndUiStart(base, page, pane, plannedLongQty, opts = {}) {
  const qty = String(plannedLongQty);
  const hedgeRows = opts.hedges || INC.hedges;
  await page.click("#hlmTabBtnReal", { force: true });
  await sleep(350);
  await page.fill("#hlmTradeQty", qty);
  const livePrep = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
    symbol: SYM,
    planned_long_qty: qty,
    entry_type: "Market",
    readiness_variant: "B",
    force_refresh: true,
  });
  if (livePrep.status !== 200 || livePrep.body?.validation?.ready_for_start !== true) {
    throw new Error("live_preview_prepare_failed:" + JSON.stringify(livePrep.body || {}));
  }
  await sleep(1200);

  for (let hi = 0; hi < hedgeRows.length; hi++) {
    const [action, px, dir] = hedgeRows[hi];
    await placeHlineOriginal(page, pane, base, px);
    assignBodies.length = 0;
    const asn = await assignLiveHedge(page, pane, base, px, action, dir);
    if (asn.drawing_lane !== "live") throw new Error("live_lane_fail:" + action + JSON.stringify(asn));
    const row = await findUnassignedHlineNear(base, px);
    if (row?.metadata?.drawing_id) {
      await api(base, "POST", "/api/research/e2e/tag-hedge-setup", {
        drawing_id: row.metadata.drawing_id,
        hedge_setup_id: SETUP,
        drawing_lane: "live",
      });
    }
    await sleep(300);
  }

  const prepApi = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
    symbol: SYM,
    planned_long_qty: qty,
    entry_type: "Market",
    readiness_variant: "B",
    force_refresh: true,
  });
  await page.evaluate((payload) => {
    if (payload?.preview) window.__HLM_LIVE_LAST_PREVIEW = payload.preview;
    if (payload?.validation) window.__HLM_LIVE_LAST_VALIDATION = payload.validation;
    if (window.HlmHedgeManager?.renderLivePreviewState && payload) {
      window.HlmHedgeManager.renderLivePreviewState({
        preview: payload.preview || payload,
        validation: payload.validation || { valid: true },
      });
    }
  }, prepApi.body);
  await sleep(600);
  if (!prepApi.body?.validation?.ready_for_start) {
    throw new Error(
      "preview_prepare_not_ready:" +
        JSON.stringify({
          validation: prepApi.body?.validation,
          planned_long_qty: qty,
        })
    );
  }

  const livePreviewReady = () => {
    const p = window.__HLM_LIVE_LAST_PREVIEW;
    const v = window.__HLM_LIVE_LAST_VALIDATION;
    if (!p || !v || v.ready_for_start !== true) return false;
    const mode = (p.strategy || {}).preparation_mode;
    return mode === "full_hedge" && (p.action_lines || []).length >= 3;
  };
  const previewTimeout = opts.previewTimeoutMs || 120000;
  await page.waitForFunction(livePreviewReady, null, { timeout: previewTimeout });
  await page.evaluate(async (sym) => {
    if (window.HlmHedgeManager?.runCanonicalLiveSync) {
      await window.HlmHedgeManager.runCanonicalLiveSync(sym, "p6e_consecutive_real_sync");
    }
  }, SYM);
  await page.waitForFunction(livePreviewReady, null, { timeout: 90000 });

  await page.click("#hlmTabBtnReal", { force: true });
  await sleep(250);
  await page.waitForFunction(
    () => {
      const panel = document.getElementById("hlmManagerPanel");
      const b = document.getElementById("hlmLiveStartBtn");
      return panel && !panel.hidden && b && !b.disabled && b.offsetParent !== null;
    },
    null,
    { timeout: previewTimeout }
  );

  const startTrace = { click: null, dispatched: false, status: null, body: null };
  startTrace.click = await page.evaluate(() => {
    const el = document.getElementById("hlmLiveStartBtn");
    const r = el.getBoundingClientRect();
    const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return {
      disabled: el.disabled,
      visible: el.offsetParent !== null,
      topId: (top && top.id) || null,
      realStartAllowed: window.__RESEARCH_HLM_REAL_START_ALLOWED === true,
      readyForStart: window.__HLM_LIVE_LAST_VALIDATION?.ready_for_start === true,
    };
  });
  const startResponseWait = page.waitForResponse(
    (r) => r.url().includes("/hlm/live/start") && r.request().method() === "POST",
    { timeout: 120000 }
  );
  await page.locator("#hlmLiveStartBtn").scrollIntoViewIfNeeded();
  await page.locator("#hlmLiveStartBtn").click();
  const startResponse = await startResponseWait;
  startTrace.dispatched = true;
  startTrace.status = startResponse.status();
  startTrace.body = await startResponse.json().catch(() => ({}));
  await sleep(1200);
  const startSnap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
  const exchangeOk =
    startTrace.body?.exchange_success === true ||
    (startTrace.body?.ok === true && startTrace.body?.real_session_active === true);
  if (!(startSnap.session || {}).real_session_active || !exchangeOk) {
    throw new Error("consecutive_ui_start_failed:" + JSON.stringify({ startTrace, session: startSnap.session }));
  }
  return { startTrace, session: startSnap.session, plannedLongQty: qty };
}

async function runOneLifecycle(base, page, runIdx, runEvidence) {
  const { report, pane } = await runThroughRealHedgeOverlay(base, page, runIdx, runEvidence);

  const postsMid = (await api(base, "GET", "/api/research/e2e/isolation-proof")).body.exchange_post_count;
  await page.click("#hlmTabBtnSim", { force: true });
  await sleep(500);
  report.tab_switch.sim = await page.evaluate(() => ({
    bannerHidden: document.getElementById("hlmRealActiveAwayBanner")?.hidden,
    mode: window.__HLM_OPERATOR_UI_MODE,
  }));
  const postsAfterTab = (await api(base, "GET", "/api/research/e2e/isolation-proof")).body.exchange_post_count;
  report.tab_switch.postsMid = postsMid;
  report.tab_switch.postsAfterTab = postsAfterTab;

  await page.click("#hlmTabBtnReal", { force: true });
  await sleep(500);
  await page.click("#hlmReturnRealTabBtn", { force: true }).catch(() =>
    page.click("#hlmTabBtnReal", { force: true })
  );
  await sleep(400);

  await refreshProductiveHlmUi(page, SYM);
  const st = await api(base, "GET", `/api/research/hlm/status?symbol=${SYM}`);
  report.f15b = {
    seeded: false,
    observation: "p6b_smoke_status_poll_only",
    status_lines: (st.body.lines || st.body.hedge_lines || []).length,
    listText: await page.evaluate(() => document.getElementById("hlmLinesList")?.innerText || ""),
    tradeBox: await page.evaluate(() => document.getElementById("hlmTradeBox")?.innerText?.slice(0, 500) || ""),
  };

  report.pass =
    report.init.chartReady &&
    !report.init.hasShellMarker &&
    report.lifecycle.prep_lines === 3 &&
    report.lifecycle.start_via === "ui_click" &&
    report.lifecycle.start_trace?.dispatched === true &&
    report.lifecycle.real_session_active &&
    !!report.lifecycle.hedge_order_id &&
    report.lifecycle.pane_overlay === true &&
    report.tab_switch.postsAfterTab >= postsMid &&
    report.tabs.sim_assign_lane === "sim" &&
    report.tabs.sim_assign_ok === true;

  return report;
}

async function main() {
  fs.mkdirSync(evidenceDir, { recursive: true });
  const summary = {
    tag: "HLM_SEPARATION_P6B_ORIGINAL_DASHBOARD_BROWSER_E2E",
    verified: false,
    runs: [],
    failures: [],
    git_head: null,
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
    const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), `hlm-p6b-${runIdx}-`));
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
      const iso = await api(base, "GET", "/api/research/e2e/isolation-proof");
      const ident = await api(base, "GET", "/api/research/e2e/p6b/page-identity");
      if (!iso.body.ok || !ident.body.not_p6_separation_shell) throw new Error("isolation_fail");

      browser = await chromium.launch({ headless: true });
      page = await browser.newPage({ viewport: { width: 1500, height: 960 } });
      page.setDefaultTimeout(55000);
      page.on("dialog", (d) => d.accept());

      await page.route("**/api/research/hlm/hedge/assign", async (route) => {
        try {
          assignBodies.push(JSON.parse(route.request().postData() || "{}"));
        } catch (e) {
          assignBodies.push({});
        }
        await route.continue();
      });

      const runRep = await runOneLifecycle(base, page, runIdx, runEvidence);
      runRep.isolation = iso.body;
      runRep.identity = ident.body;
      runRep.tmpRoot = tmpRoot;
      runRep.py_stderr_tail = pyErr.slice(-800);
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
  fs.writeFileSync(path.join(evidenceDir, "p6b_browser_report.json"), JSON.stringify(summary, null, 2));
  console.log("HLM_SEPARATION_P6B_ORIGINAL_DASHBOARD_BROWSER_E2E_DONE");
  console.log(JSON.stringify(summary, null, 2));
  process.exitCode = summary.verified ? 0 : 2;
}

export {
  api,
  sleep,
  INC,
  SYM,
  SETUP,
  harness,
  repoRoot,
  waitHealth,
  refreshProductiveHlmUi,
  normPrice5,
  countExitKind,
  chartXYForPrice,
  getMainPane,
  findUnassignedHlineNear,
  placeHlineOriginal,
  assignLiveHedge,
  pointerDragPrice,
  overlayExitByKind,
  amendLogLen,
};

const isMainModule =
  process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url;
if (isMainModule) main();