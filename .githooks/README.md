# Local Git hooks (HLM)

These hooks are **repository-local**. `core.hooksPath` is stored in the shared
Git config for linked worktrees; each worktree resolves `.githooks` relative to
its own top-level directory. They are not active until a worktree sets:

```bash
git config core.hooksPath .githooks
```

Or run:

```bash
./hedge_line_manager_v1/tools/hlm_install_local_git_hooks_v1.sh
```

## `pre-commit`

### Repository hygiene (all staged paths)

`hedge_line_manager_v1/tools/hlm_repository_hygiene_staged_v1.py` rejects commits that stage forbidden runtime paths, logs, `post_recovery/` trees, oversized blobs, or likely secrets. See `docs/hlm_v2/REPOSITORY_HYGIENE.md`.

### Canonical development (HLM staged paths)

When staged paths touch HLM development areas (`dashboard/research_charts/hlm_*`, `hedge_line_manager_v1/`, `research/hlm_real/`, …), the commit is rejected unless:

- Current worktree path is `/home/telgenbuescher/git_worktrees/hlm-unified-direction-integration-dev`
- Current branch is `feature/hlm-unified-direction-integration-v1`
- `HEAD` is not detached
- `HEAD` is on the canonical integration branch lineage

Non-HLM commits are unaffected.

The pre-commit hook invokes the guard from the **canonical development worktree**
(first), so production/runtime checkouts reject HLM commits even when their Git
`HEAD` does not yet contain the guard script.

Production byte-deploy must use:

```bash
./hedge_line_manager_v1/tools/hlm_canonical_production_byte_deploy_preflight_v1.sh \
  --candidate-sha <sha> \
  --authorized-sha <same-sha> \
  --checkpoint hedge_line_manager_v1/reports/recovery_checkpoints/<…>/CHECKPOINT.md \
  --manifest-sha256 hedge_line_manager_v1/reports/recovery_checkpoints/<…>/deploy_runtime.sha256
```

Development dry-runs and candidate inspection may use
`hlm_canonical_deployment_preflight_v1.py --mode inspect` (authorization optional).

V2 client byte-deploy (DISARMED chart-only) adds `--v2-client-byte-deploy`,
`--deploy-verify-phase pre|post`, `--production-approval-file`, `--staged-artifacts-root`,
`--archived-production-template`, and post-phase `--served-base-url` / `--served-html-url`.
Run **pre** before copy; **post** after copy (filesystem + served runtime). See `AGENTS.md`.

## Bypass (auditable, operator-only)

```bash
HLM_CANONICAL_DEVELOPMENT_OVERRIDE=1 \
HLM_CANONICAL_OVERRIDE_REASON='operator ticket …' \
git commit …
```

`--no-verify` also skips hooks entirely (Git built-in).

## Limitations

- Hooks run only on machines where `core.hooksPath` points here.
- `git commit --no-verify`, global hook path overrides, and `HUSKY=0`-style tooling can bypass.
- CI and other clones must install hooks separately; remote cannot enforce local hooks.