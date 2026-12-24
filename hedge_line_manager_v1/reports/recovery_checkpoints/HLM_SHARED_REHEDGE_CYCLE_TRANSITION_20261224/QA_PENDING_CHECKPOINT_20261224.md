# QA_PENDING — SHORT shared execution binding candidate

**Mode:** CONTROLLED / APPROVED_FUNCTIONAL_FINALIZATION / DEV_ONLY  
**Branch:** `dev/hlm-v2-shared-rehedge-cycle-transition-20261224`  
**Parent HEAD:** `b2064a19956adfa138d90db1deed7a8e03aa8e4e`  
**LONG reference (unchanged prod):** TG60 `4b670573`  
**Baseline scope:** R25 `5bd9ba41` · R26 close-rest `e2c53c44`

## Candidate contents (production)

| Area | Files |
|------|--------|
| P1 Hedge-open safety | `hlm_live_real_session_v1.py` |
| P2 Re-hedge bind | `hlm_live_rehedge_bind_v1.py`, `hlm_live_rehedge_execution_v1.py` |
| P3 / R26 Close-rest | `hlm_live_close_rest_{order_resolve,bind,execution}_v1.py` |
| Partial-TP bind | `hlm_live_partial_tp_{order_resolve,bind}_v1.py` |
| Shared cycle (prior commit on branch) | `hlm_live_rehedge_coordination_v1.py` @ HEAD |

## Logical order identity (actual state, no speculative change)

- `process_automatic_rehedge_v1` calls `apply_order_link_to_prepared_order` before submit (`hlm_live_rehedge_execution_v1.py`).
- `apply_order_link_to_prepared_order` calls `persist_logical_order_identity` when `session_doc` is provided (`hlm_logical_order_link_v1.py`) — **unchanged in this candidate**; no speculative identity changes.
- Coordinator cycle credit on HEAD still requires filled-order evidence and matching identity row at credit time.

## Minimal verification (this candidate)

```bash
export PYTHONPATH="src:$PWD/dashboard:$PWD" HLM_ALLOW_STATE_WRITES=1 \
  HLM_TEST_ALLOW_EXCHANGE_MOCK=1 HLM_FORBID_LIVE_EXCHANGE_WRITES=1 \
  HLM_REHEDGE_EXECUTION_ENABLED=1 HLM_HEDGE_EXECUTION_ENABLED=1 \
  HLM_LIVE_REAL_WRITES=1 HLM_LIVE_USER_REAL_ARMED=1
pytest dashboard/research_charts/tests/test_hlm_rehedge_authoritative_binding_persist_v1.py \
  dashboard/research_charts/tests/test_hlm_automatic_close_rest_v1.py \
  dashboard/research_charts/tests/test_hlm_partial_tp_native_amend_v1.py \
  dashboard/research_charts/tests/test_hlm_dynamic_rehedge_v1.py -q
```

**Not run / not claimed:** Phase3 two-cycle suite; R25 273 groupwise (Gate E waiver — see `GATE_E_WAIVER_PHASE3_20261224.md`).

## Known test debt (not in commit)

- `test_hlm_rehedge_after_tp_ack_staging_v1.py` — collection error `CONFIRMED_ACTIVE` import (worktree drift); **no sachfremde fix** in this candidate.

## Excluded from commit

- `test_hlm_phase3_shared_rehedge_two_cycle_parity_v1.py` (WIP harness; preserved in `recovery_worktree_snapshot_20261224T2107Z.tar.gz`).

## Acceptance path

Controlled isolated testnet/REAL + existing logs; **not** DEV_VERIFIED. SHORT_START blocker remains.