#!/usr/bin/env node
import {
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
    preview_tp: { trigger_price_exchange: "0.0492", trigger_price_raw: "0.049203" },
  },
  "0.00001"
);
assert(stale.proven === true, "stale preview proven");

const aligned = proveStalePreviewBeforeSubmit(
  {
    authoritative_chart_tp: 0.04939,
    preview_tp: { trigger_price_exchange: "0.04939" },
  },
  "0.00001"
);
assert(aligned.proven === false, "aligned preview not stale");

assert(parseCgroupMemoryEvents("oom 0\noom_kill 0").oom === 0, "memory events parse");

console.log("HLM_CONSOLIDATED_ACCEPTANCE_HELPERS_SELFCHECK_OK");