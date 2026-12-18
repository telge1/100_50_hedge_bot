# HLM V2 REAL partially personally verified — freeze checkpoint (2026-12-18)

**Tag (proposed, not pushed):** `HLM_V2_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218`  
**Prior chart freeze (unchanged):** `HLM_V2_CHART_RECOVERY_PERSONALLY_VERIFIED_20261218` @ `8d224e4d`  
**Protocols:** Global **V1.0.2**, HLM Master Operating Protocol **V5**, **CONTROLLED** — preservation only.

| Item | Value |
|------|--------|
| Canonical dev | `feature/hlm-modular-v2-v1` @ `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`, HEAD `52904c8d` |
| Production runtime | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| Assignment | Freeze **partial** REAL baseline before experiments — **no functional changes** |

## Phase status

| Phase | Status |
|-------|--------|
| F1 Source identity | **PASS** — 1038/1039 manifest paths byte-identical on production; 1 path never on prod |
| F2 Configuration | **PRESERVED** — local freeze backup (sanitized for Git in companion doc) |
| F3 Verification evidence | **DOCUMENTED** — tg10 REAL; diagnostics local-only |
| F4 Recovery mechanism | **PREPARED** — `hedge_line_manager_v1/tools/hlm_v2_frozen_baseline_recovery_v1.py` |
| F5 Isolated reconstruct | **PASS** — 1038 `sha256sum -c` OK |
| F6 Git preservation | **Operator-approved** — checkpoint commit + tag `HLM_V2_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` |
| Source authority | **Production payload `8d224e4d`** — see `PRODUCTION_SOURCE_AUTHORITY.md` |
| DEV alignment | **PLAN ONLY** — `SINGLE_CODEBASE_ALIGNMENT_*.md`; not executed |

## Artifacts

| Path | Role |
|------|------|
| `FUNCTIONAL_VERIFICATION_MATRIX.md` | Personally verified vs failed (tg10) |
| `CONFIG_PRESERVATION_SANITIZED.md` | Effective flags without secrets |
| `SOURCE_IDENTITY_F1.md` | F1 manifest comparison |
| `RECOVERY_RUNBOOK.md` | Operator fast recovery steps |
| `GITHUB_PRESERVATION_PLAN_F6.md` | Proposed commit/tag contents |
| `DIAGNOSTIC_EVIDENCE_INDEX.md` | Local-only runtime evidence pointers |
| `CANONICAL_DEV_VS_FROZEN_PROD.md` | Pre-experiment alignment note |

## Local backups (not on GitHub)

| Backup | Path |
|--------|------|
| Source payload (reuse) | `/home/telgenbuescher/backups/hlm-v2-chart-recovery-personally-verified-20261218T063716Z` |
| Freeze config + verify | `/home/telgenbuescher/backups/hlm-v2-real-partially-verified-freeze-20261218T092510Z` |

**STOP — wait for operator approval before Git finalization or production experiments.**