# Legacy → target migration map (controlled)

| Legacy path | Target path | Phase | Runtime impact |
|-------------|-------------|-------|----------------|
| `hlm_live_exchange_bundle_v1` + readonly/OM reads | V2 REST + dashboard transport | **Phase 2 exchange dev accepted** (`PHASE_2_EXCHANGE_DEVELOPMENT_ACCEPTANCE.md`) | `HLM_V2_BYBIT_REST_PORT`; production blocked — see acceptance doc P1–P3 |
| `hlm_worker_ws_v1` + `hlm_private_ws_service_v1` | `websocket/private/` + `reconciliation/` + `rest/snapshot_recovery_port.py` | **Phase 2 exchange dev accepted** | Harness default OFF; `execution.linear` still legacy (P4–P5) |
| `hlm_instrument_precision_v1` last price + chart pool WS | `websocket/public/` + REST ticker adapter | **Phase 2 exchange dev accepted** | No new WS; freshness policy P6 |
| `hlm_central_state_snapshot_v1.py` | `src/hlm/core/state_machine/` + `reconciliation/integrated_central_state.py` | **5b.1 physical migration dev verified** | V2 authoritative body; legacy module re-exports; worker `PYTHONPATH` cutover pending |
| `hlm_trade_coordinator_v1.py` | `src/hlm/core/trading_manager/` + `execution/integrated_trading_pipeline.py` + isolated worker hook | **3e.4 trading manager safety closure accepted** | Ambiguous-ack gate, multi-cycle keys, BE/trigger/entry mappings |
| `hlm_combined_be_v1.py` | `src/hlm/strategy/break_even/` | **1b.1 done** | Legacy bridge imports modular calculator |
| `hlm_hedge_targets_v1.py` (F1 + `round_qty` + G1) | `src/hlm/strategy/hedge/` | **1b.2 + 1b.7 done** | Snapshot/ratio/lock helpers remain in legacy bridge |
| `hlm_hedge_targets_v1.py` (F2 `partial_close_25_qty`) | `src/hlm/strategy/partial_tp/` | **1b.3 done** | Re-export bridge only |
| `hlm_hedge_targets_v1.py` (F4 `re_hedge_target_qty`) + `hlm_live_rehedge_qty_v1.py` (dynamic open/amend math) | `src/hlm/strategy/rehedge/` | **1b.4 done** | Pending TP / open-order aggregation stays in live wrapper |
| `hlm_live_close_rest_offset_v1.py` + qty portion of `hlm_live_close_rest_execution_v1.py` | `src/hlm/strategy/close_rest/` | **1b.5 done** | Baseline `599d08ef` math only; lifecycle/execution gates unchanged |
| `hlm_live_qty_state_v1` (entry branches) + entry validation/limit in prepare | `src/hlm/strategy/entry/` | **1b.6 done** | Operator qty + tick limit; execution/prepare gates unchanged |
| `hlm_exchange_write_guard_v1` + `hlm_live_p6_real_gate_v1` + coordinator + ownership | `src/hlm/safety/` (`evaluate_central_execution_safety`) | **3a.3 central safety dev verified** | Legacy guards still authoritative; V2 evaluates injected snapshots only |
| `hlm_live_order_terminal_v1` + entry terminal + post-fill + flat reconcile | `src/hlm/reconciliation/` (`CentralReconciliationEvaluator` + isolated harness integration) | **3b.4 central reconciliation integration dev verified** | Evidence-only; targeted REST history in harness; legacy terminal polling + worker authoritative |
| `hlm_position_authority_v1.py` + integration + contract | `src/hlm/positions/` + `reconciliation/position_authority_bridge.py` | **3b.2 WS REST → PA isolated integration dev verified** | Production `_CONFIRMED_STORE` unchanged; harness-only cutover |
| `hlm_setup_ledger_v1.py` + worker accounting replay | `src/hlm/accounting/` + `core/fee_policy.py` | **3c.1 central accounting foundation dev verified** | Legacy bridge; conservative fee policy; no persistence cutover |
| Worker `ledger_*.json` + `PersistedExecDedupe` | `src/hlm/persistence/` (isolated port) | **3c.2 accounting persistence recovery dev verified** | Single atomic test artifact; production split files unchanged |
| `hlm_live_real_store_v1` | `src/hlm/persistence/` (future session port) | 3+ | No REAL session cutover in 3c.2 |
| `hlm_live_real_execution_v1.py` | `src/hlm/execution/` + `src/hlm/safety/` | **Phase 3a execution dev accepted** (`PHASE_3A_EXECUTION_DEVELOPMENT_ACCEPTANCE.md`) | Executor cutover later; fingerprint + dedup guard + order-id ownership |
| `hlm_live_real_store_v1.py` | `src/hlm/persistence/` | 3 | Sole `save_real_session` |
| `hlm_live_preview_sync_v1.py` | `src/hlm/preview/` | 5 | Remove session writes |
| `hlm_live_preview_line_lifecycle_v1` + `hlm_live_preview_strategy_editable_v1` | `src/hlm/chart/` (read contracts) + future preview port | **4a.1 foundation dev verified** | Legacy still writes `action_lines`; V2 read-only compose |
| `hlm_live_real_chart_sync_v1` + `hlm_live_real_chart_order_adapter_v1` | `src/hlm/chart/` | **4a.3 execution sync dev verified** | `ChartLineExecutionSynchronizer` + pipeline `dispatch_chart_line_*`; production sync unchanged |
| `hlm_safe_reset_setup_v1` (preview discard) | `src/hlm/chart/reset.py` | **4a.3 RESET routing dev verified** | Chart gates/fields; legacy still owns drawings/SIM/archive |
| Worker / WS confirmed fills → chart lines | `src/hlm/chart/lifecycle_sync.py` | **4a.4 automatic lifecycle dev verified** | Harness `ConfirmedFillEvent`; production worker not cut over |
| `hlm_direction_config_v1.py` (+ WS contract) | `src/hlm/core/direction/` | **direction foundation dev verified** | Pure profiles/triggers; legacy consumers unchanged |
| `hlm_central_state_snapshot_v1` (S0–S10, direction-aware) | `src/hlm/core/state_machine/` | **5b.1** | Authoritative `snapshot_derive` + `lifecycle_merge`; no LEG-003 bridge |
| `hlm_trade_coordinator_v1` (direction gates) | `src/hlm/core/trading_manager/` | 2+ | `short_primary_*` allowlists |
| Short-primary mock suites (`test_hlm_short_primary_s*`) | V2 mirrored unit tests per strategy module | **strategy parity final accepted** | `emergency_hedge_gap_qty`, `test_strategy_direction_parity.py`, legacy gates require `POOLS_OB_DELTA_BOT_ROOT` on V2 worktree |

No duplicate permanent implementations — bridges are deleted after cutover per phase.