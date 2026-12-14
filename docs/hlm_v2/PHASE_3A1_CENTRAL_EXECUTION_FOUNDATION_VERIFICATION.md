# Phase 3a.1 — Central execution foundation verification

**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Branch:** `feature/hlm-modular-v2-v1`  
**Prior verdict:** `HLM_MODULAR_V2_EXCHANGE_DEV_ACCEPTED_FOR_CENTRAL_EXECUTION_MIGRATION`  
**Functional baseline:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`

## Existing execution ownership (confirmed)

Production write chain: `HlmLiveRealExecutor` → `central_ops_for_order_manager` / `dispatch_prepared_order` → `CentralOrderOperations` → canonical `BybitOrderManager`. Guards: `hlm_exchange_write_guard_v1`, `hlm_live_p6_real_gate_v1` (dual env REAL arm), coordinator enforcement, `hlm_order_ownership_v1` link checks.

Detail: `EXECUTION_INTERFACE_OWNERSHIP.md`.

## New typed interface

Package `src/hlm/execution/`:

- Requests: create / amend / cancel with full Bybit parameter surface.
- `AuthorizationContext` + `validate_execution_authorization` (fail-closed before transport).
- `ExecutionOperationResult`: `exchange_acknowledged` vs `fill_confirmed` (always false at foundation layer).
- `CentralExecutionPort` + `ExecutionTransportPort` (fake transport in tests only).

## Reused OM responsibilities (not reimplemented)

| Legacy | Responsibility retained |
|--------|-------------------------|
| `hlm_canonical_order_manager_v1` | Sole OM factory |
| `hlm_central_order_ops_bridge_v1` | Side/idx routing to `CentralOrderOperations` methods |
| `order_engine` | POST bodies, `ExchangeCallResult` normalization |
| `hlm_execution_trace_v1` | Authoritative audit trace |

## LONG / SHORT test evidence

`tests/hlm_v2/test_execution_central_foundation.py`:

- Parametrized primary market open (idx 1 Buy / idx 2 Sell).
- Hedge stop open both profiles.
- Reduce-only hedge close (long-primary example).
- Amend + cancel with stable `order_id`.
- SHORT primary blocked without `short_primary_real_permitted`.

## Authorization and failure semantics

| Case | Phase | Transport called |
|------|-------|------------------|
| Coordinator deny | `AUTHORIZATION_REJECTED` | No |
| REAL not armed | `AUTHORIZATION_REJECTED` | No |
| SHORT REAL blocked | `AUTHORIZATION_REJECTED` | No |
| `retCode != 0` | `EXCHANGE_REJECTED` | Yes |
| Ambiguous / timeout | `ACK_AMBIGUOUS` | Yes |
| Transport exception | `TRANSPORT_REJECTED` | Attempted |

## Remaining bypass paths

- Trading-stop prep dispatch (`dispatch_trading_stop_prep`).
- Legacy execution modules calling executor directly.
- Order Lab `CentralOrderOperations` entry (shared transport, not through V2 port).
- Production worker fill path via `execution.linear` WS (exchange blocker P4).

## Regression gates

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **346 passed** (+14 foundation) |
| Legacy 62 + 49 (`src` on `PYTHONPATH`) | **111 passed** |
| Legacy 62 (no `src`) | **62 passed** |

## Verdict

### `HLM_MODULAR_V2_PHASE3A1_CENTRAL_EXECUTION_FOUNDATION_DEV_VERIFIED`

Foundation only — no runtime migration, no exchange writes, no REAL arm on :3000.

**STOP** — do not begin automatic runtime cutover.