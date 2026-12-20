# HLM V2 — disarmed production WS recovery (Variant A)

**UTC:** 2026-12-20  
**Protocols:** Global V1.0.2 · HLM V5 · CONTROLLED · **PRODUCTION_WS_RECOVERY**

| Field | Value |
|-------|--------|
| Functional candidate | `76f1e7945660e895d2a7b2b7e11a457659e0ecf3` |
| Documentation HEAD | `00f864096d5f13760fd99f6fc77ddb7591899237` |
| Prior production activation | `f6be4d6285274503feb38a36f43523bb3f2e7b83` |
| DEV tag (immutable) | `HLM_V2_WS2B_EXCHANGE_SYNC_EPOCH_LOCK_DEV_VERIFIED_20261220` → `76f1e794` |
| Rollback bytes | `f6be4d62` + disarmed restart |

## Objective

Load WS-1 / WS-2A / WS-2B corrections via dashboard restart; restore private WS **READY** under **disarmed** REAL policy. No REAL re-arm in this activation.

## Manifest

`deploy_production_source_76f1e794.sha256` (1038 paths)