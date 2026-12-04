# HLM P1H-D — Deploy completion (code only)

**Fix commit:** (see `git log -1` on branch after push)  
**Tag:** `HLM_P1HD_REAL_PENDING_ENTRY_CHART_DRAG_PASS`  
**Production baseline:** `60459e73` — **dashboard not restarted** (operator approval required)

## Delivered

- Pending entry order bind (`orderId`, price, leaves qty) on readonly paths
- Green `long_limit_real` overlay with `pending_entry` ownership
- Panel `REAL PENDING ENTRY` / `EXCHANGE_PENDING_ENTRY` / snapshot `active`
- `ensureRealPoll` + overlay refresh after START while pending
- `PENDING_ENTRY_SESSION_ACTIVE` START guard
- Tests: P1H-D + P1H/P1H-B/P1H-C regression green

## Operator next step

1. Pull + restart `dashboard.service` when approved.
2. Hard-refresh chart; confirm `POST /api/research/hlm/live/real/state` returns `pending_entry_display` and `entry_order_bind.updated`.
3. Browser drag test → single amend (do not use Cursor for exchange writes).

**Exchange writes in this step:** 0