/**
 * P2: hline tool-sync guard vs finishToolToSelect / on_tool_idle (async race).
 */
const assert = require("assert");

function rememberToolSyncResult(state, gen, tool, snap) {
  if (!gen) return;
  if (!state._toolSyncByGen) state._toolSyncByGen = {};
  const wanted = String(tool || "");
  const ok = !!(snap && snap.success !== false && String(snap.tool || "") === wanted);
  state._toolSyncByGen[gen] = { ok: ok, tool: wanted };
}

function toolSyncOkForGen(state, gen, tool) {
  if (!gen) return false;
  const rec = state._toolSyncByGen && state._toolSyncByGen[gen];
  return !!(rec && rec.ok && rec.tool === String(tool || ""));
}

function toolMode(state) {
  return (state.workspace && state.workspace.tool) || "select";
}

function deactivateToolsLocal(state) {
  state.workspace = state.workspace || {};
  state.workspace.tool = "select";
}

function finishToolToSelect(state) {
  deactivateToolsLocal(state);
}

async function simulateHlineClickWithIdleDuringAwait() {
  const state = {
    _toolActivateGen: 1,
    _toolSyncByGen: {},
    workspace: { tool: "hline" },
    _pendingToolSync: null,
  };
  let resolveSync;
  state._pendingToolSync = new Promise(function (r) {
    resolveSync = r;
  });
  const hlineSyncGen = 1;
  let rollback = false;

  async function handleDrawingEvent() {
    await state._pendingToolSync;
    finishToolToSelect(state);
    if (!toolSyncOkForGen(state, hlineSyncGen, "hline")) {
      rollback = true;
    }
  }

  const p = handleDrawingEvent();
  rememberToolSyncResult(state, 1, "hline", { success: true, tool: "hline" });
  resolveSync();
  await p;

  assert.strictEqual(toolMode(state), "select", "on_tool_idle after one-point tool");
  assert.strictEqual(rollback, false, "must not rollback when sync snap was hline");
}

async function simulateFailedSyncRollback() {
  const state = { _toolActivateGen: 2, _toolSyncByGen: {}, workspace: { tool: "hline" } };
  rememberToolSyncResult(state, 2, "hline", { success: false, tool: "select" });
  finishToolToSelect(state);
  assert.strictEqual(toolSyncOkForGen(state, 2, "hline"), false);
}

async function simulateDelayedToolThenIdle() {
  const state = {
    _toolActivateGen: 3,
    _toolSyncByGen: {},
    workspace: { tool: "hline" },
    _pendingToolSync: null,
  };
  let resolveSync;
  state._pendingToolSync = new Promise((r) => {
    resolveSync = r;
  });
  const hlineSyncGen = 3;
  let posted = false;

  async function handleDrawingEvent() {
    await state._pendingToolSync;
    finishToolToSelect(state);
    if (toolSyncOkForGen(state, hlineSyncGen, "hline")) posted = true;
  }

  const p = handleDrawingEvent();
  await new Promise((r) => setTimeout(r, 50));
  rememberToolSyncResult(state, 3, "hline", { success: true, tool: "hline" });
  resolveSync();
  await p;
  assert.strictEqual(posted, true);
}

async function main() {
  await simulateHlineClickWithIdleDuringAwait();
  await simulateFailedSyncRollback();
  await simulateDelayedToolThenIdle();
  console.log("test_drawing_tool_sync_p2_race_v1: ok");
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});