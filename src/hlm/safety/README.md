# Central execution safety (Phase 3a.3)

## Purpose

Single authorization boundary for LONG and SHORT primary exchange writes. Injects legacy guard **outcomes** via `AuthorizationContext` and `CoordinatorAuthorizationSnapshot` — does not reimplement coordinator rules.

## Owned state

None (no competing authorization ledger).

## Public interface

| Type | Role |
|------|------|
| `ExecutionAuthorizationCredential` | Single-operation binding (no reuse across symbol/session/generation/kind) |
| `ExecutionSafetyRequest` | Operation + direction + evidence flags |
| `CentralSafetyPolicy` | Session binding required; ownership when link present |
| `evaluate_central_execution_safety` | Fail-closed gate |
| `resubmit_rejection_for_prior_outcome` | Blocks duplicate submit after ambiguous outcome |

## Allowed dependencies

`hlm.core.direction` only (no legacy `research_charts` imports).

## Forbidden dependencies

Bypassing legacy guards, duplicate coordinator engine, strategy calculators.

## Legacy guard reference

`legacy_guard_reference.py` — authoritative modules mirrored at integration boundary.

## Tests

`tests/hlm_v2/test_safety_execution_authorization.py`

## Migration status

Dev verified — production executor still applies legacy guards before cutover.