# Cumulative deployment manifest (candidate, not deployed)

| Role | SHA / tag |
|------|-----------|
| Production (disarmed) | MainPID **779586** — baseline code at operator discretion; **not** updated by this task |
| Prior candidate (PA independence) | `96b39182` — `recovery-hlm-position-authority-independence-verified-96b39182` |
| Pre-change (this scope) | `recovery-pre-hlm-order-authority-lifecycle-independence-20261212T1115Z` → `96b39182` |
| Post-change (this scope) | *(fill after commit)* |
| Frozen REAL baseline (untouched) | `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` → `0bc51292` |

## Functional delta vs `96b39182`

- Owned Order WS → session `exchange_lifecycle_confirmations` + lifecycle `tp_state` without setting `hedge_close_25_fill_confirmed`.
- Explicit exchange vs accounting helpers; coordinator uses PA qty for exposure gates; BE/DL-007 economics fail-closed on pending accounting.
- Existing REST `recover_owned_order_executions` hook unchanged; dedupe duplicate Filled order WS.

## Validation

- `test_hlm_tg20_order_authority_lifecycle_v1.py` (4)
- tg20 PA + orderId ownership regressions (13 total in focused bundle)

## Operator actions explicitly not performed

No `:3000` restart, no REAL arming, no exchange writes, no production session / ledger edits.