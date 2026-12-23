# HLM_V2_LONG_TG55_CONFIRMED_EXIT_PRICE_DEV_VERIFIED_20261223

**Marker:** `TG55_DEV_VERIFIED_FINALIZATION_COMPLETE`  
**Independent QA:** `TG55_INDEPENDENT_DEV_VERIFIED`  
**Protocols:** Global **V1.0.2** · HLM Master **V5** · **CONTROLLED**  
**Parent baseline:** `dd29d246530b18af9c87e9318b00c60813875f8a` (TG53 combined)  
**Pre-change recovery:** `HLM_V2_LONG_TG55_LIVE_RECOVERY_20261223` → `dd29d246`  
**RCA:** `hedge_line_manager_v1/reports/log_audit_TG55_20261223/00_TG55_COMPLETE_LIVE_RCA_REPORT.md`

## Runtime correction (1 file)

| File | Change |
|------|--------|
| `dashboard/research_charts/hlm_live_real_exit_lifecycle_v1.py` | `bind_manual_override_meta`: after successful operator override persist, align `exit_legs` confirmed fields for `long_tp` / `short_sl` |

## Tests

| Module | Role |
|--------|------|
| `dashboard/research_charts/tests/test_hlm_tg55_confirmed_long_tp_price_after_operator_amend_v1.py` | TG55 stale REST 0.04972 → amend 0.04979 |
| `dashboard/research_charts/tests/test_hlm_tg28_b2_be_exit_drag_session_mutate_v1.py` | BE exit drag session mutate |
| `dashboard/research_charts/tests/test_hlm_live_real_dynamic_be_exit_lifecycle_v1.py` | Override reset, skip sync |
| `dashboard/research_charts/tests/test_hlm_tg34_be_partial_tp_drag_monitor_v1.py` | Partial-fill / override monitor |

**TG48:** `test_hlm_tg48_native_exit_stale_be_overwrite_v1.py` absent @ `dd29d246` — substitutes above.

## Documented limitations (not regressions)

1. **Pre-existing TG28 failure:** `test_exit_service_drag_success_follows_real_exit` — `format(state.long_tp_price, "f")` → `0.0503` vs `0.05031` on **rejected** mock drag; **identical** on baseline `dd29d246` and candidate.
2. **`ws_confirmed` semantics:** Setting `ws_confirmed=True` on operator bind matches existing `build_exit_leg_record` convention (REST `exchange_confirmed` treated as `ws_confirmed`); not literal private-WS proof.
3. **Worker reconciliation risk:** Later worker tick that **writes** and rebuilds legs via `build_exit_leg_record` + stale REST could refresh confirmed prices **without** calling `bind_manual_override_meta`; TG55 live used `writes=0` while overrides aligned; out of scope for this minimal fix.

## Deployment

**Not deployed.** Production integration requires separate operator-approved merge/deploy; see finalization report for production HEAD compatibility.

## SHORT

Untouched.