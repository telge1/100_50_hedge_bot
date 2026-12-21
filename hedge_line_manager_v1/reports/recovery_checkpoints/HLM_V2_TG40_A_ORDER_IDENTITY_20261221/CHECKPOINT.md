# HLM V2 TG40-A — SHORT SL chart-binding order identity correction

- **Baseline:** `9526fe2795826fae1f9d0bca9079869b4ccec90b`
- **Mode:** CONTROLLED / DEV ONLY — no deployment, no REAL activation
- **Root cause:** `automatic_real_chart_binding` / partial-TP bind path could promote a native **SHORT SL** `order_id` onto an **archived** `hedge_close_25` `order_map` row (`ll-c40301ecd019`), duplicating ownership with `exit_legs.short_sl` and quarantining executions (expected applies 3+6+10+106).

## Correction (minimal)

1. `resolve_chart_binding_candidate` — partial-TP binds only non-archived active `hedge_close_25` rows; `native_exit` never selects partial-TP geometry.
2. `partial_tp_resolve_rejected_order_ids` — rejects native `exit_legs.long_tp` / `short_sl` OIDs when `native_order_bound`.
3. `_apply_partial_tp_bind` / reconcile / overlay close-line pick — use candidate resolution; refuse reserved native exit OIDs (`order_id_not_partial_tp`).

## Regression evidence

- Focused: `test_hlm_tg40_a_order_identity_v1.py`, `test_hlm_partial_tp_close_rest_identity_v1.py`, `test_hlm_real_automatic_chart_binding_v1.py`, `test_hlm_partial_tp_native_amend_v1.py` (bind paths).
- Mandatory **115** battery (section 1, worker OFF): **115 passed** — see `VERIFICATION_EVIDENCE.txt`.

## Rollback

Recovery tag on parent baseline: `recovery-pre-hlm-v2-tg40-a-order-identity-20261221T1835Z` → `9526fe27`.

## Out of scope (unchanged)

Re-Hedge calculation, Close Rest lifecycle, manual closure recovery, preview persistence, scheduling.