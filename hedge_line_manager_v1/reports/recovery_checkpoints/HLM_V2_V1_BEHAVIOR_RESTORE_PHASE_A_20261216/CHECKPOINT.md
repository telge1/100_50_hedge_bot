# HLM V2 V1 behavior restore — Phase A (drag correctness)

| Field | Value |
|-------|-------|
| Baseline | `bc6c9f066fa8215de6f015d8c13e5958bcf753a5` |
| Recovery pre-tag | `recovery-pre-hlm-v2-v1-behavior-restore-phase-a-20261216T1221Z` |
| Scope | DISARMED preview drag single-use session, full session cleanup, backend idempotent no-op |

## Changes

- `hlm_live_chart_sync_logic_v1.js`: session nonce, operator movement tracking, DISARMED dispatch/consume/clear helpers
- `research_charts.js`: drag_move updates session; DISARMED commit gate; consume-before-POST; nonce-safe cleanup on all terminal paths
- `hlm_live_preview_drag_v1.py`: idempotent DISARMED no-op; RESET epoch assert on drag; non-mutating followup assess
- `hlm_live_setup_reset_state_v1.py`: `stamp_setup_reset_epoch_on_preview` (used in transfer)
- `hlm_live_transfer_v1.py`: stamp epoch on new preview docs

## Tests

- `dashboard/static/js/research/tests/hlm_live_chart_sync_logic_v1.test.js`
- `dashboard/static/js/research/tests/hlm_live_preview_drag_dispatch_v1.test.js`
- `tests/hlm_v2/test_preview_drag_disarmed_idempotent_v1.py`
- `tests/hlm_v2/test_chart_preview_post_reset_sync_v1.py`

## Rollback

Checkout recovery tag on V2 branch; redeploy prior bytes if needed (not performed in this checkpoint).