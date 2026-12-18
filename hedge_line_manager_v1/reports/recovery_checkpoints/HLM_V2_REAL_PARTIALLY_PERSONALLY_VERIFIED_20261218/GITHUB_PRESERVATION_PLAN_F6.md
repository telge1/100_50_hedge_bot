# F6 — GitHub preservation plan (awaiting operator approval)

## Do not execute without approval

No commit, tag, or push was performed in this assignment.

## Proposed immutable tag (new)

`HLM_V2_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218`

## Preserve unchanged

- `HLM_V2_CHART_RECOVERY_PERSONALLY_VERIFIED_20261218` @ `8d224e4d`
- Branch `recovery/hlm-v2-chart-personally-verified-20261218`

## Proposed commit (canonical branch `feature/hlm-modular-v2-v1`)

**Scope:** checkpoint documentation + recovery utility only (no production source bytes in Git if unchanged).

| Path | Action |
|------|--------|
| `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218/**` | Add freeze docs |
| `hedge_line_manager_v1/tools/hlm_v2_frozen_baseline_recovery_v1.py` | Add recovery utility |

**Not in commit:**

- Full 1038-file source tarball (reuse remote recovery branch / local backup)
- Systemd drop-ins with secrets
- `user_data` traces or session JSON

## Source payload reference

- **Bytes:** `/home/telgenbuescher/backups/hlm-v2-chart-recovery-personally-verified-20261218T063716Z`
- **Git:** `8d224e4d` / `recovery/hlm-v2-chart-personally-verified-20261218`

## Secret scanning plan

1. `git diff --cached` review for `API`, `KEY`, `SECRET`, `PRIVATE`, `BYBIT`, bearer tokens.
2. Grep checkpoint docs for credential patterns before push.
3. Confirm `CONFIG_PRESERVATION_SANITIZED.md` contains **flag names only**.
4. Reject any accidental `user_data` or `.env` paths.

## Remote verification plan

1. Pre-commit: `python3 hedge_line_manager_v1/tools/hlm_canonical_development_preflight_v1.py dev`
2. Post-push: `git ls-remote origin refs/tags/HLM_V2_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218`
3. Verify new commit does not move existing chart recovery tag.
4. Optional: `python3 hedge_line_manager_v1/tools/hlm_v2_frozen_baseline_recovery_v1.py --json` on CI runner (read-only).

## Recovery utility location

`hedge_line_manager_v1/tools/hlm_v2_frozen_baseline_recovery_v1.py`

- Default: **dry-run**
- `--apply-production`: **refused** (requires approval file; delegates to byte-deploy procedure)
- `--apply-target`: isolated tree only

## Canonical development preservation

All future experiments remain on:

- Worktree: `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`
- Branch: `feature/hlm-modular-v2-v1`

Before first experiment: compare dev vs frozen prod (`CANONICAL_DEV_VS_FROZEN_PROD.tsv` — 46 divergence lines). **No automatic overwrite.**