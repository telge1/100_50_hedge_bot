# Independent `599d08ef` baseline fixtures

| Field | Value |
|-------|-------|
| Baseline SHA | `599d08ef8f1f3ced73caf3e1bbf532481d50c840` |
| Schema version | `1` |
| Oracle | `tests/hlm_v2/baseline_oracle/` (subprocess, `git show`, no `src/hlm` on `PYTHONPATH`) |
| Regenerate | `python3 tests/hlm_v2/tools/generate_independent_fixtures_599d08ef.py` |

## Decimal serialization

Fixture outputs use either:

- Plain strings for scalar hedge targets (`"2500"`), or
- `{"__decimal__": true, "value": "<format(Decimal,'f')>"}` in dynamic payloads.

## Per-calculator coverage

| Fixture file | Vectors | Source |
|--------------|---------|--------|
| `hedge_f1_baseline_599d08ef.json` | 6 | `initial_hedge_qty` |
| `partial_tp_f2_baseline_599d08ef.json` | 4 | `partial_close_25_qty` |
| `rehedge_f4_baseline_599d08ef.json` | 4 | `re_hedge_target_qty` |
| `emergency_hedge_g1_baseline_599d08ef.json` | 4 | `emergency_hedge_qty` |
| `break_even_baseline_599d08ef.json` | 4 | `combined_be_price` + `net_pnl_at_price` |
| `rehedge_dynamic_baseline_599d08ef.json` | 3 | `initial_rehedge_qty`, `required_rehedge_qty` |
| `close_rest_baseline_599d08ef.json` | 5 triggers + qty rows | Phase 1b.5 capture (`trigger_matrix`, `qty_cases`) |
| `entry_baseline_599d08ef.json` | long/short/limit rows | `long_open_cases` + aligned entry tests |

## Verification tests

`tests/hlm_v2/test_independent_baseline_equivalence.py` — oracle reproduction + modular comparison.