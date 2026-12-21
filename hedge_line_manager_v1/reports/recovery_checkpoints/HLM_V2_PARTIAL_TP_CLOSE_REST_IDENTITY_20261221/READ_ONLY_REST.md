# TG38 READ_ONLY exchange verification (2026-12-21)

## Fresh flat preflight (`hlm_deploy_flat_preflight_snapshot_v1.py`)

```json
{
  "long_size": "0",
  "short_size": "0",
  "open_orders_count": 0,
  "preflight_ok": true,
  "actual_exchange_writes": 0
}
```

Account is flat; no live Close Rest or Re-Hedge open orders remain.

## Order history API

Directed `fetch_order_history_readonly` queries for TG38 partial TP, Close Rest, and Re-Hedge OIDs returned `retCode` 10004 (signature) in the agent shell — **not** used as exchange truth. Lifecycle conclusions rely on:

- E2E trace (`DOGEUSDT_hlm-dogeusdt-baee881d-live_e2e_execution_trace.jsonl`, `trade_generation` 38)
- Pre-flat session backup under `HLM_V2_BASELINE_C6519AF4_SETUP_OPERATOR_VERIFIED_20261221` / `user_data` backups

## Trace-backed TG38 terminal notes

- Partial TP `69320734-…` — filled ~12:59:30Z; archived 12:59:41Z.
- Close Rest `6c56bff7-…` — submitted on `close_rest_auto_v1` after partial fill; mis-bind attempt 13:00:51Z (corrected by this DEV scope at resolver/bind layer only).
- Re-Hedge `60598887-…` — overlay delivered 13:00:04Z; final cancel/flat implied by zero open orders + flat positions at verification time.