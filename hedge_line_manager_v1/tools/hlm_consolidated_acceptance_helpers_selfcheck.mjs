#!/usr/bin/env node
import {
  evaluateStaleValidationOverwriteGate,
  gateTri,
  mergeGateTri,
  parseCgroupMemoryEvents,
  pricesEqualTick,
  proveStalePreviewBeforeSubmit,
  resolveConsolidatedRuns,
  roundPriceToTick,
} from "./hlm_consolidated_acceptance_helpers.mjs";

function assert(cond, msg) {
  if (!cond) throw new Error(msg);
}

assert(resolveConsolidatedRuns(undefined).runs === 2, "default runs");
assert(resolveConsolidatedRuns("1").runs === 1, "single run");
assert(resolveConsolidatedRuns("2").runs === 2, "legacy two");
let threw = false;
try {
  resolveConsolidatedRuns("0");
} catch (e) {
  threw = true;
}
assert(threw, "reject zero");

assert(roundPriceToTick(0.04938, "0.00001") === 0.04938, "tick round");
assert(pricesEqualTick("0.04939", 0.049388, "0.00001"), "tick equal");

const merged = mergeGateTri([gateTri(true, {}), gateTri(true, {})]);
assert(merged.status === "PASS", "merge pass");

const stale = proveStalePreviewBeforeSubmit(
  {
    authoritative_chart_tp: 0.04938,
    chart_drawing_independent: { tp: true },
    preview_tp: { trigger_price_exchange: "0.0492", trigger_price_raw: "0.049203" },
  },
  "0.00001"
);
assert(stale.proven === true, "stale preview proven");

const rawOnly = proveStalePreviewBeforeSubmit(
  {
    authoritative_chart_tp: 0.04938,
    chart_drawing_independent: { tp: true },
    preview_tp: { trigger_price_exchange: "0.04938", trigger_price_raw: "0.049203" },
  },
  "0.00001"
);
assert(rawOnly.proven === false, "raw-only delta does not prove stale preview");

const fixtureNoChart = proveStalePreviewBeforeSubmit(
  {
    authoritative_chart_tp: 0.04938,
    chart_drawing_independent: { tp: false },
    placed_tp_px: 0.04938,
    preview_tp: { trigger_price_exchange: "0.0492" },
  },
  "0.00001"
);
assert(fixtureNoChart.proven === false, "fixture without independent chart not eligible");

const aligned = proveStalePreviewBeforeSubmit(
  {
    authoritative_chart_tp: 0.04939,
    chart_drawing_independent: { tp: true },
    preview_tp: { trigger_price_exchange: "0.04939" },
  },
  "0.00001"
);
assert(aligned.proven === false, "aligned preview not stale");

const staleValPass = evaluateStaleValidationOverwriteGate({
  canonical_sync_trace: [
    {
      eventType: "hlm_canonical_sync_terminal",
      payload: { phase: "stale_revision_ignored", revision: 2 },
    },
  ],
  missing_qty_start_blocked: true,
  final_validation: { ready_for_start: true },
});
assert(staleValPass.status === "PASS", "stale validation overwrite pass");

const staleValBlocked = evaluateStaleValidationOverwriteGate({
  canonical_sync_trace: [],
  missing_qty_start_blocked: true,
  final_validation: { ready_for_start: true },
});
assert(staleValBlocked.status === "NOT_TESTED", "missing trace is not pass");

assert(parseCgroupMemoryEvents("oom 0\noom_kill 0").oom === 0, "memory events parse");

console.log("HLM_CONSOLIDATED_ACCEPTANCE_HELPERS_SELFCHECK_OK");