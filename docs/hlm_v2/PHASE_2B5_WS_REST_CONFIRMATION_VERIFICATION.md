# Phase 2b.5 — WS-triggered REST confirmation

**Branch:** `feature/hlm-modular-v2-v1`  
**Binding:** WS notifies; fresh complete REST evidence confirms. No trading arms.

## Verdict

`HLM_MODULAR_V2_PHASE2B5_WS_REST_CONFIRMATION_DEV_VERIFIED`

## Implementation

| Piece | Path |
|-------|------|
| Coordinator + evidence types | `src/hlm/reconciliation/ws_rest_confirmation.py` |
| Notification port adapter | `WsRestConfirmationNotificationPort` |
| Injectable REST | existing `RestRecoveryPort` + `ConfigurableFakeRestRecoveryPort` (tests) |
| Notification metadata | `PrivateWsNotification.symbols`, `confirmation_scopes` |
| Freshness fields | `RestRecoveryResult.section_observation_exchange_ms`, request/complete mono |

**Not in scope:** worker wiring, production `RestRecoveryPort` adapter, Position Authority ingest, execution/wallet WS.

## Freshness rules

- `force_fresh=True` on every confirmation request (intent; not sufficient alone).
- Reject when `stale_cache_rejected` or observation exchange ms **<** WS `creationTime` when both present.
- Incomplete or conflicting REST sections → `PENDING` / `REJECTED`, never confirmed absence.
- Stale `connection_generation` on notification or REST result → `REJECTED`.

## Tests

`tests/hlm_v2/test_reconciliation_ws_rest_confirmation.py` — 12 cases (LONG/SHORT mirror, hedge fill, duplicates, partial fill + lag, stale cache, incomplete REST, generation mismatch, conflicts, notification port).

## Regression gates (@ `ec86b297`)

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **317 passed** |
| Legacy 62 (+ `src`) + 49 | **111 passed** |
| Legacy 62 (no `src`) | **62 passed** |

**Recovery tag:** `recovery-hlm-modular-v2-phase2b5-ws-rest-confirmation-20261214T074139Z`

## Remaining blockers

- REST pagination / production cache cutover (Phase 2a.8 carry-forward).
- Production `RestRecoveryPort` binding to `compose_exchange_snapshot` (future slice).
- Legacy `execution.linear` fill wake until REST execution scope is explicitly requested.
- Worker integration explicitly **not** started.