# Phase 3d.2 — Central State Machine Integration

**Verdict:** `HLM_MODULAR_V2_PHASE3D2_CENTRAL_STATE_MACHINE_INTEGRATION_DEV_VERIFIED`

## Integrated call path (isolated harness only)

```
IsolatedPrivateWsRestWorkerHarness
  → ingest_ws_rest_confirmation_evidence → CentralPositionAuthority
  → integrate_central_reconciliation_after_evidence → CentralReconciliationEvidence
  → optional accounting_recovery_factory → recover_accounting_from_port
  → IntegratedCentralStateComposer.compose → IntegratedCentralStateSnapshot
        └── CentralStateDerivationEvaluator → legacy_bridge → build_central_state_snapshot
```

No order execution, no production worker cutover, no session dual-write.

## Contract

See [CENTRAL_STATE_SNAPSHOT_CONTRACT.md](CENTRAL_STATE_SNAPSHOT_CONTRACT.md).

- `trading_authorization_eligible` is **always False** from the composer.
- `lifecycle_confirmation_eligible=False` defers confirmed lifecycle advancement only; **not** trading permission.

## Phase 3d.1 checkpoint

Tag `HLM_MODULAR_V2_PHASE3D1_CENTRAL_STATE_MACHINE_FOUNDATION_DEV_VERIFIED` on `82c5bc7a`.

## Tests

`tests/hlm_v2/test_central_state_machine_integration.py` — composer lifecycle mirrors, scope alignment, conservative fee overlay, persistence restart, harness snapshot emission, stale ledger recovery gate.

## Remaining blockers

| Blocker | Notes |
|---------|--------|
| Production autonomous worker | Still dual-writes via legacy snapshot |
| Trading Manager | Not implemented; consumes contract when authorized |
| `HLM_V2_ISOLATED_PRIVATE_WS_WORKER` | Opt-in; default OFF |
| SHORT REAL | Unchanged production blockers |
| Safety / coordinator | Separate from state derivation |

## Out of scope

Trading Manager, chart line manager, deploy/restart, TG25, pool changes.