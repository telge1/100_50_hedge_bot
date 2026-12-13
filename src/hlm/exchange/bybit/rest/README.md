# Bybit REST adapter

## Purpose

Read-only REST snapshot port for linear instrument metadata and private position list normalization (Phase 2a.1). No order writes, signing, or live network in CI tests.

## Owned state

None — stateless normalization and transport orchestration. Instrument cache remains in legacy `hlm_instrument_precision_v1` until cutover.

## Public interface

- `BybitRestSnapshotPort` — `read_instrument_meta`, `read_positions`, `read_reference_price`, `read_exchange_snapshot`
- `ReadonlyBybitRestTransport` / `FakeBybitRestTransport` — injectable read-only transport
- `PrivateReadAuthProbe` — explicit private-read gate (fail-closed)
- Typed results: `InstrumentReadResult`, `PositionsReadResult`, `ReadonlyExchangeSnapshot`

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

**Phase 2a.1 — `callers_migrating`:** Modular port authoritative for normalization contracts; legacy remains default for runtime HTTP/signing (`hlm_bybit_readonly_v1`, `hlm_instrument_precision_v1`). See `docs/hlm_v2/PHASE_2A1_REST_PORT_VERIFICATION.md` and `LEGACY_RETIREMENT_INVENTORY.md` LEG-019.