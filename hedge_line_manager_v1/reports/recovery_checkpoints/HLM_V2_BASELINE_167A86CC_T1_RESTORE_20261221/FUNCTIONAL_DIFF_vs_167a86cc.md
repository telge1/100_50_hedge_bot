# Functional diff vs `167a86cc` (post-restore working tree)

## Production code

| Path | vs 167a86cc |
|------|-------------|
| `hlm_live_store_v1.py` | **Identical** |
| `hlm_live_real_worker_bridge_v1.py` | **Identical** |
| `hlm_hedge_overlay_exclusivity_v1.py` | **Identical** |
| `hlm_live_terminal_order_chart_v1.py` | **Identical** |
| `hlm_hedge_manager_v1.js` | **Identical** |
| `hlm_trading_box_v2_authority_v1.py` | **T1 only:** `_order_map_row_trade_generation_current`, `_expected_order_link_generation_for_pick`, `_pick_order_map_row` |

## Tests (additions vs 167a86cc)

| Path | Purpose |
|------|---------|
| `test_hlm_tg36_preview_trading_box_corrections_v1.py` | T1 + outstanding R1 `save_preview` reproductions |
| `test_hlm_tg38_prestart_c1_collection_fix_v1.py` | Pre-start assign/drag/Trading Box/START + outstanding R1 |

No other functional paths under `dashboard/research_charts` or `src/hlm` differ from `167a86cc` in this restore.