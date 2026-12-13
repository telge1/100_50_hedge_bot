# Bybit REST adapter

## Purpose

Read-only REST snapshot port for instruments, positions, open orders, wallet, order history and execution history (Phase 2a.1–2a.4). No order writes, signing, or live network in CI tests.

## Owned state

None — stateless normalization and transport orchestration. Instrument cache remains in legacy `hlm_instrument_precision_v1` until cutover.

## Public interface

- `BybitRestSnapshotPort` — instrument, positions, open orders, wallet, **order history**, **execution history**, reference price, exchange snapshot bundle
- `ReadonlyBybitRestTransport` / `FakeBybitRestTransport` — injectable read-only transport
- `PrivateReadAuthProbe` — explicit private-read gate (fail-closed)
- Typed results: `InstrumentReadResult`, `PositionsReadResult`, `OpenOrdersReadResult`, `WalletReadResult`, `ReadonlyExchangeSnapshot`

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

**Phase 2a.3 — `callers_migrating`:** Wallet/margin reads added; legacy HTTP/signing/coalescing unchanged. See Phase 2a.1–2a.3 verification docs, LEG-019.