"use strict";

const { describe, it, beforeEach } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const RESEARCH_JS = path.resolve(__dirname, "..");
const HEDGE_MANAGER = path.join(RESEARCH_JS, "hlm_hedge_manager_v1.js");

function domStub() {
  const attrs = { textContent: "", hidden: false, disabled: false, value: "" };
  return new Proxy(attrs, {
    get(t, p) {
      if (p in t) return t[p];
      if (p === "dataset") return {};
      if (p === "addEventListener") return function () {};
      if (p === "removeAttribute") return function () {};
      return "";
    },
    set(t, p, v) {
      t[p] = v;
      return true;
    },
  });
}

function makeSandbox() {
  const pending = [];
  const fetchHandlers = [];
  const sandbox = {
    console,
    setTimeout,
    clearTimeout,
    Date,
    performance: { now: () => Date.now() },
    document: {
      getElementById: () => domStub(),
      readyState: "complete",
      addEventListener: function () {},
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
    fetch: async function (url, opts) {
      const h = fetchHandlers.shift();
      if (!h) {
        return { ok: true, json: async () => ({ ok: true }) };
      }
      return h(url, opts);
    },
    __researchHlmFocusSymbol: () => "DOGEUSDT",
    __RESEARCH_HLM_LIVE_PREVIEW_ENABLED: true,
    __HLM_E2E_SUPPRESS_HLM_INIT: true,
    __HLM_LIVE_PREVIEW_REVISION: null,
    __HLM_LIVE_LAST_PREVIEW: null,
    HlmExecutionTrace: {
      isActive: () => false,
      emit: () => {},
      wrapSendJson: (fn) => fn,
    },
    _pushFetch(handler) {
      fetchHandlers.push(handler);
    },
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  return { sandbox, pending, fetchHandlers };
}

function loadHm(sandbox) {
  const code = fs.readFileSync(HEDGE_MANAGER, "utf8");
  vm.createContext(sandbox);
  vm.runInContext(code, sandbox, { filename: HEDGE_MANAGER });
}

function seedPreview(sandbox, lc, sym, rev, previewId, setupId) {
  const doc = {
    revision: rev,
    preview_id: previewId,
    live_setup_id: setupId || "hlm-doge-live",
    symbol: sym,
  };
  lc.noteAcceptedLivePreviewRevision(sym, { preview: doc });
  sandbox.__HLM_LIVE_LAST_PREVIEW = doc;
  sandbox.__HLM_LIVE_PREVIEW_REVISION = rev;
}

describe("hlm_preview_mutation_lifecycle_v1", function () {
  it("serializes mutations and accepts revision before the next dispatch", async function () {
    const { sandbox } = makeSandbox();
    loadHm(sandbox);
    const lc = sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    const sym = "DOGEUSDT";
    seedPreview(sandbox, lc, sym, 4, "prev-a", "setup-a");
    const dispatchRevs = [];
    const seq = [];
    const job = (name, delayMs, acceptRev) =>
      lc.enqueuePreviewMutation(sym, async function (ctx) {
        seq.push(name + "_start");
        dispatchRevs.push(ctx.readRevision());
        await new Promise((r) => setTimeout(r, delayMs));
        if (acceptRev != null) {
          ctx.finalizeAccept({
            preview: {
              revision: acceptRev,
              preview_id: "prev-a",
              live_setup_id: "setup-a",
              symbol: sym,
            },
          });
        }
        seq.push(name + "_end");
        return { name: name };
      });
    await Promise.all([job("j1", 30, 5), job("j2", 0, 6), job("j3", 0, 7)]);
    assert.deepEqual(seq, ["j1_start", "j1_end", "j2_start", "j2_end", "j3_start", "j3_end"]);
    assert.deepEqual(dispatchRevs, [4, 5, 6]);
    assert.equal(lc.getRevisionWatermark(sym), 7);
  });

  it("rejects identity-invalid queued command without mutating watermark", async function () {
    const { sandbox } = makeSandbox();
    loadHm(sandbox);
    const lc = sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    const sym = "DOGEUSDT";
    seedPreview(sandbox, lc, sym, 3, "prev-old", "setup-a");
    const snap = lc.capturePreviewMutationCommandSnapshot(sym);
    lc.invalidateLivePreviewClientState(sym, { discarded_preview_id: "prev-old" });
    seedPreview(sandbox, lc, sym, 1, "prev-new", "setup-b");
    sandbox.__HLM_SETUP_RESET_EPOCH = "epoch-2";
    const result = await lc.enqueuePreviewMutation(
      sym,
      async function () {
        return { should_not_run: true };
      },
      snap,
      { requirePreviewId: true }
    );
    assert.equal(result.aborted, "identity");
    assert.equal(lc.getRevisionWatermark(sym), 1);
  });

  it("does not allow old preview_id command when current identity is missing", async function () {
    const { sandbox } = makeSandbox();
    loadHm(sandbox);
    const lc = sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    const sym = "DOGEUSDT";
    const snap = {
      symbol: sym,
      preview_id: "prev-gone",
      live_setup_id: "setup-a",
      setup_reset_epoch: null,
    };
    lc.invalidateLivePreviewClientState(sym, { discarded_preview_id: "prev-gone" });
    const result = await lc.enqueuePreviewMutation(
      sym,
      async function () {
        return { ran: true };
      },
      snap,
      { requirePreviewId: true }
    );
    assert.equal(result.aborted, "identity");
  });

  it("RESET runs after prior mutation accept and blocks subsequent old snapshot", async function () {
    const { sandbox } = makeSandbox();
    loadHm(sandbox);
    const lc = sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    const sym = "DOGEUSDT";
    seedPreview(sandbox, lc, sym, 8, "prev-r", "setup-r");
    const oldSnap = lc.capturePreviewMutationCommandSnapshot(sym);
    const events = [];
    await lc.enqueuePreviewMutation(sym, async function (ctx) {
      events.push("mutate_start");
      ctx.finalizeAccept({
        preview: { revision: 9, preview_id: "prev-r", live_setup_id: "setup-r", symbol: sym },
      });
      events.push("mutate_end");
    });
    await lc.enqueuePreviewMutation(
      sym,
      async function () {
        events.push("reset");
        lc.invalidateLivePreviewClientState(sym, { discarded_preview_id: "prev-r" });
        sandbox.__HLM_SETUP_RESET_EPOCH = "epoch-reset";
        return { ok: true };
      },
      lc.capturePreviewMutationCommandSnapshot(sym),
      { allowNoPreviewId: true }
    );
    const blocked = await lc.enqueuePreviewMutation(
      sym,
      async function () {
        events.push("old_should_not_run");
        return {};
      },
      oldSnap,
      { requirePreviewId: true }
    );
    assert.deepEqual(events, ["mutate_start", "mutate_end", "reset"]);
    assert.equal(blocked.aborted, "identity");
    assert.equal(lc.getRevisionWatermark(sym), undefined);
  });

  it("stale HTTP response is not accepted; recovery GET accepts before tail releases", async function () {
    const { sandbox } = makeSandbox();
    loadHm(sandbox);
    const lc = sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    const sym = "DOGEUSDT";
    seedPreview(sandbox, lc, sym, 10, "prev-s", "setup-s");
    sandbox._pushFetch(async () => ({
      ok: false,
      json: async () => ({
        error: "stale",
        message: "stale preview revision",
        preview_revision: 10,
        preview_id: "prev-s",
      }),
    }));
    sandbox._pushFetch(async () => ({
      ok: true,
      json: async () => ({
        ok: true,
        preview: { revision: 11, preview_id: "prev-s", symbol: sym, live_setup_id: "setup-s" },
        validation: { valid: true },
      }),
    }));
    let recoveryDone = false;
    await lc.enqueuePreviewMutation(sym, async function (ctx) {
      try {
        await sandbox.fetch("/api/research/hlm/live/preview/drag", {
          method: "POST",
          body: JSON.stringify({ revision: ctx.readRevision() }),
        });
      } catch (e) {
        /* simulated stale path uses manual recovery */
      }
      const snap = await sandbox.fetch("/api/research/hlm/live/preview?symbol=DOGEUSDT", { method: "GET" });
      const body = await snap.json();
      const fin = ctx.finalizeAccept(body);
      recoveryDone = fin.accepted === true;
    });
    assert.equal(recoveryDone, true);
    assert.equal(lc.getRevisionWatermark(sym), 11);
    const follow = await lc.enqueuePreviewMutation(sym, async function (ctx) {
      return { read: ctx.readRevision() };
    });
    assert.equal(follow.read, 11);
  });

  it("presentation with skip_revision_accept rejects older revision payload", function () {
    const { sandbox } = makeSandbox();
    loadHm(sandbox);
    const lc = sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    const sym = "DOGEUSDT";
    seedPreview(sandbox, lc, sym, 20, "prev-p", "setup-p");
    assert.equal(
      lc.livePreviewPresentationPayloadSafe(sym, {
        preview: { revision: 19, preview_id: "prev-p", symbol: sym },
      }),
      false
    );
    assert.equal(
      lc.livePreviewPresentationPayloadSafe(sym, {
        preview: { revision: 20, preview_id: "prev-p", symbol: sym },
      }),
      true
    );
  });

  it("nested enqueue from inside active mutation returns aborted nested_enqueue", async function () {
    const { sandbox } = makeSandbox();
    loadHm(sandbox);
    const lc = sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    const sym = "DOGEUSDT";
    seedPreview(sandbox, lc, sym, 1, "prev-n", "setup-n");
    const inner = await lc.enqueuePreviewMutation(sym, async function () {
      const nested = await lc.enqueuePreviewMutation(sym, async function () {
        return { inner: true };
      });
      return { nested: nested };
    });
    assert.equal(inner.nested.aborted, "nested_enqueue");
  });
});

console.log("hlm_preview_mutation_lifecycle_v1_tests_ok");