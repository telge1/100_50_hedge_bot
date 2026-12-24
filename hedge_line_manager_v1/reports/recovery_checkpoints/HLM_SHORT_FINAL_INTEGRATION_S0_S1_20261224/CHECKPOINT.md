# SHORT final integration — S0 + S1 (QA_PENDING)

**Mode:** CONTROLLED / APPROVED_INTEGRATION / DEV_ONLY  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-short-final-integration-dev`  
**Branch:** `dev/hlm-v2-short-final-integration-20261224`  
**S0 baseline (R25):** `5bd9ba41cc9bbf626531687e522969c28799e8eb`  
**Pre-recovery tag:** `recovery-pre-short-final-integration-5bd9ba41-20261224T1825Z` @ `5bd9ba41` (remote-verified)

## S0 — integrationsbasis

- Worktree @ R25 `5bd9ba41`; canonical preflight with operator override (isolated worktree).
- **R25-273 regression:** `TOTAL_NODES=273` PASS · `bwrap --unshare-net` · evidence `/tmp/short-final-integration-r25-273.YpONCjfn`

## S1 — R26 close-rest binder (unchanged DEV_VERIFIED bytes)

- Prod: `e2c53c44` → cherry-pick `7d119ef3`
- Docs: `8ecaaa74` → cherry-pick `7e1e6a9f`
- No functional conflict resolution; cherry-pick clean.

## Verification (post-S1)

| Gate | Result | Evidence |
|------|--------|----------|
| `test_hlm_automatic_close_rest_v1.py` (LONG idx 2 / SHORT idx 1 bind path) | **10/10** PASS | `/tmp/short-final-integration-s1-verify.bnCySllz/close_rest_binder.log` |
| Step 7 phase2 | **7/7** PASS | `.../step7.log` |
| Close-rest dynamic subset | **9/9** PASS | `.../close_rest_dynamic.log` |
| R25-273 exact regression | **273/273** PASS | `/tmp/short-final-integration-r25-273.ZvnvjoaW` |

## Out of scope (not integrated)

S2 BE-chart `8dd2564b`, S3 TG60 minimal, S4 shared re-hedge, START gate, production/REAL.

## Rollback

Checkout `5bd9ba41` or peel `recovery-pre-short-final-integration-5bd9ba41-20261224T1825Z`.