# LONG / SHORT migration audit (V2 vs unified direction integration)

**Audit date:** 2026-12-14 (historical snapshot — body unchanged below).  
**Active parity work:** `feature/hlm-modular-v2-v1` per [CANONICAL_SOURCE_AUTHORITY.md](CANONICAL_SOURCE_AUTHORITY.md).  
**V2 HEAD at audit:** `1812c5af` (implementation `bf121605` for WS continuous runtime)  
**Direction integration checkpoint (historical):** `d24780d5` on `feature/hlm-unified-direction-integration-v1`  
**Functional baseline:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840` (long-primary functional reference)

## Executive summary

SHORT Primary has **substantial mock-era implementation** on the unified direction branch (profiles, prepare, coordinator allowlists, dedicated test slices S2–S4b). **REAL SHORT is explicitly blocked.** V2 modular strategy math is **partially mirrored** (entry short path, close rest, re-hedge `primary_side`); **partial TP remains Q0-long-named**; state machine and trading manager remain **legacy delegates** with no V2 direction layer. Exchange adapters are **leg-neutral**. Next work: extract `DirectionProfile` into V2 core and mirror-verify each strategy module before worker/runtime integration — **one engine**, not a fork.

## Existing SHORT implementation status (read-only inspection)

### Verified / implemented (mock, integration branch)

| Area | Evidence | Notes |
|------|----------|-------|
| Direction profiles | `hlm_direction_config_v1.py` | `LONG_PRIMARY_DIRECTION`, `SHORT_PRIMARY_DIRECTION` |
| Session immutability / conflict | `test_hlm_short_primary_s4a_direction_immutability_mock_v1.py` | |
| Entry + initial hedge (mock) | `test_hlm_short_primary_s3_entry_initial_hedge_mock_v1.py` | |
| Ownership / accounting (mock) | `test_hlm_short_primary_s3a_ownership_accounting_mock_v1.py` | |
| Hedge lifecycle (mock) | `test_hlm_short_primary_s4b_hedge_lifecycle_mock_v1.py` | |
| Re-hedge direction parity | `test_hlm_short_primary_s4b_automatic_rehedge_direction_parity_v1.py` | |
| Foundation S2 | `test_hlm_short_primary_s2_direction_foundation_v1.py` | |
| WS adapter | `test_hlm_unified_direction_ws_adapter_v1.py` | |
| Prepare / conditional | `hlm_live_conditional_prepare_v1.py` | mirrored kinds, partial close fn |
| Close rest execution | `hlm_live_close_rest_execution_v1.py` | `short_primary`, trigger dir |
| Coordinator allowlist | `short_primary_allowed_coordinator_action` | S4 mock scope |
| Worker accounting hook | `session_allows_short_primary_accounting_sync` | |

### Blockers / limitations (still binding)

| Limitation | Mechanism |
|------------|-----------|
| REAL SHORT START | `SHORT_PRIMARY_NOT_IMPLEMENTED` in `short_primary_start_blockers` |
| Dynamic BE (REAL coordinator) | `DYNAMIC_BE_EXIT_SYNC` denied for short |
| Position authority | `SHORT_PRIMARY_POSITION_AUTHORITY_UNSUPPORTED` |
| Several coordinator actions | `_SHORT_PRIMARY_BLOCKED_COORDINATOR_ACTIONS` |
| LONG release gates | `test_hlm_unified_long_release_candidate_s9_v1.py` (long path) |

**SHORT branch doc:** `feature/hlm-short-s2-v1` @ `c27e4921` — pre-integration mock A–Z report (read-only).

## Migration matrix

Classification: **V2** = `src/hlm` today; **Legacy** = `dashboard/research_charts` production path.

| Capability | V2 status | Legacy / integration | Classification |
|------------|---------|----------------------|----------------|
| **Direction profiles & triggers** | Not in `src/hlm` | `hlm_direction_config_v1` | **Existing reusable legacy** — extract to `core/direction` |
| **Entry (main open)** | `strategy/entry` — `resolve_main_short_open_qty`, default `long` | `hlm_live_qty_state_v1`, prepare | **Partially supported** — short resolver exists; few V2 mirrored tests |
| **Hedge open (G1)** | `strategy/hedge` — long−short gap | Same formula | **Partially supported** — symmetric qty; naming is long/short not primary/hedge |
| **Emergency hedge** | Same G1 path | Live execution gates | **Requires mirrored verification** |
| **Partial TP (F2)** | `partial_close_25_qty(original_long_qty)` | F2 bridge | **LONG-only assumption** — parameter is primary Q0 regardless of side |
| **Re-hedge (F4 + dynamic)** | `strategy/rehedge` — `primary_side` branches | `hlm_live_rehedge_qty_v1` | **Partially supported** — short errors without confirmed short primary |
| **Close Rest** | `strategy/close_rest` — `short_primary` flag | execution v1 | **Partially supported** — V2 tests mostly long-primary qty |
| **Dynamic break-even** | `strategy/break_even` — long/short PnL legs | `hlm_combined_be_v1` bridge | **Partially supported** — math symmetric; coordinator blocks short REAL |
| **Position mapping** | REST/WS split long/short, idx 1/2 | OM / authority | **Already supported in V2** exchange layer |
| **Order params / triggers** | REST models `trigger_direction`, `position_idx` | Prepare mirrors | **Already supported in V2** reads; writes still legacy |
| **State machine** | Facade → `hlm_central_state_snapshot_v1` | S0–S10 long-oriented names | **Missing in V2** — **Requires mirrored verification** on extract |
| **Trading manager** | `TradeCoordinatorFacade` → coordinator v1 | Direction gates | **Missing in V2** — reuse coordinator + profiles |
| **Chart / preview lines** | Not in `src/hlm` | Preview sync, short overlay research | **Missing** — pool/chart protected |
| **Private WS / REST** | Position/order normalize | N/A | **Already supported in V2** — direction-agnostic notifications |

## Remaining LONG-only assumptions (grep + code review)

1. **Defaults:** `primary_side: str = "long"` in entry/rehedge models; `DEFAULT_PRIMARY_SIDE`.
2. **Partial TP:** `original_long_qty` / `confirmed_original_qty` naming — always primary Q0 but named for long.
3. **Independent fixtures:** `rehedge_dynamic_baseline_599d08ef.json` — cases are `primary_side: long` only.
4. **Hedge G1:** `current_long_qty` / `current_short_qty` — correct for hedge math but callers must map primary/hedge per profile.
5. **State naming:** `MAIN_LONG_OPEN`, `INITIAL_LONG_TP_*` in coordinator blocklists — short uses `MAIN_SHORT_OPEN` parallel.
6. **V2 tests:** Most strategy tests exercise long-primary; short-primary entry test is negative-only (`not_short_primary`).
7. **Position authority / REAL:** Short paths explicitly unsupported flags (intentional until REAL unlock).

## Reusable modules and tests (do not duplicate)

| Module | Tests |
|--------|-------|
| `hlm_direction_config_v1` | S2–S4b short primary suite |
| `hlm_direction_ws_contract_v1` | unified WS adapter test |
| `hlm_live_qty_state_v1` | P1HC / prepare entry sync (long); short via mock suites |
| V2 `strategy/*` calculators | `test_entry_calculator`, `test_close_rest_calculator`, `test_independent_baseline_equivalence` |
| V2 exchange normalize | `test_exchange_bybit_rest_*`, private WS position/order tests |

## Recommended migration sequence (no implementation in this audit)

1. **Extract direction contract** — `src/hlm/core/direction/` wrapping `DirectionProfile` + trigger helpers (thin re-export, then move).
2. **Normalize primary vs hedge naming** in strategy inputs (`primary_qty`, `hedge_qty` derived from profile + leg snapshots).
3. **Mirror partial TP** — F2 on primary Q0 with profile-aware field names; paired long/short V2 tests.
4. **State machine extract** — port snapshot derivation with short-primary state labels; mirrored S0–S10 tests.
5. **Trading manager** — coordinator facade passes `primary_side` / profile into enforcement.
6. **Runtime integration slices** (post WS 2b.4) — worker notifications + REST confirm using leg-neutral snapshots, direction from session only.
7. **REAL SHORT** — only after mirrored mock parity + operator lift of `SHORT_PRIMARY_NOT_IMPLEMENTED` (out of scope).

## Regression gates for this audit

- `tests/hlm_v2/`: **280 passed** (single run before documentation).

Legacy direction suites were **not** re-run in this audit (documentation-only); run targeted `test_hlm_short_primary_*` before direction extraction commits.