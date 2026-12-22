# Agent 1 verification evidence — INITIAL_TP_OVERLAY_MATCHING_FIX

**Date (UTC):** 2026-12-22
**Baseline:** `de1ffd5f` · **CONTROLLED** · **DEV only**

## Protocol

- Global Master Development Protocol **V1.0.2**
- HLM Master Operating Protocol **V5**
- HLM canonical development preflight: **PASS** (`hlm-v2` @ `de1ffd5f`)

## Isolated DEV

| Check | Result |
|-------|--------|
| Worktree | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| Branch / HEAD | `hlm-v2` / `de1ffd5f` (pre-commit candidate = working tree) |
| Production deploy / `:3000` restart | **Not performed** |
| Exchange writes | **None** |

## Pre-change recovery

```
recovery-pre-initial-tp-overlay-matching-fix-de1ffd5f-20261222T0815Z → de1ffd5f
git ls-remote origin refs/tags/recovery-pre-initial-tp-overlay-matching-fix-de1ffd5f-20261222T0815Z → OK
```

## Reproduction (pre-fix, on baseline `hlm_hedge_manager_v1.js`)

```bash
cd dashboard && node tests/test_hlm_initial_tp_overlay_matching_fix_v1.js
```

**FAIL** (expected):

```
AssertionError: initial_long_tp must be included for long_tp drag role
```

## Approved change (sole functional diff)

```diff
--- a/dashboard/static/js/research/hlm_hedge_manager_v1.js
+++ b/dashboard/static/js/research/hlm_hedge_manager_v1.js
@@ hlmDragRoleToExitKinds
-    if (r === "long_tp") return ["long_tp"];
+    if (r === "long_tp") return ["long_tp", "initial_long_tp"];
```

`git diff --stat`: **1 file, 1 line** (functional).

## New regression coverage

| Artifact | Role |
|----------|------|
| `dashboard/tests/test_hlm_initial_tp_overlay_matching_fix_v1.js` | Node scenarios: initial_long_tp match, confirmed price patch, stale rejected, convergence, foreign short_sl / wrong role, other roles unchanged |
| `dashboard/research_charts/tests/test_hlm_initial_tp_overlay_matching_fix_v1.py` | Source wiring + node subprocess |

### Post-fix new tests

```bash
node dashboard/tests/test_hlm_initial_tp_overlay_matching_fix_v1.js
# test_hlm_initial_tp_overlay_matching_fix_v1: PASS

python3 -m pytest dashboard/research_charts/tests/test_hlm_initial_tp_overlay_matching_fix_v1.py -q
# 3 passed
```

## Existing regression (executed)

```bash
python3 -m pytest \
  dashboard/research_charts/tests/test_hlm_native_amend_overlay_rebound_v1.py \
  dashboard/research_charts/tests/test_hlm_trading_drag_role_price_isolation_v1.py \
  dashboard/research_charts/tests/test_hlm_ui_1b_preview_revision_consistency_v1.py \
  dashboard/research_charts/tests/test_hlm_hedge_close_25_preview_drag_stale_revision_v1.py \
  dashboard/research_charts/tests/test_hlm_initial_tp_overlay_matching_fix_v1.py \
  -q
# 19 passed, 2 failed (see BASELINE_REGRESSION_NOTES.md)

python3 -m pytest \
  dashboard/research_charts/tests/test_hlm_realtime_drag_price_display_v1.py -q
# 1 failed (browser e2e — baseline/environment)
```

**Not modified:** `research_charts.js`, backend, G1/G2, DL-007.

## Candidate handoff (Agent 2)

Independent re-run:

1. `git diff de1ffd5f -- dashboard/static/js/research/hlm_hedge_manager_v1.js` — single-line only.
2. `node dashboard/tests/test_hlm_initial_tp_overlay_matching_fix_v1.js`
3. `python3 -m pytest dashboard/research_charts/tests/test_hlm_initial_tp_overlay_matching_fix_v1.py -q`
4. Spot-check `hlmDragRoleToExitKinds` neighbors (`short_sl`, `hedge_close_25`, etc.) unchanged.

## Post–Agent 2 (operator workflow, not done here)

- `HLM_ASSIGNMENT_SCOPE_FILE` → `assignment_scope.v1`
- One functional commit
- Post-change recovery tag + `git push` + remote SHA verify
- **No deployment**