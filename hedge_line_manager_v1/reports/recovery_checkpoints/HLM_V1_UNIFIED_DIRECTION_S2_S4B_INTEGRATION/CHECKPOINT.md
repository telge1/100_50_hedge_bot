# HLM V1 — Unified LONG/SHORT shared infrastructure integration (S2–S4B)

**Acceptance:** `HLM_V1_UNIFIED_DIRECTION_S2_S4B_SHARED_INFRASTRUCTURE_INTEGRATION_VERIFIED`

Isolated development only. **Not** SHORT REAL readiness. **No production deploy, restart, or REAL writes.**

## Identities

| Role | Ref |
|------|-----|
| Shared infrastructure baseline | `feature/hlm-p6-ws6-integration-v1` **`5243c162`** |
| 6B recovery tag | `recovery-hlm-p6-ws6b-trace-verify-20261211T1548Z` |
| SHORT strategy baseline (authorized merge) | `feature/hlm-short-s2-v1` **`a097d0db`** |
| Common ancestor | `10c46061` |
| Pre-integration tag | `recovery-pre-hlm-unified-direction-integration-20261211T1555Z` → `5243c162` |
| Isolated worktree | `/home/telgenbuescher/git_worktrees/hlm-unified-direction-integration-dev` |
| Isolated branch | `feature/hlm-unified-direction-integration-v1` |
| Merge commit | `69c504e4` (parents `5243c162` + `a097d0db`) |
| Adapter / amend-policy commit | `43b2b17a` |
| Final tested HEAD | `8bae65ef` (this docs parent; tag on following docs pin) |
| Protected production | `05cb76dc` |
| Frozen LONG REAL baseline | `0bc51292` |

Source branches were not modified by this integration. After merge start, origin `feature/hlm-short-s2-v1` gained docs-only `c27e4921` (A–Z pre-integration report). That commit is **not** in this merge; it remains on the SHORT branch.

## Merge direction

SHORT was merged **onto** `5243c162`. Never reversed. No `-X ours/theirs`.

## Conflict-resolution matrix

| File | Git | Resolution |
|------|-----|------------|
| `hlm_worker_engine_v1.py` | **content conflict** | Keep INT WS ingest, 5B restart-dedupe (`seen` ∪ ledger fills), OBS `_emit_apply_dedupe`. Port SHORT direction fill gate, `MAIN_SHORT_OPEN` ownership, `established_session_primary_side` into `apply_merged_to_ledger` / `raw_to_setup_fill`, SHORT session accounting sync. |
| `hlm_execution_merge_v1.py` | auto-merge | Keep `ingest_raw_execution`; keep `primary_side` mapping (`MAIN_SHORT_OPEN` → idx 2; hedge actions flip for SHORT-primary). |
| `hlm_trade_coordinator_v1.py` | auto-merge | Keep OBS wrapper. Keep `MAIN_SHORT_OPEN`, `S3_SHORT_CONFIRMED`, fail-closed unsupported phases. LONG `MAIN_LONG_OPEN` / Initial TP unchanged. |
| `hlm_live_service_v1.py` | auto-merge | Keep Initial TP / strategy-editable projections. Keep immutable direction metadata and `SHORT_PRIMARY_NOT_IMPLEMENTED` on REAL START. |

## Canonical direction contract

- Physical: idx **1 = LONG**, idx **2 = SHORT**.
- Strategy: `DirectionProfile` in `hlm_direction_config_v1.py` is authoritative.
- WS adapter `resolve_direction_ws_contract` consumes explicit `primary_side`; conflicting `direction` / `trade_direction` raise `PRIMARY_DIRECTION_CONFLICT`; absent metadata remains legacy LONG.
- Connection readiness must not contain strategy fields (`readiness_must_ignore_strategy_fields`).

## Position Authority

Central `hlm_position_authority_v1.py` from `5243c162` is the store. `hlm_position_authority_contract_v1.py` is a strategy adapter onto `resolve_long/short_position_for_hedge_tick`, which already updates the canonical generation-scoped physical-leg store. Not a second authority.

## Native amendment policy

`_SHORT_PRIMARY_BLOCKED_COORDINATOR_ACTIONS` no longer includes `ORDER_TRIGGER_AMEND`, `REHEDGE_QTY_AMEND`, or `CLOSE_REST_QTY_AMEND`. Those remain in the S4 allow-list and still require `evaluate_trade_coordinator` when enforcement is on.

Still fail-closed (deferred SHORT): Dynamic BE, Initial LONG TP, DL007 remainder, exit cleanup, entry-limit amend, opening hedge cancel.

**REAL SHORT START** remains `SHORT_PRIMARY_NOT_IMPLEMENTED`. Unconditional amendment authorization was not added.

## Focused tests

| Bundle | Result |
|--------|--------|
| WS1, WS2, WS5A, WS5B, WS6A overflow, 6A integration, 6B, OBS-A/B/C | **89 passed** |
| SHORT S2–S4B (6 files) | **passed** (included in 69-pass joint with 6B + adapter after harness fix) |
| P5B serialization + preview-only | **passed** |
| Combined BE P3B + P5A | **passed** |
| WS3 execution recovery, WS4 flat reconcile | **passed** |
| Unified WS adapter | **5 passed** |
| `test_live_real_state_light_projects_initial_long_tp_chart` | **pre-existing fail on `5243c162`** (`HLM_LIVE_PREVIEW_ENABLED` not set in that test). Not introduced here. |

## Remaining SHORT-specific functionality (not this phase)

- Initial SHORT TP strategy
- SHORT Dynamic BE / Combined BE extensions
- REAL SHORT START
- New SHORT exit strategy
- New chart architecture

## Unresolved LONG verification (from 6B, unchanged)

- Full S9 worker lifecycle after confirmed entry
- Actual browser/iframe refresh restoration

## Rollback

- Isolated branch: reset to `recovery-pre-hlm-unified-direction-integration-20261211T1555Z` (`5243c162`)
- Do not move production `05cb76dc` or personally verified `0bc51292`
- Source SHORT remains `feature/hlm-short-s2-v1`
