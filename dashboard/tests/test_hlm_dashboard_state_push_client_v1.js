/**
 * Client wiring for shared HLM dashboard state SSE push.
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const HLM = path.join(__dirname, "../static/js/research/hlm_hedge_manager_v1.js");
const RC = path.join(__dirname, "../static/js/research/research_charts.js");

function assertWiring() {
  const hlm = fs.readFileSync(HLM, "utf8");
  const rc = fs.readFileSync(RC, "utf8");
  assert.ok(hlm.includes("HLM_DASHBOARD_STATE_EVENT_SCHEMA"), "schema constant");
  assert.ok(hlm.includes("function ensureHlmDashboardStateEventStream"), "SSE ensure");
  assert.ok(hlm.includes("function applyRealStateBody"), "shared apply");
  assert.ok(hlm.includes("/api/research/hlm/state-events/stream"), "shared endpoint");
  assert.ok(hlm.includes("shouldApplyIncomingRealState"), "stale poll guard");
  assert.ok(rc.includes("__researchApplyHlmChartsFromPushedState"), "generalized chart apply");
  assert.ok(rc.includes("applyHlmEntryLineFromPushedState"), "entry line patch retained");
}

assertWiring();
console.log("test_hlm_dashboard_state_push_client_v1.js: OK");