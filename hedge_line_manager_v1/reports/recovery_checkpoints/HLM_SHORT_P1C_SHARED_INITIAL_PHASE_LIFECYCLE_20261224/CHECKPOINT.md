# HLM SHORT P1C — shared initial-phase lifecycle (Wave 1 + Wave 2)

**Assignment:** `SHORT_P1C_SHARED_INITIAL_PHASE_LIFECYCLE`  
**Baseline:** `4973eb9a` (R19 `SHORT_P1B_STEP_2_FINAL_DEV_VERIFIED`)  
**Pre-recovery tag:** `recovery-pre-hlm-v2-short-p1c-shared-initial-phase-lifecycle-4973eb9a-20261224T0930Z`  
**Coordination:** `development-standards` @ `22be0f5` (§5.10 precision scope)  
**Status:** `SHORT_P1C_SHARED_INITIAL_PHASE_LIFECYCLE_QA_PENDING` — no DEV_VERIFIED self-sign

## Scope delivered (15 production + 3 tests)

Wave 1: initial SHORT TP drag/operator amend + TG55 `short_tp` mirror.  
Wave 2: setup completion + DL007 long hedge remainder; coordinator unblock **only** `INITIAL_LONG_TP_SETUP_COMPLETION` + `DL007_SHORT_REMAINDER` (`OPENING_HEDGE_CANCEL` / `TRADE_EXIT_ORDER_CLEANUP` remain blocked for SHORT primary).

## Regression (agent-run)

- P1C tests: 7/7 PASS  
- Step 2 tests: 9/9 PASS  
- SHORT P1A–P1C lineage spot: 53/53 PASS  
- `test_central_trading_manager_foundation.py`: PASS (blocklist parity)

## Out of scope (unchanged)

Hedge-SL, Dynamic BE, worker bridge, REAL-start, production.