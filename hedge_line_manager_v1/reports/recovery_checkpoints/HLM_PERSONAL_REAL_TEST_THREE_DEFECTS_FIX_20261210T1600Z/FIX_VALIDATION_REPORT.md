# HLM personal REAL test — three defects fix validation

**Status:** `HLM_PERSONAL_REAL_TEST_THREE_DEFECTS_FIX_READY_FOR_PERSONAL_TEST`  
**Base:** `90b0219f`  
**Fix commit:** see `git log -1` after apply

## 1. TypeError (BE tick 12:39:44Z)

| Item | Detail |
|------|--------|
| Production evidence | `execution_fault` / `TypeError: '>' not supported between instances of 'str' and 'int'` — no stack in audit at `90b0219f` |
| Timeline | After `pending_intent_transition` **reserved** for `tc-DYNAMIC_BE_EXIT_SYNC-4cbb82095b3f`; before any `trading_stop_sync` / `real_be_exit_sync_applied` |
| Likely function | `sync_dynamic_exits_to_real_exchange` → `HlmLiveRealExecutor.submit_trading_stop_prep` (first exchange leg after coordinator staging) |
| Failing expression | **Not provable from logs**; guarded boundary: `int(out.get("actual_exchange_writes") or 0)` in exit sync revision gate; `Decimal(str(accounting.long_qty))` in worker bridge BE denial branch |
| Variables | N/A without traceback — future faults record `traceback` on `execution_fault` audit rows |

**Correction:** `try`/`finally` on BE leg loop finalizes coordinator intent; `recover_dynamic_be_exit_coordinator_intent_on_fault` on local exceptions; bridge-level recovery duplicate.

## 2. Long entry overlay (tg8)

| Before | Stale top-level `0.048` preferred over `confirmed_position_snapshot.long_avg` `0.0485` |
| After | `authoritative_long_entry_fill_price()` prefers confirmed snapshot for current `trade_generation`; flat-reconcile clears stale top-level fields |

**Proof:** `test_long_entry_overlay_prefers_confirmed_snapshot_over_stale_top_level` — overlay price `0.0485`.

## 3. Short entry / panel

Confirmed snapshot `short_avg` `0.04848` used via `authoritative_short_entry_fill_price` in `hlm_live_real_status_v1` (removes hardcoded fallback when snapshot present).

## 4. BE execution path (mocked)

`test_be_sync_finalizes_intent_and_calls_trading_stops` — BE `0.04868034`, `submit_trading_stop_prep` called, pending intent terminal.

## 5. Partial TP

Orphaned BE intent was root blocker (`pending_intent_in_flight:tc-DYNAMIC_BE_EXIT_SYNC-…`); intent recovery restores coordinator path for native amend (no safety loosening).

## 6. Tests run

```text
pytest tests/test_hlm_personal_tg8_three_defects_fix_v1.py
pytest tests/test_hlm_personal_tg8_be_typeerror_repro_v1.py
pytest tests/test_hlm_real_ws_accounting_and_chart_fix_v1.py
pytest tests/test_hlm_live_real_dynamic_be_exit_lifecycle_v1.py
```

## 7. Limitations

- Exact TypeError source line requires personal re-test with traceback capture or live repro against Bybit OM.
- `PREVIEW_SIM_SYNC_STALE` unchanged — audit showed non-causal; no narrow isolation patch applied.
- No exchange writes performed in validation.

## 8. Deployment

Restart dashboard (and autonomous worker process) after deploy. No REAL flag or pool changes.