"use strict";

const { describe, it, beforeEach } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const RESEARCH_JS = path.resolve(__dirname, "..");
const TRACE_CLIENT = path.join(RESEARCH_JS, "hlm_execution_trace_client_v1.js");
const HEDGE_MANAGER = path.join(RESEARCH_JS, "hlm_hedge_manager_v1.js");

function makeBrowserSandbox(traceMode) {
  const pending = [];
  const sandbox = {
    console,
    setTimeout,
    clearTimeout,
    Date,
    performance: { now: () => 100 },
    document: {
      getElementById: () => ({ textContent: "", hidden: false }),
    },
    sessionStorage: {
      _d: {},
      getItem(k) {
        return this._d[k] || null;
      },
      setItem(k, v) {
        this._d[k] = String(v);
      },
    },
    fetch: async () => ({
      ok: true,
      json: async () => ({ mode: traceMode || "OFF" }),
    }),
    __researchHlmFocusSymbol: () => "DOGEUSDT",
    __RESEARCH_HLM_LIVE_PREVIEW_ENABLED: true,
    __HLM_E2E_SUPPRESS_HLM_INIT: true,
    __HLM_LIVE_PREVIEW_REVISION: 4,
    HlmExecutionTrace: {
      isActive: () => traceMode !== "OFF",
      emit: (_stage, eventType, payload) => {
        pending.push({ eventType, payload });
      },
      ensureTraceId: () => "hlm-tr-test",
    },
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  return { sandbox, pending };
}

function loadScript(sandbox, filePath) {
  const code = fs.readFileSync(filePath, "utf8");
  vm.createContext(sandbox);
  vm.runInContext(code, sandbox, { filename: filePath });
}

describe("hlm_passive_diag_trace_production_v1", function () {
  it("hedge manager noteAcceptedLivePreviewRevision emits only when trace active", function () {
    const off = makeBrowserSandbox("OFF");
    loadScript(off.sandbox, HEDGE_MANAGER);
    const lc = off.sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    assert.ok(lc && lc.noteAcceptedLivePreviewRevision);
    lc.noteAcceptedLivePreviewRevision("DOGEUSDT", {
      preview: { revision: 5, preview_id: "p-test", symbol: "DOGEUSDT" },
    });
    assert.equal(off.pending.length, 0);
    assert.equal(lc.getRevisionWatermark("DOGEUSDT"), 5);

    const on = makeBrowserSandbox("STANDARD");
    loadScript(on.sandbox, HEDGE_MANAGER);
    const lcOn = on.sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    lcOn.noteAcceptedLivePreviewRevision("DOGEUSDT", {
      preview: { revision: 6, preview_id: "p-test-2", symbol: "DOGEUSDT" },
    });
    const revWrites = on.pending.filter((e) => e.eventType === "hlm_preview_revision_write");
    assert.equal(revWrites.length, 1);
    assert.equal(revWrites[0].payload.incoming_revision, 6);
  });

  it("execution trace client does not enqueue when mode is OFF", function () {
    const sandbox = makeBrowserSandbox("OFF").sandbox;
    loadScript(sandbox, TRACE_CLIENT);
    const tr = sandbox.HlmExecutionTrace;
    assert.ok(tr && tr.isActive);
    assert.equal(tr.isActive(), false);
    tr.emit("chart", "operator_action", { action: "test" });
    const m = tr.metrics();
    assert.equal(m.pending, 0);
  });

  it("execution trace client enqueues when mode is STANDARD", async function () {
    const sandbox = makeBrowserSandbox("STANDARD").sandbox;
    loadScript(sandbox, TRACE_CLIENT);
    await new Promise((r) => setTimeout(r, 50));
    const tr = sandbox.HlmExecutionTrace;
    assert.equal(tr.isActive(), true);
    tr.emit("chart", "operator_action", { action: "test" });
    assert.ok(tr.metrics().pending >= 1);
  });
});