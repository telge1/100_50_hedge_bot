# HLM_V2_TG48_NATIVE_EXIT_STALE_BE_OVERWRITE_FIX — QA_PENDING

**Status:** `HLM_V2_TG48_NATIVE_EXIT_STALE_BE_OVERWRITE_FIX_QA_PENDING`  
**Operating mode:** CONTROLLED · DEV_ONLY · no commit · no deploy · no exchange writes  
**Functional baseline:** `512996cc`  
**Dev worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-tg46-corrections-integration-dev`  
**Branch:** `feature/hlm-v2-tg46-corrections-integration` · HEAD `811f9e85` (docs) + uncommitted functional delta  

## Defect class (TG48)

Worker `sync_dynamic_exits_to_real_exchange` could submit a **stale** dynamic-BE target (e.g. `0.04795`) after the operator had a **newer confirmed manual override** persisted (e.g. `0.04783` at 19:24:26–28Z), because the in-memory plan/`want` was not reconciled against fresh session `manual_override_map` immediately before submit.

## Implementation (uncommitted)

**File:** `dashboard/research_charts/hlm_live_real_exit_sync_v1.py`  
**Function:** `sync_dynamic_exits_to_real_exchange`

Per leg, immediately before existing unchanged-shortcut / worker submit (when `manual_drag_leg != leg` and `want` is set):

1. `load_real_session(symbol, live_setup_id)`
2. `manual_override_map(fresh_doc).get(leg)`
3. If override price exists and `str(fresh_price) != str(want)` → skip leg; trace `real_be_exit_sync_skipped` with `skip_reason: stale_manual_override_superseded`
4. If session read fails → skip leg; `skip_reason: fresh_session_read_failed` (no unsafe worker write)
5. `manual_drag_leg == leg` bypasses guard (operator amend path unchanged)
6. Skipped legs are **not** passed through `apply_sync_leg_result` as successful exit revisions

**Initial long TP:** same leg loop; guard applies to `long_tp` when plan includes that leg (including initial-TP worker path).

## Remaining race window (documented limits)

- Freshness check uses a **read immediately before submit** within the same leg iteration. No new lock or cross-process synchronization was added.
- If a manual override is written **after** this read but **before** exchange submit completes, theory allows an older in-flight submit to still land; mitigating that would require scope outside this minimal fix.
- Per-leg independence preserved: skip on one leg does not block the other.

## Automated regression evidence

Environment: `PYTHONPATH=$ROOT/src:$ROOT:$ROOT/dashboard` from dev worktree.

| Suite | Result |
|-------|--------|
| `test_hlm_tg48_native_exit_stale_be_overwrite_v1.py` | **5 passed** |
| `test_hlm_live_real_dynamic_be_exit_lifecycle_v1.py` | passed (included in batch) |
| `test_hlm_tg20_initial_long_tp_operator_amend_v1.py` | passed (included in batch) |
| `test_hlm_real_be_exit_overlay_integration_v1.py` | **2 failed** — same failures on **`512996cc` without TG48 patch** (OM posts empty / exchange write guard); **not introduced by TG48 diff** |

Batch command (2026-12-22): 29 passed, 2 failed (overlay only).

TG48 cases covered in dedicated module:

- Replay: stale long plan `0.04795` vs disk `0.04783` → no trading-stop post for long; short independent
- Matching override + target → unchanged prior behavior
- Fill-clear → legitimate recompute path not blocked by guard when prices align
- `manual_drag_leg` → bypass
- Session read failure → skip, no submit

## Operator QA still required

- Independent review of diff vs approved minimal plan
- TG48 REAL/log replay acceptance (19:24:26–28Z scenario)
- Explicit approval before commit, recovery tag, and any deploy

## Production

Production root (`spread_recovery_hedge_short_dev` @ deployed overlay) **not modified** for this assignment.