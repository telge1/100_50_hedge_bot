# HLM Modular V2 — repository hygiene (binding)

Permanent policy for what belongs in Git vs external runtime storage vs protected recovery archives. **Phase 1e.4** — protection and policy only; no destructive cleanup in this phase.

**Related:** [GIT_WORKFLOW.md](GIT_WORKFLOW.md), [WORKSPACE_CLEANUP_INVENTORY.md](WORKSPACE_CLEANUP_INVENTORY.md), [CODE_HYGIENE.md](CODE_HYGIENE.md), `.gitignore`, `hedge_line_manager_v1/tools/hlm_repository_hygiene_staged_v1.py`.

## What belongs in Git

| Category | Examples |
|----------|----------|
| Active application source | `src/hlm/**`, legacy bridges under `dashboard/research_charts/hlm_*.py` (until retired) |
| Tests and deterministic fixtures | `tests/hlm_v2/**`, `dashboard/research_charts/tests/**` |
| Architecture and migration docs | `docs/hlm_v2/**`, component `README.md` |
| Configuration templates | `config/**` examples (no live secrets) |
| Recovery **documentation** and **redacted/minimal** fixtures | `hedge_line_manager_v1/reports/recovery_checkpoints/**/CHECKPOINT.md`, SHA manifests, allowlisted `pre_recovery/` / `pre_arm/` TG21/TG23 snapshots used by V2 tests |
| Tooling and guards | `hedge_line_manager_v1/tools/**`, `.githooks/**` |

## What belongs in external runtime storage

| Category | Location (operator) |
|----------|---------------------|
| Live HLM session JSON | Exchange-adjacent runtime dir / systemd-managed state — **not** the Git tree |
| Observability JSONL / rotated logs | `HLM_OBSERVABILITY_LOG_ROOT` or system temp (`hlm_v2_observability/` — gitignored) |
| Dashboard research user_data | `dashboard/research_charts/user_data/` (gitignored) |
| Bot live state / logs | `live_bots/**/state/`, `live_bots/**/logs/` (gitignored) |
| TG `post_recovery/` capture trees | External recovery archive (see below); **gitignored** under checkpoints |

## Protected recovery archives (external)

Recovery **evidence** may be referenced from Git (CHECKPOINT.md, SHA-256 lists, commit SHA). **Raw post-capture dumps** (`post_recovery/`) default to external storage.

### Proposed external layout

```
~/hlm-recovery-archive/
  <archive_id>/                    # e.g. HLM_V1_TG23_20261212
    MANIFEST.json                  # archive_id, created_utc, source_commit, retention_class
    MANIFEST.sha256                # sha256sum -c manifest of all payloads
    RECOVERY.md                    # human recovery steps (copy of checkpoint summary)
    payloads/                      # verbatim post_recovery/, logs, session exports
    access.policy                  # operator-only; no cloud sync without review
```

| Field | Requirement |
|-------|-------------|
| Archive ID | Matches checkpoint folder name |
| Created UTC | ISO-8601 at pack time |
| Source commit | Immutable Git SHA when captured |
| Integrity | `sha256sum` manifest; verify before restore |
| Retention | `regulatory` / `incident` / `dev-reference` — operator classification |
| Disposal | Explicit operator approval; never auto-delete from Git hooks |

**This phase does not move or delete existing evidence.**

## Must never be committed

- Credentials, API keys, private keys, `.env*` with secrets
- Generated `*.log`, `*.jsonl` (runtime traces)
- `post_recovery/` trees under recovery checkpoints
- Ad-hoc `*_live_real_exec.json` outside allowlisted checkpoint paths and `tests/hlm_v2/fixtures/`
- Large generated research `results/**` blobs (prefer gitignore; do not add new multi-MB JSON)
- Temporary debug dirs (`tmp_debug_multi/`), caches (`.pytest_cache/`, `__pycache__/`)

## Temporary diagnostics

1. Prefix or path under `tmp_debug_multi/` or `/tmp` — not under `src/hlm/`.
2. Owner + expiry in PR or checkpoint note.
3. Delete locally after merge or archive externally.

## Reviewing new files

1. Is it authoritative source, test, or documented checkpoint?
2. Does `.gitignore` already exclude it? (`git check-ignore -v <path>`)
3. If staging recovery JSON: is it in the **allowlist** (TG21/TG23 `pre_recovery` / TG21 `pre_arm` only)?
4. Run V2 tests if touching fixtures or guards.

## Retiring obsolete files

1. Prove zero importers (grep + tests).
2. One scoped commit; recovery tag on parent SHA.
3. Prefer archive to external storage over silent delete for incident evidence.

## Branch and worktree retirement

Operator-approved only. Document in [WORKSPACE_CLEANUP_INVENTORY.md](WORKSPACE_CLEANUP_INVENTORY.md). No automatic `git worktree remove`, `git branch -D`, or history rewrite.

## Automated enforcement

| Layer | Mechanism |
|-------|-----------|
| `.gitignore` | Prevent accidental `git add` of runtime artifacts |
| `pre-commit` | `hlm_repository_hygiene_staged_v1.py` on **staged** paths + existing canonical guard |
| Tests | `tests/hlm_v2/test_repository_hygiene_protection.py` |

Overrides: `HLM_CANONICAL_DEVELOPMENT_OVERRIDE` applies to canonical guard only — **not** hygiene secret detection.

## TG21/TG23 evidence (current)

| Tree | Tracked | Untracked `post_recovery/` |
|------|---------|----------------------------|
| `HLM_V1_TG21_CANONICAL_HISTORICAL_RETIREMENT_20261212` | 8 files (~160K dir) | 5 files (~44K payloads) |
| `HLM_V1_TG23_CANONICAL_HISTORICAL_RETIREMENT_20261212` | 10 files + optional CHECKPOINT | 5 files (~96K payloads) |
| `HLM_V1_TG21_CANONICAL_LIFECYCLE_ACCOUNTING_PROJECTION_20261212` | 3 files (~24K) | — |

Tracked `pre_recovery` session JSON is allowlisted for SM tests; `hlm_env.txt` may contain env **names** — treat as sensitive, do not copy to public remotes without redaction review.