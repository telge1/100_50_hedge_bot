# HLM_UNIFIED_HEDGE_CANCEL_AUTHORIZATION_P2C_INTEGRITY_VERIFIED

**Zielstatus:** `HLM_UNIFIED_HEDGE_CANCEL_AUTHORIZATION_P2C_INTEGRITY_VERIFIED`  
**Branch:** `feature/hlm-state-machine-p2`  
**Basis:** P2C Candidate `91be73de`  
**Regression:** **324 passed** (315 Baseline + 9 Integrity-Tests), 13 deselected  
**Deploy:** Nicht freigegeben — Integritätspass nur Entwicklungs-Checkpoint

---

## Integrity-Anforderungen → Umsetzung

| # | Anforderung | Umsetzung |
|---|-------------|-----------|
| 1 | Mathematisch korrekte Full-Exit bei Entry-/Exit-Teilfills | `hlm_long_exit_evidence_v1`: `entry_qty_total` + `exit_qty_total`, `reference_long_qty = max(entry, max long_before)`; WS Entry Buy idx=1 (`record_ws_long_entry_fill`) |
| 2 | Produktive REST-Recovery | `order_manager.fetch_execution_list` (`/v5/execution/list`); `hlm_long_exit_rest_recovery_v1` + `HlmLiveRealExecutor.recover_long_exit_evidence_for_hlm` (Order History + Execution List) |
| 3 | WS-Evidence mit Exec-IDs, Timestamps, Generation | Worker: `exec_id`, `observation_timestamp` aus `exec_time`, `trade_generation` via `resolve_trade_generation_for_live_setup`; Summary `exec_ids` |
| 4 | Auth an Order-ID, Position Authority, Exit-Evidence | `AUTH_VERSION=p2c_integrity_v1`; Token mit `authorized_order_ids`, `exit_evidence_exec_ids`, `position_authority_snapshot_timestamp`; Write-Boundary validiert gegen `cancel_plan` |
| 5 | Produktiver Datenfluss Re-Hedge-Coordination | `process_rehedge_coordination_tick_v1`: `reconcile_positions` → `update_position_authority_from_reconcile` → Policy → Batch |
| 6 | Integrationstests Integrity-Prompt | `test_hlm_hedge_cancel_authorization_p2c_integrity_v1.py` (F, L, M, N, REST, Multi-Fill, Binding) |
| 7 | Regression 315+ erhalten | Bundle **324 passed** |

---

## Geänderte / neue Dateien

- `dashboard/research_charts/hlm_long_exit_evidence_v1.py`
- `dashboard/research_charts/hlm_long_exit_rest_recovery_v1.py` (**neu**)
- `dashboard/research_charts/hlm_hedge_cancel_authorization_v1.py`
- `dashboard/research_charts/hlm_hedge_open_cancel_v1.py`
- `dashboard/research_charts/hlm_worker_engine_v1.py`
- `dashboard/research_charts/hlm_live_rehedge_coordination_v1.py`
- `dashboard/research_charts/hlm_live_real_execution_v1.py`
- `dashboard/research_charts/hlm_hedge_execution_v1.py`
- `dashboard/research_charts/hlm_execution_trace_v1.py`
- `fixed_cycle_hedge_bot/order_manager.py` (`fetch_execution_list`)
- `dashboard/research_charts/tests/test_hlm_hedge_cancel_authorization_p2c_integrity_v1.py` (**neu**)
- `hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh`

---

## Commit SHA

**`ec953fc1`** — `feature/hlm-state-machine-p2` (gepusht)