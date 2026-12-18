# HLM V2 Correction 01 — REAL Partial TP overlay append (ready for deploy approval)

**Status:** `HLM_V2_CORRECTION_01_PARTIAL_TP_OVERLAY_READY_FOR_DEPLOY_APPROVAL`  
**Timestamp (UTC):** 2026-12-18  
**Protocols:** Global Master Development Protocol **V1.0.2**; HLM Master Operating Protocol **V5**; **CONTROLLED** mode.

## Binding authority

| Role | Value |
|------|--------|
| Frozen production payload | Git `8d224e4d3a6ccd623fab0c40d829f08d6d9d34e5` |
| Prior checkpoint | `HLM_V2_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` |
| Production root (unchanged on disk) | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| 1038-file manifest | `/home/telgenbuescher/backups/hlm-v2-chart-recovery-personally-verified-20261218T063716Z/manifests/source_post.sha256` |

## Change scope (single hunk)

**File:** `dashboard/research_charts/workspace_session.py`  
**Function:** `ResearchWorkspace.composed_overlays`  
**Action:** Restore `append_real_partial_tp_overlay` block removed by commit `24125a9f`.

Production **live** file was **not** modified during preparation. Candidate bytes are staged under `candidate/` in this checkpoint.

## Integrity

| Artifact | SHA256 |
|----------|--------|
| Original production `workspace_session.py` (backup) | `27b21b5ee27ab3ab6295891168869af3bd3208607e5c90b52c7c407e9bd47f97` |
| Candidate `workspace_session.py` | `0ad7bcddddfd73faee66f1ba4733653f3377de88b2901bbd3a47149d4a9cc5a2` |

See `VERIFICATION_REPORT.md` and `manifests/approved_unified.diff`.

## Deployment

**Not authorized** until explicit operator production deployment approval. See `DEPLOY_AND_ROLLBACK.md`.