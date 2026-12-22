# HLM_V2_EXISTING_ACCOUNTING_PENDING_SYMBOL_FLAT_RELEASE — DEV_VERIFIED

**Verdict:** `HLM_V2_EXISTING_ACCOUNTING_PENDING_SYMBOL_FLAT_RELEASE_DEV_VERIFIED`  
**Independent QA:** completed (operator confirmation in finalization assignment)  
**Baseline:** `bec3a1b3`  
**Worktree:** `hlm-v2-tg46-corrections-integration-dev`  
**Branch:** `feature/hlm-v2-tg46-corrections-integration`

## Candidate identity (pre-commit)

| Item | Value |
|------|--------|
| Parent commit | `bec3a1b3` (docs tip; functional neighbor `6c51d46b`) |
| Runtime change scope | 2 files only (see deploy supplement manifest) |
| New offline tests | `test_hlm_tg46_accounting_pending_symbol_flat_finalize_v1.py` (7 cases) |
| Fixtures | `tests/fixtures/tg46_production_accounting_pending_20261222/` |

## Pytest evidence (finalization run)

**42 passed** (core + finalize negatives + state events):

- `test_hlm_tg46_symbol_based_flat_release_v1.py`
- `test_hlm_tg46_terminal_flat_release_push_v1.py`
- `test_hlm_tg30_flat_reconcile_ledger_residual_v1.py`
- `test_hlm_tg32_flat_reconcile_pa_propagation_v1.py`
- `test_hlm_tg20_disarmed_accounting_recovery_retirement_v1.py`
- `test_hlm_tg46_accounting_pending_symbol_flat_finalize_v1.py` (includes open position, open orders, in-flight, owned-order deficit negatives)
- `test_hlm_dashboard_state_events_v1.py`

**3 pre-existing failures** on baseline `bec3a1b3` (not introduced by this candidate):

- `test_hlm_tg32_autonomous_accounting_completion_v1.py` ×2
- `test_hlm_tg32_live_service_accounting_completion_v1.py` ×1

Cause: stale PA in fixture vs REST-flat ingest enables direct symbol-based flat release; tests expect deferred `accounting_recovery_pending`.

## Production release blocker (prior assignment, preserved)

Documented: `HLM_V2_TG46_PRODUCTION_SYMBOL_BASED_FLAT_RELEASE_BLOCKED`  
Path (production root): `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG46_PRODUCTION_SYMBOL_BASED_FLAT_RELEASE_20261222/`

**Blocker chain:** `needs_flat_position_lifecycle_reconcile` false when `real_session_active=false` → authorized `live_real_state` / `maybe_flat_reconcile` skipped; `maybe_finalize_flat_accounting_recovery_at_worker_tick` stopped on `worker_ledger_not_flat_after_recovery` (500/250). **This candidate closes that gap** in the finalize path only.

## Fixture security

- No API keys / secrets (`rg` negative; `has_credentials` false on session JSON keys).
- Checksums: `fixture_security.sha256`
- Isolated under `tests/fixtures/`; not loaded at runtime in production.

## Git tags (recorded post-commit in FINALIZATION_COMPLETE.md)

- Pre-recovery on baseline: `recovery-pre-hlm-v2-existing-accounting-pending-symbol-flat-release-20261222T163500Z` → `bec3a1b3`
- DEV_VERIFIED: `HLM_V2_EXISTING_ACCOUNTING_PENDING_SYMBOL_FLAT_RELEASE_DEV_VERIFIED_20261222`
- Post-recovery: `recovery-post-hlm-v2-existing-accounting-pending-symbol-flat-release-20261222T163500Z`