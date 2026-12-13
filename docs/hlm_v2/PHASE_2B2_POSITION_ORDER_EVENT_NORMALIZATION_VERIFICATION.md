# Phase 2b.2 — Position/order WebSocket event normalization

**Checkpoint:** `db7ed29f0db56c3ebb30a41ee4c2326be4875701`  
**Reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`

## Binding subscription profile

| Topic | V2 | Legacy production |
|-------|----|-------------------|
| `position.linear` | yes | yes |
| `order.linear` | yes | yes |
| `execution.linear` | **no** | yes (default) |
| `execution.fast.linear` | **no** | optional env |
| wallet WS | **no** | not used |

**Trade-offs:** Lower WS fan-in and simpler connection scope; fill-level latency moves to REST execution history (eventual consistency, rate limits). Reconnect must REST-reconcile positions/orders; accounting must not assume immediate per-fill WS evidence.

## Bybit protocol (docs)

- Envelope: `id`, `topic`, `creationTime`, `data[]` ([position](https://bybit-exchange.github.io/docs/v5/websocket/private/position), [order](https://bybit-exchange.github.io/docs/v5/websocket/private/order))
- Categorised vs all-in-one topics must not be mixed in one subscribe
- Position messages may fire on order create/amend/cancel without position size change
- Duplicate `Filled` + cancel reject (`EC_OrigClOrdIDDoesNotExist`) documented

**Legacy discrepancy:** Production subscribes execution topics not in V2 profile (intentional split).

## Legacy event ownership

| Role | Module |
|------|--------|
| Position row normalize | `hlm_ws_position_normalize_v1` |
| Order row normalize | `hlm_ws_order_normalize_v1` |
| Envelope coerce | `hlm_worker_ws_v1._handle_topic_message` |
| Position hint / authority | `hlm_worker_engine_v1`, `hlm_position_authority_v1` |
| Order session ingest | `hlm_order_authority_integration_v1` |
| Execution fills | `hlm_fast_execution_v1`, execution WS topics |

## V2 modules

`position_events.py`, `order_events.py`, `event_normalize.py`, `_decimal_parse.py`

## Normalization guarantees

- Decimal preservation; explicit zero size; missing optional monetary fields ≠ zero
- `seq` preserved including `-1`; not used as global ID
- Unsupported topics → `UNSUPPORTED_TOPIC` (no normalized path)
- Partial invalid rows → `PARTIAL` with `invalid_rows`
- Stale `connection_generation` → `STALE_GENERATION`
- Duplicate Filled classes: `filled_execution` vs `filled_cancel_rejected`

## REST relationship (no new REST code)

Order WS → lifecycle + cumulative qty; position WS → leg observations; per-fill + fees → REST execution list; wallet → REST wallet; reconnect → REST positions/open orders.

## Remaining legacy execution dependencies

Worker fill wake, fast execution path, accounting fill rows from `execution.linear` / `execution.fast.linear` — **not migrated** in 2b.2.

## Verdict

`HLM_MODULAR_V2_PHASE2B2_POSITION_ORDER_EVENTS_DEV_VERIFIED` when gates pass.