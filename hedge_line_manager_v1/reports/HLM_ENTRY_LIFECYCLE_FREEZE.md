# HLM Entry Lifecycle — Frozen Baseline (browser verified)

**Effective:** 2026-12-04  
**Status:** `HLM_ENTRY_LIFECYCLE_FROZEN`  
**Verified tag:** `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204`  
**Production commit:** `757911fd` (`HLM_P1HEGL_REAL_LIMIT_ENTRY_CREATE_FAST_PATH_PASS`)

## Policy

The following capabilities are **personally verified in production** (DOGEUSDT LIVE setup `hlm-dogeusdt-baee881d-live`) and form the **stable entry baseline**. Further hedge or execution work **must not modify** these behaviors without:

1. A documented defect with reproduction on this baseline, and  
2. Explicit user approval to break the freeze.

Read-only audits and reporting do not require freeze breaks.

## Frozen functions

| Area | Capability | Notes |
|------|------------|--------|
| Preview | **Prepared Entry** | SIM/preview path; blocks REAL overlap |
| Preview | **Prepared Drag** | Exclusive with REAL pending |
| REAL create | **Limit Create Fast Path** | `confirm_entry_limit_create`; no 8 s terminal poll on GTC **New** |
| REAL amend | **Amend Fast Path** | `confirm_entry_limit_amend`; in-place price amend |
| REAL exit | **REAL Cancel** | Terminal wait + session release |
| Coordination | **Entry Coordination** | Serialized setup lock, generation / link IDs |
| UI | **Parent/iframe Synchronization** | HLM state + lab overlay rules |
| UI | **Overlay Cleanup** | Client purge + backend `released` |
| Reconcile | **Flat-Reconciliation** | Post-cancel flat position checks |
| Polling | **Light-State-Polling** | `live/real/state` light mode default |
| Ops | **Production-State-Isolation** | :3000 user unit; dev ports separate |
| Safety | **Exchange-Write-Guard** | Armed flags, symbol guard, audit `actual_exchange_writes` |

## Preserved recovery tags

- `stable-hlm-real-entry-lifecycle-browser-verified-20261204` (GI-era lifecycle)  
- `HLM_P1HEGL_REAL_LIMIT_ENTRY_CREATE_FAST_PATH_PASS` (GL code marker)  
- `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204` (GL fast START + GM verification)

## Evidence

`hedge_line_manager_v1/reports/HLM_P1HEGM_REAL_ENTRY_FAST_LIFECYCLE_LIVE_VERIFIED_AND_FROZEN.md`