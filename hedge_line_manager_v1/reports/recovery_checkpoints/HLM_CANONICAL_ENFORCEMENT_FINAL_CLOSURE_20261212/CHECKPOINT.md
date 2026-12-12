# HLM V1 — Canonical development enforcement final closure

**Date:** 2026-12-12  
**Pre-change recovery tag:** `recovery-pre-hlm-canonical-enforcement-final-closure-20261212T1415Z` → `5006f3c8`  
**Post-verification tag:** `recovery-hlm-canonical-enforcement-final-closure-verified-20261212T1415Z` → `96f16331`  
**Canonical integration lineage anchor:** `7076c08a40cf54a1d9ce9c4f5012a7d2e67ce444` (tag `recovery-hlm-cross-lock-economic-fee-correction-verified-20261212T1315Z`)  
**Wrong-branch candidate preserved (not integrated):** `4bcf1f15` on `hlm-real-chart-sync-long-exit-cleanup`  
**Production runtime:** unchanged — no byte-deploy, restart, or exchange writes in this scope.

## Effective Git hook configuration

| Worktree | Branch | `core.hooksPath` origin | Resolved hook |
|----------|--------|-------------------------|---------------|
| `/home/telgenbuescher/git_worktrees/hlm-unified-direction-integration-dev` | `feature/hlm-unified-direction-integration-v1` | `file:…/spread_recovery_hedge_short_dev/.git/config` → `.githooks` | `<worktree>/.githooks/pre-commit` |
| `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` | `hlm-real-chart-sync-long-exit-cleanup` | `file:.git/config` → `.githooks` | `<worktree>/.githooks/pre-commit` |

Shared setting: `core.hooksPath = .githooks` in the primary repository config (applies to all linked worktrees).

Pre-commit invokes `hlm_canonical_development_preflight_v1.py` from the **canonical worktree** first (`staged` mode), so production/runtime checkouts reject HLM commits without relying on untracked guard copies on the runtime tree.

## Mandatory production deployment enforcement

- **Production byte-deploy entry:** `hedge_line_manager_v1/tools/hlm_canonical_production_byte_deploy_preflight_v1.sh` → `hlm_canonical_deployment_preflight_v1.py --mode production` (fail-closed).
- **Inspect / regression:** `--mode inspect` (authorization, checkpoint, manifest optional).
- **Lineage:** candidate must contain anchor `7076c08a` and be reachable from `refs/heads/feature/hlm-unified-direction-integration-v1`; arbitrary rewritten branch tips without the anchor are blocked.

## Bypass limitations (honest)

- `git commit --no-verify` skips all local hooks.
- Hooks apply only where `core.hooksPath` is installed; other clones/hosts need `hlm_install_local_git_hooks_v1.sh`.
- `HLM_CANONICAL_DEVELOPMENT_OVERRIDE=1` + non-empty `HLM_CANONICAL_OVERRIDE_REASON` bypasses development/staged guard only (auditable).
- Deployment preflight override env bypass is not implemented; production mode has no silent fallback when evidence is missing.

## Focused verification

`dashboard/research_charts/tests/test_hlm_canonical_development_enforcement_v1.py` — **12 passed** (includes automatic `git commit` rejection on production worktree with isolated HLM fixture).