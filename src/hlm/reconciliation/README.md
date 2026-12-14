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

Phase **2b.5** — WS-triggered REST confirmation dev-verified. No worker integration.
