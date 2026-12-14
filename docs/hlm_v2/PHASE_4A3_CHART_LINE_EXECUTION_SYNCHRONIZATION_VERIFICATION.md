# Phase 4a.3 — Chart Line Execution Synchronization (+ RESET routing)

**Verdict:** `HLM_MODULAR_V2_PHASE4A3_CHART_LINE_EXECUTION_SYNCHRONIZATION_DEV_VERIFIED`

## Execution synchronization

- **Mandatory revision:** external mutations (`CREATE`, `UPDATE_OPERATOR_PRICE`, `UPDATE_CALCULATED`, `REMOVE_LINE`) require `expected_preview_revision`; missing → `preview_revision_required_for_external_mutation`.
- **Three price tiers:** `operator_requested_price`, `exchange_requested_price` on lines; `confirmed_exchange_price` on `order_map` (REST apply guarded by `operator_edit_seq`).
- **Amend routing:** `CentralChartLineManager` → `ChartLineExecutionSynchronizer` → `IntegratedTradingExecutionPipeline.dispatch_chart_line_amend` → Safety + Execution port (explicit `order_id` / `order_link_id` preserved).
- **REMOVE_LINE:** unbound → local line delete; bound → cancel transport, line + `order_map` retained until `finalize_cancel_terminal`.
- **Ambiguous amend:** `pending_amend_ambiguous` on binding blocks further amends until reconciliation.
- **Transport counts:** harness tests assert `amend_calls` / `cancel_calls` / `trading_stop_calls` on fake transport.

### Line edit → amend action map

| Line | Amend / transport |
|------|-------------------|
| Entry Limit | `ENTRY_LIMIT_AMEND` |
| Initial TP | `INITIAL_LONG_TP_TRADING_STOP` (long leg) |
| Hedge Open / Partial TP | `ORDER_TRIGGER_AMEND` |
| Re-Hedge | `REHEDGE_QTY_AMEND` |
| Close Rest | `CLOSE_REST_QTY_AMEND` |

Close Rest signed offset semantics unchanged from Phase 4a.2 (`hlm.strategy.close_rest`).

## RESET SETUP (Central Chart Line Manager)

**Legacy orchestration unchanged** (`hlm_safe_reset_setup_v1`, drawings, SIM lab, archive). V2 owns chart-line reset contract and gates:

| Cleared (LIVE safe reset) | Preserved |
|---------------------------|-----------|
| Entire preview file (`delete_preview`) | Session `order_map`, lifecycle, accounting, ledgers |
| `action_lines`, `order_plan`, sync metadata in preview | Operator prefs: `planned_long_qty`, `entry_type`, `close_rest_offset_pct` only |
| Chart HLM hedge hlines (legacy purge) | **Not** limit/trigger prices |

**Blocks reset:** confirm=false, flat gate fail, in-flight line status, `real_session_active`, pending entry, unresolved chart cancel/amend (`chart_line_pending_removals`, `pending_amend_ambiguous`).

**Idempotent:** second reset with no preview → `idempotent_noop`.

**Stale rehydrate:** `reject_stale_preview_rehydrate` after reset watermark `0`.

**SIM reset** (`sim_reset`): does not delete LIVE preview file — different path; browser SIM reset tests deferred to dashboard integration phase.

### Ambiguous legacy note (reported, not changed)

- SAFE RESET blocks when `real_session_active` on loaded session doc; it does not mutate an active REAL session document when gate passes flat.
- `sim_reset` purges SIM lab + SIM hedge hlines only; LIVE preview may still exist until operator runs RESET SETUP.

## Implementation tags (post-phase, not pre-recovery)

| Phase | Verdict tag → SHA |
|-------|-------------------|
| 3e.4 | `HLM_MODULAR_V2_PHASE3E4_TRADING_MANAGER_SAFETY_FINAL_ACCEPTED` → `dbfa6e83` |
| 4a.1 | `HLM_MODULAR_V2_PHASE4A1_CENTRAL_CHART_LINE_MANAGER_FOUNDATION_DEV_VERIFIED` → `96550919` |
| 4a.2 | `HLM_MODULAR_V2_PHASE4A2_CENTRAL_CHART_LINE_WRITE_INTEGRATION_DEV_VERIFIED` → `669e1a53` |
| 4a.3 pre | `recovery-pre-hlm-v2-phase4a3-chart-line-execution-synchronization-20261214T1105Z` → `669e1a53` |

## Tests

- `tests/hlm_v2/test_chart_line_execution_synchronization.py`
- `tests/hlm_v2/test_chart_line_reset_setup.py`
- `tests/hlm_v2/test_central_chart_line_write_integration.py` (revision mandatory)
- Full V2: **544** passed
- Mandatory legacy gates: **PASS**

## Remaining limitations

- Production dashboard still calls `safe_reset_setup` / `sim_reset` directly — wire `CentralChartLineManagerReset` at cutover.
- Fill projections (Partial TP, Re-Hedge qty 125→250, Dynamic BE) remain coordinator-driven on full `run_tick`; harness sync covers operator edit + cancel + REST confirm guards.
- Browser RESET button E2E → dashboard integration phase.

**STOP** after Phase 4a.3.