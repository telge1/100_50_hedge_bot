# HLM V1 SHORT primary S4B — hedge lifecycle (mock)

**Acceptance:** `HLM_V1_SHORT_PRIMARY_S4_HEDGE_LIFECYCLE_MOCK_VERIFIED`  
**Pre-S4B:** `recovery-pre-hlm-short-s4b-hedge-lifecycle-20261211T1800Z` → `3dc306be`  
**Research plan:** `84306c2a` (`HLM_V1_SHORT_PRIMARY_S4_RESEARCH_IMPLEMENTATION_PLAN.md`)

## Final check A — line-ref fill accounting

**Classification:** Not a structural S4B defect. Affects **(B)** only when the REAL session lacks explicit `primary_side=short` (deferred REAL SHORT init / S6). Authoritative SHORT mock (`start_mock` with explicit preview `primary_side=short`) persists session direction and syncs session accounting on worker apply.

**Normal chain verified** (`test_s4b_final_check_a_e2e_*`): `prepare_line_order` hedge line-ref links → mock `place_prepared` uses prepared `order_link_id` → WS fill → ownership accepted → ledger apply with `positionIdx` on full WS + `primary_side=short` → book = worker ledger = session accounting before `mock_reconcile`.

Reference quantities (400 SHORT Q0): hedge 200 → partial TP 100 → rehedge 200 **or** close rest 0; repeated partial TP cycle after rehedge.

## Final check B — rehedge quantity safety

**LONG mirror:** `pending_partial_tp` = **submitted / open** partial TP quantity (`tp_submitted_qty`, `TP_ACTIVE`/`TP_SUBMITTING`, order_map), **not** confirmed fill. Projected hedge leg subtracts pending TP before computing `need`. Automatic rehedge requires `first_tp_done` or `TP_ACTIVE`/`TP_FILLED`.

**SHORT mirror:** `max(0, 0.5×short − (long − pending_partial_tp))`; `pending_opening_rehedge_qty` / `required_rehedge_qty` accept `primary_side` (Buy open orders for SHORT).

## Focused verification

70 tests: S4B suite (incl. e2e A/B), S2/S3/S3A/S4A, `p1hfg` partial TP, `dynamic_rehedge` LONG qty.

**Exchange writes:** 0.

## Deferred

S5 primary SHORT TP, REAL SHORT START, dynamic BE, combined BE — unchanged.