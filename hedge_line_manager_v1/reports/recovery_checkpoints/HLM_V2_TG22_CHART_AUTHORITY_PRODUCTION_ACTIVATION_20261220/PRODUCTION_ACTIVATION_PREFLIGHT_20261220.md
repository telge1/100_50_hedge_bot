# TG22 chart authority — production activation preflight

**UTC:** 2026-12-20  
**Protocols:** Global Master Development Protocol **V1.0.2** · HLM Master Operating Protocol **V5** · **CONTROLLED — PRODUCTION_ACTIVATION**

| Field | Value |
|-------|--------|
| Prior production baseline | `f6be4d6285274503feb38a36f43523bb3f2e7b83` |
| Authorized candidate | `0d4e48d39aa53f0741f0a1b45acd24a208ee0f03` |
| Acceptance DEV_VERIFIED | `HLM_V2_TG22_CHART_AUTHORITY_ACCEPTANCE_DEV_VERIFIED_20261220` |

## Byte manifest

| File | Paths |
|------|-------|
| `deploy_production_source_0d4e48d3.sha256` | 1038 (`source_post.sha256` inventory @ working tree `0d4e48d3`) |

```bash
sha256sum -c deploy_production_source_0d4e48d3.sha256
```

## Deployment preflight

```bash
python3 hedge_line_manager_v1/tools/hlm_canonical_deployment_preflight_v1.py \
  --mode production \
  --candidate-sha 0d4e48d39aa53f0741f0a1b45acd24a208ee0f03 \
  --authorized-sha 0d4e48d39aa53f0741f0a1b45acd24a208ee0f03 \
  --checkpoint hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG22_CHART_AUTHORITY_PRODUCTION_ACTIVATION_20261220/CHECKPOINT.md \
  --manifest-sha256 hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG22_CHART_AUTHORITY_PRODUCTION_ACTIVATION_20261220/deploy_production_source_0d4e48d3.sha256
```

## Exchange flat preflight

```bash
HLM_PRIVATE_READ_ENABLED=1 python3 hedge_line_manager_v1/tools/hlm_deploy_flat_preflight_snapshot_v1.py
```

Required: LONG=0, SHORT=0, open orders=0, no REAL/pending session on disk, `worker_online`, **`ws.connected`**, `ws.authenticated`, no execution fault.