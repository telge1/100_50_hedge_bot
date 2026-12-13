# HLM prepared-local preview mutation authority (PLMA) — 2026-12-13

## Limited acceptance status

**`HLM_PLMA_VM_VERIFIED_PERSONAL_BROWSER_TEST_PENDING`**

- VM queue serialization + revision accept-before-release: **verified** (`test_hlm_plma_production_queue_vm_v1.js`).
- Original-dashboard browser scenario A (P6B): **not** accepted — workflow blocked before drag (hidden PREPARE control / sync navigation). Synthetic shell evidence preserved but **not** representative.
- **No** full production browser acceptance tag. **No** deploy / restart / REAL arming.

## Baselines

| Role | SHA |
|------|-----|
| Parent (pre-PLMA) | `bac86f2aa1db975e1eba88134625af101d06b88c` |
| Frozen REAL functional baseline (unchanged) | `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` → `0bc51292` |
| Pool runtime freeze | `stable-pool-runtime-browser-verified-20261202` |

## Production runtime delta (3 files)

See `deploy_runtime_production.sha256`.

| Path | Change summary |
|------|----------------|
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | PLMA lane queue per `symbol\|live_setup_id`; wrap prepare, chart_assign, canonical_sync; epoch guard; REAL bypass when session active |
| `dashboard/static/js/research/research_charts.js` | Per-setup drag via PLMA; accept revision inside `hlmLivePreviewDragPostWithRecovery`; drop per-drawing `_hlmLivePreviewDragChainByKey` |
| `dashboard/templates/research_charts.html` | Cache token `hlm-prepared-local-preview-mutation-authority-20261213` |

## Proven fixes (code + VM)

1. **No concurrent mutation reentrancy bypass** in `runPreparedLocalPreviewMutation` (removed per-drawing chain skip; all prepared-local drags serialize on one lane per setup).
2. **Successful drag accepts revision before PLMA `mutation_complete`** via `applyAcceptedLivePreviewRevision` in `hlmLivePreviewDragPostWithRecovery` inside the queued `workFn`.
3. **One lane** key: `preparedLocalMutationLaneKey(symU, liveSetupId)`.
4. **Writers:** `canonical_sync`, `chart_assign`, operator `prepare`, `preview_drag` participate in PLMA when `preparedLocalPreviewMutationAuthorityEnabled`.
5. **No self-await deadlock:** `canonical_sync` mutations skip debounced canonical flush; `runCanonicalLiveSyncDirect` unchanged worker body.
6. **Stale-revision recovery** unchanged in drag POST catch path.
7. **RESET epoch** check at PLMA job start (`setup_reset_epoch_mismatch`).
8. **REAL / pending entry:** PLMA disabled — direct bypass to legacy paths; native amend unchanged.

## Diagnostic / test-only (not active in normal production boot)

- `window.__RESEARCH_E2E_MINIMAL_HOST` skips `research_charts.js` `boot()` — **only** when set by synthetic E2E hosts.
- `__researchE2eRegisterOperatorPane`, `__researchHandlePaneDrawingEvent`, `__researchDispatchHlmLivePreviewDrag` — inert unless called by tests.
- **Uncommitted** (excluded from this commit): cols harness, PLMA/P6B `.mjs`, synthetic HTML shell, `e2e-node/`.

## VM evidence

`vm_test_evidence.json` — POST 7→accept 8, POST 8→accept 9; queue serialization; stale reject releases lane.

## Pool integrity

`pool_integrity_note.md` — no pool algorithm / mc_load / historical pipeline edits; `research_charts.js` diff limited to HLM PLMA + asset version + E2E gate.

## Browser evidence (limitations)

| Artifact | Note |
|----------|------|
| `browser_scenario_a_only.json` | Synthetic shell — stale rev 5; not accepted |
| `browser_e2e_plma_acceptance.json` | Prior synthetic acceptance harness |
| P6B scenario A | No persisted report; blocked pre-drag |

## Recovery tags

| Tag | Points to |
|-----|-----------|
| `recovery-pre-hlm-prepared-local-preview-mutation-authority-20261213T1225Z` | `bac86f2a` |
| `HLM_PLMA_VM_VERIFIED_PERSONAL_BROWSER_TEST_PENDING_20261213` | candidate commit (this checkpoint) |