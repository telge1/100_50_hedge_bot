# HLM V2 P5B.1 — hedge submit confirmed snapshot reuse (DEV verified)

**Baseline:** `1bf4d1eb`  
**Recovery pre-change tag:** `recovery-pre-hlm-p5b1-hedge-submit-snapshot-reuse-20261221T1635Z`  
**Scope:** R1/R2 only — `HlmLiveRealSession.submit_line_order` reuses `confirmed_position_snapshot` + `exchange_snapshot_reuse` on `priority_hedge_dispatch` when eligibility holds; no flat/WS-rest/recovery/lock changes.

## Verification

| Check | Result |
|-------|--------|
| Focused `test_hlm_p5b1_priority_hedge_snapshot_reuse_v1.py` | 7 PASS |
| Mandatory 115-test regression (worker OFF) | 115 PASS |
| Integrated battery (nine-step + P3 audit) | Pre-existing FAIL (unchanged vs baseline run pattern) |

## Rollback

`git checkout recovery-pre-hlm-p5b1-hedge-submit-snapshot-reuse-20261221T1635Z`