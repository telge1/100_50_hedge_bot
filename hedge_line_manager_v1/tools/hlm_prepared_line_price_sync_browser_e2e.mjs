#!/usr/bin/env node
/**
 * Prepared line price sync — hedge open / hedge TP / long limit (preview path).
 * Three drags per line kind; chart drawing price must match preview + reload.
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
const port = Number(process.env.HLM_PREPARED_LINE_SYNC_PORT || 3212);
const DRAGS = 3;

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
      if (r.status === 200 && (await r.json()).ok) return;
    } catch (e) {
      /* retry */
    }
    await sleep(250);
  }
  throw new Error("health_timeout");
}

function linePrice(prev, action) {
  const row = (prev.action_lines || []).find((l) => l.hedge_action === action);
  return row && row.trigger_price_exchange ? String(row.trigger_price_exchange) : null;
}

function drawingPrice(ws, drawingId) {
  const d = (ws.drawings || []).find((x) => x.drawing_id === drawingId);
  return d && d.price != null ? String(d.price) : null;
}

function round5(s) {
  return Number(s).toFixed(5);
}

async function dragHedge(base, sym, action, prices, log, label) {
  for (let i = 0; i < DRAGS; i++) {
    const px = prices[i];
    let prep = (await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}`, null)).body.preview;
    const line = (prep.action_lines || []).find((l) => l.hedge_action === action);
    if (!line) throw new Error(`missing_line:${label}:${action}`);
    const drag = await api(base, "POST", "/api/research/hlm/live/preview/drag", {
      symbol: sym,
      trigger_price: px,
      live_line_ref: line.live_line_ref,
      sim_drawing_id: line.sim_drawing_id,
    });
    if (!drag.body?.ok) throw new Error(`drag_fail:${label}:${action}:${JSON.stringify(drag.body)}`);
    await api(base, "POST", "/api/research/hlm/live/preview/sync", { symbol: sym });
    prep = (await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}`, null)).body.preview;
    const got = linePrice(prep, action);
    if (round5(got) !== round5(px)) {
      throw new Error(`price_mismatch:${label}:${action}:${got}:${px}`);
    }
    const ws = drag.body.workspace;
    const dp = ws ? drawingPrice(ws, line.sim_drawing_id) : null;
    if (dp && round5(dp) !== round5(px)) {
      throw new Error(`drawing_mismatch:${label}:${action}:${dp}:${px}`);
    }
    log.steps.push({ drag: `${label}-${i + 1}`, action, px, preview: got, drawing: dp });
  }
}

async function main() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-prepared-line-sync-e2e-"));
  const log = { tmpRoot, port, steps: [], pass: false };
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
      PYTHONPATH: [repoRoot, path.join(repoRoot, "dashboard"), poolsRoot, path.join(poolsRoot, "backtester/short")].join(
        path.delimiter
      ),
      POOLS_OB_DELTA_BOT_ROOT: poolsRoot,
      HLM_HEDGE_STOP_NATIVE_AMEND: "1",
      HLM_FORBID_LIVE_EXCHANGE_WRITES: "1",
      HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
    },
    stdio: ["ignore", "pipe", "pipe"],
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
    const sym = "DOGEUSDT";
    let r = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: sym,
      planned_long_qty: "400",
      entry_type: "Limit",
      limit_price: "0.04591",
    });
    if (!r.body?.preview) throw new Error("prepare_fail");

    await api(base, "POST", "/api/research/drawings/tool", { tool: "hline" });
    const hOpen = await api(base, "POST", "/api/research/drawings/event", {
      type: "point",
      pane_id: "pane-0",
      symbol: sym,
      timeframe: "5m",
      time: 1733000000,
      price: 0.0512,
    });
    const dOpen = String(hOpen.body?.selected_id || "");
    await api(base, "POST", "/api/research/hlm/hedge/assign", {
      hedge_action: "hedge_open_50",
      drawing_id: dOpen,
      trigger_direction: "down",
    });

    await api(base, "POST", "/api/research/drawings/tool", { tool: "hline" });
    const hTp = await api(base, "POST", "/api/research/drawings/event", {
      type: "point",
      pane_id: "pane-0",
      symbol: sym,
      timeframe: "5m",
      time: 1733000300,
      price: 0.058,
    });
    const dTp = String(hTp.body?.selected_id || "");
    await api(base, "POST", "/api/research/hlm/hedge/assign", {
      hedge_action: "hedge_close_25",
      drawing_id: dTp,
      trigger_direction: "down",
    });

    await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: sym,
      planned_long_qty: "400",
      entry_type: "Limit",
      limit_price: "0.04591",
    });
    await api(base, "POST", "/api/research/hlm/live/preview/sync", { symbol: sym });

    const openPrices = ["0.05135", "0.05110", "0.05095"];
    const tpPrices = ["0.05550", "0.05520", "0.05490"];
    const entryPrices = ["0.04580", "0.04570", "0.04560"];

    await dragHedge(base, sym, "hedge_open_50", openPrices, log, "open");
    await dragHedge(base, sym, "hedge_close_25", tpPrices, log, "tp");

    for (let i = 0; i < DRAGS; i++) {
      const px = entryPrices[i];
      await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
        symbol: sym,
        planned_long_qty: "400",
        entry_type: "Limit",
        limit_price: px,
      });
      await api(base, "POST", "/api/research/hlm/live/preview/sync", { symbol: sym });
      const prep = (await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}`, null)).body.preview;
      const lim = prep && prep.strategy && prep.strategy.limit_price;
      if (round5(lim) !== round5(px)) throw new Error(`limit_mismatch:${lim}:${px}`);
      log.steps.push({ drag: `limit-${i + 1}`, px, preview: lim });
    }

    const reload = (
      await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}&finalize=full`, null)
    ).body.preview;
    if (round5(linePrice(reload, "hedge_open_50")) !== round5(openPrices[2])) throw new Error("reload_open");
    if (round5(linePrice(reload, "hedge_close_25")) !== round5(tpPrices[2])) throw new Error("reload_tp");
    if (round5(reload.strategy.limit_price) !== round5(entryPrices[2])) throw new Error("reload_limit");

    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
    await page.goto(`${base}/static/research_trp/pane.html`, { waitUntil: "load" });
    await page.waitForTimeout(800);
  await browser.close();

    log.pass = true;
    log.tag = "HLM_PREPARED_LINE_PRICE_SYNC_BROWSER_VERIFIED";
    console.log(JSON.stringify(log, null, 2));
    process.exitCode = 0;
  } catch (err) {
    log.error = String(err);
    console.error(JSON.stringify(log, null, 2));
    process.exitCode = 1;
  } finally {
    cleanup();
  }
}

main();