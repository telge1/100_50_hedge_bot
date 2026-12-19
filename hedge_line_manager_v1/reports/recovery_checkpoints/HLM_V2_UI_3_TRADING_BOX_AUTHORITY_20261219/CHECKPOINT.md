# HLM V2 — UI-3 Trading Box Authority (2026-12-19)

## Protocol

Global Master Development Protocol **V1.0.2** · HLM Master Operating Protocol **V5** · **CONTROLLED**

| Item | Value |
|------|--------|
| Pre-change baseline | `28950457` (includes LOG-3) |
| Pre tag | `recovery-pre-hlm-v2-ui-3-trading-box-authority-20261219T131800Z` |
| Post tag | `recovery-hlm-v2-ui-3-trading-box-authority-20261219T132000Z` @ `76511b5b` |

## Delivered

- Server-authoritative `trading_box_v2` via `hlm_trading_box_v2_authority_v1.py`
- `session_doc` + Close Rest visibility at all attach sites
- Frontend: payload-only paint; clear absent cards (no client merge)
- Flat retired: strategy preview cards only (no close_rest, no stale REAL)

## Verification

```bash
PYTHONPATH=src:dashboard:. pytest -q \
  dashboard/research_charts/tests/test_hlm_trading_box_v2_authority_v1.py \
  dashboard/research_charts/tests/test_hlm_flat_cancel_verification_ui3_v1.py \
  tests/hlm_v2/test_dashboard_chart_api_integration.py \
  tests/hlm_v2/test_trading_box_and_drag_sync_browser_v2.py::test_drag_updates_preview_and_trading_box_v2 \
  dashboard/research_charts/tests/test_hlm_post_trade_template_completion_v1.py
```

## Cancel policy (unchanged — UI-3 report)

- Owned cancel: `cancel_all_setup_orders_real` filters by `order_belongs_to_setup`.
- Flat release re-check: after cancel `ok`, `prefetch_exchange_snapshot` must show `open_orders_total == 0` or release stays blocked (`open_orders_remain`).
- **Note:** `cancel_all_setup_orders_real` returns top-level `ok: True` after the loop even when individual cancels fail; release safety relies on the **second** eligibility check, not cancel aggregate `ok` alone.

No deployment or exchange writes.