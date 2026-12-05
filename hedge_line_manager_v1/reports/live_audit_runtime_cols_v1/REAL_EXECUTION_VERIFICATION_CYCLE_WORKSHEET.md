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
| Δ long fill → hedge create (ms) | | `autonomous_fill_timing` / execTime (baseline **6948**) |
| Exchange confirmation OK | | audit row |

### B1 — Latency chain (fill through first amend)

| Segment | ms | Evidence |
|---------|-----|----------|
| 1 Long fill → hedge create (worker dispatch end) | | `autonomous_fill_timing.marks_ms` |
| 2 Hedge create → exchange confirmation | | `hedge_line_timing` / `line_submit` confirm |
| 3 Exchange confirmation → REAL binding (`order_map`) | | `hedge_binding` / session persist ts |
| 4 REAL binding → overlay refresh (client) | | frontend audit / first full state after bind |
| 5 Binding → first successful native amend | | entry_drag / native amend audit |
| 6 Trigger price parity (chart = box = payload = Bybit) | | preview line, POST body, readonly order |

**Prior REAL baseline (2026-12-05):** fill → hedge create **6948 ms** (queue 170, pending reconcile ~1151, flat reconcile ~1158, worker tick ~4789).

---

## E — `HedgeExecutionTiming.intervals_ms` (post-deploy audit)

Capture from `p1hfg_hedge_tick.timing` and `hedge_events[].hedge_line_timing` on `autonomous_fill_timing` priority path:

| Interval key (non-overlapping) | ms | Notes |
|--------------------------------|-----|-------|
| `position_read_skipped` span (if present) | | priority dispatch |
| `span_*_to_http_create_begin_ms` | | payload / gate |
| `span_http_create_begin_to_http_create_end_ms` | | HTTP create |
| `span_overlay_binding_begin_to_overlay_binding_end_ms` | | chart bind |
| `span_persist_begin_to_persist_end_ms` | | disk |
| `timing.intervals_ms.total_ms` (p1hfg + line_submit) | | |

JSON path examples: `worker_tick.p1hfg_hedge_tick.timing`, `hedge_events[0].hedge_line_timing.intervals_ms`.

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