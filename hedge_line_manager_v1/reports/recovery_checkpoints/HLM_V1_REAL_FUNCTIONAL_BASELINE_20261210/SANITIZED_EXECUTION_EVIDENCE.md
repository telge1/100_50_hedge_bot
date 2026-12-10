# Sanitized execution evidence (read-only)

**Source:** `dashboard/research_charts/user_data/hlm_live_real_audit_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_audit.jsonl`  
**Window:** trade_generation **15**, ~`2026-12-10T19:23:48Z` – `19:27:56Z`  
**Redaction:** API keys/secrets omitted; order IDs retained as exchange correlation only.

## Timeline (selected)

| UTC | event_type | Summary |
|-----|------------|---------|
| 19:23:48 | `real_trade_execution_archived` | Archive tg15 prior slice |
| 19:23:49 | `real_clean_start_applied` | `trade_generation: 15`, `actual_exchange_writes: 0` |
| 19:23:52 | `main_long_open` | Buy 500 market, avg **0.04796**, link `…:g49`, writes 1 |
| 19:23:58 | `line_submit` | `hedge_open_50`, Sell 250 stop, link `…:g15`, trigger 0.04783, writes 1 |
| 19:24:32–19:25:08 | `execution_timing` | `real_hedge_stop_amend_drag` (drag/amend path exercised) |
| 19:25:45 | `trading_stop_sync` | Dynamic long TP **0.04812**, BE **0.04810852**, writes 1 |
| 19:25:46 | `trading_stop_sync` | Dynamic short SL **0.04810**, writes 1 |
| 19:25:46 | `worker_ingest` | Hedged fees in BE path (`fees_paid` 0.01978488) |

## Read-only agent snapshot (freeze task, no writes)

At documentation time, private read reported **0/0** position and **0** open orders on DOGEUSDT (exchange state may differ from operator ~19:27 screenshot if market moved or orders triggered/cancelled later). **No REST writes** were performed.

## Operator-confirmed values not in audit excerpt

- Partial TP **125 @ 0.04771**
- Re-Hedge **125 @ 0.04762**
- **Four** concurrent open orders at verification UI

Captured under [PERSONALLY_VERIFIED_MATRIX.md](./PERSONALLY_VERIFIED_MATRIX.md) as operator-only (`O`).