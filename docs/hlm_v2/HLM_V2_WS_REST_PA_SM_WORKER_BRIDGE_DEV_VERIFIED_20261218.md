# HLM V2 WS→REST→PA/SM worker bridge — dev verified

**Status:** `HLM_V2_WS_REST_PA_SM_WORKER_BRIDGE_DEV_VERIFIED`  
**Date:** 2026-12-18  
**Branch:** `feature/hlm-v2-ws-rest-worker-bridge-v1` (isolation worktree; **not** merged to `hlm-v2`)  
**Basis:** canonical `hlm-v2` @ `a8bffea9` + cherry-pick handoff `818c1bc8` → `24ff79fe` + worker bridge commit  
**Feature flag:** `HLM_V2_ISOLATED_PRIVATE_WS_WORKER` — default **OFF**

## Scope

- Reuse productive private WS (`order.linear` / `position.linear`) — **no** second socket.
- Per tick: WS→REST confirmation via `WsRestConfirmationCoordinator` + `SnapshotComposeRestRecoveryPort`.
- **Single** open-order source for coordinator/P1HF when confirmation succeeds (`ws_rest_confirmed_compose`).
- Legacy position authority (`update_position_authority_from_reconcile`) and in-session SM derive (`build_central_state_snapshot` with confirmed open orders).
- **No** `apply_central_state_snapshot_dual_write`, no parallel stores, no production cutover.

## Key paths

| Role | Path |
|------|------|
| Bridge | `dashboard/research_charts/hlm_v2_ws_rest_confirmation_bridge_v1.py` |
| Worker tick hook | `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py` |
| Isolated harness (handoff) | `src/hlm/reconciliation/isolated_private_ws_worker.py` |

## W0 lineage

- Preserved verified checkpoint: `818c1bc8` on `feature/hlm-v2-component-integration-v1` (unchanged).
- New integration branch from `a8bffea9` with cherry-pick `818c1bc8` only (no full branch merge).
- `tests/hlm_v2/` support tree restored from `818c1bc8` for handoff and WS/REST integration tests.

## Regression (local, mock)

```bash
export HLM_FORBID_LIVE_EXCHANGE_WRITES=1 HLM_TEST_ALLOW_EXCHANGE_MOCK=1
PYTHONPATH="src:$PWD/dashboard:$PWD" python3 -m pytest -q \
  tests/hlm_v2/test_isolated_ws_rest_pa_sm_handoff_v1.py \
  tests/hlm_v2/test_reconciliation_isolated_private_ws_worker_integration.py \
  tests/hlm_v2/test_reconciliation_ws_rest_confirmation.py \
  tests/hlm_v2/test_position_authority_ws_rest_integration.py \
  tests/hlm_v2/test_central_reconciliation_ws_rest_integration.py \
  dashboard/research_charts/tests/test_hlm_v2_ws_rest_worker_bridge_v1.py
```

**Result:** 46 passed (assignment run).

## Exclusions

- No merge/deploy to production `hlm-v2` listener.
- No REAL cutover; flag remains OFF in production env.