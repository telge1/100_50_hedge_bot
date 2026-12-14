# Trading manager interface ownership (V2)

## Owner

`src/hlm/core/trading_manager/` — **decision-only** orchestration boundary for LONG and SHORT primary.

## Public API

| Symbol | Purpose |
|--------|---------|
| `CentralTradingManagerEvaluator` | Preferred entry: state view + session → intents |
| `TradingDecisionRequest` / `TradingDecisionOutcome` | Typed decision contract |
| `TradingActionIntent` | Coordinator-backed intent (not execution) |
| `TradeCoordinatorFacade` | Legacy coordinator dict bridge |
| `legacy_coordinator_bridge.py` | Sole LEG-004 import of `hlm_trade_coordinator_v1` |

## State input

`CentralTradingStateView` (`core/models`) — built from `IntegratedCentralStateSnapshot.to_trading_state_view()` in the isolated harness.

## Legacy body (authoritative until cutover)

`dashboard/research_charts/hlm_trade_coordinator_v1.py` — action priorities, parallel lifecycle gates, economics blocks.

Strategy numerics remain in `src/hlm/strategy/*` via existing legacy bridges; 3e.1 maps intent `strategy_family` labels only (F0–F4, close_rest, G1, dynamic_be).

## Execution integration (3e.2–3e.4)

`hlm.execution.IntegratedTradingExecutionPipeline` + `trading_calculator_enrich.py` — creates/amends/cancels/trading-stops via `CentralExecutionPort`; ambiguous-ack reconciliation gate; `rehedge_cycle_gen` logical keys; isolated worker hook.

## Non-goals

- No production worker / REAL exchange cutover
- Chart lines: see `CHART_LINE_MANAGER_INTERFACE_OWNERSHIP.md` (4a.1 read foundation; TM does not own preview rows)
## Tests

`tests/hlm_v2/test_central_trading_manager_foundation.py`
`tests/hlm_v2/test_central_trading_manager_integration.py`
`tests/hlm_v2/test_central_trading_manager_finalization.py`
`tests/hlm_v2/test_central_trading_manager_safety_closure.py`