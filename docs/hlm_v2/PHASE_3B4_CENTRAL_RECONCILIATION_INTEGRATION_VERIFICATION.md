# Phase 3b.4 — Central Reconciliation Integration

**Verdict:** `HLM_MODULAR_V2_PHASE3B4_CENTRAL_RECONCILIATION_INTEGRATION_DEV_VERIFIED`

**Branch:** `feature/hlm-modular-v2-v1`  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`

## Integrated call path

```
Fake private WS notification
  → WsRestConfirmationCoordinator + SnapshotComposeRestRecoveryPort (compose open orders + positions)
  → WsRestConfirmationEvidence (CONFIRMED)
  → ingest_ws_rest_confirmation_evidence → CentralPositionAuthority (optional)
  → integrate_central_reconciliation_after_evidence
        · open book from composed snapshot (no extra REST)
        · supplemental read_order_history / read_execution_history only when required
        · CentralReconciliationEvaluator.evaluate → CentralReconciliationEvidence
```

Harness wiring: `IsolatedPrivateWsRestWorkerHarness` (`reconciliation_evaluator`, `reconciliation_plan`, `direction_profile`).

## Targeted REST

| Trigger | REST call |
|---------|-----------|
| Order key absent from composed open book | `read_order_history` (per key) |
| `execution_history_keys` in plan | `read_execution_history` (per key) |
| Explicit `order_history_keys` in plan | `read_order_history` |

Counts exposed on `IsolatedPrivateWsRestWorkerReceipt.supplemental_*_reads`.

## Execution deduplication registry

`ExecutionIdentityRegistry` is **in-process**, bound to evaluator instance (harness shares one evaluator per test/session).

| Topic | Behavior |
|-------|----------|
| Lifetime | Cleared via `registry.clear()` or new evaluator; **not** persisted across dashboard restart |
| Replay | Re-applying same `execId` under same scope → `duplicate_of_prior=True` (evidence retained, not dropped) |
| Restart | New process loses dedup memory — production remains `hlm_worker_engine_v1` authoritative |
| Accounting | No consumption in this phase — duplicates flagged before future accounting wiring |

## Scenarios covered (tests)

- Mirrored LONG/SHORT primary open (open book only, zero supplemental reads)
- Terminal order (empty open book → one order history read)
- Multi-fill 100+100+50 with fee/currency/timestamp preserved on execution evidence
- Duplicate `execId` replay, execution REST conflict, incomplete pagination
- Operation create/amend/cancel ambiguity → `operation_ambiguous_no_resubmit`
- Stale `trade_generation` / connection generation guards
- Hedge / partial / re-hedge / flat chain (filled lifecycle evidence)

## Production blockers (unchanged)

- Legacy terminal polling + worker apply remain authoritative
- Isolated harness default OFF (`HLM_V2_ISOLATED_PRIVATE_WS_WORKER`)
- No accounting, state machine, trading manager, or chart changes
- No REAL / production deploy / TG25 / pool modifications

## References

- `src/hlm/reconciliation/integrated_reconcile_bridge.py`
- `tests/hlm_v2/test_central_reconciliation_ws_rest_integration.py`
- `RECONCILIATION_INTERFACE_OWNERSHIP.md` (integration section)