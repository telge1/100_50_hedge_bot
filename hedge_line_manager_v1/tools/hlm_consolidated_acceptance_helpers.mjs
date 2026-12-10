/**
 * Test-only helpers for HLM consolidated browser acceptance (Phase 2A.2).
 */
import fs from "node:fs";
import { execSync } from "node:child_process";
import {
  INC,
  SYM,
  amendLogLen,
  api,
  countExitKind,
  normPrice5,
  overlayExitByKind,
  pointerDragPrice,
  sleep,
} from "./hlm_separation_p6b_original_dashboard_browser_e2e.mjs";

export const STALE_PREVIEW_TP = "0.0492";
export const INCIDENT_TP_DRAWING = 0.04938;

export function resolveConsolidatedRuns(envVal) {
  if (envVal === undefined || envVal === "") {
    return { runs: 2, legacy: true };
  }
  const n = Number(envVal);
  if (!Number.isFinite(n) || !Number.isInteger(n) || n < 1 || n > 8) {
    throw new Error(`invalid HLM_PERSISTENT_SYNC_BUSY_RUNS: ${envVal}`);
  }
  if (n === 1) return { runs: 1, legacy: false };
  return { runs: Math.max(2, n), legacy: n === 2 };
}

export function tickDecimalPlaces(tickSize) {
  if (!tickSize || Number(tickSize) <= 0) return 6;
  const s = `${Number(tickSize)}`.includes(".")
    ? parseFloat(tickSize).toFixed(18).replace(/0+$/, "").replace(/\.$/, "")
    : String(tickSize);
  const parts = s.split(".");
  return parts.length > 1 ? parts[1].length : 0;
}

export function roundPriceToTick(price, tickSize) {
  if (price == null || price === "") return null;
  const px = Number(price);
  if (!Number.isFinite(px)) return null;
  const ts = Number(tickSize);
  if (!ts || ts <= 0) return Number(px.toFixed(6));
  const dec = tickDecimalPlaces(ts);
  return Number((Math.round(px / ts) * ts).toFixed(dec));
}

export function pricesEqualTick(a, b, tickSize) {
  const ra = roundPriceToTick(a, tickSize);
  const rb = roundPriceToTick(b, tickSize);
  if (ra == null || rb == null) return false;
  return ra === rb;
}

export function gateTri(pass, evidence) {
  if (pass === true) return { status: "PASS", pass: true, evidence };
  if (pass === false) return { status: "FAIL", pass: false, evidence };
  return { status: "NOT_TESTED", pass: false, evidence };
}

export function mergeGateTri(entries) {
  if (!entries.length) return gateTri(null, { reason: "no_entries" });
  const st = entries.map((e) => e.status);
  if (st.every((s) => s === "PASS")) return { status: "PASS", pass: true, entries };
  if (st.some((s) => s === "FAIL")) return { status: "FAIL", pass: false, entries };
  return { status: "NOT_TESTED", pass: false, entries };
}

export async function fetchInstrumentMeta(base) {
  const body = (await api(base, "GET", `/api/research/hlm/instrument?symbol=${SYM}`)).body || {};
  if (body.status === "ok" && body.tick_size) {
    return { tick_size: String(body.tick_size), source: "hlm_instrument_api", raw: body };
  }
  return { tick_size: "0.00001", source: "e2e_fallback_doge", raw: body };
}

export async function readProductionBridgeState(page) {
  return page.evaluate(() => {
    if (typeof window.__researchReadPaneBridgeState === "function") {
      return window.__researchReadPaneBridgeState();
    }
    const fr = document.querySelector(".trp-pane iframe");
    const w = fr && fr.contentWindow;
    return {
      ok: !!(w && w.bridge && typeof w.bridge.on_drawing_event === "function"),
      bridge_generation: w ? w.__HLM_PANE_BRIDGE_GENERATION : null,
      has_dispatch: w ? typeof w.__HLM_PANE_DRAWING_DISPATCH === "function" : false,
    };
  });
}

export function dragPostsForKind(drawingPosts, kindSubstr) {
  return drawingPosts.filter((r) => {
    try {
      const p = JSON.parse(r.post || "{}");
      return p.type === "drag" && String(p.overlay_id || "").includes(kindSubstr);
    } catch (e) {
      return false;
    }
  });
}

export function amendRowsForOrder(amendLog, orderId, sinceIdx = 0) {
  return (amendLog || []).slice(sinceIdx).filter(
    (a) => String(a.orderId) === String(orderId) && !a.e2e_rejected
  );
}

export function physicalAmendGate(ev) {
  if (!ev || ev.amend_delta !== 1 || !(ev.amend_rows || []).length) return false;
  const apiRow = ev.api_amend || {};
  if (apiRow.error === "trigger_already_crossed" || apiRow.reason === "trigger_already_crossed") return false;
  if (apiRow.blocked === true && apiRow.error === "trigger_already_crossed") return false;
  if (apiRow.ok === false) return false;
  return true;
}

export async function waitAutonomousChartKinds(page, base, timeoutMs = 180000) {
  const t0 = Date.now();
  let lastDiag = null;
  while (Date.now() - t0 < timeoutMs) {
    const composed = (await api(base, "GET", `/api/research/overlays?symbol=${SYM}&timeframe=5m`)).body.overlays || [];
    const serverTp = countExitKind(composed, "hedge_close_25_real").length;
    const serverRh = countExitKind(composed, "re_hedge_real").length;
    const state = await page.evaluate(() => {
      const kinds =
        typeof window.__p6dRegistryKinds === "function" ? window.__p6dRegistryKinds() || {} : {};
      if (!Object.keys(kinds).length) {
        const fr = document.querySelector(".trp-pane iframe");
        const w = fr && fr.contentWindow;
        const list = w && w.chartApi && w.chartApi.listOverlays ? w.chartApi.listOverlays() : [];
        list.forEach((o) => {
          const k = (o.metadata || {}).hlm_exit_kind || (o.metadata || {}).hedge_action || o.id;
          kinds[k] = (kinds[k] || 0) + 1;
        });
      }
      return { kinds, sync: document.getElementById("hlmSyncStatus")?.textContent };
    });
    lastDiag = { serverTp, serverRh, state, elapsed_ms: Date.now() - t0 };
    const tp = (state.kinds.hedge_close_25_real || 0) >= 1;
    const rh = (state.kinds.re_hedge_real || 0) >= 1;
    if (tp && rh) return Object.assign(state, { serverTp, serverRh });
    await sleep(900);
  }
  throw new Error("autonomous_overlay_wait_timeout:" + JSON.stringify(lastDiag || {}));
}

export async function readChartExitDrawingPrice(page, exitKind) {
  return page.evaluate((kind) => {
    const fr = document.querySelector(".trp-pane iframe");
    const w = fr && fr.contentWindow;
    if (!w || !w.chartApi) return null;
    if (typeof w.chartApi.hlmExitHandleForKind === "function") {
      const hit = w.chartApi.hlmExitHandleForKind(kind);
      if (hit && hit.price != null) return Number(hit.price);
    }
    const list = w.chartApi.listOverlays ? w.chartApi.listOverlays() : [];
    const ov = list.find((o) => (o.metadata || {}).hlm_exit_kind === kind);
    if (!ov) return null;
    return ov.price != null ? Number(ov.price) : Number(ov.options?.price);
  }, exitKind);
}

export async function readPreviewActionLines(page) {
  return page.evaluate(() => {
    const lines = window.__HLM_LIVE_LAST_PREVIEW?.action_lines || [];
    const out = {};
    for (const l of lines) {
      if (l?.hedge_action) {
        out[l.hedge_action] = {
          trigger_price_exchange: l.trigger_price_exchange,
          trigger_price_raw: l.trigger_price_raw,
          sim_drawing_id: l.sim_drawing_id,
          authoritative_price_source: l.authoritative_price_source,
        };
      }
    }
    return out;
  });
}

export function tpFromExchangeInspect(ex) {
  const posts = ex.trading_stop_posts || [];
  const last = posts[posts.length - 1];
  if (last?.takeProfit != null) return String(last.takeProfit);
  const rows = ex.conditional_tail || ex.conditional || [];
  const tp = rows.find(
    (r) => r.submitted_take_profit || r.takeProfit != null || r.stopOrderType === "TakeProfit"
  );
  if (!tp) return null;
  return String(tp.submitted_take_profit ?? tp.triggerPrice ?? tp.takeProfit ?? "");
}

export function conditionalByOrderId(ex, orderId) {
  const rows = ex.conditional_tail || ex.conditional || [];
  return rows.find((r) => String(r.orderId) === String(orderId)) || null;
}

export function outboundCreateForOrder(ex, orderRow) {
  if (!orderRow) return null;
  const posts = ex.order_create_posts || [];
  const oid = orderRow.order_id;
  const link = orderRow.order_link_id;
  return (
    posts.find((p) => link && String(p.orderLinkId) === String(link)) ||
    posts.find((p) => oid && String(p.orderId) === String(oid)) ||
    posts.find((p) => oid && String(p.result?.orderId) === String(oid)) ||
    null
  );
}

export function proveStalePreviewBeforeSubmit(preStart, tick) {
  const previewTp = preStart?.preview_tp || {};
  const auth =
    preStart?.authoritative_chart_tp ??
    preStart?.placed_tp_px ??
    null;
  const previewEx = previewTp.trigger_price_exchange ?? null;
  const previewRaw = previewTp.trigger_price_raw ?? null;
  const authNum = auth != null ? Number(auth) : null;
  const previewDiffersFromChart =
    authNum != null &&
    previewEx != null &&
    !pricesEqualTick(previewEx, authNum, tick);
  const rawDiffersFromExchange =
    previewRaw != null &&
    previewEx != null &&
    !pricesEqualTick(previewRaw, previewEx, tick);
  const historicalStaleMarker =
    authNum != null &&
    previewEx != null &&
    normPrice5(previewEx) === normPrice5(STALE_PREVIEW_TP) &&
    !pricesEqualTick(previewEx, authNum, tick);
  const proven = previewDiffersFromChart || rawDiffersFromExchange || historicalStaleMarker;
  return {
    proven,
    preview_differs_from_chart: previewDiffersFromChart,
    raw_differs_from_exchange: rawDiffersFromExchange,
    historical_stale_marker_match: historicalStaleMarker,
    authoritative_chart_tp: authNum,
    preview_price_exchange: previewEx,
    preview_price_raw: previewRaw,
    incident_marker: STALE_PREVIEW_TP,
    mechanism:
      "same_as_hlm_drawing_submit_price_integrity_browser_e2e: INCIDENT_TP drawing vs preview trigger_price_exchange divergence before START",
  };
}

export async function capturePreStartPriceEvidence(page, placed) {
  const preview = await readPreviewActionLines(page);
  const chartTp = await readChartExitDrawingPrice(page, "hedge_close_25_real");
  const chartHo = await readChartExitDrawingPrice(page, "hedge_open_real");
  const chartRh = await readChartExitDrawingPrice(page, "re_hedge_real");
  return {
    captured_at_ms: Date.now(),
    authoritative_chart_tp: chartTp ?? placed.tp_px,
    authoritative_chart_ho: chartHo ?? placed.ho_px,
    authoritative_chart_rh: chartRh ?? placed.rh_px,
    placed_tp_px: placed.tp_px,
    placed_ho_px: placed.ho_px,
    placed_rh_px: placed.rh_px,
    preview,
    preview_tp: preview.hedge_close_25 ?? null,
    preview_ho: preview.hedge_open_50 ?? null,
    preview_rh: preview.re_hedge_50 ?? null,
  };
}

function submittedHedgeOpenPrice(ex, hoRow) {
  const cond = hoRow ? conditionalByOrderId(ex, hoRow.order_id) : null;
  if (cond?.triggerPrice != null) return String(cond.triggerPrice);
  const create = hoRow ? outboundCreateForOrder(ex, hoRow) : null;
  if (create?.triggerPrice != null) return String(create.triggerPrice);
  if (hoRow?.confirmed_trigger_price != null) return String(hoRow.confirmed_trigger_price);
  return null;
}

function submittedRehedgePrice(ex, rhRow) {
  const cond = rhRow ? conditionalByOrderId(ex, rhRow.order_id) : null;
  if (cond?.triggerPrice != null) return String(cond.triggerPrice);
  const create = rhRow ? outboundCreateForOrder(ex, rhRow) : null;
  if (create?.triggerPrice != null) return String(create.triggerPrice);
  if (rhRow?.confirmed_trigger_price != null) return String(rhRow.confirmed_trigger_price);
  return null;
}

export function buildPriceIntegrityGatesFromCaptures(captures, instrument, preStart, staleProbe) {
  const tick = instrument.tick_size;
  const ho = captures.hedge_open_initial || {};
  const tp = captures.partial_tp_initial || {};
  const rh = captures.re_hedge_initial || {};

  const records = {
    instrument,
    pre_start: { ...preStart, stale_preview_probe: staleProbe },
    hedge_open: ho,
    partial_tp: tp,
    re_hedge: rh,
    post_amend_note: captures.post_amend_note || "post-drag prices recorded only in drag_evidence; not used for initial submit gates",
  };

  const gates = {
    HEDGE_OPEN_SUBMIT_PRICE_PASS: gateTri(
      ho.chart_drawing_price != null &&
        ho.submitted_exchange_price != null &&
        pricesEqualTick(ho.submitted_exchange_price, ho.chart_drawing_price, tick),
      ho
    ),
    PARTIAL_TP_SUBMIT_PRICE_PASS: gateTri(
      tp.chart_drawing_price != null &&
        tp.submitted_exchange_price != null &&
        pricesEqualTick(tp.submitted_exchange_price, tp.chart_drawing_price, tick),
      tp
    ),
    REHEDGE_SUBMIT_PRICE_PASS: gateTri(
      rh.chart_drawing_price != null &&
        rh.submitted_exchange_price != null &&
        pricesEqualTick(rh.submitted_exchange_price, rh.chart_drawing_price, tick),
      rh
    ),
    EXCHANGE_TICK_NORMALIZATION_PASS: gateTri(
      [ho, tp, rh].every(
        (r) =>
          r.chart_drawing_price != null &&
          r.submitted_exchange_price != null &&
          r.expected_tick_normalized != null &&
          pricesEqualTick(r.submitted_exchange_price, r.expected_tick_normalized, tick)
      ),
      { tick_size: tick }
    ),
    STALE_PREVIEW_PROTECTION_PASS: (() => {
      if (!staleProbe?.proven) {
        return gateTri(null, {
          reason: "stale_preview_not_proven_before_submit",
          stale_probe: staleProbe,
          note: "BLOCKED until preview and authoritative chart genuinely differ pre-submit (price-integrity scenario)",
        });
      }
      const auth = tp.chart_drawing_price;
      const prev = tp.preview_price_exchange;
      const sub = tp.submitted_exchange_price;
      const pass =
        sub != null &&
        auth != null &&
        prev != null &&
        pricesEqualTick(sub, auth, tick) &&
        !pricesEqualTick(sub, prev, tick);
      return gateTri(pass, {
        stale_probe: staleProbe,
        submitted: sub,
        authoritative_chart: auth,
        stale_preview_exchange: prev,
      });
    })(),
    REHEDGE_ACTUAL_ORDER_SUBMITTED_PASS: gateTri(
      !!(rh.order_id && rh.submitted_exchange_price != null),
      rh
    ),
  };

  gates.DRAWING_SUBMIT_PRICE_INTEGRITY_PASS = mergeGateTri([
    gates.HEDGE_OPEN_SUBMIT_PRICE_PASS,
    gates.PARTIAL_TP_SUBMIT_PRICE_PASS,
    gates.REHEDGE_SUBMIT_PRICE_PASS,
    gates.EXCHANGE_TICK_NORMALIZATION_PASS,
    gates.STALE_PREVIEW_PROTECTION_PASS,
    gates.REHEDGE_ACTUAL_ORDER_SUBMITTED_PASS,
  ]);

  return { records, gates };
}

export async function captureSubmitPricesDuringWorker(base, page, plannedQty, instrument, preStart) {
  const tick = instrument.tick_size;
  const staleProbe = proveStalePreviewBeforeSubmit(preStart, tick);
  const captures = { post_amend_note: "initial submit snapshots only" };
  let tradingStopBaseline = 0;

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
    const ex = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body;
    const snap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
    const omap = snap.order_map || {};
    const hoRow = Object.values(omap).find((r) => r?.hedge_action === "hedge_open_50" && r.order_id);
    if (!captures.hedge_open_initial && hoRow) {
      const chartHo = preStart.authoritative_chart_ho;
      const submitted = submittedHedgeOpenPrice(ex, hoRow);
      captures.hedge_open_initial = {
        captured_at_ms: Date.now(),
        stage: "hedge_open_initial_submit",
        chart_drawing_price: chartHo,
        preview_price_exchange: preStart.preview_ho?.trigger_price_exchange ?? null,
        expected_tick_normalized: roundPriceToTick(chartHo, tick),
        submitted_exchange_price: submitted,
        outbound_create: outboundCreateForOrder(ex, hoRow),
        conditional_row: conditionalByOrderId(ex, hoRow.order_id),
        order_id: hoRow.order_id,
        order_map: hoRow,
      };
    }
    const hedgeBound = Object.values(omap).some((v) => v && v.hedge_action === "hedge_open_50" && v.order_id);
    const canon = snap.canonical_hedge_open_real_overlay;
    if ((snap.lifecycle?.hedge_order_id || hedgeBound) && canon?.metadata?.hlm_exit_kind === "hedge_open_real") {
      break;
    }
    await sleep(450);
  }

  const ex0 = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body;
  tradingStopBaseline = (ex0.trading_stop_posts || []).length;

  await api(base, "POST", "/api/research/e2e/ws-hedge-fill", {
    exec_qty: "250",
    exec_price: String(preStart.placed_ho_px),
  });
  await sleep(900);

  let snap = null;
  let tpOid = null;
  let rhOid = null;
  for (let i = 0; i < 48; i++) {
    await api(base, "POST", "/api/research/e2e/worker-tick", {});
    const ex = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body;
    snap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
    const omap = snap.order_map || {};
    const hoRow = Object.values(omap).find((r) => r?.hedge_action === "hedge_open_50" && r.order_id);
    const tpRow = Object.values(omap).find((r) => r?.hedge_action === "hedge_close_25" && r.order_id);
    const rhRow = Object.values(omap).find((r) => r?.hedge_action === "re_hedge_50" && r.order_id);

    if (!captures.hedge_open_initial && hoRow) {
      const chartHo = preStart.authoritative_chart_ho;
      const submitted = submittedHedgeOpenPrice(ex, hoRow);
      captures.hedge_open_initial = {
        captured_at_ms: Date.now(),
        stage: "hedge_open_initial_submit",
        chart_drawing_price: chartHo,
        preview_price_exchange: preStart.preview_ho?.trigger_price_exchange ?? null,
        expected_tick_normalized: roundPriceToTick(chartHo, tick),
        submitted_exchange_price: submitted,
        outbound_create: outboundCreateForOrder(ex, hoRow),
        conditional_row: conditionalByOrderId(ex, hoRow.order_id),
        order_id: hoRow.order_id,
        order_map: hoRow,
      };
    }

    const tps = ex.trading_stop_posts || [];
    if (!captures.partial_tp_initial && tps.length > tradingStopBaseline) {
      const post = tps[tps.length - 1];
      const chartTp = preStart.authoritative_chart_tp;
      captures.partial_tp_initial = {
        captured_at_ms: Date.now(),
        stage: "partial_tp_initial_submit",
        chart_drawing_price: chartTp,
        preview_price_exchange: preStart.preview_tp?.trigger_price_exchange ?? null,
        preview_price_raw: preStart.preview_tp?.trigger_price_raw ?? null,
        expected_tick_normalized: roundPriceToTick(chartTp, tick),
        submitted_exchange_price: post?.takeProfit != null ? String(post.takeProfit) : null,
        trading_stop_post: post,
        order_id: tpRow?.order_id ?? null,
        order_map: tpRow || null,
      };
    }

    if (!captures.re_hedge_initial && rhRow) {
      const chartRh = preStart.authoritative_chart_rh;
      const submitted = submittedRehedgePrice(ex, rhRow);
      captures.re_hedge_initial = {
        captured_at_ms: Date.now(),
        stage: "re_hedge_initial_submit",
        chart_drawing_price: chartRh,
        preview_price_exchange: preStart.preview_rh?.trigger_price_exchange ?? null,
        expected_tick_normalized: roundPriceToTick(chartRh, tick),
        submitted_exchange_price: submitted,
        outbound_create: outboundCreateForOrder(ex, rhRow),
        conditional_row: conditionalByOrderId(ex, rhRow.order_id),
        order_id: rhRow.order_id,
        order_map: rhRow,
      };
    }

    if (tpRow && rhRow && captures.partial_tp_initial && captures.re_hedge_initial) {
      tpOid = tpRow.order_id;
      rhOid = rhRow.order_id;
      break;
    }
    await sleep(450);
  }
  if (!snap || !tpOid || !rhOid) throw new Error("tp_rh_worker_timeout");

  for (let i = 0; i < 4; i++) await api(base, "POST", "/api/research/e2e/worker-tick", {});

  const built = buildPriceIntegrityGatesFromCaptures(captures, instrument, preStart, staleProbe);
  return { snap, tpOid, rhOid, price_captures: captures, ...built };
}

// Legacy end-of-run measurement (do not use for consolidated acceptance gates).
export async function measurePriceIntegrity() {
  return {
    records: { deprecated: true },
    gates: { DRAWING_SUBMIT_PRICE_INTEGRITY_PASS: gateTri(null, { reason: "use_staged_captures" }) },
  };
}

export async function waitTpOrderOverlayConvergence(base, tpOid, amend0, expectedPrice, timeoutMs = 20000) {
  const want = normPrice5(expectedPrice);
  const deadline = Date.now() + timeoutMs;
  let last = null;
  while (Date.now() < deadline) {
    const amendFinal = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log || [];
    const tpAmendLast = amendRowsForOrder(amendFinal, tpOid, amend0).slice(-1)[0];
    const tpOv = await overlayExitByKind(base, "hedge_close_25_real");
    const snap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
    const omap = snap.order_map || {};
    const tpMap = Object.values(omap).find((r) => r?.hedge_action === "hedge_close_25" && r?.order_id === tpOid);
    const backendPx =
      tpAmendLast?.triggerPrice ?? tpMap?.confirmed_trigger_price ?? null;
    last = {
      overlay_price: tpOv?.price,
      amend_trigger: tpAmendLast?.triggerPrice,
      backend_confirmed: tpMap?.confirmed_trigger_price,
    };
    const overlayOk = tpOv && normPrice5(tpOv.price) === want;
    const backendOk = backendPx != null && normPrice5(backendPx) === want;
    if (overlayOk && backendOk) return { ok: true, ...last };
    await api(base, "POST", "/api/research/e2e/worker-tick", {});
    await sleep(500);
  }
  return { ok: false, ...last };
}

export async function runExitDragAudit(page, pane, base, drawingPosts, drawingEventCaptures, opts) {
  const {
    label,
    exitKind,
    fromPx,
    toPx,
    orderId,
    amendBase,
    kindSubstr,
  } = opts;
  const postsBefore = drawingPosts.length;
  const capsBefore = drawingEventCaptures.length;
  const bridgeAtDrag = await readProductionBridgeState(page);
  const drag = await pointerDragPrice(page, pane, base, fromPx, toPx, { exitKind, settleMs: 2200 });
  await sleep(900);
  const amendLog = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log || [];
  const postsAfter = dragPostsForKind(drawingPosts.slice(postsBefore), kindSubstr);
  const capAfter = drawingEventCaptures.slice(capsBefore);
  const respForDrag =
    capAfter.find((r) => {
      const b = r.body || {};
      if (kindSubstr.includes("hedge_close_25")) return b.real_partial_tp_amend;
      return b.real_rehedge_amend || b.real_hedge_stop_amend;
    }) || capAfter[capAfter.length - 1];
  const amendBody =
    kindSubstr.includes("hedge_close_25")
      ? respForDrag?.body?.real_partial_tp_amend
      : respForDrag?.body?.real_rehedge_amend || respForDrag?.body?.real_hedge_stop_amend;
  const amendRows = amendRowsForOrder(amendLog, orderId, amendBase);
  return {
    label,
    exitKind,
    drag,
    bridge: bridgeAtDrag,
    drag_post_count: postsAfter.length,
    amend_delta: amendRows.length,
    amend_rows: amendRows,
    api_amend: amendBody,
    post_payload: postsAfter[0] ? JSON.parse(postsAfter[0].post) : null,
  };
}

export function attachAutonomousNetworkListeners(page, audit) {
  page.on("request", (req) => {
    if (req.method() === "POST" && req.url().includes("/api/research/drawings/event")) {
      audit.drawingPosts.push({ url: req.url(), post: req.postData(), t: Date.now() });
    }
    if (req.url().includes("/api/research/overlays")) {
      audit.overlayRequests.push({ url: req.url(), t: Date.now() });
    }
  });
  page.on("response", async (resp) => {
    const u = resp.url();
    if (!u.includes("/api/research/drawings/event")) return;
    let body = null;
    try {
      body = await resp.json();
    } catch (e) {
      body = { _parse_error: String(e) };
    }
    audit.drawingEventCaptures.push({ status: resp.status(), url: u, body, t: Date.now() });
  });
}

export function parseCgroupMemoryEvents(text) {
  const out = {};
  for (const line of String(text || "").split("\n")) {
    const parts = line.trim().split(/\s+/);
    if (parts.length >= 2) out[parts[0]] = Number(parts[1]);
  }
  return out;
}

export function readResourceSnapshot(startMs, browserSessions) {
  const snap = {
    wall_duration_sec: Math.round((Date.now() - startMs) / 1000),
    browser_session_count: browserSessions,
    memory_pressure: null,
    cgroup: null,
    oom_scan: null,
  };
  try {
    snap.memory_pressure = fs.readFileSync("/proc/pressure/memory", "utf8").trim();
  } catch (e) {
    snap.memory_pressure = String(e);
  }
  try {
    const line = fs.readFileSync("/proc/self/cgroup", "utf8").trim().split("\n").pop() || "";
    const m = line.match(/0::(.+)/);
    if (m) {
      const dir = `/sys/fs/cgroup${m[1]}`;
      const peak = fs.readFileSync(`${dir}/memory.peak`, "utf8").trim();
      const max = fs.readFileSync(`${dir}/memory.max`, "utf8").trim();
      const cur = fs.readFileSync(`${dir}/memory.current`, "utf8").trim();
      let memoryHigh = null;
      let memoryEvents = null;
      let memoryEventsParsed = null;
      try {
        memoryHigh = fs.readFileSync(`${dir}/memory.high`, "utf8").trim();
      } catch (e) {
        memoryHigh = null;
      }
      try {
        memoryEvents = fs.readFileSync(`${dir}/memory.events`, "utf8").trim();
        memoryEventsParsed = parseCgroupMemoryEvents(memoryEvents);
      } catch (e) {
        memoryEvents = null;
      }
      snap.cgroup = {
        path: dir,
        memory_peak_bytes: peak,
        memory_max_bytes: max,
        memory_high_bytes: memoryHigh,
        memory_current_bytes: cur,
        memory_events: memoryEvents,
        memory_events_parsed: memoryEventsParsed,
      };
    }
  } catch (e) {
    snap.cgroup = { error: String(e) };
  }
  try {
    snap.oom_scan = execSync(
      'journalctl -k --since "15 min ago" 2>/dev/null | grep -iE "oom|killed process" | tail -5 || true',
      { encoding: "utf8", timeout: 3000 }
    ).trim();
  } catch (e) {
    snap.oom_scan = null;
  }
  return snap;
}

export async function amendLogLenExported(base) {
  return amendLogLen(base);
}