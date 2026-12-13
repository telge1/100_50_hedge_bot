# HLM post–RESET first chart assign bootstrap (2026-12-13)

## Scope

Fix prepared-local pre-START `live/real/chart/assign` when live preview was discarded by RESET SETUP.

**Frozen RESET acceptance (unchanged semantics):** tag `HLM_V1_PREPARED_LOCAL_RESET_PERSONALLY_VERIFIED_20261213` → `b01f3144259cdeb9867f691337c560e12d786fb8`.

## Reproduced failure

1. RESET deletes preview (`delete_preview`).
2. `hedge/assign` persists drawing metadata (200).
3. `chart/assign` called immediately → `HlmHedgeValidationError("no live preview")` → HTTP 400 `hlm_live_validation`.
4. Later `preview/prepare` + sync creates preview (operator-visible lag / failed canonical sync).

Production evidence: 2026-12-13T08:55:23Z RESET, 08:56:35Z hedge_open_50 assign, 08:56:36Z chart/assign 400.

## Correction

- Record `setup_reset_epoch` + preserved operator prefs on RESET (`record_setup_reset_state`).
- `real_chart_assign`: `serialized_setup` lock; if preview missing, idempotent `live_prepare` bootstrap (canonical path, no second init implementation); then existing `merge_drawing_assign_into_preview`.
- Reject stale `setup_reset_epoch` on chart assign after a newer RESET.
- Frontend: chart assign POST carries `buildLivePreparePayload` fields + `setup_reset_epoch`.

## Changed runtime paths

| Path | Role |
|------|------|
| `dashboard/research_charts/hlm_live_setup_reset_state_v1.py` | RESET epoch + preserved prefs authority |
| `dashboard/research_charts/hlm_live_real_chart_sync_v1.py` | Bootstrap + serialization |
| `dashboard/research_charts/hlm_safe_reset_setup_v1.py` | Persist reset state (gate unchanged) |
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | Chart assign payload |

## Not changed

- `hlm_safe_reset_setup_v1` gate profiles / prepared-local RESET logic (except state recording).
- Pool / `research_charts.js` canvas pipeline (SHA256 unchanged vs integration HEAD).
- REAL execution, WS, accounting, position authority.

## Focused tests

`dashboard/research_charts/tests/test_hlm_post_reset_chart_assign_v1.py` (5 cases): reproduce merge failure, bootstrap, role sequence, stale epoch, concurrent init.

## Deployment

**Not deployed.** Candidate commit on `feature/hlm-unified-direction-integration-v1` only.