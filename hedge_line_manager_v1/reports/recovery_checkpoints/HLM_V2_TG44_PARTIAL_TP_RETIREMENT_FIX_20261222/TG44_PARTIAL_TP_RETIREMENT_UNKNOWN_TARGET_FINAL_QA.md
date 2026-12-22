# TG44 Partial-TP Retirement — Unknown-Target Final QA (independent, read-only)

Baseline e1148498 · Candidate: unknown-target fix (uncommitted; HEAD == baseline).

## Scope
Modified tracked files exactly: `hlm_live_real_worker_bridge_v1.py`,
`hlm_order_exchange_lifecycle_integration_v1.py`; new test file
`test_hlm_tg44_partial_tp_retirement_worker_ws_v1.py`; this checkpoint dir.
No other tracked modifications. Within approved assignment scope.

## Isolated battery
Archive (baseline + candidate patch; untracked Phase-2 helpers/evidence added):
**47 passed** (partial-TP module 8 incl. 4 new unknown/invalid/later-known-target
and hedge-open-unknown tests; tg26b, partial-tp-ui, ui2-terminal, tg40b-lifecycle,
tg44-independent-defect).

## Independent probes (candidate archive)
- CLOSE_25 unknown target (fill 40): flag=None, tp_state=TP_PARTIALLY_FILLED,
  display active=True, partial_tp_fill_confirmed=False. ✔
- CLOSE_25 known target 100/100: flag=True, TP_FILLED, display retired. ✔
- HEDGE_OPEN_50 unknown target (fill 250): hedge_state=HEDGE_PARTIALLY_FILLED,
  elc exchange_fill_confirmed=False. ✔
- HEDGE_OPEN_50 known target 250/250: HEDGE_FILLED, exchange_fill_confirmed=True. ✔
- Invalid zero target covered by new test. R1–R3 prior verified behavior
  unchanged (same 43 tests green within the 47).

Verdict: **TG44_PARTIAL_TP_RETIREMENT_FIX_DEV_VERIFIED**
(commit/push/recovery tag/deployment remain separate operator-authorised steps).
