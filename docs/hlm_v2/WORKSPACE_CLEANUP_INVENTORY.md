# HLM Modular V2 — workspace cleanup inventory (Phase 1e.4)

**Purpose:** Classify repository content for hygiene policy. **No deletion or relocation** in this document — operator-approved cleanup only.

**Audit date:** 2026-12-13 (UTC)  
**Worktree HEAD:** `5f97f431` (pre-1e.4 baseline)

## Summary counts

| Metric | Value |
|--------|-------|
| Tracked files (total repo) | 12,455 |
| Untracked TG `post_recovery` files (this worktree) | 10 (~140K aggregate) |
| Tracked files `results/` | ~6,307 (many multi-MB JSON summaries) |
| Tracked files `research/` | ~2,320 |
| Tracked files `dashboard/` | ~1,640 |
| Tracked files `hedge_line_manager_v1/` | ~1,494 |
| Tracked files `src/hlm/` | ~83 |
| Tracked files `tests/hlm_v2/` | part of `tests/` (~80) |

## Classification — top-level roots

| Path | Class | Notes |
|------|-------|-------|
| `src/hlm/` | Active V2 source | Modular calculators, architecture |
| `dashboard/` | Active runtime + tests | `research_charts/hlm_*` bridges |
| `tests/hlm_v2/` | Tests + fixtures | Deterministic baseline JSON |
| `docs/hlm_v2/` | Architecture documentation | |
| `config/` | Configuration templates | No committed live secrets |
| `hedge_line_manager_v1/reports/recovery_checkpoints/` | Recovery documentation + allowlisted fixtures | See TG table below |
| `results/` | Generated research output | Large tracked JSON — **cleanup candidate** for external archive only |
| `research/` | Historical / unrelated research | Gitignored outputs under many subpaths |
| `live_bots/` | Unrelated bot runtime | Mostly gitignored state |
| `legacy_backup/`, `_archive_removed_from_main_bot/` | Historical archive | Quarantined |
| `.pytest_cache/`, `hlm_v2_observability/` | Cache / runtime | Gitignored |

## TG21 / TG23 recovery trees

### Tracked (preserved — do not delete)

| Checkpoint | Files | Dir size | Notes |
|------------|-------|----------|-------|
| `HLM_V1_TG21_CANONICAL_HISTORICAL_RETIREMENT_20261212` | 8 | ~160K | `pre_recovery/state/*.json` used by SM tests |
| `HLM_V1_TG21_CANONICAL_LIFECYCLE_ACCOUNTING_PROJECTION_20261212` | 3 | ~24K | `pre_arm/state/` minimal exec JSON |
| `HLM_V1_TG23_CANONICAL_HISTORICAL_RETIREMENT_20261212` | 10 | ~224K | `pre_recovery/` + evidence hashes |

Largest tracked session blobs: ~34–38 KiB `*_live_real_exec.json` under `pre_recovery/state/`.

`pre_recovery/evidence/hlm_env.txt` (~931 bytes) — env evidence; sensitive review before wider distribution.

### Untracked (inventory only)

| Path | Files | Approx size |
|------|-------|-------------|
| `HLM_V1_TG21_*/post_recovery/` | 5 | ~44 KiB |
| `HLM_V1_TG23_*/post_recovery/` | 5 | ~96 KiB |
| `HLM_V1_TG23_*/CHECKPOINT.md` | 1 | untracked duplicate doc |

**Policy:** `.gitignore` now ignores `**/post_recovery/` under checkpoints. Pack to external archive per [REPOSITORY_HYGIENE.md](REPOSITORY_HYGIENE.md); do not `git add`.

## Git worktrees (relevant)

| Worktree path | Branch / HEAD | Class |
|---------------|---------------|-------|
| `hlm-modular-v2-dev` | `feature/hlm-modular-v2-v1` | **Active V2 development** |
| `hlm-unified-direction-integration-dev` | `feature/hlm-unified-direction-integration-v1` | **Active integration** |
| `spread_recovery_hedge_short_dev` | `hlm-real-chart-sync-long-exit-cleanup` | Production runtime / historical |
| `/tmp/hlm-ref-599d08ef`, `/tmp/hlm-regression-wt/*` | detached @ refs | **Functional reference** temp |
| Other `hlm-p6-*`, `feature/hlm-*` worktrees | various | Historical / parallel efforts |

**Cleanup procedure (operator-only):**

1. Confirm worktree idle (`git worktree list`; no uncommitted HLM work).
2. Push or tag any unique commits.
3. `git worktree remove <path>` only after operator sign-off.
4. `git branch -d` only when merged or tagged elsewhere.
5. Never remove tags starting with `recovery-` or personally verified baselines.

## Branches (sample classification)

| Branch | Class |
|--------|-------|
| `feature/hlm-modular-v2-v1` | Active development |
| `feature/hlm-unified-direction-integration-v1` | Active integration |
| `599d08ef` (via tags/commits) | Functional reference |
| `hlm-real-chart-sync-long-exit-cleanup` | Historical |
| `backup/*`, `recovery/*` | Recovery checkpoint |

## Large file note

15+ tracked files under `results/` exceed 256 KiB (up to ~80 MiB JSON summaries). Pre-commit hygiene blocks **new** large staged blobs; existing tracked files remain until a separate archive task.