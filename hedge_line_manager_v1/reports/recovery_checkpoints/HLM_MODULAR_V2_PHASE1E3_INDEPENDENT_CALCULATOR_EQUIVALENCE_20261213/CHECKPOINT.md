# HLM Modular V2 — Phase 1e.3 independent calculator equivalence (EQ-01)

**Status:** Development verified  
**Pre-change base:** `55a292e2` (Phase 1e.2 AST architecture)  
**Pre-tag:** `recovery-pre-hlm-modular-v2-phase1e3-independent-calculator-equivalence-20261213T205814Z`  
**Functional commit:** _(record after commit)_

## Delivered

- Subprocess baseline oracle: `tests/hlm_v2/baseline_oracle/` (`git show 599d08ef`, no `src/hlm` on `PYTHONPATH`)
- Oracle-backed fixtures + generator: `tests/hlm_v2/tools/generate_independent_fixtures_599d08ef.py`
- `tests/hlm_v2/test_independent_baseline_equivalence.py`
- `docs/hlm_v2/CALCULATOR_BASELINE_VERIFICATION.md`, `tests/hlm_v2/fixtures/BASELINE_FIXTURES.md`
- Audit Appendix C — EQ-01 **closed**

## Regression

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **135 passed** |
| Mandatory legacy bundle (6 modules) | **62 passed** |
| Legacy bundle without `src` on `PYTHONPATH` | **62 passed** |
| P5 same-tick isolated | **1 passed** |
| Observability lifecycle (not slow) | **24 passed** |

No new failures vs documented eleven legacy inventory.

## Equivalence

No unexplained modular vs `599d08ef` oracle discrepancies in scoped vectors.