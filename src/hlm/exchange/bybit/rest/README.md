# Bybit REST adapter

## Purpose

Read-only REST snapshot port for linear instrument metadata, private position list, and open-order normalization (Phase 2a.1–2a.2). No order writes, signing, or live network in CI tests.

## Owned state

None — stateless normalization and transport orchestration. Instrument cache remains in legacy `hlm_instrument_precision_v1` until cutover.

## Public interface

- `BybitRestSnapshotPort` — `read_instrument_meta`, `read_positions`, `read_open_orders`, `read_reference_price`, `read_exchange_snapshot`
- `ReadonlyBybitRestTransport` / `FakeBybitRestTransport` — injectable read-only transport
- `PrivateReadAuthProbe` — explicit private-read gate (fail-closed)
- Typed results: `InstrumentReadResult`, `PositionsReadResult`, `OpenOrdersReadResult`, `ReadonlyExchangeSnapshot`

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

**Phase 2a.2 — `callers_migrating`:** Open orders + instrument + positions normalization in V2; legacy HTTP/signing/coalescing unchanged. See `PHASE_2A1_REST_PORT_VERIFICATION.md`, `PHASE_2A2_OPEN_ORDERS_REST_VERIFICATION.md`, LEG-019.