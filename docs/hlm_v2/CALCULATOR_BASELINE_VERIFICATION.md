# Calculator independent baseline verification (Phase 1e.3)

**Reference commit:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`  
**Oracle:** `tests/hlm_v2/baseline_oracle/` — subprocess, `git show` materialization, **no** `src/hlm` on `PYTHONPATH`.

## Regenerate oracle-backed fixtures

```bash
python3 tests/hlm_v2/tools/generate_independent_fixtures_599d08ef.py
```

## Fixture inventory

| Calculator | Fixture | Oracle-backed |
|------------|---------|---------------|
| Break-even | `break_even_baseline_599d08ef.json` | Yes |
| Hedge F1 | `hedge_f1_baseline_599d08ef.json` | Yes |
| Partial TP F2 | `partial_tp_f2_baseline_599d08ef.json` | Yes |
| Re-Hedge F4 | `rehedge_f4_baseline_599d08ef.json` | Yes |
| Emergency G1 | `emergency_hedge_g1_baseline_599d08ef.json` | Yes |
| Re-Hedge dynamic | `rehedge_dynamic_baseline_599d08ef.json` | Yes |
| Close Rest | `close_rest_baseline_599d08ef.json` | Phase 1b.5 capture + schema |
| Entry | `entry_baseline_599d08ef.json` | 599d08ef qty_state alignment tests |

## Tests

- `tests/hlm_v2/test_independent_baseline_equivalence.py` — modular vs fixtures + oracle reproduction
- Existing per-calculator tests remain; legacy bridge compares are **secondary**

## EQ-01 status

**Closed** for all seven extracted calculators when `test_independent_baseline_equivalence` and per-component tests pass with no fixture/modular drift.