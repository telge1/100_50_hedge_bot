# HEDGE OPEN order quantity display — independent QA evidence

**Assignment:** `HLM_V2_HEDGE_OPEN_ORDER_QUANTITY_DISPLAY_FIX` → `DEV_VERIFIED` finalization  
**Operating mode:** CONTROLLED · DEV_ONLY  
**Parent baseline:** `8daafd485111e55d1edff2ce0b0400827e99d69f` (`8daafd48`)  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-performance-integration-dev`  
**Branch:** `feature/hlm-v2-performance-integration`  
**Production:** unchanged (`spread_recovery_hedge_short_dev`, `dashboard.service` :3000)

## Root cause (confirmed)

`hedge_cum_filled_qty: "0"` is a non-empty string and was treated as authoritative display qty in:

- `hlm_trading_box_v2_authority_v1.py` (`or` chain + truthy `str(lc_qty).strip()`)
- `hlm_hedge_manager_v1.js` (`mergeTradingBoxCardsWithAuthoritativeStatus`)

Exchange `order_map.qty` / `hedge_submitted_qty` (e.g. 250) was masked while short **position** correctly showed 0.

## Corrected behavior (invariants)

| State | HEDGE OPEN 50% **Menge** | SHORT position (unchanged) |
|--------|---------------------------|----------------------------|
| Pending trigger, cum filled 0 | Order qty 250 (map/submitted) | 0 |
| Partial fill cum 125 | 125 (partial semantics preserved) | per authority |
| Filled | `hedge_cum_filled_qty` | per authority |

No trading logic, chart refresh, guards, or position projection changes.

## Automated regression (executed 2026-12-22 UTC)

From `dashboard/` with `PYTHONPATH=../src:.` and repo `.venv`:

```bash
python -m pytest research_charts/tests/test_hlm_trading_box_v2_authority_v1.py -q
# 11 passed

node tests/test_hlm_hedge_open_order_qty_display_v1.js
# test_hlm_hedge_open_order_qty_display_v1.js: OK
```

New cases: `test_hedge_open_pending_zero_cum_filled_uses_order_map_qty`, `test_hedge_open_partial_fill_keeps_cum_filled_qty`.

## Verdict

**DEV_VERIFIED** for isolated integration-branch candidate (not production, not merge to `hlm-v2`).