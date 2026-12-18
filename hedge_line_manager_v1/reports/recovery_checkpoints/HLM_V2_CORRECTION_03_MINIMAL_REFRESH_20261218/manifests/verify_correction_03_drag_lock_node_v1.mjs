#!/usr/bin/env node
/** Drag-lock productive refresh gates — candidate HLM file (schedule path unchanged). */
import fs from "node:fs";
import vm from "node:vm";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const hlmPath =
  process.env.HLM_C03_CANDIDATE_HLM ||
  path.resolve(__dirname, "../candidate/hlm_hedge_manager_v1.js");

function fail(m) {
  console.error("FAIL", m);
  process.exit(1);
}

function load() {
  const win = {
    document: {
      readyState: "complete",
      addEventListener() {},
      getElementById: () => null,
      querySelector: () => null,
      querySelectorAll: () => [],
    },
    __HLM_E2E_SUPPRESS_HLM_INIT: true,
    __researchRefreshOverlays: () => Promise.resolve(),
    __researchBumpHlmOverlayFetch: () => {},
  };
  win.window = win;
  const ctx = vm.createContext(win);
  vm.runInContext(fs.readFileSync(hlmPath, "utf8"), ctx, { filename: hlmPath });
  return win.HlmHedgeManager;
}

const H = load();

H.setLiveDragPending("DOGEUSDT", "hedge_open_50", 0.045, { commandRef: "d1" });
const text = fs.readFileSync(hlmPath, "utf8");
if (!text.includes("sessionLive || fpChanged")) fail("candidate condition missing");

// scheduleProductiveOverlayRefresh is not exported; verify lock via public API
if (!H.isLiveDragUiLockActive()) fail("drag lock expected active");
H.finishHlmExitDragSyncUi({ commandRef: "d1", error: "test" });
if (H.isLiveDragUiLockActive()) fail("lock should clear after finish");

console.log("PASS correction_03_drag_lock_node_v1");