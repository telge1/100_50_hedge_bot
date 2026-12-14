# Phase 3a.3 — Central safety and execution authorization verification

**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Branch:** `feature/hlm-modular-v2-v1`  
**Prior:** `HLM_MODULAR_V2_PHASE3A2_CANONICAL_ORDER_MANAGER_INTEGRATION_DEV_VERIFIED`

## Authorization contract

- **Credential:** `ExecutionAuthorizationCredential` bound to `operation_id`, `correlation_id`, `symbol`, `profile_name`, `operation_kind`, `setup_id`, `trade_generation`.
- **Request:** `ExecutionSafetyRequest` + optional `CoordinatorAuthorizationSnapshot` + `exchange_evidence_confirmed` for risk-increasing creates.
- **Policy:** `CentralSafetyPolicy(session_binding_required=True)` by default on `CentralExecutionPort`.
- **Outcome:** Rejection → `AUTHORIZATION_REJECTED`, transport not invoked.

## Reused guards (injection, not reimplementation)

`hlm_exchange_write_guard_v1`, `hlm_live_p6_real_gate_v1`, coordinator evaluation snapshot, `order_belongs_to_setup`, dual REAL / SHORT PRIMARY flags in `AuthorizationContext`.

## LONG / SHORT tests

`test_safety_execution_authorization.py` — session required, mirrored flows, SHORT blocked, credential mismatch, coordinator denial, exchange evidence, ambiguous resubmit policy.

Updated execution integration tests use session + credential + evidence flags.

## Zero-transport rejection

`CountingTransport` + session-missing / SHORT-blocked / coordinator denial cases assert `calls == 0`.

## Ambiguous outcomes

`resubmit_rejection_for_prior_outcome` returns `ambiguous_outcome_requires_rest_reconciliation` for `ACK_AMBIGUOUS` — no V2 auto duplicate submit.

## Regression gates

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **367 passed** |
| Legacy 62 + 49 | **111 passed** |
| Legacy 62 no `src` | **62 passed** |

## Verdict

### `HLM_MODULAR_V2_PHASE3A3_CENTRAL_SAFETY_AUTHORIZATION_DEV_VERIFIED`

**STOP** — no runtime cutover.