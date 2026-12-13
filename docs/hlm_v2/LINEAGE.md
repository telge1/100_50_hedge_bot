# HLM Modular V2 — development lineage

## Binding functional reference

| Field | Value |
|-------|--------|
| Commit | `599d08ef8f1f3ced73caf3e1bbf532481d50c840` |
| Tag | `HLM_V1_REAL_DYNAMIC_BE_HEDGE_AND_PARTIAL_PERSONALLY_VERIFIED_20261212` |

## V2 development (this worktree)

| Field | Value |
|-------|--------|
| Worktree | `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev` |
| Branch | `feature/hlm-modular-v2-v1` |
| Base commit | `599d08ef` (no post-baseline trading runtime deltas) |

Open **`hlm-modular-v2.code-workspace`** — folder path is absolute to this worktree.

## Canonical integration preflight

`hlm_canonical_development_preflight_v1.py dev` targets **`feature/hlm-unified-direction-integration-v1`** only. Running it on this worktree reports `BRANCH_MISMATCH` / `WORKTREE_PATH_MISMATCH` — **expected**. Do not override guards.

## Architecture metrics

Generated at Phase 1a lineage verification:

- `src/hlm/architecture/data/architecture_metrics_baseline.json`
- Tool: `hedge_line_manager_v1/tools/hlm_v2_regenerate_architecture_metrics_v1.py`

## Recovery

Checkpoint: `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_MODULAR_V2_PHASE1A_20261213/`  
Tag: `recovery-pre-hlm-modular-v2-phase1a-599d08ef-<UTC>` (on V2 branch commit).