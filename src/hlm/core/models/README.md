# Core models

## Purpose
Immutable session views and snapshot dataclasses (non-authoritative copies).

## Owned state
None (types only).

## Public interface
`TradingSessionView`, `CentralStateSnapshot`, `ReadOnlySessionDocument`.

## Allowed dependencies
stdlib, `hlm.core` siblings.

## Forbidden dependencies
legacy `research_charts`, I/O.

## Tests
`tests/hlm_v2/test_architecture_contracts.py`.

## Migration status
Phase 1a live.
