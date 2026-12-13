# Phase 2a.8 — REST final development acceptance

**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Pre-change checkpoint:** `a766b073251df0f9758293dfa63641671cbd2bd8`  
**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`

## Readiness investigation (`build_readiness`)

| Path | Behavior | Safety |
|------|----------|--------|
| `read_error` set | `UNAVAILABLE` / `READ_FAILED` | Fail-closed |
| V2 authoritative bundle + incomplete open orders | **`read_error` via `consumer_safe_bundle_read_error`** (2a.8) | Fail-closed on flag ON |
| Legacy/shared: `open_orders.ok is False`, no `read_error` | `order_rows = []` → `open_orders_count: 0` | **Intermediate assumption — not proven START bypass** |
| `positions.ok is False`, empty legs | `long_sz=0` → variant A | **Unsafe if no `read_error`** (legacy OFF bundle) |
| Failed wallet | `avail is None` → `margin_ok is None` | No false PASS from margin boolean |
| Wallet `ok` + missing `totalAvailableBalance` | `or "0"` → `margin_ok` may be **False** | **Legacy readiness semantics** (documented) |

`compute_preview_blockers` adds `EXCHANGE_READINESS_UNAVAILABLE` only for `data_source == UNAVAILABLE`. No START arming change in this phase.

## Authorized corrections (2a.8)

- `consumer_safe_bundle_read_error` + authoritative bundle mapping — **V2 cutover path only**
- `bundle_section_presence` diagnostics on V2 bundles
- Tests reproducing readiness + legacy gap

**Not authorized:** edits to `build_readiness` shared logic (operator approval for production trading rules).

## Transport pagination

`LegacyReadonlyBybitTransport` wraps **single-page** readonly helpers. `fetch_open_orders_page` → not configured unless injected. **Cutover blocker** for multi-page open-order/history parity until OM cursor is exposed through transport (no fabricated cursors).

## Cache / coalescing

- OFF: per-section keys; ON: `exchange_bundle_v2:{sym}`
- Symbol-isolated keys verified
- Cached bundle includes stable `read_error` (TTL 2s preview coalesce)
- Failed authoritative V2 bundles surface `read_error` before readiness consumes empty lists

## REST 2a.1–2a.7 acceptance summary

| Area | Status |
|------|--------|
| Instrument / reference price | Equivalence + fake transport |
| Positions / confirmed flat | Integrity parser (2a.8 malformed size) |
| Open orders / conflicts | DATA_CONFLICT + consumer read_error ON path |
| Wallet | MonetaryFieldState in V2; readiness uses account `or "0"` |
| History / execution | Typed + pagination module; not bundle cutover |
| Auth / compose / observability | Verified |

Earlier equivalence via inlined/shaped dicts: **limitation** — bundle cutover uses **live `fetch_exchange_bundle` OFF vs ON** with same delegate deps (2a.7/2a.8 tests).

## Legacy retirement (current)

| Piece | Status |
|-------|--------|
| V2 REST composition | Migrated (dev) |
| `fetch_exchange_bundle` legacy loop | Authoritative when flag OFF |
| HTTP/signing | `hlm_bybit_readonly_v1` |
| Instrument cache | `hlm_instrument_precision_v1` |
| Coalesce | `hlm_bybit_read_coalesce_v1` |
| Position reader | `hlm_positions_read_v1` (separate) |
| History/execution | OM paths |
| Bridges | `hlm_v2_*` temporary |

## Gates

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **231 passed** (+7) |
| P1HC/P3/P5/PTP sample | **38 passed** |
| Legacy 62 ± `src` | **PASS** |
| Combined 49 | **PASS** |

## Acceptance verdict

### `HLM_MODULAR_V2_REST_DEV_ACCEPTED_FOR_WEBSOCKET_MIGRATION`

**Development acceptance** for read-only REST slice is complete.  
**Isolated integration** accepted for `fetch_exchange_bundle` V2 flag ON with consumer-safe mapping.  
**Production cutover** blocked: shared `build_readiness`, transport pagination, wallet `or "0"`, no :3000 flag, no personal REAL verify.

## Recommended next WebSocket slice (do not implement here)

Read-only **private WebSocket ingest boundary**: typed connection lifecycle, auth handshake delegation to existing credentials, topic subscription contracts (position/order/wallet **events**), fail-closed disconnect semantics — **no** trading actions, **no** Position Authority ownership move.

## Chart / Preview carry-forward (unchanged)

Canonical line identity; SIM/LIVE ownership; single operator line price; revision/stale rejection; chart projection ≠ execution state; no competing price authority; confirmed order mapping; post-fill projection; central execution authorization; protected chart pool.