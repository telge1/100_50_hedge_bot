# HLM V1 — External closure & historical session retirement (2026-12-12)

**Parent functional:** `e45aed60` (disarmed owned recovery)  
**Pre-change tag:** `recovery-pre-hlm-external-closure-historical-retirement-20261212T1215Z` → `5f221bd5`

## Summary

Operators can close positions on Bybit without permanently blocking HLM: **operator-attributed external executions** apply into the **canonical worker ledger** (`data_source=EXTERNAL_ATTRIBUTED`) via disarmed REST `execution/list`, and **`reconcile_historical_session_retirement`** archives evidence then releases the session (or operator-authorized incomplete retirement).

WS ownership remains **quarantine** for unattributed `orderId`s.

## tg20 offline result (fixture)

1. Owned partial TP `7da3d3dd…` / `8b935c01…` → **500 / 125** (disarmed).
2. Attributed external legs (Cross-Lock short `3aec0b2f…`, paired long `2377f99b…`, manual long rest `a49dd062…` / `7aaf5e20…`) → **0 / 0** ledger with exact prices/fees in tests.
3. **Canonical retirement** advances `trade_generation` → 21, `ENTRY_POSITION_FLAT_RECONCILED`, durable archive with worker fills + dedupe + external attribution.
4. **Operator incomplete** path (`operator_historical_retirement_authorization`) retires with `HISTORICAL_SESSION_RETIRED_INCOMPLETE_ACCOUNTING` when ledger residual remains after partial external attribution; clean-start gate passes.

## Remaining economics

Operator-declared **`accounting_position_discrepancy`** (e.g. fee gaps) is **preserved in archive and session**; never presented as fully reconciled (`historical_accounting_incomplete`).

## Production procedure (post cumulative deploy, REAL writes off)

1. `HLM_PRIVATE_READ_ENABLED=1`, `HLM_LIVE_REAL_WRITES=0`, `HLM_LIVE_USER_REAL_ARMED=0`.
2. Record `attributed_external_closures[]` on session (per verified REST row: `order_id`, `exec_id`, `position_idx`, `classification`, optional `cross_lock_pair_exec_id`, `operator`).
3. Run owned recovery (`recover_owned_order_executions` / accounting deficits tick) then **`recover_historical_session_retirement_operator`** (or worker finalize path + operator call).
4. If ledger still non-flat after attributed recovery: set `operator_historical_retirement_authorization` with `acknowledge_incomplete_accounting` before retirement.
5. Do not RESET, force flags, or infer prices from position snapshots.

## Tests

`test_hlm_tg20_external_closure_historical_retirement_v1.py` + disarmed recovery suite — **18 passed** (focused).