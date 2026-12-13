# Trading manager

## Purpose
Orchestration and coordinator evaluation boundary.

## Owned state
Pending intents (via legacy coordinator only).

## Public interface
`TradeCoordinatorFacade`.

## Allowed dependencies
`hlm_trade_coordinator_v1` via bridge.

## Forbidden dependencies
direct exchange writes from this package.

## Tests
coordinator tests (legacy) + future V2 contracts.

## Migration status
Phase 1a facade; full tick orchestration Phase 1b+.
