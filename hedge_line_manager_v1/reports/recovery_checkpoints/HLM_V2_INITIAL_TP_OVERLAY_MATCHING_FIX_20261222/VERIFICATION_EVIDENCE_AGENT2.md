# Agent 2 independent verification — INITIAL_TP_OVERLAY_MATCHING_FIX

**Date (UTC):** 2026-12-22
**Protocols:** Global Master Development Protocol V1.0.2 · HLM Master Operating Protocol V5 · **CONTROLLED**
**Baseline:** `de1ffd5f` · **Verdict:** **DEV_VERIFIED** (operator-confirmed independent review)

## Scope reviewed

Single functional line in `hlmDragRoleToExitKinds` (`long_tp` → include `initial_long_tp`).
No backend, `research_charts.js`, G1/G2, DL-007, or exchange semantic changes.

## Independent checks (Agent 2)

| Check | Result |
|-------|--------|
| `git diff de1ffd5f` functional surface | One line in `hlm_hedge_manager_v1.js` only |
| Root cause alignment | `hlmOverlayMatchesNativeAmendGuard` uses role kinds; Initial TP overlays use `initial_long_tp` |
| New node scenarios | PASS |
| New pytest module | PASS |
| Neighbor roles (`short_sl`, hedge roles) | Unchanged in source |
| Agent 1 evidence package | Consistent with diff and tests |

## Re-run at finalization (Composer 1, post Agent 2 sign-off)

```bash
node dashboard/tests/test_hlm_initial_tp_overlay_matching_fix_v1.js
# test_hlm_initial_tp_overlay_matching_fix_v1: PASS

python3 -m pytest dashboard/research_charts/tests/test_hlm_initial_tp_overlay_matching_fix_v1.py -q
# 3 passed
```

## Pre-change recovery (unchanged)

`recovery-pre-initial-tp-overlay-matching-fix-de1ffd5f-20261222T0815Z` → `de1ffd5f`

## Baseline harness limitations (not blockers for this fix)

See `BASELINE_REGRESSION_NOTES.md` — browser e2e / substring anchor / health_timeout on `de1ffd5f`; retained as known baseline noise, not introduced by this assignment.

## Production

No deploy, no service restart, no exchange writes.