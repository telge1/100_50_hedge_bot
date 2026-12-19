# HLM V2 — full_hedge START-only validation — production activation preflight

**UTC:** 2026-12-19 (activation assignment)  
**Protocols:** Global Master Development Protocol **V1.0.2** · HLM Master Operating Protocol **V5** · **CONTROLLED — PRODUCTION_ACTIVATION**

| Field | Value |
|-------|--------|
| **Prior production runtime baseline** | `88f23e4e9f43afebeb42e6c16010c69ab01330c0` (Trading Box activation; MainPID `282303` evidence) |
| **Rollback target (recovery tag)** | `recovery-pre-hlm-full-hedge-start-runtime-20261219T1805Z` → `78db4b87` |
| **Authorized activation candidate** | `f6be4d6285274503feb38a36f43523bb3f2e7b83` |
| **DEV_VERIFIED tag (immutable)** | `HLM_V2_FULL_HEDGE_START_RUNTIME_DEV_VERIFIED_20261219` → `f6be4d62` |

## Independent verification binding (do not rewrite)

| Artifact | Location |
|----------|----------|
| Integrated evidence | `../HLM_V2_FULL_HEDGE_START_RUNTIME_DEV_VERIFIED_20261219/VERIFICATION_EVIDENCE.txt` |
| Dev checkpoint | `../HLM_V2_FULL_HEDGE_START_RUNTIME_DEV_VERIFIED_20261219/CHECKPOINT.md` |
| Integrated runner (checkpoint-local only) | `../HLM_V2_FULL_HEDGE_START_RUNTIME_DEV_VERIFIED_20261219/run_integrated_battery.sh` |

**Do not** edit prior `VERIFICATION_EVIDENCE.txt` or move DEV_VERIFIED tags.

## Byte manifest

| File | Paths |
|------|-------|
| `deploy_production_source_f6be4d62.sha256` | 1038 (`source_post.sha256` inventory @ `f6be4d62`) |

```bash
sha256sum -c deploy_production_source_f6be4d62.sha256
```

## Deployment preflight

```bash
python3 hedge_line_manager_v1/tools/hlm_canonical_deployment_preflight_v1.py \
  --mode production \
  --candidate-sha f6be4d6285274503feb38a36f43523bb3f2e7b83 \
  --authorized-sha f6be4d6285274503feb38a36f43523bb3f2e7b83 \
  --checkpoint hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_FULL_HEDGE_START_RUNTIME_PRODUCTION_ACTIVATION_20261219/CHECKPOINT.md \
  --manifest-sha256 hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_FULL_HEDGE_START_RUNTIME_PRODUCTION_ACTIVATION_20261219/deploy_production_source_f6be4d62.sha256
```

No automatic REAL test trades in this activation.