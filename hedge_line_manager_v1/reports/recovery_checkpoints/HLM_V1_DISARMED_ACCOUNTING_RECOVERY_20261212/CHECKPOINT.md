# HLM V1 — Disarmed accounting recovery & tg20 retirement assessment (2026-12-12)

**Parent functional:** `3e1b00d8` (heartbeat flicker)  
**Parent doc:** `23207267`  
**Production:** MainPID `779586`, disarmed — no session/ledger mutation in this delivery

## Authorization correction

**Root cause:** `recover_owned_order_executions` loaded the order manager via `HlmLiveRealExecutor._om_or_load()`, which calls `assert_p6_exchange_writes_forbidden()` and **raises when REAL is disarmed**. Historical fill recovery (GET `/v5/execution/list`) was incorrectly coupled to REAL write arming.

**Fix:** `resolve_order_manager_for_accounting_recovery()` — uses `HLM_PRIVATE_READ_ENABLED` + `load_canonical_order_manager()` for read-only execution list; falls back to injected `_om` or armed `_om_or_load`; flat reconcile history OM reuses the same resolver.

**Unchanged:** No exchange writes on recovery path; `recover_owned_order_executions` still does not require `real_execution_armed()`; private-read fail-closed remains.

## Offline tg20 (trade_generation 20) reconstruction

| Step | Result |
|------|--------|
| Owned partial TP `7da3d3dd…` / `8b935c01…` | REST recovery → ledger **LONG 500 / SHORT 125** (fee 0.00327732 USDT) |
| Disarmed (`HLM_LIVE_REAL_WRITES=0`) | Recovery succeeds via read/injected OM |
| Duplicate REST/WS | Exactly-once (`ledger_complete` / dedupe) |
| Position Authority | Exchange SHORT 125 independent of ledger until recovery; flat REST does not zero ledger alone |
| External `3aec0b2f…`, `a49dd062…` / `7aaf5e20…` | **Quarantine** — not in `order_map`; no HLM attribution |

## Remaining historical accounting discrepancy

After owned recovery the worker ledger correctly shows **500 / 125**, while subsequent **external** exchange closes (Cross-Lock + LONG exit) are **not** bound to HLM `order_map`. Canonical code does **not** fabricate executions or infer prices from position snapshots. Economic closure of the residual 500 LONG + 125 SHORT (and fees) via external activity remains **explicitly unresolved** in HLM accounting until operator-attributed evidence exists — preserve via `accounting_position_discrepancy` / coordinator economics blocks.

**No additional external-accounting module** is required for this delivery; scope for any future work: proven orderId/link binding or operator-declared external attribution only — not automatic Cross-Lock inference.

## Safe tg20 historical retirement

**Cannot fully complete canonical flat release today** while:

1. Exchange-authoritative legs are flat (OK prerequisite), **but**
2. Worker ledger remains **non-flat** (500 / 125) after owned recovery → `assess_flat_release_eligibility` → `worker_ledger_not_flat`, **and**
3. External closure executions remain unattributed.

Supported path after cumulative deploy (REAL still disarmed for recovery):

1. `HLM_PRIVATE_READ_ENABLED=1`, autonomous worker **observe-only** OK.
2. Order Authority + PA refresh from REST (existing).
3. `try_recover_session_accounting_deficits` / per-order `recover_owned_order_executions` for **owned** orders only.
4. If exchange flat but ledger deficits remain → two-phase `FLAT_EXCHANGE_FLAT_ACCOUNTING_RECOVERY_PENDING` (existing); finalize via `maybe_finalize_flat_accounting_recovery_at_worker_tick` when deficits clear.
5. **Do not** force flags, RESET, or delete ledger/dedupe history.
6. Document unresolved external gap; do not mark economics fully reconciled until discrepancy cleared or explicitly accepted.

## Runtime SHA256 (pre-commit)

| File | SHA256 |
|------|--------|
| `hlm_worker_execution_accounting_recovery_v1.py` | see commit manifest |
| `hlm_live_flat_position_reconcile_v1.py` | see commit manifest |

## Tests (21 focused)

`test_hlm_tg20_disarmed_accounting_recovery_retirement_v1.py` (10) + `test_hlm_p6_ws3_execution_recovery_v1.py` + `test_hlm_tg20_order_authority_lifecycle_v1.py` (regression subset).