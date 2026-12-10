# Close Rest signed percentage — migration & rollback

**Target status:** `HLM_CLOSE_REST_SIGNED_PERCENTAGE_FIX_READY_FOR_PERSONAL_TEST`  
**Parent baseline:** `24125a9f37876e72e3d7a94a41565dc6a9a471cf`

## Semantics

- **signed_v2:** `close_rest_price = hedge_reference * (1 + signed_pct / 100)`
- **Legacy unsigned_directional_v1:** bare `0.3` meant below; migrated read-time to `-0.3` until persisted as v2.

## Persisted fields

| Field | Role |
|-------|------|
| `strategy.close_rest_offset_pct` | Canonical signed display string |
| `strategy.close_rest_offset_pct_semantics` | `signed_v2` or legacy `unsigned_directional_v1` |
| `hedge_lifecycle_p1hfg.confirmed_hedge_entry_price` | REST VWAP hedge open fill (authoritative) |
| `hedge_lifecycle_p1hfg.confirmed_hedge_entry_order_id` | Hedge open exchange order id |
| `hedge_lifecycle_p1hfg.confirmed_hedge_entry_price_source` | `rest_execution_vwap` |

## Deployment migration (NOT run in implementation phase)

1. **No** automatic writes to active `*_real_exec.json` sessions.
2. **Idle live preview JSON** (`hlm_live_preview_v1/*_preview.json`): for each file with `close_rest_offset_pct` and missing/`unsigned_directional_v1` semantics:
   - If value is unsigned positive `X` → set `close_rest_offset_pct` to `-X` (preserve below intent).
   - If value starts with `+` → normalize to signed positive without required `+`.
   - Set `close_rest_offset_pct_semantics` to `signed_v2`.
3. **Operator UI save** via `live_update` also normalizes and sets `signed_v2` (no disk touch until save).
4. **Read-time:** `effective_close_rest_offset_raw()` migrates legacy for display/math without writing disk.

Idempotent: re-running step 2 on v2 files leaves values unchanged.

## Hedge fill reference

After deploy, first hedge fill tick attempts REST execution VWAP persist by `hedge_order_id`. Close Rest submit requires cached VWAP; **no** `short_avg` fallback.

## Rollback

```bash
git checkout 24125a9f -- \
  dashboard/research_charts/hlm_live_close_rest_offset_v1.py \
  dashboard/research_charts/hlm_live_close_rest_hedge_fill_ref_v1.py \
  dashboard/research_charts/hlm_live_close_rest_execution_v1.py \
  dashboard/research_charts/hlm_live_close_rest_trigger_v1.py \
  dashboard/research_charts/hlm_live_service_v1.py \
  dashboard/research_charts/hlm_hedge_execution_v1.py \
  dashboard/research_charts/hlm_hedge_lifecycle_v1.py \
  dashboard/static/js/research/hlm_hedge_manager_v1.js \
  dashboard/templates/research_charts.html \
  dashboard/static/research_trp/pane.html
```

Restart `dashboard.service` + hard refresh after rollback.

Revert preview semantics fields manually if migration was applied.