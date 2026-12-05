# HLM — Prepared line price sync (browser verified)

**Status:** `HLM_PREPARED_LINE_PRICE_SYNC_BROWSER_VERIFIED`  
**Cache buster:** `hlm-prepared-line-price-sync-v1`

## Root cause — Hedge Open (red) vs Hedge TP (orange)

| Step | Orange `hedge_close_25` | Red `hedge_open_50` (broken) |
|------|-------------------------|------------------------------|
| Mouse release | `handleDrawingEvent` | Same |
| Handler gate | `livePreviewDrag` → `/hlm/live/preview/drag` | **Diverted:** stale `order_map` set `__HLM_REAL_HEDGE_ORDER_ID` while **flat** → `hasRealHedgeOrderBound()` true → `coerceRealHedgeDragToExitOverlay` → REAL `hedge_open_real` / amend path |
| Preview `action_lines` | Updated | **Stale** (0.04557 in box) |
| Chart drawing | Synced via `sync_chart_hedge_hline_price` | Moved locally only (0.04519…) |
| Box | Matches preview | Shows old exchange price |
| Sync chip | Green (ignored `sync_state`) | Green falsely |

**Fix:** `hasRealHedgeOrderBound()` only when `__HLM_REAL_SESSION_ACTIVE`; hedge binding from `order_map` only when REAL session active. Prepared open reuses the **same** preview-drag + canonical LIVE sync path as TP.

## Additional fixes

1. **Sync chip** — `Synchronisiert` only if `preview.sync_state.status === SYNCED` and no stale reasons; else **Nicht synchron**.
2. **REPLACING** — Set on preview drag only when `real_session_active`; otherwise `DRAFT` (UI shows **vorbereitet** when flat).
3. **Limit entry field** — `resolvedTradeLimitPrice()` + `__researchPreparedEntryLimitPrice()` + bundle `pending_entry.limit_price` on prepare when Limit and field empty.

## Verification

Harness E2E: `hedge_line_manager_v1/tools/hlm_prepared_line_price_sync_browser_e2e.mjs`

- 3× drag `hedge_open_50`, 3× `hedge_close_25`, 3× limit prepare/sync
- Preview, drawing, and post-`finalize=full` reload parity
- Tag: `HLM_PREPARED_LINE_PRICE_SYNC_BROWSER_VERIFIED`

```bash
cd dashboard && PYTHONPATH=research_charts:.. HLM_AUDIT_READ_ONLY=1 HLM_FORBID_LIVE_EXCHANGE_WRITES=1 \
  python3 -m pytest research_charts/tests/test_hlm_prepared_line_price_sync_v1.py -q
```

**No layout changes. No exchange writes. Production deploy: restart only with operator approval.**