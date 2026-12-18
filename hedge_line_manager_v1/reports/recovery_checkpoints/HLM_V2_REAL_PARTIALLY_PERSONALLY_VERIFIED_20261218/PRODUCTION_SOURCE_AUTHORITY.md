# Production source authority (binding operator decision)

**Effective:** 2026-12-18  
**Authoritative functional runtime baseline:** exact **current production** bytes at freeze verification, **not** pre-freeze canonical DEV tree at `52904c8d`.

## Immutable production source payload

| Role | Reference |
|------|-----------|
| Git commit (recovery branch) | `8d224e4d3a6ccd623fab0c40d829f08d6d9d34e5` |
| Branch | `recovery/hlm-v2-chart-personally-verified-20261218` |
| Tag (unchanged) | `HLM_V2_CHART_RECOVERY_PERSONALLY_VERIFIED_20261218` |
| Local byte archive | `/home/telgenbuescher/backups/hlm-v2-chart-recovery-personally-verified-20261218T063716Z` |
| Manifest | 1038 hashed files in `manifests/source_post.sha256` |
| Production root (verified) | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |

**This checkpoint tag** `HLM_V2_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` documents **partial REAL** functional verification on top of the **same** 1038-file production payload. It does **not** claim `feature/hlm-modular-v2-v1` @ `52904c8d` matches production.

## Alignment direction (future, not executed here)

**PRODUCTION → canonical worktree** (`/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`, branch `feature/hlm-modular-v2-v1`). Never DEV → production for baseline establishment.

See `SINGLE_CODEBASE_ALIGNMENT_PLAN.md`.