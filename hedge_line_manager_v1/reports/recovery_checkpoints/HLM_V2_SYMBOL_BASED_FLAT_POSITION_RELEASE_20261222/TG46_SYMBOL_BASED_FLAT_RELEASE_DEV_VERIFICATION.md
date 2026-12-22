# HLM V2 Symbol-Based Flat Position Release (TG46)

**Status:** superseded by `DEV_VERIFIED_FINALIZATION.md` / `HLM_V2_SYMBOL_BASED_FLAT_POSITION_RELEASE_FINALIZATION_COMPLETE`  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-tg46-flat-release-dev`  
**Branch:** `feature/hlm-v2-symbol-based-flat-release`  
**Baseline:** `8daafd485111e55d1edff2ce0b0400827e99d69f`  
**Mode:** CONTROLLED / DEV_ONLY — **no commit/push**, no production, no exchange, no TG46 recovery execution.

## Approved logic (minimal)

Exchange-confirmed symbol positions drive **physical** flat release when all existing gates pass (open orders, entry inflight, PA leg alignment, complete snapshot). Historical **ledger residual alone** no longer defers release via `apply_exchange_flat_accounting_pending` when deficits are **only** `ledger_residual_qty` after recovery attempts.

## Code touchpoints

| Area | Change |
|------|--------|
| `src/hlm/reconciliation/flat_position_lifecycle.py` | Symbol-flat helpers; PA-aligned ledger veto removal; archive residual → `_apply_flat_session_release` |
| `dashboard/research_charts/hlm_live_flat_position_reconcile_v1.py` | Bridge re-exports for tests (`_ingest_*`, `_maybe_release_symbol_guard`) |
| `dashboard/research_charts/hlm_historical_session_retirement_v1.py` | Disarmed historical path still detects ledger gap for operator authorization |

**Preserved:** accounting recovery attempts first; owned-order deficits still block; incomplete snapshots block; generation advance via `_apply_flat_session_release`; no synthetic fills.

## Operator-approved test updates

TG30/TG32 ledger-residual cases now expect `symbol_based_flat_release_with_ledger_residual_archived` (documented in test headers).

## Verification (DEV)

```bash
cd /home/telgenbuescher/git_worktrees/hlm-v2-tg46-flat-release-dev
PYTHONPATH=dashboard:src:. python3 -m pytest \
  dashboard/research_charts/tests/test_hlm_tg46_symbol_based_flat_release_v1.py \
  dashboard/research_charts/tests/test_hlm_tg30_flat_reconcile_ledger_residual_v1.py \
  dashboard/research_charts/tests/test_hlm_tg32_flat_reconcile_pa_propagation_v1.py \
  dashboard/research_charts/tests/test_hlm_tg20_disarmed_accounting_recovery_retirement_v1.py \
  dashboard/research_charts/tests/test_hlm_tg20_external_closure_historical_retirement_v1.py \
  dashboard/research_charts/tests/test_hlm_p6_ws4_authoritative_flat_reconcile_v1.py \
  dashboard/research_charts/tests/test_hlm_p1hec_flat_position_reconcile_v1.py -q
```

**Result:** 51 passed (independent dev run).

## Git

Uncommitted working tree only — await independent QA before commit/push.

**End:** `HLM_V2_SYMBOL_BASED_FLAT_POSITION_RELEASE_QA_PENDING`