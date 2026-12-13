/**
 * Prepared LIVE preview revision authority — production lifecycle semantics (no e2e shortcuts).
 * Mirrors applyAcceptedLivePreviewRevision + livePreviewResponseStale contract.
 */
const assert = require("assert");

function previewDocFromResponse(body) {
  if (!body) return null;
  return body.preview || null;
}

function previewRevisionFromResponse(body) {
  if (!body) return null;
  if (body.preview_revision != null) return body.preview_revision;
  const prev = previewDocFromResponse(body);
  return prev && prev.revision != null ? prev.revision : null;
}

function makeLifecycleState() {
  return {
    watermark: {},
    identity: {},
    discarded: {},
    windowRevision: null,
    lastPreview: null,
    trace: [],
  };
}

function livePreviewResponseStale(symU, body, state) {
  const prev = previewDocFromResponse(body);
  const rev = previewRevisionFromResponse(body);
  const pid = prev && prev.preview_id;
  const discarded = state.discarded[symU];
  if (pid && discarded && pid === discarded) return true;
  const knownPid = state.identity[symU];
  const knownRev = state.watermark[symU];
  const activePid = (state.lastPreview || {}).preview_id;
  if (knownPid == null && knownRev == null) return false;
  if (pid && knownPid && pid !== knownPid) {
    if (activePid && pid !== activePid) return true;
    if (!activePid && discarded && pid === discarded) return true;
  }
  if (knownRev != null && rev != null && rev < knownRev) {
    if (!pid || !knownPid || pid === knownPid) return true;
  }
  return false;
}

function applyAcceptedLivePreviewRevision(symU, body, state, opts) {
  opts = opts || {};
  const symKey = String(symU || (previewDocFromResponse(body) || {}).symbol || "").toUpperCase();
  if (!symKey || !body) return false;
  const prev = previewDocFromResponse(body);
  if (prev && prev.preview_id && state.discarded[symKey] === prev.preview_id) {
    state.trace.push({ type: "skip", reason: "discarded_preview_id", sym: symKey });
    return false;
  }
  if (livePreviewResponseStale(symKey, body, state)) {
    state.trace.push({ type: "skip", reason: "stale_response", sym: symKey, rev: previewRevisionFromResponse(body) });
    return false;
  }
  if (prev && prev.preview_id) state.identity[symKey] = prev.preview_id;
  const rev = previewRevisionFromResponse(body);
  if (rev != null) state.watermark[symKey] = rev;
  if (rev != null) state.windowRevision = rev;
  if (prev) state.lastPreview = prev;
  state.trace.push({ type: "accept", sym: symKey, rev: rev, source: opts.source || "unknown" });
  return true;
}

function test_a_chart_assign_revision_immediate() {
  const st = makeLifecycleState();
  applyAcceptedLivePreviewRevision("DOGEUSDT", { preview: { symbol: "DOGEUSDT", revision: 4, preview_id: "p1" } }, st, {
    source: "chart_assign",
  });
  assert.strictEqual(st.watermark.DOGEUSDT, 4);
  assert.strictEqual(st.windowRevision, 4);
}

function test_b_drag_uses_watermark_after_assign() {
  const st = makeLifecycleState();
  applyAcceptedLivePreviewRevision("DOGEUSDT", { preview: { symbol: "DOGEUSDT", revision: 3, preview_id: "p1" } }, st, {
    source: "chart_assign",
  });
  const dispatchRevision = st.watermark.DOGEUSDT != null ? st.watermark.DOGEUSDT : st.windowRevision;
  assert.strictEqual(dispatchRevision, 3);
}

function test_c_delayed_older_preview_ignored() {
  const st = makeLifecycleState();
  applyAcceptedLivePreviewRevision("DOGEUSDT", { preview: { symbol: "DOGEUSDT", revision: 7, preview_id: "p1" } }, st, {
    source: "drag",
  });
  const ok = applyAcceptedLivePreviewRevision(
    "DOGEUSDT",
    { preview: { symbol: "DOGEUSDT", revision: 6, preview_id: "p1" } },
    st,
    { source: "delayed_sync" }
  );
  assert.strictEqual(ok, false);
  assert.strictEqual(st.watermark.DOGEUSDT, 7);
  assert.strictEqual(st.windowRevision, 7);
}

function test_d_rapid_consecutive_drags_monotonic() {
  const st = makeLifecycleState();
  for (const rev of [5, 6, 7]) {
    applyAcceptedLivePreviewRevision(
      "DOGEUSDT",
      { preview: { symbol: "DOGEUSDT", revision: rev, preview_id: "p1" } },
      st,
      { source: "drag" }
    );
  }
  assert.strictEqual(st.watermark.DOGEUSDT, 7);
}

function test_e_different_lines_same_preview_identity() {
  const st = makeLifecycleState();
  applyAcceptedLivePreviewRevision("DOGEUSDT", { preview: { symbol: "DOGEUSDT", revision: 2, preview_id: "p1" } }, st, {
    source: "drag_open",
  });
  applyAcceptedLivePreviewRevision("DOGEUSDT", { preview: { symbol: "DOGEUSDT", revision: 3, preview_id: "p1" } }, st, {
    source: "drag_rehedge",
  });
  assert.strictEqual(st.watermark.DOGEUSDT, 3);
}

function test_f_discarded_preview_after_reset() {
  const st = makeLifecycleState();
  stateApplyReset(st, "p-old");
  const ok = applyAcceptedLivePreviewRevision(
    "DOGEUSDT",
    { preview: { symbol: "DOGEUSDT", revision: 99, preview_id: "p-old" } },
    st,
    { source: "stale_reset_response" }
  );
  assert.strictEqual(ok, false);
}

function stateApplyReset(st, discardedId) {
  st.discarded.DOGEUSDT = discardedId;
  delete st.watermark.DOGEUSDT;
  delete st.identity.DOGEUSDT;
  st.windowRevision = null;
  st.lastPreview = null;
}

function test_g_stale_drag_recover_accepts_server_revision() {
  const st = makeLifecycleState();
  applyAcceptedLivePreviewRevision("DOGEUSDT", { preview: { symbol: "DOGEUSDT", revision: 4, preview_id: "p1" } }, st, {
    source: "canonical_sync",
  });
  applyAcceptedLivePreviewRevision(
    "DOGEUSDT",
    { preview: { symbol: "DOGEUSDT", revision: 4, preview_id: "p1" }, preview_revision: 4 },
    st,
    { source: "drag_stale_recover" }
  );
  assert.strictEqual(st.watermark.DOGEUSDT, 4);
}

function test_h_assign_sync_inflight_does_not_regress_when_newer_drag() {
  const st = makeLifecycleState();
  applyAcceptedLivePreviewRevision("DOGEUSDT", { preview: { symbol: "DOGEUSDT", revision: 7, preview_id: "p1" } }, st, {
    source: "drag",
  });
  const regressed = applyAcceptedLivePreviewRevision(
    "DOGEUSDT",
    { preview: { symbol: "DOGEUSDT", revision: 6, preview_id: "p1" } },
    st,
    { source: "inflight_sync" }
  );
  assert.strictEqual(regressed, false);
  assert.strictEqual(st.watermark.DOGEUSDT, 7);
}

const tests = [
  test_a_chart_assign_revision_immediate,
  test_b_drag_uses_watermark_after_assign,
  test_c_delayed_older_preview_ignored,
  test_d_rapid_consecutive_drags_monotonic,
  test_e_different_lines_same_preview_identity,
  test_f_discarded_preview_after_reset,
  test_g_stale_drag_recover_accepts_server_revision,
  test_h_assign_sync_inflight_does_not_regress_when_newer_drag,
];

for (const t of tests) {
  t();
}
console.log("test_hlm_prepared_preview_revision_authority_v1: ok (" + tests.length + " cases)");