# INITIAL_TP_OVERLAY_MATCHING_FIX — DEV checkpoint

**Protocols:** Global Master Development Protocol V1.0.2 · HLM Master Operating Protocol V5 · **CONTROLLED**
**Baseline:** `de1ffd5f3e4cc7f34b72522446df0f7d5c63da26` (`hlm-v2`)
**Production:** unchanged · no deploy · no service restarts

## Approved functional change (single line)

File: `dashboard/static/js/research/hlm_hedge_manager_v1.js`
Function: `hlmDragRoleToExitKinds`
`long_tp` role exit kinds: `["long_tp"]` → `["long_tp", "initial_long_tp"]`

## Recovery

| Item | Ref |
|------|-----|
| Pre-change tag | `recovery-pre-initial-tp-overlay-matching-fix-de1ffd5f-20261222T0815Z` → `de1ffd5f` |
| Remote verify | `git ls-remote origin refs/tags/recovery-pre-initial-tp-overlay-matching-fix-de1ffd5f-20261222T0815Z` |

## Isolated DEV

- Canonical worktree `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev`, branch `hlm-v2`, HEAD baseline `de1ffd5f`
- Development preflight PASS; production `:3000` not modified for this assignment
- Tests: local pytest + node (no exchange writes)

## Root cause (confirmed)

Native amend overlay authority uses `hlmOverlayMatchesNativeAmendGuard`, which resolves exit kinds via `hlmDragRoleToExitKinds("long_tp")`. Initial LONG TP overlays carry `hedge_action` / `hlm_exit_kind` **`initial_long_tp`**, so pre-fix matching failed; stale server overlay price was not patched with confirmed amend price.

## Evidence

| Role | Document |
|------|----------|
| Agent 1 | `VERIFICATION_EVIDENCE_AGENT1.md` |
| Agent 2 (independent **DEV_VERIFIED**) | `VERIFICATION_EVIDENCE_AGENT2.md` |
| Baseline harness limits | `BASELINE_REGRESSION_NOTES.md` |

Regression: `dashboard/tests/test_hlm_initial_tp_overlay_matching_fix_v1.js`, `dashboard/research_charts/tests/test_hlm_initial_tp_overlay_matching_fix_v1.py`

## Git (post-finalization)

Recorded in commit message and tag annotations; remote verify in `VERIFICATION_EVIDENCE_AGENT2.md` after push.

**No deployment**