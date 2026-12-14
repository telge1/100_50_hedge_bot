# Phase 2b.7 — Public market price interface

**Branch:** `feature/hlm-modular-v2-v1`

## Verdict

`HLM_MODULAR_V2_PHASE2B7_PUBLIC_MARKET_PRICE_INTERFACE_DEV_VERIFIED`

**Commit:** `7aa694aba2a18872c2ab02402fab8edf7727ddef`  
**Recovery tag:** `recovery-hlm-modular-v2-phase2b7-public-market-price-interface-20261214T075100Z`

## Existing price authority (reused)

| Role | Owner | Notes |
|------|--------|------|
| HLM trading **last** reference | `hlm_instrument_precision_v1.fetch_linear_last_price_public` | Public REST `/v5/market/tickers` |
| V2 REST port | `BybitRestSnapshotPort.read_reference_price` | Same ticker envelope |
| Instrument meta cache | `hlm_instrument_precision_v1` | **Not** chart pool |
| Chart / pool prices | Pool publishers + collectors | **Out of scope** — not duplicated |

**No new WebSocket connection** — no HLM-owned public WS stream required for trading last price today.

## New V2 interface

`src/hlm/exchange/bybit/websocket/public/`:

- `MarketPriceSnapshot` — last / mark / bid / ask + exchange + local timestamps + freshness
- `PublicMarketPricePort`
- `RestTickerPublicMarketPriceAdapter` → existing `fetch_linear_ticker_last_price` transport
- `InMemoryPublicMarketPricePort` (tests)

Observability: `ComponentId.WEBSOCKET_PUBLIC` / `public_market_price_snapshot`.

## Future consumers (requirements only)

| Consumer | Need | Interface use |
|----------|------|----------------|
| Chart Line Manager | Drag/sync reference, display mark vs last | `read_snapshot`; never substitute mark↔last |
| Trading Manager | Preflight / coordinator reference price | `usable_last` or explicit kind; freshness gate |
| Break-even / preview | Mark for risk, last for triggers | Select `MarketPriceKind` explicitly |

## Tests

`tests/hlm_v2/test_exchange_bybit_websocket_public_market_price.py` — distinct kinds, zero/malformed/disconnected/missing, REST fake transport, LONG/SHORT agnostic.

## Limitations

- No live public WS push in V2; sub-second freshness uses future adapter only if product assigns HLM-owned stream.
- Bid/ask absent when ticker payload omits fields (MISSING, not inferred).
- Stale-by-age policy deferred (connectivity reflects parse/zero/malformed/disconnected only).

## Regression gates (@ checkpoint)

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **332 passed** |
| Legacy 62+49 (+ `src`) | **111 passed** |
| Legacy 62 (no `src`) | **62 passed** |