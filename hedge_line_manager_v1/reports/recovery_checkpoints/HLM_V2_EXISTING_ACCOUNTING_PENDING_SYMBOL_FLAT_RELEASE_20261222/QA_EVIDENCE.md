# HLM V2 — existing accounting-pending symbol flat release (DEV implementation)

**Status:** `HLM_V2_EXISTING_ACCOUNTING_PENDING_SYMBOL_FLAT_RELEASE_DEV_VERIFIED`  
**Baseline:** `bec3a1b3`  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-tg46-corrections-integration-dev`  
**Branch:** `feature/hlm-v2-tg46-corrections-integration`  
**Mode:** CONTROLLED · DEV_ONLY · no production change · no commit

## Protocol

| Item | Value |
|------|--------|
| Global Master Development Protocol | V1.0.2 |
| HLM Master Operating Protocol | V5 · CONTROLLED |
| Plan | `HLM_V2_EXISTING_ACCOUNTING_PENDING_SYMBOL_FLAT_RELEASE_MINIMAL_PLAN_READY` |

## Implementation summary

1. **`hlm_flat_accounting_recovery_v1.py`** — at `worker_ledger_not_flat_after_recovery`, after existing recovery attempts: exchange snapshot + PA + `assess_flat_release_eligibility`; on exchange-flat with ledger-residual-only deficits and PA alignment, call `_archive_historical_ledger_residual_before_release` then reuse existing `_apply_flat_session_release` block.
2. **`hlm_live_real_worker_bridge_v1.py`** — after `accounting_fin.finalized`, load persisted session and `_try_publish_dashboard_state_after_persist` with reason `worker_flat_accounting_recovery_finalized` (existing deduplication).

## Offline proof (TG46 production snapshot copy)

Fixtures: `dashboard/research_charts/tests/fixtures/tg46_production_accounting_pending_20261222/`  
Tests: `dashboard/research_charts/tests/test_hlm_tg46_accounting_pending_symbol_flat_finalize_v1.py`

| Check | Result |
|-------|--------|
| Recovery attempts run first (spy) | PASS |
| Residual 500/250 archived | PASS |
| TG 46 → 47 | PASS |
| No `accounting_recovery_pending` after finalize | PASS |
| Worker ledger 0/0 new generation | PASS |
| `order_map` / `exit_legs` cleared | PASS |
| Single terminal SSE on worker finalize | PASS |
| Second finalize idempotent (`None`) | PASS |
| Open position negative case still blocked | PASS |

```bash
export PYTHONPATH="$ROOT/src:$ROOT:$ROOT/dashboard"
pytest -q dashboard/research_charts/tests/test_hlm_tg46_accounting_pending_symbol_flat_finalize_v1.py
# 4 passed
```

## Regression suites (requested)

```bash
pytest -q \
  dashboard/research_charts/tests/test_hlm_tg46_symbol_based_flat_release_v1.py \
  dashboard/research_charts/tests/test_hlm_tg46_terminal_flat_release_push_v1.py \
  dashboard/research_charts/tests/test_hlm_tg30_flat_reconcile_ledger_residual_v1.py \
  dashboard/research_charts/tests/test_hlm_tg32_flat_reconcile_pa_propagation_v1.py \
  dashboard/research_charts/tests/test_hlm_tg20_disarmed_accounting_recovery_retirement_v1.py \
  dashboard/research_charts/tests/test_hlm_tg46_accounting_pending_symbol_flat_finalize_v1.py \
  dashboard/research_charts/tests/test_hlm_dashboard_state_events_v1.py
```

**Core suites:** 33 + state-events — **PASS** (see command output in dev worktree).

### Pre-existing failures on baseline `bec3a1b3` (unchanged by this diff)

`test_hlm_tg32_autonomous_accounting_completion_v1.py` and `test_hlm_tg32_live_service_accounting_completion_v1.py` (3 tests) expect `accounting_recovery_pending` after flat reconcile with stale PA; baseline already returns direct `symbol_based_flat_release_with_ledger_residual_archived` / `ENTRY_POSITION_FLAT_RECONCILED` when REST flat ingest aligns PA. Verified by stashing this assignment’s two-file diff and re-running one failing test — **still fails on pristine baseline**.

## Production isolation

No edits under `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` production root for this assignment.

## Finalization regression (42 + 3 pre-existing)

**42 passed:** suites listed in `DEV_VERIFIED_FINALIZATION.md` including finalize-path negatives (open orders, in-flight, owned-order deficit).

**3 failed (pre-existing on `bec3a1b3`):** TG32 autonomous / live_service accounting completion tests.