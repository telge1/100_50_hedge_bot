# Integrity verification — SHORT final integration (minimal)

**Date:** 2026-12-24  
**Baseline:** `6c45d067` → integrated candidates `a608a8bc`, `a866081e`

## Candidate completeness

| Check | Result |
|-------|--------|
| `hlm_live_close_rest_*` vs `a608a8bc` | **0 diff** (already on branch; not re-applied) |
| Execution-binding prod modules vs `a608a8bc` | **0 diff** (staged) |
| S2 BE prod + static vs `a866081e` | **0 diff** (staged) |
| `dea0e351` harness paths | **not staged** |

## LONG protection (diff scope)

- Integration delta is **only** vs `6c45d067`; production LONG TG60 `4b670573` not modified in this worktree.
- Shared modules retain direction-parameter branching; no new SHORT-only engines.

## Syntax / import (this integration)

```bash
python3 -m compileall -q dashboard/research_charts/hlm_exit_service_v1.py \
  dashboard/research_charts/hlm_live_{partial_tp_bind,partial_tp_order_resolve,real_session,rehedge_bind,rehedge_coordination,rehedge_execution}_v1.py
```

## Reused test evidence (not re-run as Gate-E)

- S0/S1: R25-273 and close-rest binder logs in `HLM_SHORT_FINAL_INTEGRATION_S0_S1_20261224/CHECKPOINT.md`.
- Candidate `a608a8bc`: 51 focused pytest pass documented in `QA_PENDING_CHECKPOINT_20261224.md`.
- Candidate `a866081e`: `test_hlm_short_dynamic_be_shared_exit_sync_v1.py` passes in isolation on `a866081e`.

### Post-integration minimal run (combined tree)

- `compileall` on integrated prod modules: **PASS**
- `test_hlm_short_dynamic_be_shared_exit_sync_v1.py` + `test_hlm_tg26_a_chart_routing_correction_v1.py`: **12 passed, 1 failed, 1 error**
- **Failure:** `test_b_two_rehedge_cycles_unique_links_one_replan_per_fill` — passes on `a866081e` alone, fails after adding shared re-hedge coordination (`a608a8bc`); **no code change applied** (cross-candidate interaction; deferred to testnet/logs).
- **Error:** `test_hlm_tg26_a_chart_routing_correction_v1.py::test_initial_long_tp_chart_assign_sets_chart_line_unified` — collection/runtime setup (not expanded in this assignment).

## Known open items

- `test_hlm_rehedge_after_tp_ack_staging_v1.py` — `CONFIRMED_ACTIVE` import (not fixed).
- Full trade acceptance pending isolated testnet plan.