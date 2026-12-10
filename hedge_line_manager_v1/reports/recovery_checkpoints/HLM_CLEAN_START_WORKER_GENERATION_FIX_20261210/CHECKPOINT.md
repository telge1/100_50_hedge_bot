# HLM clean-start worker trade_generation sync + full backend lifecycle

**Status:** `HLM_CLEAN_START_WORKER_GENERATION_FIX_FULL_BACKEND_LIFECYCLE_VERIFIED` (mock backend; **not deployed**)  
**Production:** `d8bd80c5` (dashboard PID `261612`)  
**Worker-gen fix commit:** `3c3a787d`  
**Evidence:** [FULL_BACKEND_LIFECYCLE_VALIDATION_EVIDENCE.md](./FULL_BACKEND_LIFECYCLE_VALIDATION_EVIDENCE.md)  
**RCA:** [research/hlm_real/HLM_REAL_POST_CLEAN_START_MULTIPLE_REGRESSION_ROOT_CAUSE_20261210.md](../../../../research/hlm_real/HLM_REAL_POST_CLEAN_START_MULTIPLE_REGRESSION_ROOT_CAUSE_20261210.md)

## Rollback tags

| Tag | Points to |
|-----|-----------|
| `recovery-pre-hlm-clean-start-worker-gen-sync-20261210T1905Z` | `d8bd80c5` (pre worker-gen fix deploy baseline) |
| `recovery-hlm-clean-start-worker-gen-fix-20261210T1910Z` | `3c3a787d` |
| `recovery-pre-hlm-full-backend-lifecycle-validation-20261210T1906Z` | `fa9d690e` |
| `recovery-pre-hlm-clean-start-exit-state-realign-20261210T2000Z` | `fa9d690e` |
| `recovery-hlm-clean-start-worker-gen-full-backend-lifecycle-verified-20261210T2015Z` | post-validation commit (see remote) |

## Changes in validation scope

1. **Worker generation** (`3c3a787d`): sync worker before new entry; clean start passes executor; coordinator guard for false initial TP completion.
2. **Full lifecycle tests:** Scenario B steps 14–20 + terminal flat; Scenario F three consecutive trades.
3. **Exit state realign:** `realign_exit_state_for_automatic_clean_start` on automatic clean start so trade 2+ initial TP is not blocked by prior `dynamic_exits_armed` persistence.

## Validation command

```bash
.venv/bin/python -m pytest \
  dashboard/research_charts/tests/test_hlm_clean_start_worker_generation_full_backend_lifecycle_v1.py \
  dashboard/research_charts/tests/test_hlm_real_clean_start_three_trades_v1.py \
  dashboard/research_charts/tests/test_hlm_worker_trade_generation_reset_v1.py \
  dashboard/research_charts/tests/test_hlm_tg8_real_be_execution_path_v1.py \
  dashboard/research_charts/tests/test_hlm_live_real_dynamic_be_exit_lifecycle_v1.py \
  dashboard/research_charts/tests/test_hlm_real_order_identity_and_initial_tp_fix_v1.py -q
```

**Last run:** 40 passed (lifecycle 6 + clean-start 7 + worker reset + regression 26).

## Deploy

Requires explicit operator authorization; no `:3000` restart in this checkpoint.