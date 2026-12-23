# TG55–TG60 LONG corrections — consolidated index

Production stack **authority** at operator acceptance: eight-file manifest in `manifests/production_runtime_authority_tg60.sha256` (TG60 JS + TG59..TG55 backend chain).

| TG | Theme | Functional commit (DEV_VERIFIED) | DEV_VERIFIED tag | Production deploy checkpoint | Notes |
|----|--------|----------------------------------|------------------|------------------------------|-------|
| **55** | Confirmed exit price / lifecycle | `0017c7c9` | `HLM_V2_LONG_TG55_CONFIRMED_EXIT_PRICE_DEV_VERIFIED_20261223` | `HLM_V2_TG55_PRODUCTION_DEPLOY_DISARMED_20261223` | 1-file lifecycle deploy on TG53 stack |
| **56** | BE exit leg price authority | `5e6ac3d1` | `HLM_V2_LONG_TG56_BE_EXIT_PRICE_AUTHORITY_DEV_VERIFIED_20261223` | `HLM_V2_TG56_PRODUCTION_DEPLOY_DISARMED_20261223` | 2-file exit leg + bridge |
| **57** | Session persist / simplified price authority | `44a27613` | `HLM_V2_LONG_TG57_SIMPLIFIED_PRICE_AUTHORITY_DEV_VERIFIED_20261223` | `HLM_V2_TG57_PRODUCTION_DEPLOY_DISARMED_20261223` | 2-file session + bridge |
| **58** | `dynamic_exits_armed` in worker owned keys | `38f19a3d` | `HLM_V2_LONG_TG58_BE_PHASE_PERSIST_DEV_VERIFIED_20261223` | `HLM_V2_TG58_PRODUCTION_DEPLOY_DISARMED_20261223` | 1-file bridge; fixes TG61-class BE overlay persistence gap |
| **59** | Re-Hedge `orderLinkId` + trade generation | `0ed4835a` | `HLM_V2_LONG_TG59_REHEDGE_ID_DEV_VERIFIED_20261223` | `HLM_V2_TG59_PRODUCTION_DEPLOY_DISARMED_20261223` · recovery `HLM_V2_LONG_TG59_REHEDGE_ID_PRODUCTION_DEPLOY_RECOVERY_20261223` | 2-file re-hedge prepare/execution; RCA `log_audit_TG59_20261223` |
| **60** | Chart poll/SSE revision gate | `4b670573` | `HLM_V2_LONG_TG60_CHART_STABILIZATION_DEV_VERIFIED_20261223` | **No formal DISARM deploy** · reconciliation `HLM_V2_TG60_PRODUCTION_RUNTIME_ACCEPTANCE_20261223` | 1-file `hlm_hedge_manager_v1.js`; plan `log_audit_TG60_20261223` |

## Recovery reproduction (production :3000)

1. Verify eight-file SHA256: `manifests/production_runtime_authority_tg60.sha256` on `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev`.
2. Roll back single layer using the TG-specific `PRODUCTION_DEPLOY_DISARMED` pre_deploy backup_runtime + manifest for that TG.
3. Git archives: peel DEV_VERIFIED tags above for byte-exact candidates.

## Pool / chart baselines (unchanged)

- Pool runtime freeze: tag `stable-pool-runtime-browser-verified-20261202` (do not alter pool load path without explicit pool task).
- `research_charts.js` unchanged by TG60; overlay fetchGen and `syncOverlays` diff semantics preserved.