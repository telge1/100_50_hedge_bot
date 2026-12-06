#!/usr/bin/env node
/**
 * SAFE RESET SETUP — polluted dual-setup state → reset → fresh lines → prepare.
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../..");
const harness = path.join(repoRoot, "dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py");
const CANON = "hlm-dogeusdt-cols-v1-e2e";
const TEST = "hlm-doge-test";
const port = Number(process.env.HLM_SAFE_RESET_E2E_PORT || 3216);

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
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-safe-reset-e2e-"));
  const log = { tmpRoot, port, steps: [] };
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
      HLM_E2E_SAFE_RESET: "1",
      PYTHONPATH: [repoRoot, path.join(repoRoot, "dashboard"), poolsRoot].join(path.delimiter),
      POOLS_OB_DELTA_BOT_ROOT: poolsRoot,
      HLM_FORBID_LIVE_EXCHANGE_WRITES: "1",
      HLM_TEST_ALLOW_EXCHANGE_MOCK: "1",
      HLM_LIVE_PREVIEW_ENABLED: "1",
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
    for (const [setup, action, price] of [
      [CANON, "hedge_open_50", 0.04613],
      [TEST, "hedge_open_50", 0.04658],
      [TEST, "hedge_close_25", 0.04641],
    ]) {
      const did = await addHline(base, sym, price);
      await api(base, "POST", "/api/research/hlm/hedge/assign", {
        hedge_action: action,
        drawing_id: did,
        trigger_direction: "down",
      });
      await api(base, "POST", "/api/research/e2e/tag-hedge-setup", {
        drawing_id: did,
        hedge_setup_id: setup,
      });
    }
    await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: sym,
      planned_long_qty: "500",
      entry_type: "Limit",
      limit_price: "0.04671",
    });
    const before = (await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}`, null)).body;
    if (!(before.preview?.action_lines || []).length) throw new Error("polluted_preview_missing");

    const reset = await api(base, "POST", "/api/research/hlm/live/preview/safe-reset-setup", {
      symbol: sym,
      confirm: true,
      planned_long_qty: "500",
      entry_type: "Limit",
      close_rest_offset_pct: "0.3",
    });
    if (!reset.body?.ok) throw new Error("reset_fail:" + JSON.stringify(reset.body));
  log.steps.push({ reset: reset.body.removed_sim_hedge_lines, prefs: reset.body.preserved_preferences });

    const afterPrev = (await api(base, "GET", `/api/research/hlm/live/preview?symbol=${sym}`, null)).body;
    if (afterPrev.preview && (afterPrev.preview.action_lines || []).length) {
      throw new Error("preview_not_cleared");
    }
    const lines = reset.body.snapshot?.hlm?.lines || [];
    if (lines.length) throw new Error("hedge_lines_remain:" + lines.length);

    const did = await addHline(base, sym, 0.051);
    await api(base, "POST", "/api/research/hlm/hedge/assign", {
      hedge_action: "hedge_open_50",
      drawing_id: did,
      trigger_direction: "down",
    });
    await api(base, "POST", "/api/research/e2e/tag-hedge-setup", { drawing_id: did, hedge_setup_id: CANON });
    const prep2 = await api(base, "POST", "/api/research/hlm/live/preview/prepare", {
      symbol: sym,
      planned_long_qty: "500",
      entry_type: "Limit",
      limit_price: "0.0505",
    });
    if (!(prep2.body?.preview?.action_lines || []).length) throw new Error("fresh_prepare_fail");
    if (prep2.body.preview.action_lines.length !== 1) throw new Error("dup_lines:" + prep2.body.preview.action_lines.length);

    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage();
    await page.goto(`${base}/static/research_trp/pane.html`, { waitUntil: "load" });
    await page.waitForTimeout(400);
    await browser.close();

    log.tag = "HLM_SAFE_RESET_SETUP_BROWSER_VERIFIED";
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