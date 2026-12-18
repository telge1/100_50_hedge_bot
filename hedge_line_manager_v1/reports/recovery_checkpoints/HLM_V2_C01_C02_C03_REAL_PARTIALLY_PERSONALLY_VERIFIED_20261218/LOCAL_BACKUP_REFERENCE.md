# Phase 3 — Local backup (independent of production tree)

**Created (UTC):** `20261218T121725Z`  
**Root:**

`/home/telgenbuescher/backups/hlm-v2-c01-c02-c03-real-partially-verified-20261218T121725Z`

## Layout

| Path | Contents |
|------|----------|
| `source/` | 1038 production runtime files (relative paths preserved; modes copied) |
| `manifests/source_post.sha256` | SHA256 manifest of **current** production (includes C01–C03) |
| `manifests/source_frozen_pre_c01_baseline.sha256` | Copy of pre-C01 frozen manifest for lineage |
| `manifests/backup_bundle.sha256` | Hashes of all non-`source/` backup metadata files |
| `metadata/python_version.txt` | Production venv interpreter version |
| `metadata/pip_freeze.txt` | Installed dependency versions |
| `metadata/backup_info.txt` | Production root, MainPID, correction identifiers |
| `config/systemd/` | `systemctl cat dashboard.service` + user drop-ins (**local-only; may contain secrets**) |

## Verification performed

| Check | Result |
|-------|--------|
| Files under `source/` | **1038** |
| `source/` vs `manifests/source_post.sha256` | **1038/1038 PASS** |
| Live production vs same manifest | **1038/1038 PASS** |
| Bundle size | ~12M (source payload only) |

## Excluded from restorable source payload (by design)

- `dashboard/research_charts/user_data/**` (sessions, drawings, order maps, trade_generation, traces)
- Exchange credentials and API secrets (never copied into Git-bound artifacts)
- Mutable trading state

## Prior backups (unchanged)

| Role | Path |
|------|------|
| Pre-C01 chart recovery | `/home/telgenbuescher/backups/hlm-v2-chart-recovery-personally-verified-20261218T063716Z` |
| Config freeze reference | `/home/telgenbuescher/backups/hlm-v2-real-partially-verified-freeze-20261218T092510Z` |

## Note on failed attempt

An earlier backup at `20261218T121656Z` was **removed** — manifest path parsing used a leading-space relative path and copied **zero** source files. The backup above was rebuilt with `split(None, 1)` parsing.