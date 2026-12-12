# HLM V1 — Order Authority lifecycle independence (2026-12-12)

**Branch:** `feature/hlm-unified-direction-integration-v1`  
**Pre-change recovery tag:** `recovery-pre-hlm-order-authority-lifecycle-independence-20261212T1115Z` → `96b39182`  
**Parent capability:** Position Authority independence (`96b39182`, tag `recovery-hlm-position-authority-independence-verified-96b39182`)

**Production:** disarmed MainPID **779586** — **no** deploy, restart, REAL arming, exchange writes, or production accounting recovery.

## Semantics

| Concept | Session / lifecycle signal | Notes |
|--------|-----------------------------|-------|
| Exchange partial-TP fill confirmed | `exchange_lifecycle_confirmations.hedge_close_25.exchange_fill_confirmed`, `hedge_lifecycle_p1hfg.tp_state=TP_FILLED` | Order WS / REST order evidence via `apply_owned_order_exchange_lifecycle` |
| Exact partial-TP accounting complete | `hedge_close_25_fill_confirmed` | **Unchanged** — ledger / worker apply only |
| Accounting still pending | `execution_accounting_pending.hedge_close_25`, `execution_accounting_recovery_recommended` | Triggers existing `recover_owned_order_executions`; no fabricated fills |
| Coordinator “partial TP done” gate | `partial_tp_fill_confirmed()` | Exchange **or** accounting (not redefined) |
| Economics (BE / DL-007) | `economics_action_blocked()` | Requires canonical accounting complete + no pending deficit |

## tg20 focused replay (fake transport)

- LONG 500 / SHORT 250 ledger; Order Authority **Filled** 125 on `8b935c01…`; PA SHORT **125**; accounting pending.
- `HEDGE_CLOSE_REST` allowed; `DYNAMIC_BE_EXIT_SYNC` blocked until REST recovery applies `7da3d3dd…` once.
- Post-recovery offline BE ≈ **0.04778165** (tradeable **0.04778**); prod reference **0.04778156** within fee-rounding tolerance.

## Focused tests

`test_hlm_tg20_order_authority_lifecycle_v1.py` (+ tg20 PA / ownership regressions).

## Runtime file SHA256 (candidate)

See `MANIFEST.sha256` in this directory.