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

## Non-goals (3e.1)

- No `execution_authorization_eligible` True
- No order dispatch, preview mutation, or filesystem session writes
- No competing trading engine

## Tests

`tests/hlm_v2/test_central_trading_manager_foundation.py`