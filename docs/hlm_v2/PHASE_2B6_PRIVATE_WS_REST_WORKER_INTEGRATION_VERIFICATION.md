# Phase 2b.6 — Isolated private WS / REST worker integration

**Branch:** `feature/hlm-modular-v2-v1`  
**Binding:** Read-only harness; `HLM_V2_ISOLATED_PRIVATE_WS_WORKER` default OFF.

## Verdict

`HLM_MODULAR_V2_PHASE2B6_PRIVATE_WS_REST_WORKER_INTEGRATION_DEV_VERIFIED`

## Integrated call path

```
FakePrivateWebSocketTransport (position.linear | order.linear)
  → PrivateWsReconnectOrchestrator (optional full loop)
  → PrivateWsNotification (+ symbols, scopes, semantic_hint)
  → WsRestConfirmationNotificationPort
  → WsRestConfirmationCoordinator
  → RestRecoveryRequest (force_fresh=True, semantic hint)
  → SnapshotComposeRestRecoveryPort
  → compose_exchange_snapshot / BybitRestSnapshotPort
  → FakeBybitRestTransport
  → WsRestConfirmationEvidence → IsolatedPrivateWsRestWorkerReceipt
```

No Position Authority, accounting mutation, or order authorization.

## Components

| Piece | Path |
|-------|------|
| Harness (default OFF) | `src/hlm/reconciliation/isolated_private_ws_worker.py` |
| REST recovery adapter | `src/hlm/exchange/bybit/rest/snapshot_recovery_port.py` |
| Semantic corroboration | `src/hlm/exchange/bybit/rest/confirmation_semantics.py` |
| WS semantic hints | `notification_boundary.semantic_hint_from_normalized` |

## Tests

- `tests/hlm_v2/test_reconciliation_isolated_private_ws_worker_integration.py`
- Existing `test_reconciliation_ws_rest_confirmation.py`

## Legacy `execution.linear` / `execution.fast.linear` (replacement plan)

| Legacy consumer | Role | V2 replacement |
|-----------------|------|----------------|
| `hlm_worker_ws_v1` default topics | Fill wake / fast path | `order.linear` WS notify + REST open orders / execution history scope when product requires |
| `hlm_autonomous_worker_v1` priority WS queue | Expedited reconcile after exec WS | Confirmation coordinator + worker bridge (not production-armed) |
| Readiness / overflow resync | Post-gap REST sync | `RestRecoveryPort` on reconnect (2b.3) + per-event confirmation (2b.5/2b.6) |

**Still subscribed in production** — not removed in 2b.6.

## Remaining blockers

- REST open-order pagination incomplete proofs (2a.8).
- Production `RestRecoveryPort` must bypass preview coalesce (`hlm_bybit_read_coalesce_v1`).
- Orchestrator not default-wired in harness worker loop tests use notification port directly + optional full loop.

**Commit:** `6ec05850598ac9c043e3f95a27222aff628c4800`  
**Recovery tag:** `recovery-hlm-modular-v2-phase2b6-private-ws-rest-worker-integration-20261214T074715Z`

## Regression gates (@ checkpoint)

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **323 passed** |
| Legacy 62+49 (+ `src`) | **111 passed** |
| Legacy 62 (no `src`) | **62 passed** |