# Phase 2a.5 — REST pagination and data integrity verification

**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Pre-change checkpoint:** `fc91a5498fcde08cbef9e4158758534fa6090137`  
**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`

## Legacy pagination ownership (unchanged in production)

| Area | Authority | Semantics |
|------|-----------|-----------|
| Open orders | `hlm_bybit_readonly_v1.fetch_open_orders` | Single fetch per `Order` + `StopOrder` filter; **no cursor loop**; orderId dedupe across filters |
| Order history | `fetch_order_history_readonly` | Single `/v5/order/history` response — **no bundled pagination** |
| Execution list | OM `fetch_execution_list_result` + recovery helpers | Cursor via `nextPageCursor`; **8 pages × 100** (`_fetch_execution_pages`, hedge fill ref `_MAX_EXEC_PAGES=8`) |
| Dedupe | `hlm_live_close_rest_hedge_fill_ref_v1.dedupe_execution_rows` | Identical `execId` repeats suppressed |

Legacy does **not** fail-closed on conflicting `execId` facts or mixed malformed rows; V2 adds explicit integrity outcomes (documented as V2-only guarantees).

## V2 central mechanism

- Module: `src/hlm/exchange/bybit/rest/pagination.py` — `paginate_cursor_pages`, `open_orders_page_key`
- Defaults: `DEFAULT_MAX_PAGES = 8` (aligned with hedge fill ref / worker recovery)
- Termination: complete, max pages, repeated cursor, malformed cursor, mid-pagination errors
- **Max pages reached ≠ all exchange rows retrieved**

## Endpoint completeness

| Endpoint | Scope type | Complete when |
|----------|------------|---------------|
| Open orders | `OpenOrdersQueryScope` (`order_filters`) | Each **requested** filter fully paginated; missing filter in bundle → `INCOMPLETE_DATA` |
| Order history | `HistoryQueryScope` (+ `end_time_ms`) | All cursor pages within scope; bounded query does not prove fills outside window |
| Execution history | `HistoryQueryScope` | Paginated + deduped; conflicts → `DATA_CONFLICT` |

## Integrity rules

- Mixed valid/malformed rows → `INCOMPLETE_DATA`, `snapshot_complete=False`, partial typed rows retained
- All malformed → `INVALID_PAYLOAD`
- Conflicting same `execId` → `DATA_CONFLICT` (no price/qty arbitration)
- Identical duplicate `execId` → suppressed (legacy parity via `classify_execution_rows`)

## Timestamps

- `PaginatedReadStats.request_started_monotonic` / `request_completed_monotonic` on results
- Multi-page walks are **not** atomic exchange snapshots

## Equivalence evidence

- `classify_execution_rows` identical dedupe vs legacy `dedupe_execution_rows` on shared fixtures
- Open-order merge unchanged vs `merge_open_order_items` oracle tests

## Gates (@ Phase 2a.5 commit)

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **208 passed** (+11) |
| Legacy 62 ± `src` | **PASS** |
| Combined 49 | **PASS** |

## Cutover blockers (carry-forward)

- Production consumers must inspect `outcome`, `snapshot_complete`, and pagination stats
- Single cache/coalesce owner; live OM signing; bridge default off
- Open-order / history production pagination loops not wired to V2 port yet

## Verdict

`HLM_MODULAR_V2_PHASE2A5_REST_PAGINATION_INTEGRITY_DEV_VERIFIED`