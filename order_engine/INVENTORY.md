# Order function inventory (P1)

Verification levels: **REAL_VERIFIED** | **MOCK_VERIFIED** | **IMPLEMENTED_UNVERIFIED** | **NOT_AVAILABLE**

Canonical implementation: **`fixed_cycle_hedge_bot/order_manager.py`** unless noted.

| Function | Level | Source | Endpoint |
|----------|-------|--------|----------|
| Long Market Open | IMPLEMENTED_UNVERIFIED | `place_market_order` (Buy, idx 1) | POST /v5/order/create |
| Short Market Open | IMPLEMENTED_UNVERIFIED | `place_market_order` (Sell, idx 2) | POST /v5/order/create |
| Long Limit Open | MOCK_VERIFIED | `place_limit_order` + GTC | POST /v5/order/create |
| Short Limit Open | IMPLEMENTED_UNVERIFIED | `OrderPayload` + limit | POST /v5/order/create |
| Conditional Sell Stop Market | MOCK_VERIFIED | `_post` + trigger fields; HLM `prepare_sell_stop_market_conditional` | POST /v5/order/create |
| Conditional Buy Stop Market | IMPLEMENTED_UNVERIFIED | vendor `reentry_handler` / OM triggers | POST /v5/order/create |
| Conditional Limit | NOT_AVAILABLE | — | — |
| Long TP partial | IMPLEMENTED_UNVERIFIED | `set_long_take_profit` | POST /v5/position/trading-stop |
| Short TP partial/limit | IMPLEMENTED_UNVERIFIED | `set_short_take_profit_limit` | POST /v5/position/trading-stop |
| Short SL partial | IMPLEMENTED_UNVERIFIED | `set_short_stop_loss` | POST /v5/position/trading-stop |
| Full TP/SL | IMPLEMENTED_UNVERIFIED | `set_full_position_trading_stop` | POST /v5/position/trading-stop |
| Reduce-Only Market Close | IMPLEMENTED_UNVERIFIED | `place_reduce_market_order` | POST /v5/order/create |
| Reduce-Only Limit Close | NOT_AVAILABLE | build via OrderPayload | — |
| Partial / full close | IMPLEMENTED_UNVERIFIED | reduce market qty | POST /v5/order/create |
| Hedge open | IMPLEMENTED_UNVERIFIED | HLM prepare + OM create | POST /v5/order/create |
| Order amend | IMPLEMENTED_UNVERIFIED | `order_engine/amend_v1` (vendor legacy) | POST /v5/order/amend |
| Order cancel | IMPLEMENTED_UNVERIFIED | `cancel_order` | POST /v5/order/cancel |
| Open orders | REAL_VERIFIED | `fetch_open_orders` | GET /v5/order/realtime |
| Conditional orders (query) | IMPLEMENTED_UNVERIFIED | same realtime feed | GET /v5/order/realtime |
| Order history | IMPLEMENTED_UNVERIFIED | `fetch_order_history` | GET /v5/order/history |
| Execution history | NOT_AVAILABLE | — | — |
| Positions | REAL_VERIFIED | `fetch_positions` | GET /v5/position/list |
| Wallet | IMPLEMENTED_UNVERIFIED | `fetch_wallet_balance` | GET /v5/account/wallet-balance |
| Private WS | IMPLEMENTED_UNVERIFIED | `core/websocket_client.py` | wss private |

## Bots surveyed

| Bot / component | Role |
|-----------------|------|
| `fixed_cycle_hedge_bot` | Primary LIVE hedge cycles — **selected canonical OM** |
| `live_bots/*_hedge_bot` | Operational wrappers; flat checks use V5 REST |
| `dashboard/vendor/core/bybit_order_manager.py` | Older dashboard bots; amend/cancel helpers — **not merged** |
| `dashboard/research_charts/hlm_*` | HLM prepare/submit; uses canonical OM via `hlm_live_real_execution_v1` |
| `orders_hlm_dev/manual_long_box_live_sync_v1` | Box sync adapter; tests **mocked** (no writes in CI) |
| `bybit_order_execution_lab` | Isolated lab; payload MOCK for A/C |

## Code ratio (P1)

- **Reused:** `BybitOrderManager`, `OrderPayload`, exchange_errors (100% of HTTP/signing/instrument rules).
- **New:** facade (`operations_v1`, `result`, `payload_builders`, `amend_v1`, `reconciliation_v1`, docs, tests) — no duplicate order engine.