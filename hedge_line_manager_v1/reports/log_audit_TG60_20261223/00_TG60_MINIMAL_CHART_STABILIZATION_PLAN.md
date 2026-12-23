# TG60 — Minimal Chart Refresh Stabilization Plan

- **Protocols confirmed:** Global Master Development Protocol **V1.0.2**, HLM
  Master_Prompt **V5**. Mode: CONTROLLED / DEV_ONLY / READ_ONLY /
  MINIMAL_CORRECTION_PLANNING. Baseline TG59 `0ed4835a`.
- Source basis: TG59 RCA Part B (`log_audit_TG59_20261223/00_…md`) + code
  verification at `0ed4835a` (`hlm_hedge_manager_v1.js`,
  `research_charts.js`). READ_ONLY planning only.

## 1. Verified conflict (poll vs push)

Two producers write the same HLM overlays:

- **Poll:** 1 s light poll → `refreshRealState` → `applyRealStateBody` →
  `scheduleProductiveOverlayRefresh` (140 ms debounce, coalesced) →
  `loadOverlays` fetch → `syncOverlays`. Poll-fetch staleness is guarded
  (`fetchGen` in `loadOverlays`, research_charts.js:14465ff).
- **Push (SSE):** `handleHlmDashboardStateEvent` → `applyRealStateBody`
  (source `sse`) → `__researchApplyHlmChartsFromPushedState` →
  `syncOverlays(pane, next, pushMeta)` with prices built from the pushed
  `body.session.order_map/exit_legs` snapshot.

Existing guards (`shouldApplyIncomingRealState`, hlm_hedge_manager_v1.js:4273)
are **stream-internal only**:

- SSE: rejects `seq <= last.seq` (per-push-stream monotonic) and older TG —
  then **`return true` before any revision comparison**.
- Poll: rejects TG regression and `rev < last.state_revision`.
- `noteHlmStatePushApplied` (the only writer of `last{seq,state_revision,tg}`)
  is called **only from the SSE handler** (:4454). Poll-applied revisions are
  never noted.

Failure sequence (matches TG63 trace price alternation
`hedge_open_real` 0.04878↔0.04901, `hedge_close_25_real` 0.04888↔0.04883 at
stable overlay IDs): poll applies revision *N* (new prices) → an SSE push with
newer *seq* but body snapshot built at revision *N−k* passes the seq-only
guard → `applyHlmChartsFromPushedState` overwrites with stale prices → next
poll restores. `syncOverlays` itself is ID/fingerprint-diff based, so
unchanged lines are preserved once stale producers stop — the guard belongs
at the apply gate, not in sync.

## 2. Smallest correction (one function + one noting call, ~6 lines)

File: `dashboard/static/js/research/hlm_hedge_manager_v1.js` only.
No timer/frequency/backend/TG55–TG59 changes.

1. **`shouldApplyIncomingRealState` (:4273): remove the SSE early-return.**
   Apply the existing TG + `state_revision` monotonic checks to **both**
   sources; keep the additional `seq` check for SSE when both seqs present:
   reject if `inTg < lastTg`, or (same TG) `rev != null && lastRev != null &&
   rev < lastRev`. Equal revision still applies (idempotent re-render of
   identical state; legitimate same-revision pushes unaffected).
2. **Note poll-applied revisions:** after a successful poll-path
   `applyRealStateBody` (in `refreshRealState`, :4504 area, alongside the
   existing `shouldApplyIncomingRealState` call), call
   `noteHlmStatePushApplied(key, { state_revision:
   stateRevisionFromRealBody(body), trade_generation:
   tradeGenerationFromRealBody(body) })`.
3. **`noteHlmStatePushApplied` (:4267): merge instead of replace** —
   `Object.assign({}, hlmStatePushStore()[key] || {}, meta||{})` — so a poll
   note cannot erase the last SSE `seq` (and vice versa).

Why this is sufficient and preserves required visibility:

- Every legitimate change (fill, order amend, drag, retirement) persists a
  **higher `state_revision`** (session persist bumps it) or a higher TG —
  passes the guard immediately on either producer. Overlay removals travel
  the same bodies (session-cleared branch in
  `applyHlmChartsFromPushedState`) with bumped revision/higher TG → applied.
- Stale push (rev < last applied from *either* source) is rejected before
  panel/overlay apply — no temporary price regression possible.
- Unchanged lines: `syncOverlays` diffing already preserves them; with
  producers serialized by revision, fingerprint-equal refreshes become no-ops.
- Rejected alternative (single-producer/syncOverlays guard): larger blast
  radius (two files, pushMeta plumbing), duplicates what the revision gate
  already expresses. Existing `fetchGen` poll guard stays untouched.

Edge cases: `rev == null` (body without session revision) → guard passes
(baseline behaviour, unchanged); first body per symbol (`last` undefined) →
applies; TG increase → applies regardless of revision value (existing rule
kept), so generation transitions never block.

## 3. Focused regression test plan

1. **Node unit test** (new `test_hlm_tg60_push_poll_revision_guard_v1.js`,
   existing plain-node style in `dashboard/static/js/research/`): slice-eval
   `stateRevisionFromRealBody`, `tradeGenerationFromRealBody`,
   `noteHlmStatePushApplied`, `shouldApplyIncomingRealState` (+ store stub)
   from the manager source and assert the sequence:
   poll rev100 apply+note → push rev99 seq+1 **rejected** → push rev101
   seq+2 applied → poll rev100 **rejected** → push rev102 applied →
   session-cleared push rev103 applied → new-TG rev1 applied → SSE seq
   regression still rejected.
2. **Existing suites unchanged:** TG55–TG59 backend suites (58 passed at TG59
   verification) + frontend asset sanity (manager loads, no syntax break).
3. **Trace acceptance (operator/dev listener, TG63 replay shape):** ≥5 min
   REAL session; assert in trace that `hlm_overlay_sync_operation` prices per
   overlay ID never alternate back to a previous value (no 0.04878↔0.04901
   pattern), while a real drag/fill updates lines within one refresh cycle.

## 4. Non-goals (explicit)

No polling-frequency changes, no new timers/sync layers, no backend changes,
no `syncOverlays`/`loadOverlays` redesign, no TG55–TG59 logic touched.
If the node test cannot slice-eval the closure functions cleanly, fall back
to test plan (3) only — do not refactor the manager for testability in this fix.

Final status:

`TG60_MINIMAL_CHART_STABILIZATION_PLAN_AWAITING_APPROVAL`

STOP — awaiting approval. No implementation made.
