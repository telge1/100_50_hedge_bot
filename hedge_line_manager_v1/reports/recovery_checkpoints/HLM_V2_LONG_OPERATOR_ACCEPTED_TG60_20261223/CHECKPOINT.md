# HLM LONG — operator acceptance (TG60 runtime authority)

**Status:** `HLM_LONG_TG60_OPERATOR_ACCEPTED_FINALIZATION_COMPLETE`  
**Protocols:** Global V1.0.2 · HLM Master V5 · CONTROLLED · DOCUMENTATION_ONLY  
**Runtime authority:** TG60 `4b67057360e16967d636c7e86ed043ad4470ad0e` (functional) · acceptance docs `8133f8ce`+  
**Recovery tag:** `HLM_V2_LONG_TG60_OPERATOR_ACCEPTED_20261223`  
**Production listener:** `:3000` · `spread_recovery_hedge_short_dev`  
**SHORT PRIMARY:** untouched

## Operator acceptance (2026-12-23)

Operator accepts current **LONG** REAL functionality and **improved chart stability** after TG55–TG60 corrections. **Minor line-drawing latency** is accepted for now; further latency work is **deferred** (see `DEFERRED_TG61_LATENCY_AND_CHART.md`).

## Verified production runtime (reproducible)

Eight-file manifest `manifests/production_runtime_authority_tg60.sha256` — **8/8 OK** on disk at finalization (`verified_runtime_20261223T200057Z.json`).

## Documentation set

| Document | Role |
|----------|------|
| `OPERATOR_ACCEPTANCE.md` | Accepted scope vs explicit non-claims |
| `TG55_TG60_CORRECTIONS_AND_RECOVERY_INDEX.md` | Consolidated corrections + Git/tags/checkpoints |
| `DEFERRED_TG61_LATENCY_AND_CHART.md` | TG61-era latency/overlay findings — deferred |
| `SHORT_DEVELOPMENT_HANDOFF.md` | LONG findings for subsequent SHORT work (read-only) |

## Lineage anchors

- TG60 DEV_VERIFIED: `HLM_V2_LONG_TG60_CHART_STABILIZATION_DEV_VERIFIED_20261223` → `4b670573`
- TG60 production reconciliation: `HLM_V2_LONG_TG60_CHART_STABILIZATION_PRODUCTION_RUNTIME_ACCEPTANCE_20261223` → `8133f8ce`
- TG59 backend deploy: `HLM_V2_TG59_PRODUCTION_DEPLOY_DISARMED_20261223` + tag `HLM_V2_LONG_TG59_REHEDGE_ID_PRODUCTION_DEPLOY_RECOVERY_20261223`

## Discipline reminder

Future HLM **implementation** only in isolated DEV worktrees (`dev/hlm-v2-tg*-*`); production byte-deploy only via documented DISARM → manifest verify → re-arm.