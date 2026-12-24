# HLM_SHARED_REHEDGE_CYCLE_TRANSITION — DEV checkpoint (QA_PENDING)

**Mode:** CONTROLLED / APPROVED_MINIMAL_IMPLEMENTATION / DEV_ONLY  
**Baseline (R25):** `5bd9ba41cc9bbf626531687e522969c28799e8eb`  
**LONG reference (TG60):** `4b67057360e16967d636c7e86ed043ad4470ad0e`  
**Branch:** `dev/hlm-v2-shared-rehedge-cycle-transition-20261224`  
**Pre-recovery tag:** `recovery-pre-shared-rehedge-cycle-transition-5bd9ba41-20261224T1710Z` @ `5bd9ba41`

## Root cause (Variant A)

`_apply_lifecycle_substates` can set `REHEDGE_FILLED` before the coordinator tick. The coordinator only incremented `rehedge_cycle_gen` when `rehedge_state == REHEDGE_ACTIVE`, so a full productive fill often left cycle at 0.

## Production change (single file)

`dashboard/research_charts/hlm_live_rehedge_coordination_v1.py`

- After existing gates (`first_tp_done`, exchange fill confirmed, hedge leg at/above target), credit **one** cycle when `rehedge_cycle_gen == submit_cycle`.
- `submit_cycle` = `logical_order_identities[*].order_link_generation - entry_order_link_generation` for the **filled** `re_hedge_50` order (match via lifecycle `rehedge_order_id` / `order_map`; resolve `order_link_id` from `order_map` when lifecycle link missing).
- **No** `order_map.generation` as link-gen substitute, **no** orderLinkId parsing, **no** coordinator-side identity materialization.
- Set `REHEDGE_FILLED` only if still `REHEDGE_ACTIVE` (preserve worker-owned FILLED when already set).

## Productive identity evidence (operator note)

`process_automatic_rehedge_v1` + `prepare_automatic_rehedge` do **not** call `persist_logical_order_identity` / `apply_order_link_to_prepared_order` today. Cycle credit **requires** a persisted `logical_order_identities` row; without it the coordinator **does not** bump (by design). A separate assignment would be needed to persist identity at productive prepare/submit if REAL parity is required.

## Tests (minimal)

| Area | File | Notes |
|------|------|--------|
| Step 7 cycle credit | `test_hlm_phase2_execution_accounting_recovery_v1.py` | Assert cycle +1 after coord; test bind helper persists identity (transport fidelity); productive bind simulation only |
| Idempotent two-cycle credit | `test_hlm_dynamic_rehedge_v1.py` | LONG + SHORT parametrized |
| No identity → no credit | `test_hlm_dynamic_rehedge_v1.py` | Stale / missing identity |

**Not in assignment scope:** `test_hlm_phase3_shared_rehedge_two_cycle_parity_v1.py` (pre-existing harness failure: `save_preview` `root=dict`).

## Local verification

| Suite | Result | Evidence |
|-------|--------|----------|
| Step 7 (7 nodes) | PASS | in-session |
| Dynamic rehedge cycle (3 nodes) | PASS | in-session |
| R25 group-wise regression (Step6b layout) | **283/283 PASS** | `/tmp/r25-273-groupwise-20261224T171826/` (R25 **273** + 10 nodes from expanded phase2/dynamic on branch) |
| Unique union regression | **260/260 PASS** | `/tmp/r25-273-candidate-qa-20261224T171716/` |
| Network isolation env | `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`, `HLM_TEST_ALLOW_EXCHANGE_MOCK=1`, Bybit guard installed in phase2 fixture |

Independent QA with full `unshare`/`bwrap` bundle pending (not run in this commit).

## Rollback

Checkout `5bd9ba41` or peel `recovery-pre-shared-rehedge-cycle-transition-5bd9ba41-20261224T1710Z`.