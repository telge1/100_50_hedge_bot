# Central reconciliation interface ownership (Phase 3b.4)

## Production authority (unchanged)

| Responsibility | Authoritative module |
|----------------|---------------------|
| Order terminal polling | `hlm_live_order_terminal_v1.resolve_order_terminal` |
| Entry terminal classification | `hlm_live_entry_terminal_reconcile_v1` |
| Post-fill position reconcile | `hlm_central_post_fill_reconcile_v1` |
| Flat lifecycle reconcile | `hlm_live_flat_position_reconcile_v1` |
| Order link setup ownership | `hlm_order_ownership_v1` |
| Worker execution apply + dedup | `hlm_worker_engine_v1` |
| Confirmed positions | `hlm_position_authority_v1` / future `CentralPositionAuthority` cutover |
| Execution JSONL audit | `hlm_execution_trace_v1` |

No competing position store, order ledger, or reconciliation worker in V2 foundation.

## V2 modular authority (foundation)

| Responsibility | Path |
|----------------|------|
| Scope / correlation keys | `reconciliation/contracts.py` |
| Order lifecycle classification | `reconciliation/order_state.py` |
| Execution `execId` registry | `reconciliation/execution_identity.py` |
| Typed evidence bundles | `reconciliation/evidence_models.py` |
| Central evaluator (read-only) | `reconciliation/evaluate.py` |
| WS REST → PA bridge (3b.2) | `reconciliation/position_authority_bridge.py` |
| WS REST → central reconcile (3b.4) | `reconciliation/integrated_reconcile_bridge.py` + harness hook in `isolated_private_ws_worker.py` |
| Observability | `ComponentId.RECONCILIATION` + `ComponentId.POSITION_AUTHORITY` |
| Legacy registry | `reconciliation/legacy_responsibilities.py` |

## Intentional safety (vs legacy)

| Topic | Behavior |
|-------|----------|
| Missing open order | **Not** cancel/fill proof without order history |
| Position qty delta | **Not** fill proof without order/execution evidence |
| Pagination | Incomplete `OpenOrdersReadResult` / history → `rest_complete=False` blockers |
| Duplicates | `ExecutionIdentityRegistry` flags `duplicate_execution_id` / conflicts |
| Registry lifetime | In-process only; restart/replay limits documented in `PHASE_3B4_CENTRAL_RECONCILIATION_INTEGRATION_VERIFICATION.md` |
| Ambiguous ops | `OperationAmbiguityEvidence` → `operation_ambiguous_no_resubmit`; never auto-resubmit |
| Output | `CentralReconciliationEvidence` only — no accounting, SM, TM, or new authorization |

## Direction

`DirectionProfile` maps `position_idx` to primary / hedge roles on order and execution evidence only.