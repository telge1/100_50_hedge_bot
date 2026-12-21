# HLM V2 P5C.2 K1 — WS-REST snapshot_current skip (BLOCKED)

**Status:** BLOCKED — not deployment verified  
**Blocked candidate (preserved in history):** `88ed1306` · tag `HLM_V2_P5C2_K1_WS_REST_SNAPSHOT_CURRENT_DEV_VERIFIED_20261221`  
**Restored application baseline:** `92d0ebdf` (P5C.1 final contract + prior corrections)

## Blocker (independent A/B evidence)

Skipping WS→REST confirmation when `snapshot_current` matches ledger revision does **not** detect **external position changes** that leave ledger revision unchanged. Dependent writes can proceed without fresh REST position authority.

K1 must not ship without a separate, operator-approved approach; no additional guards added in this restoration.

## Restoration

Revert commit removes K1 functional and test changes only. P5C.1 REST adapter contract correction (`92d0ebdf`) remains authoritative dev baseline.

## Rollback of restoration

`git checkout recovery-pre-hlm-p5c2-k1-revert-restoration-20261221T1735Z` (blocked K1 HEAD) if re-analysis is required.