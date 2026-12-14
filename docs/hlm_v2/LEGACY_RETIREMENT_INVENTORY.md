# HLM Modular V2 — legacy retirement inventory

Living register of legacy modules, bridges, and duplicate candidates. Update in the same commit as migration or retirement work.

**Policy:** [LEGACY_RETIREMENT_POLICY.md](LEGACY_RETIREMENT_POLICY.md)

## Status values

| Status | Meaning |
|--------|---------|
| `planned` | Target path known; no modular body yet |
| `extracted_bridge` | Modular authoritative; legacy thin wrapper remains |
| `callers_migrating` | Some importers switched to `hlm.*` |
| `retirement_pending` | Zero duplicate body; awaiting removal commit |
| `retired` | Legacy path removed or archived; replacement only |
| `archive_only` | Not runtime; checkpoint or historical reference |

## Inventory

| ID | File / component | Current responsibility | Active callers (summary) | Replacement component | Migration status | Removal prerequisites | Verification evidence | Retirement commit |
|----|------------------|------------------------|--------------------------|------------------------|------------------|----------------------|-------------------------|-------------------|
| LEG-001 | `dashboard/research_charts/hlm_combined_be_v1.py` | Legacy import path; type adapter + `sys.path` bootstrap to `src/hlm` | Many `hlm_*` modules and tests import `compute_combined_be` / primitives; `hlm_expected_exit_pnl_v1` uses `_FC`, `_ZERO` | `src/hlm/strategy/break_even/` | `extracted_bridge` | All callers import `hlm.strategy.break_even`; production `PYTHONPATH` or packaging includes `src`; private constants moved or re-exported from modular API; `test_hlm_p5a_combined_be_v1.py` green | Checkpoint `HLM_MODULAR_V2_PHASE1B1_BREAK_EVEN_20261213`; `tests/hlm_v2/test_break_even_calculator.py` (7); P5A + mandatory gates PASS on V2 and `599d08ef` | — |
| LEG-002 | `dashboard/research_charts/hlm_central_state_snapshot_v1.py` (+ `hlm_hedge_lifecycle_v1` merge shim) | Import-path shim; body in `src/hlm/core/state_machine/` | Worker dual-write, chart sync, coordinator views | `src/hlm/core/state_machine/snapshot_derive.py`, `lifecycle_merge.py` | `extracted_bridge` | Direct `hlm.core.state_machine` imports at worker/runtime cutover; shim removal after byte-deploy | Phase 5b.1, `test_central_state_machine_*`, `test_state_machine_equivalence.py` | — |
| LEG-003 | — | **Retired** (Phase 5b.1) | — | `src/hlm/core/state_machine/` | `retired` | — | `HLM_MODULAR_V2_PHASE5B1_STATE_MACHINE_PHYSICAL_MIGRATION_DEV_VERIFIED` | — |
| LEG-004 | — | **Retired** (Phase 5b.2): `legacy_coordinator_bridge.py` removed | — | `src/hlm/core/trading_manager/coordinator_evaluate.py` + `decide.py` / `coordinator_facade.py` | `retired` | — | `HLM_MODULAR_V2_PHASE5B2_TRADING_MANAGER_PHYSICAL_MIGRATION_DEV_VERIFIED`, `test_central_trading_manager_foundation.py`, architecture import graph | — |
| LEG-005 | `dashboard/research_charts/hlm_trade_coordinator_v1.py` | Import-path shim: wires `coordinator_runtime_ports` + observability eval wrapper; body in V2 | Worker, autonomous paths, separation tests | `src/hlm/core/trading_manager/` (`coordinator_evaluate`, `coordinator_pending_intent`, `coordinator_write_authorization`, `coordinator_shadow_p1hfg`, `coordinator_runtime_ports`) | `extracted_bridge` | Remove `hlm_hedge_schema_v1` `ImportError` fallback for `HlmHedgeValidationError`; require `src` on production PYTHONPATH; REAL cutover: default `HLM_TRADE_COORDINATOR_ENFORCEMENT=1` at worker/runtime | Phase 5b.3, P5/P6E regressions, mandatory legacy gates | — |
| LEG-006 | `dashboard/research_charts/hlm_live_real_execution_v1.py` | Exchange write egress (authoritative) | Execution chain across live REAL | `src/hlm/execution/` + `src/hlm/safety/` | `callers_migrating` | Phase 3a dev accepted; live guard wiring + order-id registry at cutover | `PHASE_3A_*`, `test_execution_safety_finalization.py` | production executor swap |
| LEG-025 | `hlm_exchange_write_guard_v1` + `hlm_live_p6_real_gate_v1` + coordinator + `hlm_order_ownership_v1` | REAL/write/coordinator/link guards | All REAL submits | `src/hlm/safety/` (injected snapshots) | `extracted_bridge` | 3a.3 boundary; legacy remains source of truth until cutover | `SAFETY_INTERFACE_OWNERSHIP.md`, `test_safety_execution_authorization.py` | wire live guard readers at executor boundary |
| LEG-007 | `dashboard/research_charts/hlm_live_real_store_v1.py` | `save_real_session` persistence | Live store callers per baseline JSON | `src/hlm/persistence/` | `planned` | Writer inventory unchanged or reduced with intent | `persistence_writers_baseline.json` test | — |
| LEG-008 | `dashboard/research_charts/hlm_live_preview_sync_v1.py` | Preview sync (session writes) | Chart / preview paths | `src/hlm/preview/` + `src/hlm/chart/` contracts | `planned` | Session writes removed from preview path per phase 5 map; 4a.1 read model only | Preview regression subset + `test_central_chart_line_manager_foundation.py` | — |
| LEG-030 | `hlm_live_preview_line_lifecycle_v1`, `hlm_live_preview_strategy_editable_v1`, `hlm_live_real_chart_sync_v1`, `hlm_live_real_chart_order_adapter_v1` | Preview `action_lines`, chart submit/cancel, `order_map` | Chart UI, REAL sync, worker-adjacent paths | `src/hlm/chart/` (`Writer` + `ChartLineExecutionSynchronizer`) | `callers_migrating` | 4a.3 harness sync; production writers unchanged | `PHASE_4A3_*`, `test_chart_line_execution_synchronization.py` | production chart sync cutover |
| LEG-031 | `hlm_safe_reset_setup_v1` / `live_safe_reset_setup` | RESET SETUP flat-gated preview discard | Dashboard RESET button | `src/hlm/chart/reset.py` | `callers_migrating` | V2 owns line/preview reset contract; legacy owns drawings/SIM/archive | `test_chart_line_reset_setup.py`, `test_hlm_safe_reset_setup_v1.py` (legacy) | orchestration wire at cutover |
| LEG-032 | Worker fill handlers → preview `action_lines` / automatic Close Rest bind | Post-fill chart projections | Worker bridge (opt-in env), drag/prepare/reset API | `src/hlm/chart/lifecycle_sync.py` + `dashboard_api_bridge.py` | `callers_migrating` | `HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION=1` fake-exchange path | `test_chart_line_automatic_lifecycle_sync.py`, `test_dashboard_chart_api_integration.py` | production worker default OFF |
| LEG-011 | `hlm_hedge_targets_v1.partial_close_25_qty` re-export | F2 via `hlm.strategy.partial_tp` | Same as LEG-010 callers | `src/hlm/strategy/partial_tp/` | `extracted_bridge` | Direct `hlm.strategy.partial_tp` imports | Phase 1b.3 checkpoint + `test_partial_tp_calculator.py` | — |
| LEG-012 | `hlm_hedge_targets_v1.re_hedge_target_qty` re-export | F4 via `hlm.strategy.rehedge` | `hlm_manual_sim_lab_v1`, `hlm_live_qty_state_v1`, matrix tests | `src/hlm/strategy/rehedge/` | `extracted_bridge` | Direct modular F4 imports | Phase 1b.4 + `test_rehedge_calculator.py` | — |
| LEG-013 | `hlm_live_rehedge_qty_v1` open/amend qty wrappers | Delegates to `compute_initial/required_rehedge_qty`; keeps pending TP + open-order aggregation | Re-hedge execution, coordination, dynamic tests | `src/hlm/strategy/rehedge/` | `extracted_bridge` | Orchestration imports modular inputs; lifecycle dict helpers remain until phase 2+ | `test_hlm_dynamic_rehedge_v1.py`, coordinator same-tick gates | — |
| LEG-014 | `hlm_live_close_rest_offset_v1.py` | Bridge: modular offset/trigger + preview/chart hedge-open resolution | Offset tests, execution, UI status | `src/hlm/strategy/close_rest/` | `extracted_bridge` | Direct `hlm.strategy.close_rest` for math; instrument meta at boundary | Phase 1b.5 + `test_close_rest_calculator.py` + `test_hlm_close_rest_offset_v1.py` | — |
| LEG-015 | `hlm_live_close_rest_execution_v1.py` (qty slice) | Delegates eligibility + order qty to modular | Automatic close rest tests | `src/hlm/strategy/close_rest/` | `extracted_bridge` | Full execution path migrates later | `test_hlm_automatic_close_rest_v1.py`, partial TP fill gate | — |
| LEG-016 | `hlm_live_qty_state_v1` entry branches | Delegates main_long/short open qty | Order prepare, P3 | `src/hlm/strategy/entry/` | `extracted_bridge` | Full `resolve_action_qty` migrates later | `test_entry_calculator.py`, `test_hlm_p1hc_entry_only_preparation_v1.py` | — |
| LEG-017 | `hlm_live_entry_preparation_v1.validate_entry_config` | Strategy validation modular; preview gates local | Entry-only prepare | `src/hlm/strategy/entry/` | `extracted_bridge` | Lifecycle gates in orchestration layer | entry preparation tests | — |
| LEG-018 | `hlm_live_conditional_prepare_v1` entry limit/qty format | `_validate_trigger` + `_format_entry_qty` | REAL-TEST-03, limit prepare | `src/hlm/strategy/entry/` | `extracted_bridge` | Order-link assembly stays legacy | `test_hlm_real_test_03_v1.py` | — |
| LEG-010 | `dashboard/research_charts/hlm_hedge_targets_v1.py` | Legacy import path; snapshot/ratio/lock helpers; re-exports F1/F2/F4/G1 + `round_qty` | `hlm_hedge_lifecycle_v1`, `hlm_emergency_v1`, coordinator, many live modules | `src/hlm/strategy/hedge/` + `partial_tp/` + `rehedge/` | `extracted_bridge` | Callers use `hlm.strategy.*`; only snapshot helpers remain local | Phase 1b.2–1b.7 checkpoints | — |
| LEG-019 | `hlm_live_exchange_bundle_v1` + readonly/OM + parsers | Preview bundle; history OM | bundle, readiness, recovery | V2 REST + cutover/transport bridges | `callers_migrating` | Phase 2 exchange **dev accepted**; production blocked (pagination, readiness, cache) | `PHASE_2A1`–`2A8`, `PHASE_2_EXCHANGE_DEVELOPMENT_ACCEPTANCE.md` | shared `build_readiness`; transport pagination; prod flag |
| LEG-020 | `hlm_worker_ws_v1` + `hlm_private_ws_service_v1` + readiness | Private WS owner, reconnect, REST resync, **execution topics** | autonomous worker, REAL chain | `websocket/private` + `reconciliation` + `SnapshotComposeRestRecoveryPort` | `callers_migrating` | Phase 2 exchange **dev accepted**; worker cutover + execution WS still legacy | `PHASE_2B1`–`2B6`, `PHASE_2_EXCHANGE_DEVELOPMENT_ACCEPTANCE.md` | production worker arm; preview coalesce bypass |
| LEG-021 | `hlm_ws_position_normalize_v1` + `hlm_ws_order_normalize_v1` | WS row parsers | worker engine, authority | V2 `position_events` / `order_events` | `callers_migrating` | Overlap equivalence tested; legacy authoritative in production | `PHASE_2B2` | switch worker imports |
| LEG-024 | `hlm_instrument_precision_v1` public ticker + chart pool price streams | Last/mark reference, pool publishers | bundle, preflight, charts | `websocket/public` `RestTickerPublicMarketPriceAdapter` | `extracted_bridge` | Phase 2 exchange **dev accepted**; prod freshness policy open | `PHASE_2B7`, `PHASE_2_EXCHANGE_DEVELOPMENT_ACCEPTANCE.md` | consumer cutover; no pool WS duplication |
| LEG-022 | `hlm_direction_config_v1` + `hlm_direction_ws_contract_v1` | Profiles, triggers, WS idx mapping | prepare, coordinator, worker gates | `src/hlm/core/direction/` | `extracted_bridge` | Pure profile extracted; session/REAL gates remain legacy | `test_direction_foundation.py` | consumer cutover; no bridge delete until callers migrated |
| LEG-023 | Strategy qty bridges (`hlm_live_qty_state_v1`, hedge_targets) | Entry/hedge/rehedge/close REST dispatch; G1 `emergency_hedge_qty` bridge | live modules | `src/hlm/strategy/*` + `core/direction` | `callers_migrating` | Calculator parity; `resolve_main_open_qty`, `for_primary_side`, `emergency_hedge_gap_qty` | `test_strategy_direction_parity.py`, G1 baseline oracle | live wrapper + direction-aware G1 dispatch |
| LEG-026 | `hlm_position_authority_v1.py` | Import-path shim; canonical store in `hlm.positions.confirmed_store` | reconcile paths, hedge probes, worker, flat reconcile | `src/hlm/positions/` (`confirmed_runtime`, `rest_apply`, `hint_apply`, `authority`) | `extracted_bridge` | Worker/integration cutover to `hlm.positions` imports; trace port wired at shim; `stage_pending=False` REAL safety review (coordinator) | Phase 5b.4, `test_position_authority_legacy_parity.py`, WS/REST integration tests | — |
| LEG-027 | `hlm_live_order_terminal_v1` + entry/post-fill/flat reconcile | Terminal + post-fill reconcile (authoritative) | executor, worker, session | `src/hlm/reconciliation/evaluate.py` + `integrated_reconcile_bridge.py` | `callers_migrating` | 3b.4 harness integration (isolated) | `PHASE_3B4_CENTRAL_RECONCILIATION_INTEGRATION_VERIFICATION.md`, `test_central_reconciliation_ws_rest_integration.py` | production worker wiring |
| LEG-028 | `hlm_setup_ledger_v1.py` | Worker/sim fill ledger, fees, realized gross | `hlm_worker_engine_v1`, TG20/TG21 | `src/hlm/accounting/` + `hlm_setup_ledger_v1` bridge | `extracted_bridge` | 3c.1 modular body + `FEE_POLICY.md` | `PHASE_3C1_*`, `test_central_accounting_foundation.py`, `test_fee_policy.py` | worker import cutover |
| LEG-029 | `hlm_worker_engine_v1` ledger persist + `PersistedExecDedupe` | On-disk fills + exec markers | worker engine | `src/hlm/persistence/` | `callers_migrating` | 3c.2 isolated atomic document + recovery | `PHASE_3C2_*`, `test_accounting_persistence_recovery.py` | production worker path |

## Duplicate implementation candidates

Rows to watch—**must not** reach `retired` on the modular side while a full legacy body still exists.

| ID | Candidate A | Candidate B | Owner decision |
|----|-------------|-------------|----------------|
| DUP-001 | `hlm_combined_be_v1.py` (bridge) | `strategy/break_even/calculator.py` | **Resolved:** calculator authoritative; bridge only (LEG-001) |
| DUP-002 | `hlm_hedge_targets_v1.py` F1 body (removed) | `strategy/hedge/calculator.py` | **Resolved:** F1 + `round_qty` modular (LEG-010) |
| DUP-007 | `hlm_hedge_targets_v1.py` G1 body (removed) | `strategy/hedge/calculator.py` | **Resolved:** G1 modular Phase 1b.7 |
| DUP-003 | `hlm_hedge_targets_v1.py` F2 body (removed) | `strategy/partial_tp/calculator.py` | **Resolved:** F2 modular; legacy re-exports (LEG-011) |
| DUP-004 | `hlm_hedge_targets_v1.py` F4 body (removed) | `strategy/rehedge/calculator.py` | **Resolved:** F4 + dynamic qty math modular (LEG-012/013) |
| DUP-005 | `hlm_live_close_rest_offset_v1.py` calc bodies (removed) | `strategy/close_rest/calculator.py` | **Resolved:** baseline math modular (LEG-014/015) |
| DUP-006 | entry qty/limit bodies in qty_state + prepare | `strategy/entry/calculator.py` | **Resolved:** LEG-016–018 |
| DUP-008 | `hlm_position_authority_v1` REST ingest body | `positions/rest_apply.py` + `reconcile_normalize.py` | **Open:** modular authoritative for new code only until cutover (LEG-026); legacy store remains production |
| DUP-009 | Legacy order terminal classify / dedup loops | `reconciliation/order_state.py` + `execution_identity.py` | **Open:** state labels shared; legacy polling remains production (LEG-027) |
| DUP-010 | `hlm_setup_ledger_v1` (bridge) | `accounting/ledger.py` | **Resolved:** ledger authoritative; bridge re-exports (LEG-028) |

## How to add a row

1. Assign next `LEG-###` ID.
2. Fill all columns; link checkpoint path in verification column when available.
3. Reference the ID in the migration commit message and recovery `CHECKPOINT.md`.
4. Set `retirement commit` SHA when the legacy file is removed.

## Automated cross-checks (future)

Planned hygiene tooling may flag inventory drift (bridge file with non-delegating body, modular module with zero tests). Until then, reviewers update this file manually during each V2 PR.