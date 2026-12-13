# Bybit REST adapter

## Purpose

Read-only REST snapshot port with pagination, integrity, and central snapshot composition (Phase 2a.1–2a.6). No order writes, signing, or live network in CI tests.

## Owned state

None — stateless normalization and transport orchestration. Instrument cache remains in legacy `hlm_instrument_precision_v1` until cutover.

## Public interface

- `BybitRestSnapshotPort` — per-section reads; `compose_exchange_snapshot()` for explicit multi-section snapshots
- `ComposedExchangeSnapshot` / `ExchangeSnapshotRequest` — typed composition (history only when scoped)
- `ReadonlyBybitRestTransport` / `FakeBybitRestTransport` — injectable read-only transport
- `PrivateReadAuthProbe` — explicit private-read gate (fail-closed)
- Typed results: instrument/position/open-order/wallet/history results; `PaginatedReadStats`, `OpenOrdersQueryScope`, `pagination.paginate_cursor_pages`

Legacy dict adapters: `InstrumentMeta.to_legacy_dict()`, `PositionsReadResult.to_legacy_positions_dict()`.

Opt-in bridge: `dashboard/research_charts/hlm_v2_bybit_rest_bridge_v1.py` (`HLM_V2_BYBIT_REST_PORT=1`).

## Allowed dependencies

- `hlm.observability` (`ComponentId.REST_ADAPTER`)
- `hlm.exchange.bybit.rest.*` internal modules

## Forbidden dependencies

- `hlm.strategy.*`
- `research_charts` / dashboard legacy (in `src/hlm`)
- `requests` / HTTP clients (transport is injected)
- Order execution / write paths

## Tests

- `tests/hlm_v2/test_exchange_bybit_rest_*.py` — normalization oracle vs legacy parsers, port, transport, observability, bridge

## Migration status

**Phase 2a.8 — REST dev accepted for WebSocket migration:** consumer-safe authoritative bundle mapping (`consumer_safe_bundle_read_error`). See `PHASE_2A8_REST_FINAL_ACCEPTANCE.md`.