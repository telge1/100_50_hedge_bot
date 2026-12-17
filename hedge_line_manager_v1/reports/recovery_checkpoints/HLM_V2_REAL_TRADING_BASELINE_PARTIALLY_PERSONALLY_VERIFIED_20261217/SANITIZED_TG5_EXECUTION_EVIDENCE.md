# Sanitized TG5 execution evidence (trade_generation 5)

**Source:** Production `hlm_execution_trace_v1` for `DOGEUSDT` / `hlm-dogeusdt-baee881d-live` (operator REAL session 2026-12-17).  
**Redaction:** No API keys, account IDs, or full order payloads. Event types and timestamps only.

## REAL START window (excerpt)

| UTC timestamp | Stage | Event | Notes |
|---------------|-------|-------|-------|
| 2026-12-17T11:42:59Z | worker | `flat_reconcile_decision` | tg5, `flat_confirmed` (pre-entry generation sync) |
| 2026-12-17T11:42:59Z | worker | `worker_trade_accounting_retired` | tg5, `pre_entry_generation_sync` |
| 2026-12-17T11:43:01Z | validation | `coordinator_write_gate` | `MAIN_LONG_OPEN`, authorized, S0_IDLE |
| 2026-12-17T11:43:01Z | order_engine | `order_plan` | Entry submission path |
| 2026-12-17T11:43:01–02Z | bybit_rest | request/response chain | Exchange transport (entry) |
| 2026-12-17T11:43:03Z | ws_parser | `ws_execution_parsed` | Fill event with order_id (redacted in exports) |

## Defect A/B reference window (operator + RCA)

| UTC (approx) | Observation |
|--------------|-------------|
| ~11:48:36Z | Partial TP fill confirmed |
| ~11:48:44–46Z | Close Rest created then cancelled `partial_tp_obsolete` (Defect A) |
| ~11:50:13Z | Dual-leg flat; flat reconcile blocked; Re-Hedge orphan (Defect B) |

Full JSONL remains on production disk under `user_data/hlm_execution_trace_v1/` — not committed.

## Archive copy

`hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_REAL_ACTIVATION_FAULT_ARCHIVE_20261217T1142Z/` — systemd env backups, trace samples, worker status at archive time.