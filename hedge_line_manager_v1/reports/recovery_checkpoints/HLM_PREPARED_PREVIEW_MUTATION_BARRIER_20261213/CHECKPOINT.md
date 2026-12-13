# HLM prepared-local preview mutation barrier (2026-12-13)

## Scope

Close remaining prepared-local race: in-flight / debounced `preview/sync` advancing server revision between drag dispatch and POST (RCA limitation from `ca82d562`).

Builds on revision authority (`applyAcceptedLivePreviewRevision`, chart/assign accept) — **does not change** that adoption logic.

## Baselines

| Role | SHA |
|------|-----|
| Deployed production (DISARMED) | `f7b8b2e3fe39917c5bd7254dc85d3163b76b4d5c` |
| Prior candidate | `ca82d5621d877a921d76b997ff9eecbfc2bc6985` |
| Pre-change tag | `recovery-pre-hlm-prepared-preview-mutation-barrier-20261213T0955Z` |
| Frozen RESET | `HLM_V1_PREPARED_LOCAL_RESET_PERSONALLY_VERIFIED_20261213` → `b01f3144` |

## Race correction

| Before (`ca82d562`) | After |
|---------------------|--------|
| Drag await chart/assign only | `awaitPreparedLocalPreviewMutationBarrier(sym)` before drag POST |
| Debounced canonical sync (420ms) could run during drag | `flushScheduledCanonicalLiveSync()` coalesces pending debounce before drag |
| In-flight canonical chain / light preview GET / standalone prepare not awaited | Await `_hlmCanonicalSyncChain`, `_hlmPreviewInflight`, `registerLivePrepareInflight` |
| REAL session | Barrier **skipped** (`__HLM_REAL_SESSION_ACTIVE`) — native amend path unchanged |

Trace: `hlm_canonical_sync_debounce_flushed`, `hlm_prepared_local_mutation_barrier_ok`.

Cache: `hlm-prepared-preview-mutation-barrier-20261213`.

## Async timeline (prepared-local)

1. `hedge/assign` → chart/assign accept (rev N) → schedule debounced sync  
2. Operator drag end → **barrier**: chart/assign done → flush debounce → await sync chain → await light preview/prepare inflight  
3. `getAcceptedPreviewRevision` → drag POST with rev matching server  
4. Success → optional `scheduleCanonicalLiveSync("preview_drag")` after commit  

## Node execution (v22.12.0)

- `dashboard/tests/test_hlm_prepared_preview_revision_authority_v1.js` — 8 cases OK  
- `dashboard/tests/test_hlm_prepared_local_mutation_barrier_async_v1.js` — 7 async cases OK (assign+drag, inflight sync, debounce flush, rapid drags, delayed reject, RESET discard, REAL skip)  
- `dashboard/tests/test_hlm_prepared_drawing_overlay_authority_v1.js` — OK  
- `dashboard/tests/test_hlm_native_amend_overlay_authority_v1.js` — OK  

## Avoidable stale rollbacks

Locally initiated assign + debounced/in-flight sync **before** drag end should no longer cause revision mismatch. Remaining stale cases: legitimate external concurrent mutation, or REAL-session paths (barrier skipped by design).

## Pool

No pool subsystem files changed.

## Deployment

Not deployed. No restart, production mutations, exchange writes, or REAL arming.