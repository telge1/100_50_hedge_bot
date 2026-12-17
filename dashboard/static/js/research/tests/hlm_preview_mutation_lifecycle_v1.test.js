"use strict";

const { describe, it, beforeEach } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const RESEARCH_JS = path.resolve(__dirname, "..");
const HEDGE_MANAGER = path.join(RESEARCH_JS, "hlm_hedge_manager_v1.js");
const RESEARCH_CHARTS = path.join(RESEARCH_JS, "research_charts.js");

function domEl() {
  const noop = function () {};
  return {
    textContent: "",
    hidden: false,
    disabled: false,
    value: "1000",
    dataset: { hlmRealFormHydrated: "1" },
    classList: { contains: () => false, add: noop, remove: noop, toggle: noop },
    addEventListener: noop,
    removeAttribute: noop,
    setAttribute: noop,
    innerHTML: "",
  };
}

function createDeferredFetch(opts) {
  opts = opts || {};
  const log = [];
  const dragWaiters = [];
  let seq = 0;
  const planned = [];
  const holdDrag = opts.holdDrag === true;
  const holdPrepare = opts.holdPrepare === true;
  const holdLight = opts.holdLight === true;
  const prepareWaiters = [];
  const lightWaiters = [];

  function planDragResponse(factory) {
    planned.push(factory);
  }

  async function fetch(url, opts) {
    const method = (opts && opts.method) || "GET";
    const body = opts && opts.body ? JSON.parse(opts.body) : null;
    log.push({ url: String(url), method, body, order: seq++ });
    const u = String(url);
    if (u.indexOf("/live/preview/drag") >= 0) {
      const factory = planned.shift();
      if (!holdDrag && factory) {
        return factory(url, opts, log);
      }
      return new Promise(function (resolve) {
        dragWaiters.push({
          resolve,
          url: u,
          body,
          factory: factory || null,
        });
      });
    }
    if (u.indexOf("/live/preview?") >= 0) {
      const factory = planned.shift();
      if (holdLight) {
        return new Promise(function (resolve) {
          lightWaiters.push({ resolve, url: u, factory: factory || null });
        });
      }
      if (factory) return factory(url, opts, log);
      return {
        ok: true,
        json: async () => ({
          ok: true,
          preview: {
            revision: 12,
            preview_id: "prev-s",
            symbol: "DOGEUSDT",
            live_setup_id: "setup-s",
            action_lines: [],
          },
          validation: { valid: true },
        }),
      };
    }
    if (u.indexOf("/live/preview/prepare") >= 0) {
      const factory = planned.shift();
      if (holdPrepare) {
        return new Promise(function (resolve) {
          prepareWaiters.push({ resolve, url: u, factory: factory || null });
        });
      }
      if (factory) return factory(url, opts, log);
      return {
        ok: true,
        json: async () => ({
          ok: true,
          preview: { revision: 2, preview_id: "prev-a", symbol: "DOGEUSDT", live_setup_id: "setup-a" },
          validation: { valid: true },
        }),
      };
    }
    if (u.indexOf("/live/preview/sync") >= 0) {
      const factory = planned.shift();
      if (factory) return factory(url, opts, log);
      return { ok: true, json: async () => ({ ok: false, error: "sync_fail" }) };
    }
    return { ok: true, json: async () => ({ ok: true }) };
  }

  function releaseNextDrag(response) {
    const w = dragWaiters.shift();
    if (!w) throw new Error("no drag waiter");
    let res;
    if (typeof response === "function") {
      res = response(w);
    } else if (response !== undefined) {
      res = { ok: true, json: async () => response };
    } else if (w.factory) {
      res = w.factory(w.url, { method: "POST", body: JSON.stringify(w.body) }, log);
    } else {
      res = { ok: true, json: async () => ({ ok: false }) };
    }
    w.resolve(res);
    return w;
  }

  function releaseNextLight(response) {
    const w = lightWaiters.shift();
    if (!w) throw new Error("no light waiter");
    let res;
    if (typeof response === "function") {
      res = response(w);
    } else if (response !== undefined) {
      res = { ok: true, json: async () => response };
    } else if (w.factory) {
      res = w.factory(w.url, { method: "GET" }, log);
    } else {
      res = {
        ok: true,
        json: async () => ({
          ok: true,
          preview: {
            revision: 12,
            preview_id: "prev-s",
            symbol: "DOGEUSDT",
            live_setup_id: "setup-s",
            action_lines: [],
          },
          validation: { valid: true },
        }),
      };
    }
    w.resolve(res);
    return w;
  }

  function releaseNextPrepare(response) {
    const w = prepareWaiters.shift();
    if (!w) throw new Error("no prepare waiter");
    let res;
    if (typeof response === "function") {
      res = response(w);
    } else if (response !== undefined) {
      res = { ok: true, json: async () => response };
    } else if (w.factory) {
      res = w.factory(w.url, { method: "POST" }, log);
    } else {
      res = {
        ok: true,
        json: async () => ({
          ok: true,
          preview: { revision: 2, preview_id: "prev-a", symbol: "DOGEUSDT", live_setup_id: "setup-a" },
          validation: { valid: true },
        }),
      };
    }
    w.resolve(res);
    return w;
  }

  return {
    fetch,
    log,
    dragWaiters,
    prepareWaiters,
    lightWaiters,
    planDragResponse,
    releaseNextDrag,
    releaseNextPrepare,
    releaseNextLight,
  };
}

function loadProductionStack(extra, fetchOpts) {
  const noop = function () {};
  const deferred = createDeferredFetch(fetchOpts);
  const sandbox = Object.assign(
    {
      console,
      setTimeout,
      clearTimeout,
      Date,
      performance: { now: () => Date.now() },
      localStorage: {
        _d: {},
        getItem(k) {
          return this._d[k] || null;
        },
        setItem(k, v) {
          this._d[k] = String(v);
        },
        removeItem(k) {
          delete this._d[k];
        },
      },
      location: { search: "", href: "http://localhost/" },
      history: { replaceState: noop },
      addEventListener: noop,
      removeEventListener: noop,
      document: {
        getElementById: (id) => {
          if (id === "hlmLivePreviewSection") return { hidden: false };
          if (id === "hlmLiveSyncStatusDot") return domEl();
          return domEl();
        },
        querySelector: () => null,
        querySelectorAll: () => [],
        readyState: "complete",
        addEventListener: noop,
        body: { classList: { contains: () => false, add: noop, remove: noop } },
      },
      fetch: deferred.fetch,
      __researchHlmFocusSymbol: () => "DOGEUSDT",
      __RESEARCH_HLM_LIVE_PREVIEW_ENABLED: true,
      __HLM_E2E_SUPPRESS_HLM_INIT: true,
      __HLM_PREVIEW_MUTATION_LIFECYCLE_TEST: true,
      __HLM_LIVE_PREVIEW_REVISION: null,
      __HLM_LIVE_LAST_PREVIEW: null,
      HlmExecutionTrace: {
        isActive: () => false,
        emit: noop,
        wrapSendJson: (fn) => fn,
      },
    },
    extra || {}
  );
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(fs.readFileSync(HEDGE_MANAGER, "utf8"), sandbox, {
    filename: HEDGE_MANAGER,
    timeout: 30000,
  });
  vm.runInContext(fs.readFileSync(RESEARCH_CHARTS, "utf8"), sandbox, {
    filename: RESEARCH_CHARTS,
    timeout: 120000,
  });
  sandbox.panesForSymbol = () => [];
  sandbox.refreshOverlaysVisible = async () => {};
  return { sandbox, deferred };
}

function seedPreview(sandbox, rev, previewId, setupId) {
  const lc = sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
  const sym = "DOGEUSDT";
  const doc = {
    revision: rev,
    preview_id: previewId,
    live_setup_id: setupId || "setup-a",
    symbol: sym,
    action_lines: [
      {
        hedge_action: "hedge_close_25",
        sim_drawing_id: "d-tp",
        trigger_price_exchange: "0.04300",
      },
    ],
  };
  lc.noteAcceptedLivePreviewRevision(sym, { preview: doc });
  sandbox.__HLM_LIVE_LAST_PREVIEW = doc;
  sandbox.__HLM_LIVE_PREVIEW_REVISION = rev;
}

async function waitFor(condition, timeoutMs) {
  timeoutMs = timeoutMs || 500;
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (condition()) return;
    await new Promise((r) => setImmediate(r));
  }
  throw new Error("waitFor timeout");
}

describe("hlm_preview_mutation_lifecycle_v1", function () {
  it("M01 queues external drags while first drag HTTP is in flight", async function () {
    const { sandbox, deferred } = loadProductionStack(null, { holdDrag: true });
    seedPreview(sandbox, 4, "prev-a", "setup-a");
    const dispatch = sandbox.__HLM_TEST_dispatchHlmLivePreviewDrag;
    assert.equal(typeof dispatch, "function");
    deferred.planDragResponse(() => ({
      ok: true,
      json: async () => ({
        ok: true,
        preview: {
          revision: 5,
          preview_id: "prev-a",
          symbol: "DOGEUSDT",
          live_setup_id: "setup-a",
          action_lines: [],
        },
        validation: { valid: true },
      }),
    }));
    deferred.planDragResponse(() => ({
      ok: true,
      json: async () => ({
        ok: true,
        preview: {
          revision: 6,
          preview_id: "prev-a",
          symbol: "DOGEUSDT",
          live_setup_id: "setup-a",
          action_lines: [],
        },
        validation: { valid: true },
      }),
    }));
    deferred.planDragResponse(() => ({
      ok: true,
      json: async () => ({
        ok: true,
        preview: {
          revision: 7,
          preview_id: "prev-a",
          symbol: "DOGEUSDT",
          live_setup_id: "setup-a",
          action_lines: [],
        },
        validation: { valid: true },
      }),
    }));
    const base = {
      symbol: "DOGEUSDT",
      hedge_action: "hedge_close_25",
      sim_drawing_id: "d-tp",
      trigger_price: 0.0431,
    };
    const p1 = dispatch("DOGEUSDT", Object.assign({}, base, { trigger_price: 0.0431 }));
    await waitFor(() => deferred.dragWaiters.length === 1);
    assert.equal(deferred.dragWaiters[0].body.revision, 4);
    const p2 = dispatch("DOGEUSDT", Object.assign({}, base, { trigger_price: 0.0432 }));
    const p3 = dispatch("DOGEUSDT", Object.assign({}, base, { trigger_price: 0.0433 }));
    assert.equal(deferred.dragWaiters.length, 1);
    deferred.releaseNextDrag();
    await p1;
    assert.equal(sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE.getRevisionWatermark("DOGEUSDT"), 5);
    const waitDragWaiter = () =>
      new Promise((resolve) => {
        (function tick() {
          if (deferred.dragWaiters.length >= 1) resolve();
          else setImmediate(tick);
        })();
      });
    await waitDragWaiter();
    assert.equal(deferred.dragWaiters[0].body.revision, 5);
    deferred.releaseNextDrag();
    await p2;
    await waitDragWaiter();
    assert.equal(deferred.dragWaiters[0].body.revision, 6);
    deferred.releaseNextDrag();
    await p3;
    const r1 = await p1;
    const r2 = await p2;
    const r3 = await p3;
    const results = [r1, r2, r3];
    assert.equal(results.length, 3);
    for (const r of results) {
      assert.equal(r.kind, "live_preview_drag_mutation");
      assert.equal(r.operator_command_committed, true);
    }
    assert.equal(sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE.getRevisionWatermark("DOGEUSDT"), 7);
    const dragPosts = deferred.log.filter((e) => e.url.indexOf("/live/preview/drag") >= 0);
    assert.equal(dragPosts.length, 3);
  });

  it("M02 rejected drag with successful stale recovery is not operator_command_committed", async function () {
    const { sandbox, deferred } = loadProductionStack();
    seedPreview(sandbox, 10, "prev-s", "setup-s");
    const dispatch = sandbox.__HLM_TEST_dispatchHlmLivePreviewDrag;
    deferred.planDragResponse(() => ({
      ok: true,
      json: async () => ({
        ok: false,
        chart_rollback: true,
        message: "stale preview revision",
        revert_price: "0.0427",
        sim_drawing_id: "d-tp",
      }),
    }));
    const r = await dispatch("DOGEUSDT", {
      symbol: "DOGEUSDT",
      hedge_action: "hedge_close_25",
      sim_drawing_id: "d-tp",
      trigger_price: 0.0435,
    });
    assert.equal(r.kind, "live_preview_drag_mutation");
    assert.equal(r.operator_command_committed, false);
    assert.equal(r.authority_recovered, true);
    assert.equal(sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE.getRevisionWatermark("DOGEUSDT"), 12);
    const getCalls = deferred.log.filter((e) => e.url.indexOf("/live/preview?") >= 0);
    assert.equal(getCalls.length, 1);
  });

  it("M03 failed stale recovery invalidates client authority without discarded preview", async function () {
    const { sandbox, deferred } = loadProductionStack();
    seedPreview(sandbox, 10, "prev-s", "setup-s");
    const lc = sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    const dispatch = sandbox.__HLM_TEST_dispatchHlmLivePreviewDrag;
    deferred.planDragResponse(() => ({
      ok: true,
      json: async () => ({
        ok: false,
        chart_rollback: true,
        message: "stale preview revision",
        revert_price: "0.0427",
        sim_drawing_id: "d-tp",
      }),
    }));
    const origHttp = lc.refreshLivePreviewHttp;
    lc.refreshLivePreviewHttp = async function () {
      throw new Error("get_fail");
    };
    const r = await dispatch("DOGEUSDT", {
      symbol: "DOGEUSDT",
      hedge_action: "hedge_close_25",
      sim_drawing_id: "d-tp",
      trigger_price: 0.0435,
    });
    lc.refreshLivePreviewHttp = origHttp;
    assert.equal(r.recovery_failed, true);
    assert.equal(lc.getRevisionWatermark("DOGEUSDT"), undefined);
    assert.equal(lc.getDiscardedPreviewId("DOGEUSDT"), undefined);
    assert.equal(sandbox.__HLM_LIVE_LAST_PREVIEW, null);
    const blocked = await lc.enqueuePreviewMutation(
      "DOGEUSDT",
      async function () {
        return { ran: true };
      },
      lc.capturePreviewMutationCommandSnapshot("DOGEUSDT"),
      { requirePreviewId: true }
    );
    assert.equal(blocked.aborted, "identity");
  });

  it("M04 refresh re-establishes authority after failed recovery invalidate", async function () {
    const { sandbox } = loadProductionStack();
    const lc = sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    lc.invalidateLivePreviewClientState("DOGEUSDT", { clear_discarded_preview_id: true });
    const body = await lc.refreshLivePreviewHttp("DOGEUSDT", { finalize: "light" });
    await lc.enqueuePreviewMutation(
      "DOGEUSDT",
      async function (ctx) {
        ctx.renderAccepted(body, { revision_source: "test_refresh" });
        return {};
      },
      lc.capturePreviewMutationCommandSnapshot("DOGEUSDT"),
      { allowNoPreviewId: true }
    );
    assert.equal(lc.getRevisionWatermark("DOGEUSDT"), 12);
  });

  it("M05 RESET during in-flight drag runs after drag accept", async function () {
    const { sandbox, deferred } = loadProductionStack(null, { holdDrag: true });
    seedPreview(sandbox, 4, "prev-r", "setup-r");
    const lc = sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    const dispatch = sandbox.__HLM_TEST_dispatchHlmLivePreviewDrag;
    deferred.planDragResponse(() => ({
      ok: true,
      json: async () => ({
        ok: true,
        preview: {
          revision: 5,
          preview_id: "prev-r",
          symbol: "DOGEUSDT",
          live_setup_id: "setup-r",
        },
        validation: { valid: true },
      }),
    }));
    const dragP = dispatch("DOGEUSDT", {
      symbol: "DOGEUSDT",
      hedge_action: "hedge_close_25",
      sim_drawing_id: "d-tp",
      trigger_price: 0.0432,
    });
    await waitFor(() => deferred.dragWaiters.length === 1);
    const oldSnap = lc.capturePreviewMutationCommandSnapshot("DOGEUSDT");
    const resetP = lc.enqueuePreviewMutation(
      "DOGEUSDT",
      async function () {
        lc.invalidateLivePreviewClientState("DOGEUSDT", { discarded_preview_id: "prev-r" });
        sandbox.__HLM_SETUP_RESET_EPOCH = "epoch-reset";
        return { ok: true };
      },
      lc.capturePreviewMutationCommandSnapshot("DOGEUSDT"),
      { allowNoPreviewId: true }
    );
    assert.equal(deferred.dragWaiters.length, 1);
    deferred.releaseNextDrag();
    await dragP;
    await resetP;
    const blocked = await lc.enqueuePreviewMutation(
      "DOGEUSDT",
      async function () {
        return { must_not: true };
      },
      oldSnap,
      { requirePreviewId: true }
    );
    assert.equal(blocked.aborted, "identity");
  });

  it("M06 renderLivePreviewState skip_revision_accept blocks older preview prices", function () {
    const { sandbox } = loadProductionStack();
    seedPreview(sandbox, 20, "prev-p", "setup-p");
    const hm = sandbox.HlmHedgeManager;
    const el = domEl();
    sandbox.document.getElementById = (id) => {
      if (id === "hlmLivePreviewSection") return { hidden: false };
      if (id === "hlmHedgeTpPx") return el;
      return domEl();
    };
    const ok = hm.renderLivePreviewState(
      {
        preview: {
          revision: 19,
          preview_id: "prev-p",
          symbol: "DOGEUSDT",
          action_lines: [{ hedge_action: "hedge_close_25", trigger_price_exchange: "0.099" }],
        },
        validation: { valid: true },
      },
      { skip_revision_accept: true, revision_source: "test_old_payload" }
    );
    assert.notEqual(el.textContent, "0.099");
    hm.renderLivePreviewState(
      {
        preview: {
          revision: 20,
          preview_id: "prev-p",
          symbol: "DOGEUSDT",
          action_lines: [{ hedge_action: "hedge_close_25", trigger_price_exchange: "0.044" }],
        },
        validation: { valid: true },
      },
      { skip_revision_accept: true, revision_source: "test_new_payload" }
    );
    assert.equal(sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE.getRevisionWatermark("DOGEUSDT"), 20);
  });

  it("M07 canonical prepare then sync failure accepts prepare preview authority", async function () {
    const { sandbox, deferred } = loadProductionStack();
    seedPreview(sandbox, 1, "prev-a", "setup-a");
    const hm = sandbox.HlmHedgeManager;
    sandbox.document.getElementById = () => domEl();
    deferred.planDragResponse();
    const out = await hm.runCanonicalLiveSync("DOGEUSDT", "test_prep_sync_fail");
    assert.ok(out);
    assert.equal(sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE.getRevisionWatermark("DOGEUSDT"), 2);
  });

  it("M08 external enqueue during in-flight mutation is queued not nested_enqueue", async function () {
    const { sandbox } = loadProductionStack();
    seedPreview(sandbox, 4, "prev-a", "setup-a");
    const lc = sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    const events = [];
    const p1 = lc.enqueuePreviewMutation("DOGEUSDT", async function () {
      events.push("j1_start");
      await new Promise((r) => setTimeout(r, 40));
      lc.noteAcceptedLivePreviewRevision("DOGEUSDT", {
        preview: { revision: 5, preview_id: "prev-a", symbol: "DOGEUSDT", live_setup_id: "setup-a" },
      });
      events.push("j1_end");
    });
    await new Promise((r) => setImmediate(r));
    const p2 = lc.enqueuePreviewMutation("DOGEUSDT", async function (ctx) {
      events.push("j2_start");
      return { read: ctx.readRevision() };
    });
    const res = await Promise.all([p1, p2]);
    assert.deepEqual(events, ["j1_start", "j1_end", "j2_start"]);
    assert.notEqual(res[1].aborted, "nested_enqueue");
    assert.equal(res[1].read, 5);
  });

  it("M09 canonical UI timeout fires while worker still holds tail until prepare completes", async function () {
    const { sandbox, deferred } = loadProductionStack(
      { __HLM_TEST_CANONICAL_SYNC_TIMEOUT_MS: 25 },
      { holdPrepare: true }
    );
    seedPreview(sandbox, 1, "prev-a", "setup-a");
    const hm = sandbox.HlmHedgeManager;
    const events = [];
    const lc = sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    sandbox.document.getElementById = (id) => {
      if (id === "hlmTradeQty") return { value: "1000", dataset: {} };
      return domEl();
    };
    const canonP = hm.runCanonicalLiveSync("DOGEUSDT", "test_timeout_hold").then(function (r) {
      events.push("canon_done");
      return r;
    });
    await waitFor(() => deferred.prepareWaiters.length === 1);
    events.push("prepare_held");
    const tailP = lc.enqueuePreviewMutation("DOGEUSDT", async function () {
      events.push("tail_job");
      return {};
    });
    await new Promise((r) => setTimeout(r, 35));
    events.push("after_ui_timeout");
    deferred.planDragResponse(() => ({
      ok: true,
      json: async () => ({
        ok: true,
        preview: {
          revision: 2,
          preview_id: "prev-a",
          symbol: "DOGEUSDT",
          live_setup_id: "setup-a",
        },
        validation: { valid: true },
      }),
    }));
    deferred.releaseNextPrepare();
    await canonP;
    await tailP;
    assert.ok(events.indexOf("after_ui_timeout") < events.indexOf("canon_done"));
    assert.deepEqual(events.slice(-2), ["canon_done", "tail_job"]);
    assert.equal(sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE.getRevisionWatermark("DOGEUSDT"), 2);
  });

  it("M11 concurrent light preview refreshes coalesce to one GET", async function () {
    const { sandbox, deferred } = loadProductionStack(null, { holdLight: true });
    seedPreview(sandbox, 5, "prev-c", "setup-c");
    const lc = sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    const burst = [];
    for (let i = 0; i < 12; i++) {
      burst.push(lc.refreshLivePreview("DOGEUSDT", { finalize: "light" }));
    }
    await waitFor(() => deferred.lightWaiters.length === 1);
    assert.equal(deferred.lightWaiters.length, 1);
    assert.equal(
      deferred.log.filter((e) => e.url.indexOf("/live/preview?") >= 0).length,
      1
    );
    deferred.releaseNextLight({
      ok: true,
      preview: {
        revision: 5,
        preview_id: "prev-c",
        symbol: "DOGEUSDT",
        live_setup_id: "setup-c",
        action_lines: [],
      },
      validation: { valid: true },
    });
    await Promise.all(burst);
    assert.equal(
      deferred.log.filter((e) => e.url.indexOf("/live/preview?") >= 0).length,
      1
    );
  });

  it("M12 in-flight light GET does not block queued drag POST", async function () {
    const { sandbox, deferred } = loadProductionStack(null, { holdDrag: true, holdLight: true });
    seedPreview(sandbox, 4, "prev-d", "setup-d");
    const lc = sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    const dispatch = sandbox.__HLM_TEST_dispatchHlmLivePreviewDrag;
    const lightP = lc.refreshLivePreview("DOGEUSDT", { finalize: "light" });
    await waitFor(() => deferred.lightWaiters.length === 1);
    const dragP = dispatch("DOGEUSDT", {
      symbol: "DOGEUSDT",
      hedge_action: "hedge_close_25",
      sim_drawing_id: "d-tp",
      trigger_price: 0.0432,
    });
    await waitFor(() => deferred.dragWaiters.length === 1);
    assert.equal(deferred.dragWaiters.length, 1);
    deferred.releaseNextDrag({
      ok: true,
      preview: {
        revision: 5,
        preview_id: "prev-d",
        symbol: "DOGEUSDT",
        live_setup_id: "setup-d",
      },
      validation: { valid: true },
    });
    await dragP;
    deferred.releaseNextLight({
      ok: true,
      preview: {
        revision: 5,
        preview_id: "prev-d",
        symbol: "DOGEUSDT",
        live_setup_id: "setup-d",
        action_lines: [],
      },
      validation: { valid: true },
    });
    await lightP;
    assert.equal(
      deferred.log.filter((e) => e.url.indexOf("/live/preview/drag") >= 0).length,
      1
    );
  });

  it("M13 delayed stale light GET cannot regress newer accepted revision", async function () {
    const { sandbox, deferred } = loadProductionStack(null, { holdLight: true });
    seedPreview(sandbox, 10, "prev-e", "setup-e");
    const lc = sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    const lightP = lc.refreshLivePreview("DOGEUSDT", { finalize: "light" });
    await waitFor(() => deferred.lightWaiters.length === 1);
  lc.noteAcceptedLivePreviewRevision("DOGEUSDT", {
      preview: {
        revision: 11,
        preview_id: "prev-e",
        symbol: "DOGEUSDT",
        live_setup_id: "setup-e",
      },
    });
    sandbox.__HLM_LIVE_PREVIEW_REVISION = 11;
    deferred.releaseNextLight({
      ok: true,
      preview: {
        revision: 9,
        preview_id: "prev-e",
        symbol: "DOGEUSDT",
        live_setup_id: "setup-e",
        action_lines: [],
      },
      validation: { valid: true },
    });
    await lightP;
    assert.equal(lc.getRevisionWatermark("DOGEUSDT"), 11);
    assert.equal(sandbox.__HLM_LIVE_PREVIEW_REVISION, 11);
  });

  it("M14 drag_move drawing events do not trigger focus-related preview GETs", async function () {
    const { sandbox, deferred } = loadProductionStack();
    seedPreview(sandbox, 3, "prev-f", "setup-f");
    sandbox.__HLM_TEST_ensurePane("pane-0", "DOGEUSDT");
    const before = deferred.log.filter((e) => e.url.indexOf("/live/preview?") >= 0).length;
    for (let i = 0; i < 12; i++) {
      await sandbox.__HLM_TEST_handleDrawingEvent(
        "pane-0",
        JSON.stringify({
          type: "drag_move",
          symbol: "DOGEUSDT",
          overlay_id: "d-test:line",
          price: 0.04531 - i * 0.00001,
          metadata: { hedge_action: "hedge_open_50", drawing_id: "d-test" },
        })
      );
    }
    const after = deferred.log.filter((e) => e.url.indexOf("/live/preview?") >= 0).length;
    assert.equal(after, before);
  });

  it("M15 unrelated renderLivePreviewState does not clear pending drag", function () {
    const { sandbox } = loadProductionStack(null);
    seedPreview(sandbox, 4, "prev-a", "setup-a");
    const hm = sandbox.HlmHedgeManager;
    const cmdA = { symbol: "DOGEUSDT", trigger_price: 0.0431, hedge_action: "hedge_close_25" };
    hm.setLiveDragPending("DOGEUSDT", "hedge_close_25", 0.0431, { commandRef: cmdA });
    assert.equal(hm.__HLM_TEST_getDragLive().pending, true);
    hm.renderLivePreviewState({
      preview: sandbox.__HLM_LIVE_LAST_PREVIEW,
      validation: { valid: true },
    });
    const st = hm.__HLM_TEST_getDragLive();
    assert.equal(st.pending, true);
    assert.equal(st.pendingCommandRef, cmdA);
  });

  it("M16 older command confirm cannot clear newer pending", function () {
    const { sandbox } = loadProductionStack(null);
    const hm = sandbox.HlmHedgeManager;
    const cmdA = { id: "cmd-a", trigger_price: 0.0431 };
    const cmdB = { id: "cmd-b", trigger_price: 0.0432 };
    hm.setLiveDragPending("DOGEUSDT", "hedge_close_25", 0.0431, { commandRef: cmdA });
    hm.setLiveDragPending("DOGEUSDT", "hedge_close_25", 0.0432, { commandRef: cmdB });
    hm.confirmLiveDragPriceDisplay(null, null, cmdA);
    const st = hm.__HLM_TEST_getDragLive();
    assert.equal(st.pending, true);
    assert.equal(st.pendingCommandRef, cmdB);
    hm.confirmLiveDragPriceDisplay(null, null, cmdB);
    assert.equal(hm.__HLM_TEST_getDragLive().pending, false);
  });

  it("M17 repeated target prices X Y X only completes matching commandRef", function () {
    const { sandbox } = loadProductionStack(null);
    const hm = sandbox.HlmHedgeManager;
    const price = 0.0433;
    const cmdA = { seq: 1, trigger_price: price };
    const cmdB = { seq: 2, trigger_price: 0.0434 };
    const cmdC = { seq: 3, trigger_price: price };
    hm.setLiveDragPending("DOGEUSDT", "hedge_open_50", price, { commandRef: cmdA });
    hm.setLiveDragPending("DOGEUSDT", "hedge_open_50", 0.0434, { commandRef: cmdB });
    hm.setLiveDragPending("DOGEUSDT", "hedge_open_50", price, { commandRef: cmdC });
    hm.confirmLiveDragPriceDisplay(null, null, cmdA);
    assert.equal(hm.__HLM_TEST_getDragLive().pendingCommandRef, cmdC);
    hm.confirmLiveDragPriceDisplay(null, null, cmdC);
    assert.equal(hm.__HLM_TEST_getDragLive().pending, false);
  });

  it("M18 different drawing overlapping pending retains newest owner on stale confirm", function () {
    const { sandbox } = loadProductionStack(null);
    const hm = sandbox.HlmHedgeManager;
    const cmdTp = { drawing: "d-tp", trigger_price: 0.0431 };
    const cmdHo = { drawing: "d-ho", trigger_price: 0.0451 };
    hm.setLiveDragPending("DOGEUSDT", "hedge_close_25", 0.0431, {
      commandRef: cmdTp,
      overlayId: "d-tp:line",
    });
    hm.setLiveDragPending("DOGEUSDT", "hedge_open_50", 0.0451, {
      commandRef: cmdHo,
      overlayId: "d-ho:line",
    });
    hm.confirmLiveDragPriceDisplay(null, null, cmdTp);
    const st = hm.__HLM_TEST_getDragLive();
    assert.equal(st.pending, true);
    assert.equal(st.pendingCommandRef, cmdHo);
    assert.equal(st.role, "hedge_open_50");
  });

  it("M19 reject with wrong commandRef leaves newer pending intact", function () {
    const { sandbox } = loadProductionStack(null);
    const hm = sandbox.HlmHedgeManager;
    const cmdOld = { n: 1 };
    const cmdNew = { n: 2 };
    hm.setLiveDragPending("DOGEUSDT", "hedge_close_25", 0.0432, { commandRef: cmdOld });
    hm.setLiveDragPending("DOGEUSDT", "hedge_close_25", 0.0433, { commandRef: cmdNew });
    hm.rejectLiveDragPriceDisplay("stale", "0.0430", "DOGEUSDT", cmdOld);
    const st = hm.__HLM_TEST_getDragLive();
    assert.equal(st.pending, true);
    assert.equal(st.pendingCommandRef, cmdNew);
  });

  it("M20 held light GET concurrent with RESET does not block RESET job", async function () {
    const { sandbox, deferred } = loadProductionStack(null, { holdLight: true });
    seedPreview(sandbox, 8, "prev-r", "setup-r");
    const lc = sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    const lightP = lc.refreshLivePreview("DOGEUSDT", { finalize: "light" });
    await waitFor(() => deferred.lightWaiters.length === 1);
    let resetRan = false;
    const resetP = lc.enqueuePreviewMutation(
      "DOGEUSDT",
      async function () {
        resetRan = true;
        return { ok: true };
      },
      lc.capturePreviewMutationCommandSnapshot("DOGEUSDT"),
      { allowNoPreviewId: true }
    );
    await waitFor(() => resetRan === true);
    deferred.lightWaiters[0].resolve({
      ok: true,
      json: async () => ({
        ok: true,
        preview: {
          revision: 8,
          preview_id: "prev-r",
          symbol: "DOGEUSDT",
          live_setup_id: "setup-r",
          action_lines: [],
        },
        validation: { valid: true },
      }),
    });
    await Promise.all([lightP, resetP]);
  });

  it("M21 active pointer drag before release survives unrelated mutation render", function () {
    const { sandbox } = loadProductionStack(null);
    const hm = sandbox.HlmHedgeManager;
    hm.beginLiveDragPriceDisplay({
      sym: "DOGEUSDT",
      role: "hedge_open_50",
      price: 0.0452,
      overlayId: "d-active:line",
    });
    assert.equal(hm.__HLM_TEST_getDragLive().active, true);
    assert.equal(hm.__HLM_TEST_getDragLive().pending, false);
    hm.renderLivePreviewState({
      preview: {
        revision: 3,
        preview_id: "prev-x",
        symbol: "DOGEUSDT",
        live_setup_id: "setup-x",
        action_lines: [],
      },
      validation: { valid: true },
    });
    const st = hm.__HLM_TEST_getDragLive();
    assert.equal(st.active, true);
    assert.equal(st.pending, false);
  });

  it("M22 overlay native-amend merge applies production guard authority on server overlay price", function () {
    const { sandbox } = loadProductionStack(null);
    const mergeFn = sandbox.__HLM_TEST_mergeHlmNativeAmendOverlayAuthority;
    assert.equal(typeof mergeFn, "function");
    const cmdHo = { drawing: "d-ho" };
    sandbox.HlmHedgeManager.setLiveDragPending("DOGEUSDT", "hedge_open_50", 0.04533, {
      commandRef: cmdHo,
      overlayId: "d-ho:line",
    });
    const serverOverlays = [
      {
        id: "hlm-exit:hedge_open",
        price: 0.04538,
        metadata: { hedge_action: "hedge_open_50", execution_status: "ACTIVE" },
      },
    ];
    const merged = mergeFn(serverOverlays, "DOGEUSDT", []);
    const ho = merged.find((o) => o && String(o.id || "").indexOf("hedge_open") >= 0);
    assert.ok(ho);
    assert.notEqual(Number(ho.price), 0.04538);
    assert.equal(sandbox.HlmHedgeManager.__HLM_TEST_getDragLive().pendingCommandRef, cmdHo);
    assert.equal(sandbox.HlmHedgeManager.__HLM_TEST_getDragLive().pending, true);
  });

  it("M10 RESET enqueue allowed after failed stale recovery invalidate", async function () {
    const { sandbox, deferred } = loadProductionStack();
    seedPreview(sandbox, 10, "prev-s", "setup-s");
    const lc = sandbox.__HLM_PREVIEW_CLIENT_LIFECYCLE;
    const dispatch = sandbox.__HLM_TEST_dispatchHlmLivePreviewDrag;
    deferred.planDragResponse(() => ({
      ok: true,
      json: async () => ({
        ok: false,
        chart_rollback: true,
        message: "stale preview revision",
        revert_price: "0.0427",
        sim_drawing_id: "d-tp",
      }),
    }));
    const origHttp = lc.refreshLivePreviewHttp;
    lc.refreshLivePreviewHttp = async function () {
      throw new Error("get_fail");
    };
    await dispatch("DOGEUSDT", {
      symbol: "DOGEUSDT",
      hedge_action: "hedge_close_25",
      sim_drawing_id: "d-tp",
      trigger_price: 0.0435,
    });
    lc.refreshLivePreviewHttp = origHttp;
    const resetOut = await lc.enqueuePreviewMutation(
      "DOGEUSDT",
      async function (ctx) {
        ctx.renderAccepted(
          {
            preview: null,
            validation: { valid: true, structural_valid: true },
          },
          { revision_source: "test_reset_after_recovery_fail", allowNoPreviewId: true }
        );
        return { reset: true };
      },
      lc.capturePreviewMutationCommandSnapshot("DOGEUSDT"),
      { allowNoPreviewId: true }
    );
    assert.notEqual(resetOut.aborted, "identity");
    assert.equal(resetOut.reset, true);
  });
});

console.log("hlm_preview_mutation_lifecycle_v1_tests_ok");