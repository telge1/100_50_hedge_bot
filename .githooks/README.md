# Local Git hooks (HLM)

These hooks are **repository-local**. They are not active until this worktree sets:

```bash
git config core.hooksPath .githooks
```

Or run:

```bash
./hedge_line_manager_v1/tools/hlm_install_local_git_hooks_v1.sh
```

## `pre-commit`

When staged paths touch HLM development areas (`dashboard/research_charts/hlm_*`, `hedge_line_manager_v1/`, `research/hlm_real/`, …), the commit is rejected unless:

- Current worktree path is `/home/telgenbuescher/git_worktrees/hlm-unified-direction-integration-dev`
- Current branch is `feature/hlm-unified-direction-integration-v1`
- `HEAD` is not detached
- `HEAD` is on the canonical integration branch lineage

Non-HLM commits are unaffected.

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