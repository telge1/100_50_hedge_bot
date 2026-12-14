# Reconciliation

## Purpose
Flat reconcile, retirement, post-fill.

## Owned state
None.

## Public interface

- `WsRestConfirmationCoordinator` — targeted REST confirmation from `PrivateWsNotification`
- `WsRestConfirmationNotificationPort` — `PrivateWsNotificationPort` adapter (evidence only)
- `WsRestConfirmationEvidence` / `WsRestConfirmationStatus`

## Allowed dependencies
positions, accounting.

## Forbidden dependencies
execution.

## Tests
flat reconcile + retirement tests.

## Migration status

Phase **2b.6** — isolated worker harness (`IsolatedPrivateWsRestWorkerHarness`, default OFF) wired to compose-backed `RestRecoveryPort`.

Phase **3b.2** — optional `CentralPositionAuthority` on harness; `position_authority_bridge` ingests CONFIRMED evidence via `compose_snapshots` correlation (fake exchange only).
