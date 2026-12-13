# HLM Modular V2 — Phase 1b.2 Hedge Open calculator

**Status:** Phase 1b.2 development verified (not personally REAL verified)  
**Branch:** `feature/hlm-modular-v2-v1`  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`  
**Pre-change base:** `53d2ae09` — tag `recovery-pre-hlm-modular-v2-phase1b2-hedge-open-20261213T210800Z`  
**Phase 1b.2 commit:** `8621596b430f60eac6603e98677e5438c6acd452`

## Scope

Extracted **F1** `initial_hedge_qty` and shared `round_qty` only. Left in legacy `hlm_hedge_targets_v1.py`: F2/F4/G1, ratio, lock, `targets_snapshot`. No changes to `hlm_hedge_lifecycle_v1.net_initial_hedge_open_qty` (authorization / pending orders).

## Architecture metrics

| Metric | Before (post 1b.1) | After (1b.2) |
|--------|-------------------|--------------|
| `src/hlm` Python modules | 18 | 21 |
| Legacy baseline JSON (256 / 1904 / 42) | unchanged | unchanged |
| `validate_src_hlm_dependencies` | 0 | 0 |
| Legacy `hlm_*.py` vs `599d08ef` | `hlm_combined_be_v1.py` | + `hlm_hedge_targets_v1.py` (bridge) |

## Regression evidence

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **36 passed** (29 + 7 hedge) |
| `test_isolated_tick_partial_tp_then_rehedge_same_tick` | PASS (V2 + `599d08ef`) |
| Mandatory Phase 1a gates (P5A, P6E race, clean-start lifecycle) | PASS |
| `test_hlm_live_p3_v1.py::test_initial_hedge_qty_long100_short0` | PASS (Q0 100 → qty 50) |
| `test_f1_500_long_yields_250_hedge_open` | PASS |
| `test_hlm_verified_hedge_create_path_restored_v1.py` | PASS (7) |
| `test_hlm_p1hfg_initial_hedge_partial_tp_v1.py` | PASS (11) |
| `test_hlm_f0_manual_sim_v1.py` / `test_hlm_auto_v2_matrix_v1.py` | PASS |
| PYTHONPATH without `src/` | PASS on mandatory + hedge-target imports (bridge bootstrap) |

**Note:** Full `test_hlm_live_p3_v1.py` reports 4 failures on unrelated order-link / preview setup assertions; same count with pre-1b.2 `hlm_hedge_targets_v1.py` at `53d2ae09` (not introduced by F1 extraction). Hedge qty gate above passes.

## Obsolete (not removed)

- In-file F1/`round_qty` body in `hlm_hedge_targets_v1.py` — replaced by modular delegation (LEG-010).

## Recovery tags

| Tag | Role |
|-----|------|
| `recovery-pre-hlm-modular-v2-phase1b2-hedge-open-20261213T210800Z` | Pre–1b.2 @ `53d2ae09` |
| `recovery-hlm-modular-v2-phase1b2-hedge-open-dev-verified-20261213T211500Z` | Post–1b.2 development verification |