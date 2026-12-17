# HLM Modular V2 — Git workflow

Binding workflow for the V2 lineage worktree. Does not replace [AGENTS.md](../../AGENTS.md) canonical integration rules.

**Canonical source authority:** [CANONICAL_SOURCE_AUTHORITY.md](CANONICAL_SOURCE_AUTHORITY.md).

## Worktree and branch

| Role | Path | Branch |
|------|------|--------|
| HLM development | `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev` | `feature/hlm-modular-v2-v1` |
| Dashboard / chart development | separate checkout of `feature/dashboard-research-charts-v2` (optional dedicated worktree later) | `feature/dashboard-research-charts-v2` |
| Integration (historical) | `/home/telgenbuescher/git_worktrees/hlm-unified-direction-integration-dev` | `feature/hlm-unified-direction-integration-v1` |

Preflight before **HLM** edits (HLM worktree only):

```bash
python3 hedge_line_manager_v1/tools/hlm_canonical_development_preflight_v1.py dev --root "$(pwd)"
```

Must **PASS** on `feature/hlm-modular-v2-v1` @ `hlm-modular-v2-dev`. Dashboard-only commits that do not stage HLM guard paths are not subject to the HLM canonical guard (see `.githooks/README.md`).

## Local hooks

```bash
./hedge_line_manager_v1/tools/hlm_install_local_git_hooks_v1.sh
```

`pre-commit` order:

1. **Canonical development guard** (`hlm_canonical_development_preflight_v1.py staged`) when HLM paths are staged.
2. **Repository hygiene** (`hlm_repository_hygiene_staged_v1.py`) on all staged paths.

Do not change global `git config` or shared hooks without operator approval.

## Commit discipline

- One functional scope per commit; recovery tag after verified gates.
- Stage explicitly — **never** `git add .` on this monorepo.
- No `--no-verify` except audited operator bypass (canonical override does not skip hygiene).
- Push recovery tags to `origin` after verification commits.

## Recovery tags

| Type | Pattern |
|------|---------|
| Pre-change | `recovery-pre-hlm-modular-v2-<phase>-<UTC>` |
| Consolidated source (QA pending) | `recovery-hlm-v2-consolidated-source-qa-pending-<UTC>` |
| Canonical docs / organization | `recovery-hlm-v2-canonical-project-organization-<UTC>` |
| Two-branch policy established | `recovery-hlm-v2-two-branch-policy-established-<UTC>` |
| Dashboard branch established | `recovery-dashboard-research-charts-v2-established-<UTC>` |
| Dev-verified | `recovery-hlm-modular-v2-<phase>-dev-verified-<UTC>` |

Verify remote: `git ls-remote origin refs/tags/<tag>`.

## Branch policy

- HLM trading work stays on `feature/hlm-modular-v2-v1`.
- Dashboard / general chart work stays on `feature/dashboard-research-charts-v2`.
- Cross-branch integration only with explicit operator approval.
- `feature/hlm-unified-direction-integration-v1` and other historical branches are read-only unless authorized.

## What not to do

- `git clean -fdx`, `git reset --hard`, `git push --force` without explicit operator request.
- Commit runtime session JSON, logs, or `post_recovery/` trees.
- Byte-deploy or production restart from the V2 worktree unless explicitly tasked.