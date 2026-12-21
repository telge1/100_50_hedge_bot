# HLM V2 P5C.2 K1 — WS-REST skip when snapshot_current authority holds (DEV verified)

**Baseline:** `92d0ebdf`  
**Recovery pre-change tag:** `recovery-pre-hlm-p5c2-k1-ws-rest-snapshot-current-20261221T1725Z`  
**Scope:** Reuse `snapshot_current_authority_established`; skip `apply_productive_ws_rest_tick` compose when post-fill authority is current (same `block_snapshot_current` composite).

## Verification

| Check | Result |
|-------|--------|
| `test_hlm_p5c2_k1_ws_rest_snapshot_current_skip_v1.py` | 7 PASS |
| Mandatory 115-test regression (worker OFF) + P5C.1 + P5C.2 K1 | **130 PASS** (local `battery_run.log`, gitignored) |

Independent operator verification required. No deploy or REAL activation.

## Rollback

`git checkout recovery-pre-hlm-p5c2-k1-ws-rest-snapshot-current-20261221T1725Z`