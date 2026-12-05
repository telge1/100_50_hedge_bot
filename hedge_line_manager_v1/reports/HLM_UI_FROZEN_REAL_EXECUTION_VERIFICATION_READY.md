# HLM — UI frozen, REAL execution verification ready

**Status:** `HLM_UI_FROZEN_REAL_EXECUTION_VERIFICATION_READY`  
**Recovery tag:** `stable-hlm-trading-panel-realtime-browser-verified-20261205`  
**Branch:** `feature/ema-touch-structure-v2`

**User acceptance (2026-12-05):** Trading box OK · automatic price sync OK · realtime drag box display OK · **no further UI changes.**

## 1. Frozen baseline (production browser-verified)

| Layer | Commit | Tag / note |
|-------|--------|------------|
| COLS V1 simple stable fast | `73b988de` | foundation |
| REAL hedge drag dispatch | `ab1ceb51` | native amend path |
| REAL hedge line routing / fill priority | `38ddf64d` | |
| Simple Trading Panel + automatic LIVE sync | `0e96d1d0` | deploy doc `089d533f` |
| Prepared line price sync | `74acc17f` | deploy doc `01e10390` |
| REAL drawing ownership lifecycle | `5d9492da` | `HLM_REAL_DRAWING_OWNERSHIP_LIFECYCLE_FIXED` |
| Realtime drag price display | `7d2e4e04` | `HLM_REALTIME_DRAG_PRICE_DISPLAY_PASS` |
| **Frozen HEAD (docs)** | **`dcbf35df`** | deploy verification only |

### Runtime (unchanged during freeze doc)

| Field | Value |
|-------|--------|
| `dashboard.service` | **active** |
| MainPID | **2756339** |
| ActiveEnterTimestamp | **2026-12-05 10:22:49 CET** (~09:22 UTC) |
| Working tree on server | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| Exchange writes by Cursor | **0** · **no restart** for this milestone |

### Cache busters (authoritative for browser)

| Asset | Query `v=` | Role |
|-------|------------|------|
| `research_charts.js` | **`hlm-realtime-drag-price-display-v1`** | parent host, drag_move, LIVE sync |
| `hlm_hedge_manager_v1.js` | **`hlm-realtime-drag-price-display-v1`** | trading box, realtime drag display |
| `chart.js` (in `pane.html`) | **`hlm-realtime-drag-price-display-v1`** | iframe chart, drag_move emit |
| `pane.html` (iframe URL) | `research-hlm-p5b-ctx-v1` | via `ASSET_V` in `research_charts.js` |

Earlier busters superseded in template/static chain: `hlm-prepared-line-price-sync-v1`, `hlm-simple-trading-panel-automatic-live-sync-v1`, `hlm-cols-v1-chart-order-lines-v1`.

### Regression reference (last isolated run)

- Realtime + ownership + prepared sync: **13 passed**
- Browser E2E realtime drag: **`pass: true`**

## 2. Scope freeze

- **No** further UI / panel / chart layout work.
- **No** new features, workers, or monitoring architecture.
- **Partial TP amend:** remains **BLOCKED**.
- **Close Rest, Re-Hedge, Combined BE execution:** remain **deactivated**.

## 3. Live monitor — next personal REAL cycle

**Script (existing):** `hedge_line_manager_v1/tools/hlm_cols_v1_live_monitor.sh`  
**Status / checklist:** `hedge_line_manager_v1/reports/live_audit_runtime_cols_v1/LIVE_AUDIT_MONITOR_STATUS.md`  
**Cycle worksheet:** `hedge_line_manager_v1/reports/live_audit_runtime_cols_v1/REAL_EXECUTION_VERIFICATION_CYCLE_WORKSHEET.md`

After the REAL cycle, append one log under `reports/live_audit_runtime_cols_v1/` e.g. `monitor_post_real_execution_verification_YYYYMMDDTHHMMZ.log` (read-only `journalctl` + audit tail).

### A — LONG ENTRY

| Field | Source |
|-------|--------|
| Entry type Market / Limit | preview `strategy.entry_type` · session |
| Quantity | `planned_long_qty` · fill event |
| Fill time (exchange) | Bybit `execTime` / audit `wall_utc` |
| Order ID | `order_map` · entry audit · open orders |

### B — AUTOMATIC HEDGE ORDER

| Field | Source |
|-------|--------|
| Setup trigger (confirmed) | preview `action_lines` · `prepared_orders.body` at dispatch rev |
| Create payload | audit `line_submit` · `order_params` |
| Bybit `triggerPrice` | `exchange_confirm` · open order row |
| Hedge qty | worker target / conditional body |
| Long fill → hedge create latency | `execTime` hedge `createdTime` − long fill |
| Exchange confirmation | audit `exchange_confirm` · `order_map.confirmed_trigger_price` |

### C — REAL HEDGE AMEND

| Field | Source |
|-------|--------|
| Old trigger | `order_map` / amend audit `old_confirmed_price` |
| New chart / confirmed price | drag audit · amend ack · `confirmed_trigger_price` |
| Amend payload | `native_trigger_amend` / cancel-replace audit |
| Bybit trigger after amend | readonly open order / history |
| Same order ID | amend audit `order_id` unchanged |
| Same qty | body qty vs position hedge target |
| Amend / cancel / create count | sum `actual_exchange_writes` per correlation id |
| Latency | `entry_drag_audit` / amend timing marks |

### D — AUTOMATIC PARTIAL TP (only if hedge fill occurred)

| Field | Source |
|-------|--------|
| Confirmed hedge qty | position + fill events |
| Planned TP price | preview TP line · `prepared_orders` |
| Partial TP payload | worker `line_submit` TP action |
| TP qty | 25% rule / worker plan |
| Exchange confirmation | TP order row + audit |
| Hedge fill → partial TP create latency | timestamps in audit chain |

## 4. Recovery

```bash
git fetch origin tag stable-hlm-trading-panel-realtime-browser-verified-20261205
git checkout stable-hlm-trading-panel-realtime-browser-verified-20261205
# or: git checkout dcbf35df
```

Restore UI/sync behaviour verified in production browser **2026-12-05** without re-opening panel or drag UX work.