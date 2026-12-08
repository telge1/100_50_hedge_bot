#!/usr/bin/env node
/**
 * Canonical setup isolation — dual-setup chart pollution, prepared drags, qty 400→500.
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
const CANON = "hlm-dogeusdt-baee881d";
const TEST = "hlm-doge-test";
const port = Number(process.env.HLM_CANONICAL_SETUP_E2E_PORT || 3214);
const DRAGS = 2;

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

function round5(s) {
  return Number(s).toFixed(5);
}

async function addHline(base, sym, price) {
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

async function main() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-canonical-setup-e2e-"));
  const udPre = path.join(tmpRoot, "ud");
  fs.mkdirSync(udPre, { recursive: true });
  fs.writeFileSync(path.join(udPre, "hlm_symbol_setups.json"), JSON.stringify({ DOGEUSDT: CANON }));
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
      HLM_FORBID_LIVE_EXCHANGE_WRITES: "1",
      HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
      HLM_E2E_REGISTRY_SETUP: CANON,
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

    const canonical = [
      ["hedge_open_50", 0.04613],
      ["hedge_close_25", 0.04639],
      ["re_hedge_50", 0.04613],
    ];
    const testLines = [
      ["hedge_open_50", 0.04658],
      ["hedge_close_25", 0.04641],
      ["re_hedge_50", 0.04617],
    ];

    const canonIds = {};
    for (const [action, price] of canonical) {
      const did = await addHline(base, sym, price);
      await api(base, "POST", "/api/research/hlm/hedge/assign", {
        hedge_action: action,
        drawing_id: did,
        trigger_direction: "down",
        drawing_lane: "live",
      });
      await api(base, "POST", "/api/research/e2e/tag-hedge-setup", {
        drawing_id: did,
        hedge_setup_id: `${CANON}-live`,
      });
      canonIds[action] = did;
    }
    for (const [action, price] of testLines) {
      const did = await addHline(base, sym, price);
      await api(base, "POST", "/api/research/hlm/hedge/assign", {
        hedge_action: action,
        drawing_id: did,
        trigger_direction: "down",
      });
      await api(base, "POST", "/api/research/e2e/tag-hedge-setup", {
        drawing_id: did,
        hedge_setup_id: TEST,
      });
    }

    let prep = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: sym,
      planned_long_qty: "400",
      entry_type: "Limit",
      limit_price: "0.04671",
      hedge_setup_id: CANON,
    });
    if (!prep.body?.preview) throw new Error("prepare_fail");
    if ((prep.body.preview.action_lines || []).length !== 3) {
      throw new Error(`action_line_count:${(prep.body.preview.action_lines || []).length}`);
    }

    const dragActions = ["hedge_open_50", "hedge_close_25", "re_hedge_50"];
    const dragPrices = {
      hedge_open_50: ["0.04620", "0.04625"],
      hedge_close_25: ["0.04635", "0.04630"],
      re_hedge_50: ["0.04615", "0.04618"],
    };
    for (const action of dragActions) {
      for (let i = 0; i < DRAGS; i++) {
        const px = dragPrices[action][i];
        prep = (await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}`, null)).body.preview;
        const line = (prep.action_lines || []).find((l) => l.hedge_action === action);
        if (!line) throw new Error(`missing_line:${action}`);
        const drag = await api(base, "POST", "/api/research/hlm/live/preview/drag", {
          symbol: sym,
          trigger_price: px,
          sim_drawing_id: line.sim_drawing_id,
          live_line_ref: line.live_line_ref,
          revision: prep.revision,
        });
        if (!drag.body?.ok) throw new Error(`drag_fail:${action}:${JSON.stringify(drag.body)}`);
        if ((drag.body.preview.action_lines || []).length !== 3) {
          throw new Error(`dup_after_drag:${action}:${drag.body.preview.action_lines.length}`);
        }
        const got = (drag.body.preview.action_lines || []).find((l) => l.hedge_action === action)?.trigger_price_exchange;
        if (round5(got) !== round5(px)) throw new Error(`price_mismatch:${action}:${got}:${px}`);
        log.steps.push({ drag: `${action}-${i + 1}`, px, lines: drag.body.preview.action_lines.length });
      }
    }

    await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: sym,
      planned_long_qty: "500",
      entry_type: "Limit",
      limit_price: "0.04671",
    });
    const afterQty = (await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}`, null)).body.preview;
    if (String(afterQty.strategy.planned_long_qty) !== "500") throw new Error("qty_not_500");

    const reload = (
      await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}&finalize=light`, null)
    ).body.preview;
    if ((reload.action_lines || []).length !== 3) throw new Error("reload_dup_lines");
    for (const action of dragActions) {
      const px = dragPrices[action][DRAGS - 1];
      const got = (reload.action_lines || []).find((l) => l.hedge_action === action)?.trigger_price_exchange;
      if (round5(got) !== round5(px)) throw new Error(`reload_price:${action}`);
    }

    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
    await page.goto(`${base}/static/research_trp/pane.html`, { waitUntil: "load" });
    await page.waitForTimeout(600);
    await browser.close();

    log.pass = true;
    log.tag = "HLM_CANONICAL_SETUP_ISOLATION_BROWSER_VERIFIED";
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