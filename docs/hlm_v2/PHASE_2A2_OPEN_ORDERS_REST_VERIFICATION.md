# Phase 2a.2 — Read-only open orders REST verification

**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Branch:** `feature/hlm-modular-v2-v1`  
**Pre-change checkpoint:** `ef894507427da5773dab6556652fb63aa98c922c`  
**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`

## Legacy ownership

| Concern | Owner |
|---------|--------|
| Open order fetch | `hlm_bybit_readonly_v1.fetch_open_orders` |
| OM calls | `fetch_open_orders_direct(symbol, order_filter=Order\|StopOrder)` |
| Normalization | Inline loop in `fetch_open_orders` (orderId dedupe, field mapping) |
| Coalescing | `hlm_live_exchange_bundle_v1` → `coalesced_read(f"open_orders:{sym}", ...)` |
| Auth | `assert_private_read_allowed` before OM load (raises if blocked) |
| Pagination | None in legacy — single direct fetch per filter; V2 models explicit `pagination_complete` per page |

## V2 extension (`src/hlm/exchange/bybit/rest/`)

| Module | Change |
|--------|--------|
| `models.py` | `OpenOrderSnapshot`, `OpenOrdersReadResult`, `INCOMPLETE_PAGINATION` |
| `normalize.py` | `normalize_open_order_info`, `merge_open_order_items` |
| `transport.py` | `fetch_open_orders` on protocol + fake |
| `port.py` | `read_open_orders`, `_parse_open_orders_envelope` |
| Bridge | `open_orders_dict_via_v2` |

## Fail-closed semantics

| State | `ok` | `confirmed_empty` | `snapshot_complete` |
|-------|------|---------------------|---------------------|
| Success with orders | True | False | True |
| Success empty | True | True | True |
| Auth blocked | False | False | False |
| Transport / exchange error | False | False | False |
| Incomplete pagination | False | False | False |

Failed reads never return `confirmed_empty`.

## Equivalence

- `test_exchange_bybit_rest_open_orders_equivalence.py` — V2 merge vs inlined legacy oracle on frozen `open_order_pages_mixed.json`
- Dedup and field mapping match `fetch_open_orders` (triggerDirection optional extension on V2 row only)

## Gates (@ Phase 2a.2 commit)

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **180 passed** (+10) |
| Legacy 62 ± `src` | **PASS** |
| Combined 49-case | **PASS** |
| Architecture AST | **PASS** |

## Verdict

`HLM_MODULAR_V2_PHASE2A2_READ_ONLY_OPEN_ORDERS_DEV_VERIFIED` when commit + tag pushed.