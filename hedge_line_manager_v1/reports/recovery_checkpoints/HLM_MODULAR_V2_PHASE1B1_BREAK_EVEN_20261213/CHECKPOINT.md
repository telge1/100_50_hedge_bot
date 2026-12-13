# HLM Modular V2 — Phase 1b.1 Dynamic Break-even Calculator

**Status:** Phase 1b.1 development verified (not personally REAL verified)  
**Branch:** `feature/hlm-modular-v2-v1`  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`  
**Pre-change base:** hygiene policy commit (see tag `recovery-pre-hlm-modular-v2-phase1b1-break-even-20261213T200500Z`)  
**Phase 1b.1 commit:** `169eb645031e65349b47ef6c2313c4ffe59e16c7e`

## Delivered

- Authoritative calculator: `src/hlm/strategy/break_even/` (`models.py`, `calculator.py`, `__init__.py`)
- Legacy bridge: `dashboard/research_charts/hlm_combined_be_v1.py` (adapter + `sys.path` bootstrap only)
- Component tests: `tests/hlm_v2/test_break_even_calculator.py`
- Inventory: `LEG-001`, `DUP-001` in `docs/hlm_v2/LEGACY_RETIREMENT_INVENTORY.md`

## `_ZERO` / `_FC` bridge compatibility

`hlm_expected_exit_pnl_v1` imports private `_FC` and `_ZERO` from `hlm_combined_be_v1`. Extraction removed the in-file formula body; the bridge re-exports `_FC` via `DEFAULT_FEE_CLOSE` and defines `_ZERO = Decimal("0")` / `_EPS` unchanged from the pre-extraction module so P&L helpers keep identical constants—**not** a second formula implementation.

## Architecture metrics

| Metric | Before (pre-1b.1 @ hygiene HEAD) | After (1b.1) |
|--------|----------------------------------|--------------|
| Legacy `hlm_*.py` @ reference diff | — | **1 file** (`hlm_combined_be_v1.py` bridge only) |
| `src/hlm` Python modules | 15 | 18 |
| Legacy baseline JSON (`hlm_module_count` / edges / mutual pairs) | 256 / 1904 / 42 | unchanged (legacy graph tool input unchanged) |
| `validate_src_hlm_dependencies` violations | 0 | 0 |

## Regression evidence

| Gate | `599d08ef` ref worktree | V2 candidate + `src` | V2 candidate, no `src` |
|------|-------------------------|----------------------|------------------------|
| `test_isolated_tick_partial_tp_then_rehedge_same_tick` | PASS | PASS | PASS |
| `test_hlm_p5a_combined_be_v1.py` (11) | PASS | PASS | PASS |
| `test_hlm_separation_p6e_race_regression_gate_v1.py` | PASS | PASS | PASS |
| `test_hlm_clean_start_worker_generation_full_backend_lifecycle_v1.py` (5) | PASS | PASS | PASS |
| `tests/hlm_v2/` | — | **29 passed** | — |

Coordinator P5 isolated tick test: **PASS** on unmodified `599d08ef` and on V2 candidate (no regression vs reference).

## Commands

```bash
export PYTHONPATH="$ROOT/dashboard:$ROOT/src:$ROOT:$POOLS"
python -m pytest tests/hlm_v2/ -q
cd dashboard && PYTHONPATH="$ROOT/dashboard:$ROOT:$POOLS" python -m pytest -q \
  research_charts/tests/test_hlm_p5a_combined_be_v1.py \
  research_charts/tests/test_hlm_trade_coordinator_p5_enforcement_v1.py::test_isolated_tick_partial_tp_then_rehedge_same_tick
```

## Recovery tags

| Tag | Role |
|-----|------|
| `recovery-pre-hlm-modular-v2-phase1b1-break-even-20261213T200500Z` | Pre–1b.1 code @ hygiene policy |
| `recovery-hlm-modular-v2-phase1b1-break-even-dev-verified-20261213T201500Z` | Post–1b.1 development verification |