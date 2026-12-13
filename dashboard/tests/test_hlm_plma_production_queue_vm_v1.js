/**
 * PLMA queue — production hlm_hedge_manager_v1.js + research_charts.js in Node VM.
 * Exercises __researchDispatchHlmLivePreviewDrag and applyAcceptedLivePreviewRevision.
 */
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const REPO = path.resolve(__dirname, "..", "..");
const HLM_JS = path.join(REPO, "dashboard/static/js/research/hlm_hedge_manager_v1.js");
const RC_JS = path.join(REPO, "dashboard/static/js/research/research_charts.js");
const TIMEOUT_MS = 28000;

function jsonResponse(body, status) {
  return {
    ok: status == null || status < 400,
    status: status == null ? 200 : status,
    json: async () => body,
    text: async () => JSON.stringify(body),
  };
}

function tick() {
  return new Promise((r) => setImmediate(r));
}

function elStub() {
  return {
    hidden: false,
    value: "",
    textContent: "—",
    disabled: false,
    dataset: {},
    classList: { add: () => {}, remove: () => {}, toggle: () => {} },
    addEventListener: () => {},
    removeEventListener: () => {},
    querySelector: () => null,
    querySelectorAll: () => [],
    appendChild: () => {},
    setAttribute: () => {},
    dispatchEvent: () => true,
    focus: () => {},
    blur: () => {},
    select: () => {},
    closest: () => null,
  };
}

function loadProductionStack(fetchImpl) {
  const doc = {
    readyState: "loading",
    body: { classList: { contains: () => false } },
    getElementById: () => elStub(),
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: () => {},
  };
  const sandbox = {
    console,
    setTimeout,
    clearTimeout,
    setImmediate,
    clearImmediate,
    performance: { now: () => Date.now() },
    Date,
    Math,
    JSON,
    Promise,
    Object,
    Array,
    String,
    Number,
    Boolean,
    Error,
    parseInt,
    parseFloat,
    isNaN,
    isFinite,
    encodeURIComponent,
    decodeURIComponent,
    document: doc,
    localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    sessionStorage: { getItem: () => null, setItem: () => {} },
    fetch: fetchImpl,
    location: { href: "http://127.0.0.1/e2e", search: "", pathname: "/" },
    history: { replaceState: () => {} },
    URL: URL,
    URLSearchParams,
    requestAnimationFrame: (fn) => setTimeout(fn, 0),
    cancelAnimationFrame: clearTimeout,
    navigator: { userAgent: "node" },
    MutationObserver: function () {
      this.observe = () => {};
      this.disconnect = () => {};
    },
    ResizeObserver: function () {
      this.observe = () => {};
      this.disconnect = () => {};
    },
  };
  sandbox.addEventListener = () => {};
  sandbox.removeEventListener = () => {};
  sandbox.window = sandbox;
  sandbox.self = sandbox;
  sandbox.globalThis = sandbox;
  sandbox.$ = () => elStub();
  sandbox.window.__RESEARCH_HLM_LIVE_PREVIEW_ENABLED = true;
  sandbox.window.__RESEARCH_E2E_MINIMAL_HOST = true;
  sandbox.window.DASH_URL_PREFIX = "";

  vm.createContext(sandbox);
  vm.runInContext(fs.readFileSync(HLM_JS, "utf8"), sandbox, { filename: "hlm_hedge_manager_v1.js", timeout: TIMEOUT_MS });
  vm.runInContext(fs.readFileSync(RC_JS, "utf8"), sandbox, { filename: "research_charts.js", timeout: TIMEOUT_MS });

  const hm = sandbox.window.HlmHedgeManager;
  const dispatch = sandbox.window.__researchDispatchHlmLivePreviewDrag;
  assert(hm && hm.runPreparedLocalPreviewMutation);
  assert(typeof dispatch === "function");
  return { sandbox, hm, dispatch };
}

function seedRevision7(hm) {
  hm.applyAcceptedLivePreviewRevision("DOGEUSDT", {
    preview: {
      symbol: "DOGEUSDT",
      revision: 7,
      preview_id: "hlm-prev-test-vm",
      live_setup_id: "setup-live",
    },
  });
  assert.strictEqual(hm.getAcceptedPreviewRevision("DOGEUSDT"), 7);
}

async function withTimeout(promise, label) {
  let timer;
  const t = new Promise((_, rej) => {
    timer = setTimeout(() => rej(new Error("timeout:" + label)), TIMEOUT_MS);
  });
  try {
    return await Promise.race([promise, t]);
  } finally {
    clearTimeout(timer);
  }
}

async function test1_cross_line_serialization() {
  const posts = [];
  let releaseA = null;
  const gateA = new Promise((r) => {
    releaseA = r;
  });
  const fetchImpl = async (url, init) => {
    const u = String(url);
    if (u.indexOf("/api/research/hlm/live/preview/drag") >= 0) {
      const body = JSON.parse(init.body || "{}");
      posts.push({
        revision: body.revision,
        sim_drawing_id: body.sim_drawing_id,
        at: posts.length + 1,
      });
      if (posts.length === 1) {
        await gateA;
      }
      if (body.revision === 7) {
        return jsonResponse({
          ok: true,
          preview: {
            symbol: "DOGEUSDT",
            revision: 8,
            preview_id: "hlm-prev-test-vm",
            live_setup_id: "setup-live",
          },
        });
      }
      if (body.revision === 8) {
        return jsonResponse({
          ok: true,
          preview: {
            symbol: "DOGEUSDT",
            revision: 9,
            preview_id: "hlm-prev-test-vm",
            live_setup_id: "setup-live",
          },
        });
      }
      return jsonResponse({ ok: false, message: "unexpected revision " + body.revision }, 400);
    }
    return jsonResponse({ ok: true });
  };

  const { hm, dispatch } = loadProductionStack(fetchImpl);
  seedRevision7(hm);
  const setupMeta = { live_setup_id: "setup-live", drag_meta: { hedge_action: "hedge_open_50" } };

  const pA = dispatch(
    "DOGEUSDT",
    { symbol: "DOGEUSDT", sim_drawing_id: "d-open", trigger_price: 0.0515, hedge_action: "hedge_open_50" },
    setupMeta
  );
  await tick();
  await tick();
  assert.strictEqual(posts.length, 1, "B must not POST while A held");
  assert.strictEqual(posts[0].revision, 7);

  const pB = dispatch(
    "DOGEUSDT",
    { symbol: "DOGEUSDT", sim_drawing_id: "d-close", trigger_price: 0.0508, hedge_action: "hedge_close_25" },
    { live_setup_id: "setup-live", drag_meta: { hedge_action: "hedge_close_25" } }
  );
  await tick();
  await tick();
  assert.strictEqual(posts.length, 1, "B still blocked before A completes");

  releaseA();
  await withTimeout(pA, "dragA");
  assert.strictEqual(hm.getAcceptedPreviewRevision("DOGEUSDT"), 8, "A accepts 8 before lane release");
  await withTimeout(pB, "dragB");
  assert.strictEqual(posts.length, 2);
  assert.strictEqual(posts[1].revision, 8, "B submits 8 after A accepted");
  assert.strictEqual(hm.getAcceptedPreviewRevision("DOGEUSDT"), 9);

  return {
    posts: posts.map((p) => ({ rev: p.revision, drawing: p.sim_drawing_id })),
    accepted: [8, 9],
  };
}

async function test2_sync_queued_no_bypass_fixed() {
  const events = [];
  let releaseA = null;
  const gateA = new Promise((r) => {
    releaseA = r;
  });
  const fetchImpl = async (url, init) => {
    const u = String(url);
    if (u.indexOf("/preview/drag") >= 0) {
      events.push("drag_post");
      if (events.filter((e) => e === "drag_post").length === 1) await gateA;
      return jsonResponse({
        ok: true,
        preview: {
          symbol: "DOGEUSDT",
          revision: 8,
          preview_id: "hlm-prev-test-vm",
          live_setup_id: "setup-live",
        },
      });
    }
    if (u.indexOf("/preview/sync") >= 0) {
      events.push("sync_post");
      return jsonResponse({ ok: true, preview: { symbol: "DOGEUSDT", revision: 8, preview_id: "p1" } });
    }
    return jsonResponse({ ok: true });
  };

  const { hm, dispatch } = loadProductionStack(fetchImpl);
  seedRevision7(hm);

  const pA = dispatch("DOGEUSDT", { symbol: "DOGEUSDT", sim_drawing_id: "d-a", trigger_price: 1 }, { live_setup_id: "setup-live" });
  await tick();
  const nested = hm.runPreparedLocalPreviewMutation(
    "DOGEUSDT",
    { type: "canonical_sync", live_setup_id: "setup-live" },
    async function () {
      events.push("sync_work_start");
      return null;
    }
  );
  await tick();
  const orderBefore = events.slice();
  assert.deepStrictEqual(orderBefore, ["drag_post"], "unrelated sync must wait; only drag in flight");
  releaseA();
  await withTimeout(pA, "dragA");
  await withTimeout(nested, "nestedSync");
  assert.ok(events.indexOf("sync_work_start") > events.indexOf("drag_post"));
  return { events };
}

async function test4_drag_posts_frozen_setup_reset_epoch() {
  const posts = [];
  const fetchImpl = async (url, init) => {
    if (String(url).indexOf("/preview/drag") >= 0) {
      const body = JSON.parse(init.body || "{}");
      posts.push(body);
      return jsonResponse({
        ok: true,
        preview: {
          symbol: "DOGEUSDT",
          revision: 8,
          preview_id: "hlm-prev-test-vm",
          live_setup_id: "setup-live",
        },
      });
    }
    return jsonResponse({ ok: true });
  };

  const { sandbox, hm, dispatch } = loadProductionStack(fetchImpl);
  seedRevision7(hm);
  sandbox.window.__HLM_SETUP_RESET_EPOCH = "epoch-vm-hydrated-20261213";
  await withTimeout(
    dispatch(
      "DOGEUSDT",
      { symbol: "DOGEUSDT", sim_drawing_id: "d-epoch", trigger_price: 1, hedge_action: "hedge_open_50" },
      { live_setup_id: "setup-live" }
    ),
    "drag_epoch"
  );
  assert.strictEqual(posts.length, 1);
  assert.strictEqual(posts[0].setup_reset_epoch, "epoch-vm-hydrated-20261213");
  return { setup_reset_epoch: posts[0].setup_reset_epoch };
}

async function test5_queued_drag_keeps_dispatch_epoch_after_reset() {
  const posts = [];
  let releaseA = null;
  const gateA = new Promise((r) => {
    releaseA = r;
  });
  const fetchImpl = async (url, init) => {
    if (String(url).indexOf("/preview/drag") >= 0) {
      const body = JSON.parse(init.body || "{}");
      posts.push(body);
      if (posts.length === 1) {
        await gateA;
      }
      return jsonResponse({
        ok: true,
        preview: {
          symbol: "DOGEUSDT",
          revision: 8,
          preview_id: "hlm-prev-test-vm",
          live_setup_id: "setup-live",
        },
      });
    }
    return jsonResponse({ ok: true });
  };

  const { sandbox, hm, dispatch } = loadProductionStack(fetchImpl);
  seedRevision7(hm);
  sandbox.window.__HLM_SETUP_RESET_EPOCH = "epoch-before-reset";
  const pA = dispatch(
    "DOGEUSDT",
    { symbol: "DOGEUSDT", sim_drawing_id: "d-queued", trigger_price: 1 },
    { live_setup_id: "setup-live" }
  );
  await tick();
  await tick();
  assert.strictEqual(posts.length, 1);
  sandbox.window.__HLM_SETUP_RESET_EPOCH = "epoch-after-reset";
  releaseA();
  await withTimeout(pA, "queued_drag");
  assert.strictEqual(posts[0].setup_reset_epoch, "epoch-before-reset");
  return { frozen_epoch: posts[0].setup_reset_epoch };
}

async function test6_queued_drag_without_dispatch_epoch_never_inherits_later() {
  const posts = [];
  let releaseA = null;
  const gateA = new Promise((r) => {
    releaseA = r;
  });
  const fetchImpl = async (url, init) => {
    if (String(url).indexOf("/preview/drag") >= 0) {
      const body = JSON.parse(init.body || "{}");
      posts.push(body);
      if (posts.length === 1) {
        await gateA;
      }
      return jsonResponse({
        ok: true,
        preview: {
          symbol: "DOGEUSDT",
          revision: 8,
          preview_id: "hlm-prev-test-vm",
          live_setup_id: "setup-live",
        },
      });
    }
    return jsonResponse({ ok: true });
  };

  const { sandbox, hm, dispatch } = loadProductionStack(fetchImpl);
  seedRevision7(hm);
  sandbox.window.__HLM_SETUP_RESET_EPOCH = null;
  const pA = dispatch(
    "DOGEUSDT",
    { symbol: "DOGEUSDT", sim_drawing_id: "d-no-epoch", trigger_price: 1 },
    { live_setup_id: "setup-live" }
  );
  await tick();
  await tick();
  assert.strictEqual(posts.length, 1);
  sandbox.window.__HLM_SETUP_RESET_EPOCH = "epoch-hydrated-after-queue";
  releaseA();
  await withTimeout(pA, "no_epoch_queued");
  assert.strictEqual(posts[0].setup_reset_epoch, undefined);
  return { inherited: posts[0].setup_reset_epoch };
}

async function test3_rejected_releases_lane() {
  const posts = [];
  const fetchImpl = async (url, init) => {
    if (String(url).indexOf("/preview/drag") >= 0) {
      const body = JSON.parse(init.body || "{}");
      posts.push(body.revision);
      if (posts.length === 1) {
        return jsonResponse({ ok: false, chart_rollback: true, message: "policy reject", preview_revision: 7 }, 400);
      }
      return jsonResponse({
        ok: true,
        preview: {
          symbol: "DOGEUSDT",
          revision: 8,
          preview_id: "hlm-prev-test-vm",
          live_setup_id: "setup-live",
        },
      });
    }
    return jsonResponse({ ok: true });
  };

  const { hm, dispatch } = loadProductionStack(fetchImpl);
  seedRevision7(hm);

  await withTimeout(
    dispatch(
      "DOGEUSDT",
      { symbol: "DOGEUSDT", sim_drawing_id: "d-fail", trigger_price: 1 },
      { live_setup_id: "setup-live" }
    ).catch(() => null),
    "first_fail"
  );
  await withTimeout(
    dispatch("DOGEUSDT", { symbol: "DOGEUSDT", sim_drawing_id: "d-ok", trigger_price: 2 }, { live_setup_id: "setup-live" }),
    "second_ok"
  );
  assert.strictEqual(posts.length, 2);
  assert.strictEqual(posts[1], 7);
  assert.strictEqual(hm.getAcceptedPreviewRevision("DOGEUSDT"), 8);
  return { revisions: posts };
}

async function main() {
  const results = {};
  results.test1 = await test1_cross_line_serialization();
  results.test2 = await test2_sync_queued_no_bypass_fixed();
  results.test3 = await test3_rejected_releases_lane();
  results.test4 = await test4_drag_posts_frozen_setup_reset_epoch();
  results.test5 = await test5_queued_drag_keeps_dispatch_epoch_after_reset();
  results.test6 = await test6_queued_drag_without_dispatch_epoch_never_inherits_later();
  console.log(JSON.stringify({ ok: true, results }, null, 2));
}

main().catch((err) => {
  console.error(JSON.stringify({ ok: false, error: String(err), stack: err.stack }, null, 2));
  process.exit(1);
});