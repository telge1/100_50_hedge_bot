# HLM Modular V2 — Phase 1b.5 Close Rest calculator

**Status:** Development verified (not personally REAL verified)  
**Branch:** `feature/hlm-modular-v2-v1`  
**Pre-change base:** `e096b40b` (Re-Hedge `e0b8df58`)  
**Pre-tag:** `recovery-pre-hlm-modular-v2-phase1b5-close-rest-20261213T223000Z`  
**Phase 1b.5 commit:** _(after commit)_

## Baseline

Behavioral reference: `599d08ef` — offset/trigger file byte-identical pre-bridge; frozen vectors in `tests/hlm_v2/fixtures/close_rest_baseline_599d08ef.json`.

## Extracted

- Offset parse + legacy migration + signed trigger formula.
- Close Rest order qty = `round_qty(remaining hedge leg)` after partial TP eligibility.
- Eligibility: hedge leg must be below 50% of primary.

## Architecture metrics

| Metric | Before (1b.4) | After (1b.5) |
|--------|---------------|--------------|
| `src/hlm` `.py` modules | 38 | 41 |
| Dependency violations | 0 | 0 |

## Regression

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **76 passed** |
| `test_hlm_close_rest_offset_v1.py` | **PASS** |
| `test_hlm_automatic_close_rest_v1.py` | **PASS** |
| `test_hlm_partial_tp_fill_close_rest_gate_v1.py` | **PASS** |
| `test_hlm_dynamic_rehedge_v1.py` | **11 passed** |
| P5 same-tick (isolated) | **PASS** |
| P5 full module | **1 fail** LEG-REG-P5-01 (documented, pre-existing) |

## Known legacy inventory

Nine tracked failures: eight original + LEG-REG-P5-01 — see `docs/hlm_v2/KNOWN_LEGACY_REGRESSION_BASELINE.md`.