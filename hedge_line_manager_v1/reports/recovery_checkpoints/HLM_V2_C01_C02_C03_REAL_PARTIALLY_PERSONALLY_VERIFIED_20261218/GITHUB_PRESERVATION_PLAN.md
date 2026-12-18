# Phase 6 — GitHub preservation plan (awaiting operator approval)

**Do not execute without explicit approval:** no commit, annotated tag, or push in Phases 1–6.

## Proposed immutable annotated tag (new)

`HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218`

- **Must not** move or overwrite existing tags (`HLM_V2_CHART_RECOVERY_PERSONALLY_VERIFIED_20261218`, `HLM_V2_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218`, frozen REAL baseline tags, recovery tags).

## Branch and worktree (only)

- Branch: `feature/hlm-modular-v2-v1`
- Worktree: `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`
- Pre-commit: `python3 hedge_line_manager_v1/tools/hlm_canonical_development_preflight_v1.py dev --root "$(pwd)"`
- **No** hook bypass, **no** protocol overrides, **no** production Git operations, **no** new branches/worktrees.

## Preserve unchanged on remote

- Tag `HLM_V2_CHART_RECOVERY_PERSONALLY_VERIFIED_20261218` @ `8d224e4d`
- Embedded archive under `hedge_line_manager_v1/reports/recovery_archives/HLM_V2_CHART_RECOVERY_PERSONALLY_VERIFIED_20261218/`
- Branch `recovery/hlm-v2-chart-personally-verified-20261218`

## Recommended payload strategy

**Primary (deterministic, mirrors proven chart recovery):** add a **full 1038-file** embedded archive for **current** production bytes (C01+C02+C03 included), parallel to the pre-C01 archive:

```text
hedge_line_manager_v1/reports/recovery_archives/
  HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218/
    recovery_runtime_20261218/
      RESTORE.md
      manifests/source_post.sha256          # identical bytes to deploy_runtime.sha256 in checkpoint
      source/<1038 relpaths>                # staged from local backup at Phase 7 only
      config/systemd/                       # optional sanitized samples only (no API secrets)
```

**Lineage option (smaller Git object graph):** store only `source/` **delta** (3 files) + `RESTORE.md` instructing:

1. Extract base tree from `8d224e4d` embedded archive (`.../CHART_RECOVERY.../source/`).
2. Overlay the three files from `C01_C02_C03_SOURCE_DELTAS.tsv`.
3. Verify `sha256sum -c` against `deploy_runtime.sha256`.

Operator should pick **full archive** unless repository size policy mandates delta overlay.

## Proposed commit scope (Phase 7)

| Path | Action |
|------|--------|
| `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218/**` | Add (this checkpoint; docs + `deploy_runtime.sha256` + deltas) |
| `hedge_line_manager_v1/reports/recovery_archives/HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218/**` | Add **if approved** — full or delta archive |
| `hedge_line_manager_v1/tools/hlm_v2_frozen_baseline_recovery_v1.py` | **No change** unless separately approved |

**Not in commit:**

- Local backup under `/home/telgenbuescher/backups/` (referenced in docs only)
- Production `user_data/`, traces, session JSON
- Systemd drop-ins containing credentials
- `.env` or API key material

## Secret scanning (pre-commit)

Planned scans on staged paths:

```bash
rg -n -i 'api[_-]?key|secret|password|private.?key|bearer |BYBIT.*=' \
  hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218 \
  hedge_line_manager_v1/reports/recovery_archives/HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218
```

Checkpoint markdown uses **flag names only** in `CONFIG_PRESERVATION_SANITIZED.md`.

**Phase 6 scan (checkpoint docs only):** no credential literals detected in staged markdown/tsv/sha256 artifacts prepared under this directory.

## Phase 7 — reconstruction commands (after push)

Fresh clone or worktree on approved commit:

```bash
REPO=/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev
TAG=HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218
ARCH=$REPO/hedge_line_manager_v1/reports/recovery_archives/HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218/recovery_runtime_20261218
CHK=$REPO/hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218
TARGET=/tmp/github-only-reconstruct-$$

mkdir -p "$TARGET"
rsync -a "$ARCH/source/" "$TARGET/"
( cd "$TARGET" && sha256sum -c "$CHK/deploy_runtime.sha256" )
```

Optional utility cross-check:

```bash
# Build ephemeral backup layout expected by utility
BK=/tmp/recovery-payload-$$
mkdir -p "$BK/manifests" "$BK/source"
cp "$CHK/deploy_runtime.sha256" "$BK/manifests/source_post.sha256"
rsync -a "$ARCH/source/" "$BK/source/"
python3 hedge_line_manager_v1/tools/hlm_v2_frozen_baseline_recovery_v1.py \
  --source-backup "$BK" --apply-target --target-root /tmp/util-reconstruct-$$
```

**Acceptance:** 1038/1038 match between reconstructed tree and **live production** `deploy_runtime.sha256` (read-only hash on production disk after preservation).

## Remote verification (Phase 7)

```bash
git push origin <approved-commit-sha>
git push origin refs/tags/HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218
git ls-remote origin refs/tags/HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218
git rev-parse 'HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218^{}'
```

Create unique pre-tag recovery tag per stability policy before commit (operator workflow).

## Commit message (proposed)

```text
recovery: HLM V2 C01-C02-C03 partially verified production checkpoint 2026-12-18

Document and preserve exact current production source manifest (1038 paths)
including corrections C01-C02-C03. Embedded recovery archive per approved plan.
No production or runtime changes in this commit.
```

## STOP

Await explicit operator approval to execute Phase 7 (stage archive bytes, commit, annotated tag, push, remote-only reconstruction vs production manifest).