#!/usr/bin/env node
import {
  gateTri,
  mergeGateTri,
  pricesEqualTick,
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

console.log("HLM_CONSOLIDATED_ACCEPTANCE_HELPERS_SELFCHECK_OK");