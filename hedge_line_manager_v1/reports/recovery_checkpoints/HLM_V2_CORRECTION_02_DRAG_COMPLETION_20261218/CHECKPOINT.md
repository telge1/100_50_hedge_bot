# HLM V2 Correction 02 — uncertain native amend drag UI completion (ready for deploy approval)

**Status:** `HLM_V2_CORRECTION_02_DRAG_COMPLETION_READY_FOR_DEPLOY_APPROVAL`  
**Timestamp (UTC):** 2026-12-18  
**Protocols:** Global Master Development Protocol **V1.0.2**; HLM Master Operating Protocol **V5**; **CONTROLLED** mode.

## Binding authority

| Role | Value |
|------|--------|
| Frozen production payload (1038-file manifest) | Git `8d224e4d3a6ccd623fab0c40d829f08d6d9d34e5` |
| Production root (read-only; live file **not** modified) | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| 1038-file manifest | `/home/telgenbuescher/backups/hlm-v2-chart-recovery-personally-verified-20261218T063716Z/manifests/source_post.sha256` |
| Canonical recovery artifact workspace | `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev` @ `feature/hlm-modular-v2-v1` |

## Change scope (single functional hunk)

**File:** `dashboard/static/js/research/research_charts.js`  
**Function:** `hlmFinishNativeAmendDragUi`  
**Behavior:** On `keep_pending === true` (uncertain native amend / `needs_reconcile`), call `hlmFinishExitDragSyncUi` so `clearLiveDragPresentationOwned` runs and `live_drag_ui_lock` clears while `overlayGuard.outcome` stays `uncertain`.

**Out of scope:** fingerprint defer (`_lastRealOrderMapFingerprint`), Correction 01, production deploy, service restart.

## Integrity

| Artifact | SHA256 | Permissions |
|----------|--------|-------------|
| Original production `research_charts.js` (backup) | `42b4ef43e98b5a6975421caef9e540404051c2deaa7caa39a37437aadb8cff94` | `664` |
| Verified candidate `research_charts.js` | `e12a754f32866bcac5bd4835418b159dc3a8e55fe056253a19d100e222f1e56c` | `664` |
| Frozen `hlm_hedge_manager_v1.js` (unchanged) | `9bd40d1a9cd4545bf805f13540f47c27bf2fbf5ab961be7d2968387683a27f44` | — |

## Artifact locations (canonical workspace)

| Role | Path |
|------|------|
| Pre-change backup (workspace-local; **not** in Git — hygiene >256KiB) | `…/original/research_charts.js` or `…/post_recovery/payloads/original/research_charts.js` |
| Verified candidate (workspace-local; **not** in Git) | `…/candidate/research_charts.js` or `…/post_recovery/payloads/candidate/research_charts.js` |
| Unified diff (**tracked**) | `…/manifests/approved_unified.diff` |
| Diff reconstruct verify | `…/manifests/verify_candidate_from_approved_diff_v1.sh` |
| Node harness (**tracked**) | `…/manifests/verify_correction_02_drag_completion_node_v1.mjs` |
| Pytest harness (**tracked**) | `…/verify_correction_02_targeted_v1.py` |

## Mirrored preparation (preserved, not deleted)

An identical byte copy of `original/` and `candidate/` was first prepared under the production tree checkpoint path (read-only mirror of production source bytes). Canonical verification and reports live **only** in this dev worktree checkpoint.

## Deployment

**Not authorized** until explicit operator production deployment approval. See `DEPLOY_AND_ROLLBACK.md`.

## Remote preservation

Git tracks **CHECKPOINT**, verification reports, **approved_unified.diff**, SHA manifests, and harnesses per `docs/hlm_v2/REPOSITORY_HYGIENE.md` (full `research_charts.js` payloads exceed staged size limits).

**Remote byte equivalence:** `manifests/verify_candidate_from_approved_diff_v1.sh` applies the tracked diff to the frozen original SHA and must yield candidate SHA `e12a754f…`.

**Workspace / mirror bytes:** untracked `original/`, `candidate/`, and gitignored `post_recovery/payloads/`; plus production-tree mirror under `spread_recovery_hedge_short_dev/…/HLM_V2_CORRECTION_02_DRAG_COMPLETION_20261218/` (preserved, read-only).