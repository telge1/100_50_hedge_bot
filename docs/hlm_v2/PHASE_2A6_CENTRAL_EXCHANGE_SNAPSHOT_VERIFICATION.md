# Phase 2a.6 — Central exchange snapshot verification

**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Pre-change checkpoint:** `f1dbee52f273482c2805904e7f1a05a9180ab89b`  
**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`

## Legacy snapshot ownership (unchanged)

| Concern | Owner |
|---------|--------|
| Preview bundle | `hlm_live_exchange_bundle_v1.fetch_exchange_bundle` |
| Coalescing | `hlm_bybit_read_coalesce_v1.coalesced_read` |
| Cache | Legacy instrument cache + coalesce keys (not V2) |
| Bridge | `hlm_v2_bybit_rest_bridge_v1` (`HLM_V2_BYBIT_REST_PORT`, default off) |

Legacy bundle: positions, open orders, wallet, instrument meta, reference price — **no history**.

## V2 composition

- `compose_exchange_snapshot(port, ExchangeSnapshotRequest, auth)` in `snapshot_compose.py`
- `ComposedExchangeSnapshot` — per-section typed results (`None` = not requested)
- `ExchangeSnapshotRequest.legacy_preview_bundle(symbol)` mirrors legacy section set
- `composed_snapshot_to_legacy_bundle_dict` — fail-closed `v2_authoritative` flag
- Bridge: `exchange_bundle_dict_via_v2`

## Section semantics

- `SectionPresence`: not_requested, success, empty_confirmed, failed, incomplete, conflict, auth_blocked
- `required_data_complete`: all **required** sections success or empty_confirmed
- History requires explicit `order_history_scope` / `execution_history_scope`

## Integrity (2a.5 carry-forward)

- `count_open_order_id_conflicts` — conflicting duplicate `orderId` → `DATA_CONFLICT` (not complete)
- Execution `DATA_CONFLICT` visible in composed snapshot

## Equivalence

- Deterministic fake payloads: legacy bundle dict fields vs `legacy_bundle_dict_from_composed(authoritative=False)`
- Request-count tests: public-only vs legacy preview (no duplicate history calls)

## Observability

- `rest_compose_exchange_snapshot` + per-section REST events → `rest_adapter.log`

## Phase 2a.7 cutover prerequisites

- Production consumers use coalesce/cache owner explicitly
- Inspect `v2_authoritative`, `required_data_complete`, section presence
- Wire `HLM_V2_BYBIT_REST_PORT` only after consumer readiness
- Position Authority / reconciliation freshness outside REST

## Gates

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **218 passed** (+10) |
| Legacy 62 ± `src` | **PASS** |
| Combined 49 | **PASS** |

## Verdict

`HLM_MODULAR_V2_PHASE2A6_CENTRAL_EXCHANGE_SNAPSHOT_DEV_VERIFIED`