# HLM_V2_TG48_NATIVE_EXIT_STALE_BE_OVERWRITE_FIX — Independent QA evidence

**Verdict (operator):** `HLM_V2_TG48_NATIVE_EXIT_STALE_BE_OVERWRITE_FIX_DEV_VERIFIED`  
**Functional baseline:** `512996cc03a6bc8eed89db1e5f942ceed102d7d6`  
**Pre-finalization tip:** `811f9e85266cae6048f49ac352abb2bdde657fcc` (docs-only SHA correction on integration branch)

## Candidate identity

| Check | Result |
|-------|--------|
| Runtime functional delta vs `512996cc` | **1 file:** `dashboard/research_charts/hlm_live_real_exit_sync_v1.py` (+43 lines in `sync_dynamic_exits_to_real_exchange`) |
| New tests | `dashboard/research_charts/tests/test_hlm_tg48_native_exit_stale_be_overwrite_v1.py` (5 cases) |
| Unrelated functional paths | None staged |
| Strategy / SSE / accounting / chart | Untouched |

## Baseline comparison (`git diff 512996cc`)

Functional change limited to per-leg freshness guard before worker submit:

- `load_real_session` + `manual_override_map`
- Skip with `stale_manual_override_superseded` or `fresh_session_read_failed`
- `manual_drag_leg` bypass preserved
- No new locks or cross-process sync

## Pytest evidence (finalization run, 2026-12-23)

`PYTHONPATH=$ROOT/src:$ROOT:$ROOT/dashboard` · worktree `hlm-v2-tg46-corrections-integration-dev`

### Approved regression subset (25 tests — overlay integration **excluded**)

| Module | Collected | Result |
|--------|-----------|--------|
| `test_hlm_tg48_native_exit_stale_be_overwrite_v1.py` | 5 | **5 passed** |
| `test_hlm_live_real_dynamic_be_exit_lifecycle_v1.py` | (batch) | **passed** |
| `test_hlm_tg20_initial_long_tp_operator_amend_v1.py` | (batch) | **passed** |
| **Subset total** | **25** | **25 passed** |

### Extended batch (+ overlay integration, 31 tests)

| Module | Result |
|--------|--------|
| `test_hlm_real_be_exit_overlay_integration_v1.py` | **2 failed** (pre-existing on `512996cc` without TG48 patch) |
| **Extended total** | **29 passed, 2 failed** |

**Overlay failures (not introduced by TG48):**

1. `test_tg9_sync_persists_both_confirmed_legs` — `len(om.posts) == 0` (expected 2)
2. `test_independent_native_exit_drag_paths` — `submit_trading_stop_prep` blocked (`HLM_FORBID_LIVE_EXCHANGE_WRITES` / pytest isolation guard)

Verified on baseline: reverting only `hlm_live_real_exit_sync_v1.py` to `512996cc` reproduces `test_tg9_sync_persists_both_confirmed_legs` failure.

### Initial-TP environmental limitation

`test_hlm_tg20_initial_long_tp_operator_amend_v1.py` passes in finalization run using **fake transport** and focused patches (`execute_initial_long_tp_operator_amend` session open stub). Full exchange submit paths in overlay integration remain subject to **`HLM_FORBID_LIVE_EXCHANGE_WRITES`** unless additional guard patches are applied (see overlay failure #2). TG48 guard applies to the **same** `sync_dynamic_exits_to_real_exchange` leg loop used by initial long TP worker writes when `long_tp` is in the plan.

## TG48 replay acceptance (automated)

- Stale plan `0.04795` vs disk manual override `0.04783` → no long trading-stop post; short leg independent
- Matching override + target → prior behavior unchanged
- Fill-clear path → legitimate BE recompute not blocked when prices align
- `manual_drag_leg` → guard bypass
- Session read failure → skip leg, no submit

## Non-atomic read → submit race (transparent limit)

Freshness is evaluated **once per leg** immediately before submit inside the existing loop. A manual override persisted **after** that read but **before** the exchange ACK can still theoretically lose to an in-flight stale submit. No additional synchronization was authorized or implemented.

## Live REAL acceptance

**PENDING** — separate operator step; this record is DEV_VERIFIED finalization only.

## Production

No production root changes, deploy, restart, or exchange writes in this assignment.