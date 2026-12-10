# HLM V1 REAL functional baseline — personally verified (frozen)

**Status:** `HLM_V1_REAL_FUNCTIONAL_BASELINE_FROZEN_AND_REMOTE_VERIFIED`  
**Frozen functional commit (immutable tag):** `0bc512921e5fec1934159dabde467fc3e5766864`  
**Tag:** `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` → **`0bc51292` only** (never move)  
**Branch:** `hlm-real-chart-sync-long-exit-cleanup`  
**Production at verification:** MainPID `275824`, dashboard `:3000`  
**Symbol / setup:** DOGEUSDT — `hlm-dogeusdt-baee881d-live`  
**Personal REAL trade_generation:** **15** (operator ~`2026-12-10T19:27Z`)

## Pool runtime (unchanged)

- Tag: `stable-pool-runtime-browser-verified-20261202`  
- Doc: [research/pool_recovery_p5e/POOL_RECOVERY_P5E_CHECKPOINT.md](../../../../research/pool_recovery_p5e/POOL_RECOVERY_P5E_CHECKPOINT.md)

## Artifacts in this directory

| File | Purpose |
|------|---------|
| [PERSONALLY_VERIFIED_MATRIX.md](./PERSONALLY_VERIFIED_MATRIX.md) | Operator-confirmed vs audit-backed scope |
| [KNOWN_REMAINING_ISSUES.md](./KNOWN_REMAINING_ISSUES.md) | Documented only — **no fix in freeze task** |
| [SANITIZED_EXECUTION_EVIDENCE.md](./SANITIZED_EXECUTION_EVIDENCE.md) | Read-only audit excerpts (no secrets) |
| [source_file_hashes.sha256](./source_file_hashes.sha256) | Key HLM module hashes @ `0bc51292` |
| [frontend_cache_chain.md](./frontend_cache_chain.md) | Host + iframe cache tokens |
| [recovery_instructions.md](./recovery_instructions.md) | Code rollback; **do not restore live session JSON** |
| [focused_test_results.txt](./focused_test_results.txt) | Pre-freeze backend validation bundle |
| [remote_tag_verification.txt](./remote_tag_verification.txt) | `git ls-remote` proof |

## Related recovery tags (historical)

- `recovery-hlm-clean-start-full-backend-deployed-20261210T1920Z` → `0bc51292`  
- `recovery-hlm-clean-start-worker-gen-full-backend-lifecycle-verified-20261210T2015Z` → `0bc51292`

## Policy

All future HLM functional work must regression-validate against this baseline. Experimental work stays off the protected execution path until separately verified.