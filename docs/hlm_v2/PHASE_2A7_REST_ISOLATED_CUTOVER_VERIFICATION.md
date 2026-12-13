# Phase 2a.7 — Isolated REST cutover verification

**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Pre-change checkpoint:** `6e0c309c32ddf6fe61f632f9fbae582f2ddf6259`  
**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`

## Consumer migration matrix (this phase)

| Consumer | Bundle use | Migrated in 2a.7 | Required sections | Notes |
|----------|------------|------------------|-------------------|-------|
| `hlm_live_exchange_bundle_v1.fetch_exchange_bundle` | self | **YES** (flag ON) | all preview sections | Single entry cutover |
| `hlm_live_readiness_v1.refresh_preview_exchange_state` | indirect | **NO** (uses bundle API) | positions, wallet, orders, meta, mark | Preview profile ≠ universal trading |
| `hlm_live_readiness_v1.build_readiness` | injected bundle | **NO** | same | `orders` with `ok=False` still → `[]` rows (**consumer blocker** for strict cutover) |
| `hlm_bybit_readonly_v1` | underlying transport | transport delegate | — | Still authoritative when flag OFF |
| `hlm_instrument_precision_v1` | meta/mark | cache owner unchanged | — | Not replaced |
| `hlm_positions_read_v1` | separate path | **not in scope** | — | |
| Order/execution history OM paths | recovery | **not in scope** | — | |

## Migrated path (flag ON)

```
fetch_exchange_bundle
  → fetch_exchange_bundle_v2
  → coalesced_read(exchange_bundle_v2:{sym})
  → LegacyReadonlyBybitTransport → compose_exchange_snapshot → legacy_bundle_dict
```

**Flag:** `HLM_V2_BYBIT_REST_PORT=1` (default **OFF**)  
**OFF:** `legacy_coalesced` — five `coalesced_read` keys unchanged.

## Cache / coalescing ownership

| Mode | Owner | Key pattern |
|------|--------|-------------|
| OFF | `hlm_bybit_read_coalesce_v1` | `positions:`, `open_orders:`, `wallet:`, `instrument:`, `mark:` |
| ON | same module, **bundle-level** | `exchange_bundle_v2:{sym}` only (no parallel per-section coalesce) |

Failed/incomplete authoritative bundles set `v2_authoritative=False` and `read_error`; not cached as success when result is `None` from exception paths.

## Transport

`hlm_v2_bybit_legacy_read_transport_v1.LegacyReadonlyBybitTransport` — read-only delegates to existing readonly helpers; tests inject `LegacyReadonlyTransportDeps` fakes (no live HTTP).

## Integrity closed in 2a.7

- Malformed position `size` → `INVALID_PAYLOAD` / `INCOMPLETE_DATA`, **not** `confirmed_flat`
- Historical order `orderId` conflicts across pages → `DATA_CONFLICT`
- Open-order `orderId` conflicts (2a.5/2a.6) retained

## Independent equivalence

Deterministic deps: `fetch_exchange_bundle` OFF vs ON — positions, open-order count, instrument `tick_size`, reference price aligned; equal underlying call counts per bundle fetch.

## Observability

`rest_compose_exchange_snapshot` + per-section events when flag ON; correlation id `bundle-v2:{sym}` (override in tests).

## Legacy retirement (LEG-019 update)

| Artifact | Status |
|----------|--------|
| `fetch_exchange_bundle` legacy body | **Temporary** — OFF path until production cutover |
| `hlm_bybit_readonly_v1` | **Transport dependency** when ON |
| `hlm_v2_exchange_bundle_cutover_v1` | **Bridge** — narrow, documented |
| V2 `src/hlm/exchange/bybit/rest` | **Migrated responsibility** for composed reads |
| Coalesce module | **Still authoritative** |

No file deletion this phase.

## Chart / Preview carry-forward (docs only)

- Canonical line identity; SIM/LIVE ownership; single operator line price
- Line revision / stale-update rejection; chart projection ≠ execution state
- No competing price authority (`action_lines` vs `order_plan`)
- Confirmed exchange order mapping; post-fill line projection
- Central execution authorization; protected chart pool unchanged

## Production blockers (2a.8+)

- Do **not** enable flag on :3000 without operator authorization
- Readiness consumer must treat `open_orders.ok is False` explicitly before production cutover
- Pool / REAL / deployment unchanged

## Gates

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **224 passed** (+6) |
| Legacy 62 ± `src` | **PASS** |
| Combined 49 | **PASS** |

## Verdict

`HLM_MODULAR_V2_PHASE2A7_REST_ISOLATED_CUTOVER_DEV_VERIFIED`