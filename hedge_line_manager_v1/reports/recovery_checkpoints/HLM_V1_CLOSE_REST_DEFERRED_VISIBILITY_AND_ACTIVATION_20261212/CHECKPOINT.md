# HLM V1 Close Rest deferred visibility and activation

**Date:** 2026-12-12  
**Pre-change recovery tag:** `recovery-pre-hlm-close-rest-deferred-visibility-20261212T1515Z` → `4ddef786`  
**Post-verify tag:** `HLM_V1_CLOSE_REST_DEFERRED_VISIBILITY_AND_ACTIVATION_VERIFIED_20261212`  
**Branch:** `feature/hlm-unified-direction-integration-v1`  
**Deployed production candidate (unchanged):** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`  
**Production:** not deployed; no restart; no exchange writes.

## Scope

- Close Rest deferred / active / terminal projection (panel, preview action_lines, REAL overlay, central snapshot substates).
- Automatic create LastPrice freshness gate (reproduced missing-last eligibility defect; fixed via `trigger_block_for_last_price`).
- Minimal FULL trace: `close_rest_lifecycle_decision` on defer, defer-clear, skip (stale/missing), submit.
- Focused fake-transport verification (Cases A–E, I + existing tg20 deferred activation).

## Preserved (not modified)

- Close Rest payload semantics (`POST /v5/order/create`, Buy Stop Market, idx=2, triggerDirection=1, LastPrice, reduceOnly, closeOnTrigger, 0.5% offset default).
- Dynamic BE stack, Re-Hedge policy, coordinator architecture, accounting gate.

## Focused test evidence

```text
pytest dashboard/research_charts/tests/test_hlm_close_rest_deferred_visibility_activation_v1.py \
  dashboard/research_charts/tests/test_hlm_tg20_close_rest_deferred_activation_v1.py \
  dashboard/research_charts/tests/test_hlm_automatic_close_rest_v1.py  → 14 passed

pytest test_hlm_tg21_lifecycle_accounting_gate_v1.py::test_phase_b_dynamic_be_after_hedge_fill \
  test_phase_c_dynamic_be_after_partial_tp_fill  → 2 passed

pytest test_hlm_exit_order_coordination_v1.py (Re-Hedge / cancel)  → 8 passed, 1 pre-existing failure (qty resize D, baseline `4ddef786`)
```

## Acceptance marker

`HLM_V1_CLOSE_REST_DEFERRED_VISIBILITY_AND_ACTIVATION_VERIFIED` (fake transport only; not REAL create/fill).