# HLM tg8 TypeError — complete fix committed

**Status:** `HLM_TG8_COMPLETE_FIX_COMMITTED_READY_FOR_DEPLOYMENT`  
**Parent commit:** `b4772c65` (entry overlay, BE intent recovery, fault tracing)  
**Production fault baseline:** `90b0219f`  
**Final fix commit SHA:** `eb047b9201c2f3ce153c5bfe61818f51997e284d` (also `post_commit_head.txt`; verify with `git rev-parse HEAD` on this commit)

## 1. Original TypeError (production tg8, trade_generation 8)

```text
TypeError: '>' not supported between instances of 'str' and 'int'
```

**Timeline:** After coordinator `pending_intent` reserved for `tc-DYNAMIC_BE_EXIT_SYNC-4cbb82095b3f`; before `trading_stop_sync` / exchange posts.

## 2. Corrected source (`fixed_cycle_hedge_bot/order_manager.py`)

**Pre-fix (`90b0219f`):**

```python
if take_profit is not None and take_profit > 0:
if stop_loss is not None and stop_loss > 0:
```

**Post-fix:** coerce via `Decimal(str(...))` into `tp_val` / `sl_val`; compare `tp_val > 0` / `sl_val > 0`; emit `format(tp_val, "f")` / `format(sl_val, "f")`. Empty string and invalid values become `None` (no TP/SL field — same as omit/cancel leg semantics as before for falsy inputs).

HLM execution path passes string prices from prepared bodies (`takeProfit` / `stopLoss`); float callers from `fixed_cycle_hedge_bot/runtime.py` remain valid via `Decimal(str(...))`.

## 3. Verified BE exchange payloads (mock transport, tg8 fixture)

| Field | Value |
|-------|--------|
| Mathematical BE | `0.04868034` |
| DL-007 long TP | `0.0487` |
| DL-007 short SL | `0.04868` |

**Long TP POST** (`positionIdx` 1): `category` linear, `symbol` DOGEUSDT, `tpslMode` Full, `takeProfit` `0.0487`, `tpOrderType` Market.

**Short SL POST** (`positionIdx` 2): `category` linear, `symbol` DOGEUSDT, `tpslMode` Full, `stopLoss` `0.04868`, `slOrderType` Market.

Evidence: `test_tg8_full_be_path_two_trading_stops` + fixture `tg8_be_fault_session_v1.json`.

## 4. Coordinator evidence

| Check | Evidence |
|-------|----------|
| Intent finalized after successful BE sync | `pending_intent` terminal (`acked` / `completed`) in full-path test |
| Partial TP blocked while BE pending | `require_coordinator_write_authorization` → `pending_intent_in_flight:tc-DYNAMIC_BE_EXIT_SYNC-…` |
| Partial TP authorized after BE | `ACTION_ORDER_TRIGGER_AMEND` allowed + `require_coordinator_write_authorization` succeeds when pending cleared |

## 5. Test isolation

- `HLM_TEST_ALLOW_EXCHANGE_MOCK=1` set only in `test_hlm_tg8_real_be_execution_path_v1.py` fixture (with `HLM_FORBID_LIVE_EXCHANGE_WRITES=0` for that harness).
- Production guard unchanged: `hlm_exchange_write_guard_v1.exchange_writes_explicitly_forbidden()` still blocks when `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` unless test mock flag is set (existing project convention).
- Exchange I/O intercepted by `Tg8TransportOM._post` override; no outbound HTTP.

## 6. Focused validation

```text
pytest dashboard/research_charts/tests/test_hlm_tg8_real_be_execution_path_v1.py \
     dashboard/research_charts/tests/test_hlm_personal_tg8_three_defects_fix_v1.py \
     dashboard/research_charts/tests/test_hlm_personal_tg8_be_typeerror_repro_v1.py \
     order_engine/tests/test_operations_dry_run.py -q
```

Order Manager price-type spot-check: `test_canonical_om_accepts_string_tp_after_decimal_guard` + manual matrix on `Tg8TransportOM` (str/Decimal/float/int/none/zero).

## 7. Limitations (retained)

- Post-first-leg exceptions and unknown exchange outcomes were **not** revalidated in the tg8 reproduction module (covered separately by `b4772c65` exit-sync `try`/`finally`).
- No live exchange writes in validation.
- Deploy requires process restart to load `order_manager.py`; no REAL flag or pool changes in this commit.

## 8. Deployment

Deploy child of `b4772c65` including this commit. Restart dashboard and autonomous worker after deploy.