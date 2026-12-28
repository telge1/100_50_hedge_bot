# Public market price interface (HLM V2)

## Purpose

Read-only typed market prices for **HLM trading** consumers. Distinct from protected chart pool publishers / public WS collectors.

## Price authority (binding)

| Price | HLM authority today | V2 interface |
|-------|-------------------|--------------|
| Last (reference) | `hlm_instrument_precision_v1.fetch_linear_last_price_public` / REST ticker | `RestTickerPublicMarketPriceAdapter` |
| Mark | Ticker `markPrice` when present; position REST `markPrice` for leg snapshots | `MarketPriceKind.MARK` field |
| Bid / Ask | Ticker `bid1Price` / `ask1Price` when present | Separate fields — never copied from last |

**No new public WebSocket** in Phase 2b.7 — chart pool owns separate streams.

## Owned state

None (read-through adapters only).

## Public interface

- `PublicMarketPricePort.read_snapshot`
- `MarketPriceSnapshot` + `MarketPriceFreshness`
- `RestTickerPublicMarketPriceAdapter` (reuse `ReadonlyBybitRestTransport`)
- `InMemoryPublicMarketPricePort` (tests)

## Allowed dependencies

- `hlm.observability` (`ComponentId.WEBSOCKET_PUBLIC`)
- `hlm.exchange.bybit.rest.transport` (read-only ticker fetch)

## Forbidden dependencies

- Chart pool modules, collectors, ClickHouse
- Strategy calculators, execution writes
- Duplicate WS connection owners

## Tests

`tests/hlm_v2/test_exchange_bybit_websocket_public_market_price.py`

## Migration status

Phase **2b.7** — interface dev-verified. Chart Line Manager / Trading Manager consumers documented only.