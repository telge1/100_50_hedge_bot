# Personally verified functionality matrix (trade_generation 15)

**Operator verification:** ~`2026-12-10T19:27Z` (Bybit + dashboard screenshots)  
**Production code:** `0bc51292`  
**Evidence types:** `O` = operator personal; `A` = sanitized `real_audit.jsonl`; `—` = not independently logged in audit slice reviewed

| Function | Verified | Operator values | Corroboration |
|----------|----------|-----------------|---------------|
| Automatic clean start (pre REAL START) | O, A | tg15 archive | `real_clean_start_applied` `19:23:49Z` |
| Worker trade_generation sync | O, A | entry applied; hedge link `g15` | clean start + `main_long_open` without stale gen |
| REAL START / long market entry 500 | O, A | 500 @ **0.04796** | `main_long_open` `19:23:52Z`, avgPrice 0.04796 |
| Long entry chart overlay | O | correct overlay | — |
| Initial long TP (pre-hedge phase) | O, partial A | chart TP line | `trading_stop_sync` initial `takeProfit` 0.0481 before dynamic |
| Hedge open conditional 250 | O, A | short @ **0.04797** | `line_submit` `hedge_open_50` `g15` `19:23:58Z` |
| Short entry chart overlay | O | correct overlay | — |
| Hedge fill → hedged accounting | O, A | long+short open | `combined_be` fees step @ `19:25:46Z` (post-hedge fees) |
| Combined BE | O, A | **0.04810852** | `trading_stop_sync` `combined_be.price` @ `19:25:45–46Z` |
| Dynamic full long TP | O, A | **0.04812** | `trading_stop_sync` leg `long_tp` `takeProfit` 0.04812, `exit_phase: dynamic` |
| Dynamic full short SL | O, A | **0.04810** | `trading_stop_sync` leg `short_sl` `stopLoss` 0.04810 |
| Partial TP 125 @ 0.04771 | O | per screenshot | — (audit slice for tg15 window did not surface Partial `tpSize` row) |
| Re-Hedge 125 @ 0.04762 | O | per screenshot | — (audit slice for tg15 window showed single `line_submit` hedge_open only) |
| Four open exchange orders | O | 4 orders at verification | — |
| Close Rest placement | — | — | **Not** claimed personally verified this trade |
| Full-trade flat / RESET | — | — | **Not** claimed |

**Not claimed:** browser pool load, unrelated symbols, mock-only paths, consecutive trade #2+ on same session after tg15.