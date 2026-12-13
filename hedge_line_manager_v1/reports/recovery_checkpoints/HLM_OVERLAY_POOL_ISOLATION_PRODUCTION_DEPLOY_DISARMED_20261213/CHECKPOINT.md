# HLM overlay pool isolation — disarmed production byte-deploy

**Date (UTC):** 2026-12-13  
**Immutable functional candidate (runtime bytes):** `e8bdcbcda1546f4af1678d079fa83e9b77270f3f`  
**Evidence commit:** `4e501c5d62d529c8affc0cca849251f9cc380eef`  
**Prior deployed functional baseline:** `5cde9a7bb9ccb5eebca5cfb199761de03d669b62`  
**Development checkpoint:** `HLM_OVERLAY_POOL_REFRESH_ISOLATION_20261212/CHECKPOINT.md`  
**Manifest:** `HLM_OVERLAY_POOL_REFRESH_ISOLATION_20261212/deploy_runtime_delta_vs_5cde9a7b.sha256`  

**Acceptance (limited):** `HLM_V1_OVERLAY_POOL_ISOLATION_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST` — personal non-trading browser verification only; not full browser or REAL acceptance.

## Runtime delta (two files only)

| Path | SHA256 |
|------|--------|
| `dashboard/static/js/research/research_charts.js` | `73ae3161e1f90ee3617602688b7568340709c9e20bcc9e29267f85b19dd3dbdb` |
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `dd774fcb4b8f85b68d368104b550f4db6b28d6fa5d1f450ee2ad2cbde04fb53e` |

## Disarm preserved

`~/.config/systemd/user/dashboard.service.d/zz-hlm-unified-controlled-deploy-disarm.conf` unchanged. Cooperative Yield effective via existing `zzz-hlm-cooperative-yield-enabled-disarmed-20261212.conf` (`HLM_COOPERATIVE_YIELD_ENABLED=1` in MainPID env).

## Recovery

- Pre-change tag: `recovery-pre-hlm-overlay-pool-isolation-20261212T1901Z`
- Lightweight verification tag: `recovery-hlm-overlay-pool-isolation-lightweight-verified-20261213T0740Z`
- Post-deploy tag: `recovery-hlm-overlay-pool-isolation-production-deploy-disarmed-20261213T0747Z`

## Restart

Not required (static JS byte-deploy only). MainPID unchanged `922865`.

## Pool baseline

`stable-pool-runtime-browser-verified-20261202` → `3d0a77a5` (reference only).