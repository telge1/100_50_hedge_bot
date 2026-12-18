#!/usr/bin/env node
/**
 * Correction 02 — isolated drag-completion verification (frozen production HLM JS, no exchange).
 */
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ckpt = path.resolve(__dirname, "..");
const prodRoot = process.env.HLM_FROZEN_PRODUCTION_ROOT || "/home/telgenbuescher/projects/spread_recovery_hedge_short_dev";
const hlmPath = path.join(prodRoot, "dashboard/static/js/research/hlm_hedge_manager_v1.js");
const candidateRc = path.join(ckpt, "candidate/research_charts.js");
const originalRc = path.join(ckpt, "original/research_charts.js");

function fail(msg) {
  console.error("FAIL:", msg);
  process.exit(1);
}

function assert(cond, msg) {
  if (!cond) fail(msg);
}

function loadHlm() {
  const win = {
    document: {
      readyState: "complete",
      addEventListener() {},
      getElementById: () => null,
      querySelector: () => null,
      querySelectorAll: () => [],
    },
    __HLM_E2E_SUPPRESS_HLM_INIT: true,
  };
  win.window = win;
  const context = vm.createContext(win);
  vm.runInContext(fs.readFileSync(hlmPath, "utf8"), context, { filename: hlmPath });
  assert(win.HlmHedgeManager, "HlmHedgeManager export");
  return win.HlmHedgeManager;
}

function staticCandidateDiff() {
  const orig = fs.readFileSync(originalRc, "utf8");
  const cand = fs.readFileSync(candidateRc, "utf8");
  if (orig === cand) fail("candidate must differ from original");
  const needle = `if (opts.keep_pending === true) {
      hlmFinishExitDragSyncUi(
        wsBody,
        errMsg || "Exchange-Zustand unklar — Reconcile erforderlich",
        opts.commandRef
      );
      return;
    }`;
  assert(cand.includes(needle), "approved keep_pending hunk missing in candidate");
  const origBlock = `if (opts.keep_pending === true) {
      return;
    }`;
  assert(orig.includes(origBlock), "baseline keep_pending hunk missing in original");
  assert(!cand.includes(origBlock), "candidate still has pre-correction keep_pending stub");
  assert(cand.split("opts.keep_pending === true").length === 2, "unexpected keep_pending references");
}

function scenarioUncertainClearsLockKeepsGuard(H) {
  H.setLiveDragPending("DOGEUSDT", "hedge_open_50", 0.04591, { commandRef: "cmd-a" });
  H.noteLiveNativeAmendOutcome({
    symbol: "DOGEUSDT",
    ok: false,
    needs_reconcile: true,
    uncertain: true,
  });
  assert(H.isLiveDragUiLockActive(), "lock active before finish");
  const guardBefore = H.getLiveNativeAmendOverlayGuard();
  assert(guardBefore && guardBefore.outcome === "uncertain", "guard uncertain before finish");
  H.finishHlmExitDragSyncUi({
    error: "Exchange-Zustand unklar — Reconcile erforderlich",
    commandRef: "cmd-a",
  });
  assert(!H.isLiveDragUiLockActive(), "lock cleared after uncertain finish");
  const guardAfter = H.getLiveNativeAmendOverlayGuard();
  assert(guardAfter && guardAfter.outcome === "uncertain", "overlay guard must remain uncertain");
  const snap = H.__HLM_TEST_getDragLive();
  assert(snap.pending === false && snap.active === false, "presentation flags cleared");
}

function scenarioCommandRefProtection(H) {
  H.setLiveDragPending("DOGEUSDT", "re_hedge_50", 0.0455, { commandRef: "owner-1" });
  H.finishHlmExitDragSyncUi({ commandRef: "owner-2", error: "stale" });
  assert(H.isLiveDragUiLockActive(), "foreign commandRef must not clear pending drag");
  H.finishHlmExitDragSyncUi({ commandRef: "owner-1", error: "Exchange-Zustand unklar" });
  assert(!H.isLiveDragUiLockActive(), "owner commandRef clears pending");
}

function scenarioSuccessPathUnchanged(H) {
  H.setLiveDragPending("DOGEUSDT", "hedge_close_25", 0.04562, { commandRef: "ok-1" });
  H.noteLiveNativeAmendOutcome({
    symbol: "DOGEUSDT",
    ok: true,
    confirmed_price: "0.04562",
  });
  H.finishHlmExitDragSyncUi({ commandRef: "ok-1" });
  assert(!H.isLiveDragUiLockActive(), "success finish clears lock");
  const g = H.getLiveNativeAmendOverlayGuard();
  assert(g && g.outcome === "confirmed", "success still confirms guard");
}

function scenarioTerminalReject(H) {
  H.setLiveDragPending("DOGEUSDT", "hedge_close_rest", 0.0458, { commandRef: "rej-1" });
  H.noteLiveNativeAmendOutcome({
    symbol: "DOGEUSDT",
    ok: false,
    needs_reconcile: false,
    revert_price: "0.04575",
  });
  H.finishHlmExitDragSyncUi({ commandRef: "rej-1", error: "fehlgeschlagen" });
  assert(!H.isLiveDragUiLockActive(), "terminal reject clears lock");
  const g = H.getLiveNativeAmendOverlayGuard();
  assert(g && g.outcome === "rejected", "rejected guard preserved");
}

staticCandidateDiff();
scenarioUncertainClearsLockKeepsGuard(loadHlm());
scenarioCommandRefProtection(loadHlm());
scenarioSuccessPathUnchanged(loadHlm());
scenarioTerminalReject(loadHlm());
console.log("PASS correction_02_drag_completion_node_v1");