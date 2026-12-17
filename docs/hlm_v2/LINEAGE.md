# HLM Modular V2 — development lineage

**Current source identity:** [CANONICAL_SOURCE_AUTHORITY.md](CANONICAL_SOURCE_AUTHORITY.md) (evolving `HEAD`, consolidated checkpoint `5f932daa`, functional status).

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
| Calculator / parity reference | `599d08ef` (see table above — not the consolidated trading tip) |
| Consolidated trading checkpoint | `5f932daadff68e86fe0cdda6eb90f54c8cd758f7` (merge of foundation `28cb6961`; fixed historical reference) |

Open **`hlm-modular-v2.code-workspace`** (multi-root). Use the absolute path to this worktree when opening over Remote SSH. Explorer layout is documented in `docs/hlm_v2/WORKSPACE_ORGANIZATION.md`.

## Canonical development preflight

`hlm_canonical_development_preflight_v1.py dev` accepts **either** the integration worktree (`feature/hlm-unified-direction-integration-v1`) **or** this V2 worktree (`feature/hlm-modular-v2-v1` @ `hlm-modular-v2-dev`) with functional base `599d08ef`. Integration-only edits to `dashboard/research_charts/hlm_*` still belong on the integration branch unless explicitly migrated per `MIGRATION_MAP.md`.

## Architecture metrics

Generated at Phase 1a lineage verification:

- `src/hlm/architecture/data/architecture_metrics_baseline.json`
- Tool: `hedge_line_manager_v1/tools/hlm_v2_regenerate_architecture_metrics_v1.py`

## Recovery

Checkpoint: `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_MODULAR_V2_PHASE1A_20261213/`  
Tag: `recovery-pre-hlm-modular-v2-phase1a-599d08ef-<UTC>` (on V2 branch commit).