# REST read interface ownership (Phase 2a.1)

## Authoritative runtime (default)

| Concern | Owner |
|---------|--------|
| HTTP / OM signing / credentials | `hlm_bybit_readonly_v1`, pools OM |
| Public instrument fetch + cache | `hlm_instrument_precision_v1` |
| Coalesced multi-read bundle | `hlm_live_exchange_bundle_v1` — OFF: per-section coalesce; ON: `exchange_bundle_v2:{sym}` |
| Legacy→V2 transport (dashboard) | `hlm_v2_bybit_legacy_read_transport_v1` |
| Bundle cutover (flag) | `hlm_v2_exchange_bundle_cutover_v1` |
| Open orders fetch + normalize | `hlm_bybit_readonly_v1.fetch_open_orders` |
| Wallet balance fetch | `hlm_bybit_readonly_v1.fetch_wallet_balance` |
| Available USDT (preflight) | `hlm_live_preflight_v1._wallet_available_usdt` |
| Readiness margin input | `hlm_live_readiness_v1` (`totalAvailableBalance` on account row) |
| Order history | `hlm_bybit_readonly_v1.fetch_order_history_readonly` |
| Execution list | OM `fetch_execution_list_result`; dedupe `hlm_live_close_rest_hedge_fill_ref_v1.dedupe_execution_rows` |
| Strict positions read contract | `hlm_positions_read_v1` |

## Modular port (`src/hlm/exchange/bybit/rest/`)

| Concern | Owner |
|---------|--------|
| Normalization parity | `normalize.py` |
| Typed read results + fail-closed auth model | `models.py`, `auth.py` |
| Transport injection | `transport.py` |
| Orchestration + observability | `port.py` (`BybitRestSnapshotPort`) |
| Open-order merge + normalize | `normalize.py` (`merge_open_order_items`) |
| Wallet normalize + legacy oracle copies | `normalize.py` (`normalize_wallet_api_result`, `wallet_available_usdt_from_legacy_wallet`) |
| Order / execution history | `normalize.py` + `port.read_order_history` / `read_execution_history` |
| Cursor pagination + integrity | `pagination.py`; `classify_execution_rows`; `PaginatedReadStats` on read results |
| Central snapshot composition | `snapshot_compose.py`, `ComposedExchangeSnapshot` |
| Legacy bundle mapping | `snapshot_legacy.py` (`consumer_safe_bundle_read_error` on authoritative cutover) |
| Dev bridge (opt-in) | `hlm_v2_bybit_rest_bridge_v1.py` (`exchange_bundle_dict_via_v2`) |

## Dependency direction

`strategy/*` must not import exchange REST. Exchange REST may import `hlm.observability` only (not legacy dashboard).

## Retirement

See LEG-019 in `LEGACY_RETIREMENT_INVENTORY.md`.