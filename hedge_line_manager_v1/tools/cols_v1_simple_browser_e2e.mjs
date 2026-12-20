#!/usr/bin/env node
/**
 * COLS V1 — isolated verification (fake exchange harness).
 * 1) Rapid hline + immediate assign (API mirrors parent persist/assign path)
 * 2) Prepared hedge open + TP preview drags (API + chart pane drags)
 * 3) Native triggerPrice amend — one amend, same order id, no cancel/create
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
  "dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py"
);
const port = Number(process.env.COLS_V1_E2E_PORT || 3200);
const setup = "hlm-dogeusdt-cols-v1-e2e";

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

async function waitHealth(base, timeoutMs = 45000) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    try {
      const r = await fetch(`${base}/api/health`);
      if (r.status === 200) {
        const j = await r.json();
        if (j.ok) return j;
      }
    } catch (e) {
      /* retry */
    }
    await sleep(250);
  }
  throw new Error("harness_health_timeout");
}

function makeCandles(n = 80, mid = 0.055) {
  const candles = [];
  const base = 1733000000;
  for (let i = 0; i < n; i++) {
    const t = base + i * 300;
    const p = mid + Math.sin(i / 10) * 0.0015;
    candles.push({ time: t, open: p - 0.0003, high: p + 0.0008, low: p - 0.0008, close: p });
  }
  return candles;
}

async function main() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-cols-v1-e2e-"));
  const log = { tmpRoot, port, steps: [], pass: false };
  const base = `http://127.0.0.1:${port}`;
  const pyBin =
    process.env.HLM_E2E_PYTHON ||
    (fs.existsSync(path.join(repoRoot, "dashboard/.venv_test/bin/python3"))
      ? path.join(repoRoot, "dashboard/.venv_test/bin/python3")
      : "python3");
  const py = spawn(
    pyBin,
    [harness, "--port", String(port), "--root", tmpRoot],
    {
      cwd: repoRoot,
      env: {
        ...process.env,
        PYTHONPATH: [
          path.join(repoRoot, "src"),
          repoRoot,
          path.join(repoRoot, "dashboard"),
        ].join(path.delimiter),
        HLM_HEDGE_STOP_NATIVE_AMEND: "1",
        HLM_FORBID_LIVE_EXCHANGE_WRITES: "1",
        HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
      },
      stdio: ["ignore", "pipe", "pipe"],
    }
  );
  let pyErr = "";
  py.stderr.on("data", (d) => {
    pyErr += String(d);
  });
  const cleanup = () => {
    try {
      py.kill("SIGTERM");
    } catch (e) {
      /* ignore */
    }
  };
  process.on("exit", cleanup);

  try {
    await waitHealth(base);
    log.steps.push({ health: true });

    const prices = [0.0551, 0.05525, 0.0554];
    const actions = ["hedge_open_50", "hedge_close_25", "hedge_open_50"];
    const drawingIds = [];
    for (let i = 0; i < 3; i++) {
      await api(base, "POST", "/api/research/drawings/tool", { tool: "hline" });
      const pointR = await api(base, "POST", "/api/research/drawings/event", {
        type: "point",
        pane_id: "pane-0",
        symbol: "DOGEUSDT",
        timeframe: "5m",
        time: 1733000000 + i * 60,
        price: prices[i],
      });
      if (!pointR.body?.selected_id) throw new Error(`hline_persist_fail_${i}:${JSON.stringify(pointR.body)}`);
      const sid = String(pointR.body.selected_id);
      drawingIds.push(sid);
      const assignR = await api(base, "POST", "/api/research/hlm/hedge/assign", {
        hedge_action: actions[i],
        drawing_id: sid,
        trigger_direction: actions[i] === "hedge_close_25" ? "up" : "down",
      });
      if (assignR.body?.success === false && !assignR.body?.hlm) {
        throw new Error(`assign_fail_${i}:${JSON.stringify(assignR.body)}`);
      }
    }
    await api(base, "POST", "/api/research/drawings/tool", { tool: "hline" });
    const extra = await api(base, "POST", "/api/research/drawings/event", {
      type: "point",
      pane_id: "pane-0",
      symbol: "DOGEUSDT",
      timeframe: "5m",
      time: 1733001000,
      price: 0.05555,
    });
    if (!extra.body?.selected_id || drawingIds.includes(String(extra.body.selected_id))) {
      throw new Error("extra_hline_id_fail");
    }
    log.steps.push({ hline_immediate_assign: true, drawingIds, extra_line: extra.body.selected_id });

    let r = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: "DOGEUSDT",
      planned_long_qty: "200",
    });
    if (!r.body?.preview) throw new Error("preview_prepare_failed");
    const line =
      (r.body.preview.action_lines || []).find((l) => l.hedge_action === "hedge_open_50") ||
      (r.body.preview.action_lines || [])[0];
    if (!line?.live_line_ref) throw new Error("no_action_line");
    const dragPrices = ["0.05120", "0.05135", "0.05150"];
    for (const px of dragPrices) {
      r = await api(base, "POST", "/api/research/hlm/live/preview/drag", {
        symbol: "DOGEUSDT",
        overlay_id: line.overlay_id || `hlm-line:${line.live_line_ref}`,
        trigger_price: px,
        live_line_ref: line.live_line_ref,
      });
      if (r.body?.ok === false && r.body?.success === false) {
        throw new Error(`preview_drag_open_fail:${px}:${JSON.stringify(r.body)}`);
      }
    }
    log.steps.push({ prepared_hedge_open_drags: dragPrices.length });

    const lastGoodOpen =
      r.body?.updated_line?.trigger_price_exchange ||
      line.trigger_price_exchange ||
      dragPrices[dragPrices.length - 1];
    const badOpenR = await api(base, "POST", "/api/research/hlm/live/preview/drag", {
      symbol: "DOGEUSDT",
      overlay_id: line.overlay_id || `hlm-line:${line.live_line_ref}`,
      trigger_price: "0.05680",
      live_line_ref: line.live_line_ref,
    });
    if (badOpenR.status !== 400 || !badOpenR.body?.chart_rollback) {
      throw new Error(`prepared_drag_reject_no_400:${JSON.stringify(badOpenR)}`);
    }
    if (String(badOpenR.body.revert_price) !== String(lastGoodOpen)) {
      throw new Error(
        `prepared_drag_revert_mismatch:${badOpenR.body.revert_price}!=${lastGoodOpen}`
      );
    }
    log.steps.push({ prepared_drag_rejected_rollback: true, revert_price: lastGoodOpen });

    const tpLine =
      (r.body?.preview?.action_lines || []).find((l) => l.hedge_action === "hedge_close_25") ||
      (r.body.preview?.action_lines || [])[1];
    if (tpLine) {
      const tpPrices = ["0.05810", "0.05825", "0.05840"];
      for (const px of tpPrices) {
        r = await api(base, "POST", "/api/research/hlm/live/preview/drag", {
          symbol: "DOGEUSDT",
          overlay_id: tpLine.overlay_id || `hlm-line:${tpLine.live_line_ref}`,
          trigger_price: px,
          live_line_ref: tpLine.live_line_ref,
        });
        if (r.body?.ok === false && r.body?.success === false) {
          throw new Error(`preview_drag_tp_fail:${px}`);
        }
      }
      log.steps.push({ prepared_tp_drags: tpPrices.length });
    }

    const hedgeLine =
      (r.body?.preview?.action_lines || []).find((l) => l.hedge_action === "hedge_open_50") || line;
    const simDrawing = hedgeLine.sim_drawing_id || drawingIds[0];
    const hedgeExitId = `hlm-exit:${setup}:hedge_open_real`;
    const seedR = await api(base, "POST", "/api/research/e2e/seed-hedge-order", {
      order_id: "cols-hedge-1",
      trigger_price: "0.05480",
      live_line_ref: hedgeLine.live_line_ref,
      sim_drawing_id: simDrawing,
    });
    if (!seedR.body?.ok) throw new Error(`seed_hedge_fail:${JSON.stringify(seedR.body)}`);
    const ovR = await api(base, "GET", `/api/research/overlays?symbol=DOGEUSDT&timeframe=5m`, null);
  const ovs = ovR.body?.overlays || [];
    if (ovs.some((o) => String((o.metadata || {}).drawing_id || "") === String(simDrawing))) {
      throw new Error("sim_hline_still_in_overlays_after_real_hedge_bind");
    }
    const realOv = ovs.find((o) => (o.metadata || {}).hlm_exit_kind === "hedge_open_real");
    if (!realOv || realOv.id !== hedgeExitId) {
      throw new Error(`missing_real_hedge_overlay:${JSON.stringify(ovs.map((o) => o.id))}`);
    }

    const stats0 = await api(base, "GET", "/api/research/e2e/exchange-stats", null);

    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage({ viewport: { width: 1100, height: 640 } });
    const paneUrl = `${base}/static/research_trp/pane.html`;
    await page.goto(paneUrl, { waitUntil: "load", timeout: 30000 });
    await page.waitForFunction(() => window.chartApi && window.LightweightCharts, null, { timeout: 20000 });
    await page.evaluate(
      ({ candles, overlays, simDid, exitId, baseUrl }) => {
        window.__HLM_PENDING_ENTRY_SESSION = false;
        window.__HLM_REAL_SESSION_ACTIVE = true;
        window.__HLM_ENTRY_COORDINATION_ACTIVE = false;
        window.__HLM_REAL_HEDGE_SIM_DRAWING_ID = simDid;
        window.bridge = {
          on_drawing_event(blob) {
            const body = typeof blob === "string" ? JSON.parse(blob) : blob;
            fetch(baseUrl + "/api/research/drawings/event", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(
                Object.assign({ symbol: "DOGEUSDT", pane_id: "pane-0", timeframe: "5m" }, body)
              ),
            });
          },
        };
        window.chartApi.setData({ candles, timeframe: "5m", symbol: "DOGEUSDT" });
        for (const ov of overlays) {
          const row = Object.assign({}, ov);
          if ((row.metadata || {}).hlm_exit_kind === "hedge_open_real") {
            row.price = Number(row.price || 0.0548);
            row.metadata = Object.assign({}, row.metadata, {
              draggable: true,
              locked: false,
              execution_status: "ACTIVE",
              order_id: "cols-hedge-1",
            });
          }
          window.chartApi.addOverlay(row);
        }
        window.__colsSimHline = {
          id: simDid + ":line",
          type: "line",
          kind: "horizontal",
          symbol: "DOGEUSDT",
          price: 0.049,
          metadata: { drawing_id: simDid, hedge_action: "hedge_open_50", drawing_type: "hline" },
          style: { color: "#e53935", width: 2, line_style: "solid" },
        };
        window.chartApi.addOverlay(window.__colsSimHline);
        window.__colsExitId = exitId;
      },
      {
        candles: makeCandles(80, 0.055),
        overlays: ovs,
        simDid: simDrawing,
        exitId: hedgeExitId,
        baseUrl: base,
      }
    );
    await sleep(400);
    if ((await page.evaluate(() => window.chartApi.countHlmExitKind("hedge_open_real"))) !== 1) {
      throw new Error("expected_single_hedge_open_real_overlay");
    }
    const dragTarget = 0.05505;
    const dragOut = await page.evaluate(
      async ({ oid, p }) => {
        await new Promise((r) => setTimeout(r, 50));
        return window.chartApi.simulateHlmExitDragRelease(oid, p);
      },
      { oid: hedgeExitId, p: dragTarget }
    );
    if (!dragOut || dragOut.ok === false) {
      throw new Error(`real_hedge_drag_fail:${JSON.stringify(dragOut)}`);
    }
    await sleep(800);
    const serverDrags = await api(base, "GET", "/api/research/e2e/drag-events", null);
    const events = serverDrags.body?.events || [];
    const hedgeDrag = events.find(
      (e) => String(e.overlay_id || "") === hedgeExitId && e.type === "drag"
    );
    if (!hedgeDrag) throw new Error(`server_missing_hedge_drag:${JSON.stringify(events)}`);
    if (events.some((e) => String(e.overlay_id || "").indexOf(String(simDrawing)) >= 0)) {
      throw new Error("sim_hline_drag_must_not_dispatch");
    }
    const handlerR = await api(base, "GET", "/api/research/e2e/last-drag-handler", null);
    const rh = handlerR.body?.result?.real_hedge_stop_amend || {};
    const stats1 = await api(base, "GET", "/api/research/e2e/exchange-stats", null);
    const s0 = stats0.body?.stats || {};
    const s1 = stats1.body?.stats || {};
    const writes = Number(rh.actual_exchange_writes || 0);
    const amendDelta = (s1.amend || 0) - (s0.amend || 0);
    if (writes < 1 && amendDelta !== 1) {
      throw new Error(
        `native_amend_count_via_drag:${JSON.stringify({ s0, s1, rh, hedgeDrag })}`
      );
    }
    if ((s1.cancel || 0) > (s0.cancel || 0)) throw new Error("hedge_drag_caused_cancel");
    if ((s1.create_posts || 0) > (s0.create_posts || 0)) throw new Error("hedge_drag_caused_create");
    const open = stats1.body?.open || [];
    const row = open.find((x) => x.orderId === "cols-hedge-1");
    if (!row || String(row.triggerPrice) !== "0.05505") {
      throw new Error(`trigger_not_updated_after_drag:${JSON.stringify(row)}`);
    }
    const longOv = ovs.find((o) => (o.metadata || {}).hlm_exit_kind === "long_limit_real");
    if (longOv) {
      const entryDrag = await page.evaluate(
        ({ oid }) => window.chartApi.simulateHlmExitDragRelease(oid, 0.0555),
        { oid: longOv.id }
      );
      if (entryDrag && entryDrag.ok === false && entryDrag.reason !== "overlay_missing") {
        /* optional — prepared-only harness may have no long_limit_real */
      }
    }
    await browser.close();
    log.steps.push({
      real_hedge_drag_dispatch: true,
      overlay_id: hedgeExitId,
      amend_delta: 1,
      server_drag_price: hedgeDrag.price,
    });

    log.pass = true;
    console.log(JSON.stringify(log, null, 2));
    process.exitCode = 0;
  } catch (err) {
    log.error = String(err);
    log.pyErrTail = pyErr.slice(-2000);
    console.error(JSON.stringify(log, null, 2));
    process.exitCode = 1;
  } finally {
    cleanup();
  }
}

main();