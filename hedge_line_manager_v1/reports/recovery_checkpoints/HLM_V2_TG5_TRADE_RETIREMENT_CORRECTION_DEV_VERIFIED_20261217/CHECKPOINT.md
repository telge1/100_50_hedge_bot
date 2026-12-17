# HLM V2 TG5 trade retirement correction — DEV_VERIFIED (2026-12-17)

**Status:** DEV_VERIFIED (offline regression). **Production:** not deployed.

## Scope

Canonical trade retirement fixes A–C (TG5-class incomplete retirement):

- **A:** Defer `position_authority_conflict` / `worker_ledger_not_flat` at authoritative exchange-flat when stale accounting-only conflicts; reach existing deficit recovery.
- **B:** `_apply_flat_session_release` clears `confirmed_position_snapshot` and related accounting residue; accounting-pending path clears snapshot on exchange-flat deferral.
- **C:** SAFE RESET calls `_canonical_session_retirement_at_exchange_flat` (no three-field fake reconcile).
- **Fix:** Instantiate `HlmWorkerEngine` in flat lifecycle deficit recovery (latent `ensure_setup` TypeError).

## Candidate

Branch: `recovery/hlm-v2-cr-rh-coord-correction-20261217` (post-commit SHA recorded in tag).

Production candidate **`f3f0b9ca`** and GOLDEN six-byte manifest **unchanged**.

## Verification (network-isolated)

| Suite | Result |
|-------|--------|
| `dashboard/research_charts/tests/test_hlm_tg5_trade_retirement_correction_v1.py` | 6 passed |
| `tests/hlm_v2/` | 784 passed, 5 skipped |
| `tests/hlm_v2/test_architecture_import_graph.py` + package structure | 18 passed |
| Mandatory legacy gates 111+62+49 | `HLM_V2_MANDATORY_LEGACY_REGRESSION_GATES_PASS` |

## Rollback

Restore `flat_position_lifecycle.py`, `hlm_safe_reset_setup_v1.py`, `hlm_live_real_clean_start_v1.py`, `hlm_flat_accounting_recovery_v1.py` from pre-change recovery tag.