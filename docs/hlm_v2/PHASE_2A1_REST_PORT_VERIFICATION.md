# Phase 2a.1 — Read-only Bybit REST snapshot port verification

**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Branch:** `feature/hlm-modular-v2-v1`  
**Pre-change checkpoint:** `b12a12cf0e0b2e84b0fdb9e45c27f36633d2b162`  
**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`  
**Scope:** Read-only instrument + positions normalization port — **no** live network, **no** writes

## Legacy responsibility inventory

| Module | Responsibility | REST owner | Cache |
|--------|----------------|------------|-------|
| `hlm_instrument_precision_v1.py` | Public instruments-info + tickers parse; `_INSTRUMENT_CACHE` | `requests.get` in `fetch_linear_*_public` | Module-global cache |
| `hlm_bybit_readonly_v1.py` | Private position list via OM; `_normalize_position_row`; `private_read_status` | OM `_get` / `fetch_positions_direct` | None |
| `hlm_positions_read_v1.py` | Strict read contract via `fetch_positions_read_result` | OM | None |
| `hlm_live_exchange_bundle_v1.py` | Coalesced bundle (positions, orders, wallet, meta, mark) | Delegates to readonly + instrument | `coalesced_read` |
| `hlm_live_exchange_snapshot_v1.py` | Planning DTO `LiveExchangeSnapshot` | Mock/fixture assembly | None |

**Authoritative for Phase 2a.1 math:** legacy row parsers above remain runtime default; V2 port replicates normalization for equivalence.

## Migrated vs remaining

| Migrated to `src/hlm/exchange/bybit/rest/` | Remains legacy |
|---------------------------------------------|----------------|
| Typed results + fail-closed auth representation | HTTP, signing, OM load, credentials |
| Instrument list-item + position row normalization | `fetch_exchange_bundle` coalescing |
| Injectable `ReadonlyBybitRestTransport` | Production polling paths |
| Structured logs via `ComponentId.REST_ADAPTER` | Position Authority, state machine |

## Bridge

- File: `dashboard/research_charts/hlm_v2_bybit_rest_bridge_v1.py`
- Flag: `HLM_V2_BYBIT_REST_PORT=1` (default **off**)
- Tests inject `FakeBybitRestTransport` — no production wiring to bundle yet

## Test coverage

| Module | Focus |
|--------|--------|
| `test_exchange_bybit_rest_normalize_equivalence.py` | V2 vs `_normalize_position_row` oracle |
| `test_exchange_bybit_rest_port.py` | Auth blocked, flat, unavailable, errors |
| `test_exchange_bybit_rest_observability.py` | REST_ADAPTER routing, no secrets |
| `test_exchange_bybit_rest_bridge.py` | Opt-in flag + bridge dict adapters |

## Gates (@ Phase 2a.1 commit)

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **170 passed** (+15 REST) |
| Architecture AST | **PASS** |
| Mandatory legacy 62 | **PASS** (± `src`) |
| P3/P1HC/P5/PTP combined | **PASS** |
| TG21 + worker hedge-link | **PASS** |

## Known limitations

- No live Bybit HTTP in CI; legacy OM path still sole production transport.
- Open orders / wallet / order history not ported.
- `target_component_for_import` package-root fix required for `hlm.observability` layer check.

## Retirement (LEG-019)

Remove bridge and switch `get_instrument_meta` / readonly entry when: V2 transport backed by shared OM adapter, equivalence + P2A position-read regressions green under flag, no duplicate coalesced reads.

## Verdict token

`HLM_MODULAR_V2_PHASE2A1_READ_ONLY_REST_PORT_DEV_VERIFIED` when commit + tag pushed and gates recorded here.