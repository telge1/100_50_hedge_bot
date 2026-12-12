#!/usr/bin/env node
/**
 * SAFE RESET — stale ACTIVE Partial TP + Re-Hedge metadata (no order id), flat mock gate.
 * API-only harness (no Playwright); exercises purge_decisions + remaining_hlm_owned_hlines.
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "../..");
const harness = path.join(repoRoot, "dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py");
const CANON = process.env.HLM_E2E_REGISTRY_SETUP || "hlm-dogeusdt-cols-v1-e2e";
const port = Number(process.env.HLM_SAFE_RESET_STALE_E2E_PORT || 3217);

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
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "hlm-safe-reset-stale-"));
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
    const incident = [
      ["hedge_open_50", 0.04793, "FILLED"],
      ["hedge_close_25", 0.04659, "ACTIVE"],
      ["re_hedge_50", 0.046, "ACTIVE"],
    ];
    const drawingIds = [];
    for (const [action, price, execSt] of incident) {
      const did = await addHline(base, sym, price);
      drawingIds.push(did);
      await api(base, "POST", "/api/research/hlm/hedge/assign", {
        hedge_action: action,
        drawing_id: did,
        trigger_direction: "down",
      });
      await api(base, "POST", "/api/research/e2e/tag-hedge-setup", {
        drawing_id: did,
        hedge_setup_id: CANON,
      });
      await api(base, "POST", "/api/research/e2e/patch-drawing-meta", {
        drawing_id: did,
        metadata: {
          execution_status: execSt,
          exchange_status: execSt === "ACTIVE" ? "ACTIVE" : "FILLED",
        },
      });
    }

    const reset = await api(base, "POST", "/api/research/hlm/live/preview/safe-reset-setup", {
      symbol: sym,
      confirm: true,
      planned_long_qty: "500",
      entry_type: "Market",
      close_rest_offset_pct: "0.3",
    });
    const body = reset.body || {};
    if (!body.ok) throw new Error("reset_fail:" + JSON.stringify(body));
    const removed = new Set(body.removed_drawing_ids || []);
    for (const did of drawingIds) {
      if (!removed.has(did)) {
        const decision = (body.purge_decisions || []).find((d) => d.drawing_id === did);
        throw new Error(
          "not_purged:" + did + " skip=" + (decision && decision.skip_reason)
        );
      }
    }
    if ((body.remaining_hlm_owned_hlines || 0) !== 0) {
      throw new Error("hlm_hlines_remain:" + body.remaining_hlm_owned_hlines);
    }
    if (body.chart_reload_recommended === true) {
      throw new Error("unexpected_chart_reload_recommended");
    }
    if (!body.phase_timings_ms || body.phase_timings_ms.total_ms == null) {
      throw new Error("missing_phase_timings");
    }
    console.log(
      JSON.stringify({
        ok: true,
        removed_count: body.removed_sim_hedge_lines,
        phase_timings_ms: body.phase_timings_ms,
        setup_reset_epoch: body.setup_reset_epoch,
      })
    );
  } finally {
    cleanup();
  }
}

main().catch((e) => {
  console.error(String(e));
  process.exit(1);
});