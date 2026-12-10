# HLM tg8 — production-equivalent BE execution path

**Status:** `HLM_TG8_REAL_BE_EXECUTION_PATH_VERIFIED`  
**Production baseline:** `90b0219f`  
**Coordinator / intent fix base:** `b4772c65`  
**OM string TP/SL guard:** local change in `fixed_cycle_hedge_bot/order_manager.py` (uncommitted at validation time)

## TypeError

| Item | Result |
|------|--------|
| Reproduced | **YES** |
| Location | `fixed_cycle_hedge_bot/order_manager.py` — pre-fix `take_profit > 0` / `stop_loss > 0` at lines ~874 and ~878 (`90b0219f`) |
| Cause | `set_full_tp_sl` / executor prep passes string `takeProfit` / `stopLoss`; comparison to `int` `0` raises `TypeError` |
| Fix proof | `Decimal(str(...))` normalization before compare; `test_canonical_om_accepts_string_tp_after_decimal_guard` + full-path sync with `Tg8TransportOM` |

Secondary hardening in `b4772c65` (exit-sync write count, bridge Decimal) remains; **primary** production fault aligns with OM guard.

## Production-equivalent path (tg8 fixture)

Evidence: `dashboard/research_charts/tests/fixtures/tg8_be_fault_session_v1.json` (trace `session_saved` 2026-12-10T12:39:44.886Z).

| Input | Value |
|-------|--------|
| Long | 500 @ 0.04850 (string fields in snapshot) |
| Short | 250 @ 0.04848 |
| Mathematical combined BE | 0.04868034 |
| DL-007 center (tradeable) | 0.04869 |
| Normalized Long TP | **0.0487** |
| Normalized Short SL | **0.04868** |

Mock boundary: `Tg8TransportOM._post` only; real `HlmLiveRealExecutor`, `submit_trading_stop_prep`, canonical `set_full_position_trading_stop`.

Exchange posts (sanitized bodies):

- `positionIdx` 1, `tpslMode` Full, `takeProfit` `0.0487`, `tpOrderType` Market
- `positionIdx` 2, `tpslMode` Full, `stopLoss` `0.04868`, `slOrderType` Market

## Coordinator / Partial TP

- Pending `DYNAMIC_BE_EXIT_SYNC` blocks new write reservation via `require_coordinator_write_authorization` → `pending_intent_in_flight:…` (not via `evaluate_trade_coordinator` allow-list alone).
- After successful BE sync: `ORDER_TRIGGER_AMEND` authorized and `require_coordinator_write_authorization` succeeds when pending cleared.

## Focused tests

```text
pytest dashboard/research_charts/tests/test_hlm_tg8_real_be_execution_path_v1.py \
     dashboard/research_charts/tests/test_hlm_personal_tg8_three_defects_fix_v1.py \
     dashboard/research_charts/tests/test_hlm_personal_tg8_be_typeerror_repro_v1.py -q
# 10 passed
```

## Remaining limitations

- Post-first-leg / unknown-exchange intent scenarios not re-run in tg8 module (covered partially in three-defects + `b4772c65` exit-sync `try`/`finally`).
- No live exchange I/O; transport mock only.
- Superseded by commit documented in `HLM_TG8_COMPLETE_FIX_COMMITTED_20261210T1715Z/` (`post_commit_head.txt`).