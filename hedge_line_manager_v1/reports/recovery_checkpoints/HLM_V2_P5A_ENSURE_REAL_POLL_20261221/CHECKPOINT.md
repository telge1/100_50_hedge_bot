# HLM V2 — P5A `ensureRealPoll` cadence (DEV)

- **Functional DEV baseline:** `522ca316`
- **Frozen production ref:** `c6519af4`
- **Scope:** `dashboard/static/js/research/hlm_hedge_manager_v1.js` → `ensureRealPoll` only
- **No** backend, worker systemd, or production deploy

## Change

| Parameter | Before | After | Wall-clock (unchanged where noted) |
|-----------|--------|-------|-------------------------------------|
| Light interval | 5000 ms | **1000 ms** | UI state refresh cadence 5× faster |
| Full-state divisor | 8 | **40** | **40 s** non-worker full (`40 × 1s`) |
| Pending-bind divisor | 3 | **15** | **15 s** pending bind (`15 × 1s`) |
| Worker interval | 20000 ms | **20000 ms** | **20 s** worker full |

## Verification (isolated)

- Static: `test_hlm_p5a_ensure_real_poll_cadence_v1.py`
- Request coalescing: `_realStateInFlight` on `refreshRealState` unchanged; overlay debounce `coalesced_pending` unchanged
- Drag: `isLiveDragUiLockActive` gate in `scheduleProductiveOverlayRefresh` untouched (not in `ensureRealPoll`)
- Browser drag / pre-start E2E: not run on :3000 production (operator READ_ONLY acceptance); static cadence proves wall-clock full/pending schedules match approved P5A analysis

## Tags

- Pre-change: `recovery-pre-hlm-p5a-ensure-real-poll-20261221T1615Z` → `522ca316`
- Verified: `HLM_V2_P5A_ENSURE_REAL_POLL_DEV_VERIFIED_20261221`