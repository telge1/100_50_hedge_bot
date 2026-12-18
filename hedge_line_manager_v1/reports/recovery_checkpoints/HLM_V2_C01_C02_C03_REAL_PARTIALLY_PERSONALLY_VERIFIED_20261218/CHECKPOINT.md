# HLM V2 C01+C02+C03 — partially personally verified recovery checkpoint (2026-12-18)

**Proposed tag (not created):** `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218`  
**Prior chart freeze (unchanged):** `HLM_V2_CHART_RECOVERY_PERSONALLY_VERIFIED_20261218` @ `8d224e4d`  
**Prior partial REAL freeze (unchanged):** `HLM_V2_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` (documentation only on canonical branch)

**Protocols:** Global Master Development Protocol **V1.0.2**, HLM Master Operating Protocol **V5**, **CONTROLLED** — recovery preservation only (Phases 1–6).

| Item | Value |
|------|--------|
| Production runtime (byte authority) | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| Canonical dev (Git artifacts only) | `feature/hlm-modular-v2-v1` @ `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev` |
| Dev HEAD at preservation | `6c43d1d653f49e7f90c100b51a9517daa966c908` (C03 on branch; **not** deployed byte authority) |
| Dashboard MainPID at preservation | `3755558` |
| Assignment | Preserve exact **current** production including C01/C02/C03 — **no production mutations** |

## Phase status

| Phase | Status |
|-------|--------|
| 1 — Read-only source verification | **PASS** — 1038 paths; 1035 identical to pre-C01 frozen baseline; **3** approved deltas (C01–C03); 0 missing; 0 unexpected |
| 2 — `8d224e4d` discrepancy resolution | **RESOLVED** — see `PHASE2_GIT_VS_ARCHIVE_DISCREPANCY.md` |
| 3 — Local backup | **COMPLETE** — see `LOCAL_BACKUP_REFERENCE.md` |
| 4 — Functional checkpoint docs | **COMPLETE** — scoped limitations; not globally verified |
| 5 — Isolated reconstruction | **PASS** — 1038/1038 SHA256 vs production manifest |
| 6 — GitHub preservation plan | **PREPARED** — `GITHUB_PRESERVATION_PLAN.md` — **STOP for operator approval** |
| 7 — Commit / tag / push / remote reconstruct | **NOT EXECUTED** (awaiting approval) |

## Classification

This checkpoint is **HLM_V2 C01+C02+C03 REAL partially personally verified** only.

It is **not** globally or fully functionally verified. Hybrid V1/V2 architecture remains in production.

## Artifacts in this directory

| File | Role |
|------|------|
| `deploy_runtime.sha256` | Authoritative 1038-file production manifest at preservation time |
| `C01_C02_C03_SOURCE_DELTAS.tsv` | Three byte changes vs pre-C01 frozen baseline |
| `PHASE2_GIT_VS_ARCHIVE_DISCREPANCY.md` | Why `git show 8d224e4d:<normal-path>` ≠ production |
| `LOCAL_BACKUP_REFERENCE.md` | Independent backup path and bundle manifest |
| `ISOLATED_RECONSTRUCTION.md` | Phase 5 evidence |
| `FUNCTIONAL_VERIFICATION_SCOPE.md` | Operator-confirmed scope and limitations |
| `CONFIG_PRESERVATION_SANITIZED.md` | Effective runtime flags (no secrets) |
| `RECOVERY_RUNBOOK.md` | Future restore procedure (not executed here) |
| `GITHUB_PRESERVATION_PLAN.md` | Proposed commit scope and Phase 7 commands |
| `EXTERNAL_REFERENCES.md` | Agent 1 trace report and Agent 2 audit pointers |

## Final byte integrity (assignment end)

Production tree re-hashed against `deploy_runtime.sha256`: **1038/1038 PASS** — zero changes vs preservation manifest captured during Phase 3.

**Status:** Recovery preservation Phases 1–6 complete. **Await explicit operator approval for Phase 7.**