# Phase 2a.4 — Order and execution history REST verification

**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Pre-change checkpoint:** `45a49ee9e96368f941c080cd05ba3ae35f5e3614`  
**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`

## Legacy ownership

| Concern | Authority |
|---------|-----------|
| Order history REST | `hlm_bybit_readonly_v1.fetch_order_history_readonly` → `/v5/order/history`, **raw list pass-through** |
| Execution list REST | `fixed_cycle_hedge_bot.order_manager.fetch_execution_list_result` (OM); **no** `hlm_bybit_readonly` wrapper |
| Execution dedupe | `hlm_live_close_rest_hedge_fill_ref_v1.dedupe_execution_rows` (execId identity) |
| Pagination (recovery) | `hlm_worker_execution_accounting_recovery_v1._fetch_execution_pages`, hedge fill ref pages |
| Coalescing | Not on history endpoints in bundle (on-demand reads) |

Exchange-reported fills ≠ local accounting ledger (`hlm_worker_*`).

## V2 contracts (separate)

- `HistoryQueryScope` — symbol, orderId / orderLinkId, limit, startTime, cursor
- `HistoricalOrderSnapshot` + `OrderHistoryReadResult`
- `ExecutionSnapshot` + `ExecutionHistoryReadResult` (dedupe count, raw_row_count)

## Fail-closed

- Auth blocked before transport
- `INCOMPLETE_PAGINATION` when cursor remains and `pagination_complete` not true — not proof of zero fills
- `confirmed_empty_in_scope` only when `ok` + zero rows in **this** query scope
- Malformed rows → `INVALID_PAYLOAD` if no parseable rows remain

No synthetic executions for filled orders.

## Equivalence

| Oracle | Evidence |
|--------|----------|
| Order history shape | Inlined `fetch_order_history_readonly` vs `to_legacy_dict()` |
| Execution dedupe | V2 `dedupe_execution_rows` vs `hlm_live_close_rest_hedge_fill_ref_v1.dedupe_execution_rows` |

**Limitation:** No standalone legacy execution normalizer — dedupe contract only; row typing is new V2 structure preserving `raw` dict.

## REST cutover carry-forward (unchanged + history)

- Open-order pagination completion
- Consumer completeness checks
- Open-order `599d08ef` oracle
- `triggerDirection` review
- Single cache/coalesce owner
- Wallet preflight vs readiness semantics
- Readiness `or "0"` behavior
- Explicit missing-value handling
- **History query scope** and **execId** idempotency for future accounting (document only)

## Gates

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **197 passed** (+17 vs 2a.3) |
| Legacy mandatory 62 (with / without `src`) | **62 passed** each |
| Combined 49-case legacy regression | **49 passed** |
| AST architecture + hygiene (pre-commit) | **PASS** |

## Release

| Item | Value |
|------|-------|
| Commit (primary) | `d88fa7ffd56c89952c2d1182f818afc01c5bcf19` |
| Recovery tag | `recovery-hlm-modular-v2-phase2a4-order-execution-history-rest-20261213T214703Z` → `d88fa7ff` |

## Verdict

`HLM_MODULAR_V2_PHASE2A4_READ_ONLY_ORDER_EXECUTION_HISTORY_DEV_VERIFIED`