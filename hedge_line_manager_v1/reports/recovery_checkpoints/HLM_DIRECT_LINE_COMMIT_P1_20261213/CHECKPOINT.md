# HLM Direct Line Commit P1 + P1B — 2026-12-13

## Limited acceptance status

**`HLM_DIRECT_LINE_COMMIT_DEV_VERIFIED_PERSONAL_BROWSER_PENDING`**

- Focused production-function tests (25): **pass** — P1 A–J, P1B gap closures, prepared-local placeability, drawing submit integrity (active REAL chart authority preserved).
- Personal browser acceptance: **not** claimed.
- **No** deploy / restart / REAL arming / exchange writes.

## Baselines (unchanged)

| Role | Ref |
|------|-----|
| Parent pre-change | `ae84844abc7664f86a74efec371b824a741a9779` |
| Frozen REAL functional baseline | `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` → `0bc51292` |
| Pool runtime freeze | `stable-pool-runtime-browser-verified-20261202` |
| Deployed frontend (runtime) | `56aedc90ea68423208ef0d7d3ae2ddd48407ae97` |
| Deployed backend (runtime) | `bac86f2aa1db975e1eba88134625af101d06b88c` |

## Candidate commit

Set at commit time in recovery tag `HLM_DIRECT_LINE_COMMIT_DEV_VERIFIED_PERSONAL_BROWSER_PENDING_20261213`.

## Architecture (P1)

Persisted preview JSON is the **exclusive configured trigger-price authority** for prepared-local lines (`action_lines` + `strategy.initial_long_tp_price`). Chart/sync/PREPARE/finalize paths preserve committed prices; direct line commit persists via `/live/preview/drag` under `serialized_setup` before optional chart projection.

## P1B gap closures

1. **Armed-before-START:** `prepared_local_configured_price_authority_active` no longer disabled by `real_execution_armed` alone; disabled when `real_session_active`, pending entry, non-empty `order_map`, etc. `process_p1hfg_tick` passes `preview` + `session_doc` into `_authoritative_trigger_for_line`.
2. **RESET epoch:** `assert_preview_drag_reset_epoch` on server drag path when epoch guard active.
3. **Persist:** `save_preview(..., expected_revision=)` optimistic guard on prepared-local drag persist; temp name includes pid + 8 hex; `os.replace`.
4. **Frontend:** no changes; chart projection does not synthesize `type: drag` events (see checkpoint notes).

## Production runtime surface

See `deploy_runtime.sha256` (10 Python modules).

## Tests

- `dashboard/research_charts/tests/test_hlm_direct_line_commit_p1_v1.py`
- `dashboard/research_charts/tests/test_hlm_direct_line_commit_p1b_v1.py`
- Extended: `test_hlm_prepared_local_trigger_placeability_v1.py` (price snap isolation)

## Recovery tags

| Tag | Role |
|-----|------|
| `recovery-pre-hlm-direct-line-commit-p1-20261213T1330Z` | Parent `ae84844a` |
| `HLM_DIRECT_LINE_COMMIT_DEV_VERIFIED_PERSONAL_BROWSER_PENDING_20261213` | Candidate |

## Pool integrity

No pool algorithm, canvas, Exact Origin, historical pipeline, or concurrency limit changes.