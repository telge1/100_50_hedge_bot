# Independent QA — Backend integration (P5–P8)

**Assignment basis:** `HLM_V2_PERFORMANCE_INTEGRATION_BACKEND_QA_PASSED`  
**Integration candidate:** `0c054a5a6cb52c1ebcf9f6af282dec0f70e3fffe`  
**Backend parent:** `fed940bee5fc61a47006ccadc9097fb74448a586`  
**Canonical baseline:** `deadae76f916c1b4e58b71eed90f03e1740071c1`  
**Mode:** CONTROLLED · DEV_ONLY · archive QA (no source edits by QA)

## 1. Candidate identity

Productive backend paths @ `0c054a5a` vs backend line tip `fed940be`:

| Path | Diff |
|------|------|
| `dashboard/research_charts/api.py` | **none** |
| `dashboard/research_charts/hlm_live_close_rest_bind_v1.py` | **none** |
| `dashboard/research_charts/hlm_live_rehedge_bind_v1.py` | **none** |
| `dashboard/research_charts/hlm_live_orphan_entry_recovery_v1.py` | **none** |
| `src/hlm/exchange/bybit/rest/snapshot_compose.py` | **none** |
| `src/hlm/exchange/bybit/rest/independent_read_pair.py` | **none** |
| `tests/hlm_v2/test_hlm_p5_confirmed_state_early_delivery_v1.py` | **none** |
| `tests/hlm_v2/test_hlm_p7_rest_parallelization_v1.py` | **none** |
| `dashboard/research_charts/tests/test_hlm_worker_status_event_loop_offload_v1.py` | **none** |

Backend performance implementation **fully preserved** in merge (no integration drift).

## 2. Dedicated backend regressions (pytest)

On integration archive @ `0c054a5a`:

| Suite | Result |
|-------|--------|
| `tests/hlm_v2/test_hlm_p5_confirmed_state_early_delivery_v1.py` | **4 passed** |
| `tests/hlm_v2/test_hlm_p7_rest_parallelization_v1.py` | **4 passed** |
| `test_hlm_worker_status_event_loop_offload_v1.py` | **4 passed** |
| **P5–P8 perf total** | **12 passed** |

**P6:** `NO_CHANGE_VERIFIED` (trace audit doc only — no backend code delta).

## 3. TG44-adjacent / lifecycle (selected, integration)

| Module group | Result |
|--------------|--------|
| `test_hlm_tg44_amend_fill_race_v1.py` + `test_hlm_tg44_dynamic_be_pending_intent_finalize_v1.py` + `test_hlm_tg44_partial_tp_retirement_worker_ws_v1.py` | **35 passed** |

## 4. Known baseline-class failures (unchanged, not integration defects)

**Module:** `test_hlm_p1hfld_real_hedge_dispatch_v1.py` — **11 passed, 3 failed** on candidate (same class as pre-integration frontend/backend archives):

- `test_priority_ws_duplicate_wake_no_second_hedge`
- `test_trigger_crossed_blocks_submit`
- `test_execution_fault_recorded_on_p1hfg_crash` (`MagicMock` vs `int` in accounting gate — third baseline failure; individually reproducible on candidate)

**Not repaired** in performance integration scope.

## 5. Pool smoke (backend line parity check)

Same controlled pool smoke as frontend QA (**25 passed / 15 failed** on both `deadae76` and `0c054a5a`). Confirmed on backend-only `fed940be` — failure set unchanged. **No new failures** attributable to P5–P8.

## 6. Exclusions

No exchange live tests, no production systemd, no merge to `hlm-v2`.

## Verdict

**HLM_V2_PERFORMANCE_INTEGRATION_BACKEND_QA_PASSED**