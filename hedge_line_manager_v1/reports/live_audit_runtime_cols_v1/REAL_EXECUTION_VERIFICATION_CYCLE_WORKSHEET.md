# REAL execution verification — cycle worksheet (read-only)

Use with **`hlm_cols_v1_live_monitor.sh`** output and on-disk audit JSONL. Fill during/after one personal REAL cycle on `DOGEUSDT` / `hlm-dogeusdt-baee881d-live`.

**Env:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` for analysis only.

---

## Cycle meta

| Field | Value |
|-------|--------|
| UTC window start | |
| UTC window end | |
| MainPID | |
| Git HEAD | |
| Preview revision at START | |
| Preview revision at hedge dispatch | |

---

## A — LONG ENTRY

| Field | Value | Evidence path |
|-------|--------|----------------|
| Entry type (Market/Limit) | | preview / session |
| Quantity | | strategy / fill |
| Limit price (if Limit) | | strategy / order |
| Order ID | | order_map / exchange |
| Fill time (UTC) | | exec / audit |
| Fill price | | exec |

---

## B — AUTOMATIC HEDGE ORDER

| Field | Value | Evidence path |
|-------|--------|----------------|
| Confirmed setup trigger | | preview line @ rev |
| `line_submit` trigger in POST body | | `*_live_real_audit.jsonl` |
| Bybit `triggerPrice` after create | | exchange_confirm |
| Hedge qty | | conditional body |
| Conditional order ID | | order_map |
| Δ long fill → hedge create (ms) | | execTime diff |
| Exchange confirmation OK | | audit row |

---

## C — REAL HEDGE AMEND

| Field | Value | Evidence path |
|-------|--------|----------------|
| Old trigger | | amend audit / order_map |
| New chart price (drag) | | entry_drag frontend/audit |
| New confirmed trigger | | amend ack |
| Amend payload summary | | native amend audit |
| Bybit trigger after amend | | readonly order |
| Order ID unchanged? | | Y/N |
| Qty unchanged? | | Y/N |
| # amend / cancel / create | | writes tally |
| Amend latency (ms) | | timing marks |

**Note:** Partial TP **amend** remains **BLOCKED** — only create path in section D.

---

## D — AUTOMATIC PARTIAL TP (if hedge filled)

| Field | Value | Evidence path |
|-------|--------|----------------|
| Confirmed hedge fill qty | | position / fill |
| Planned TP price | | hedge_close_25 line |
| TP create payload | | worker audit |
| TP qty (25%) | | order_plan |
| TP order ID | | order_map |
| Exchange confirmation | | audit |
| Δ hedge fill → TP create (ms) | | timestamps |

---

## Monitor capture command

```bash
HLM_PROJECT_ROOT=/home/telgenbuescher/projects/spread_recovery_hedge_short_dev \
  hedge_line_manager_v1/tools/hlm_cols_v1_live_monitor.sh \
  | tee hedge_line_manager_v1/reports/live_audit_runtime_cols_v1/monitor_post_real_execution_verification_$(date -u +%Y%m%dT%H%MZ).log
```