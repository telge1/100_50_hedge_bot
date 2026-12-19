# HLM V2 — Trading Box generation authority — production activation preflight

**UTC:** 2026-12-19 (activation assignment)  
**Protocols:** Global Master Development Protocol **V1.0.2** · HLM Master Operating Protocol **V5** · **CONTROLLED — PRODUCTION ACTIVATION**

| Field | Value |
|-------|--------|
| **Prior production runtime baseline** | `9cb5becb97a98e12ed311f85aa9ac158ddda14d9` (last `dashboard.service` restart evidence) |
| **Authorized activation candidate** | `88f23e4e9f43afebeb42e6c16010c69ab01330c0` |
| **DEV_VERIFIED tag** | `recovery-hlm-v2-trading-box-generation-authority-dev-verified-20261219` → `88f23e4e` |
| **Pre-change recovery tag** | `recovery-pre-hlm-v2-trading-box-generation-authority-20261219T163500Z` → `024a5559` |

## Byte manifests

| File | Paths | Scope |
|------|-------|--------|
| `deploy_production_source_88f23e4e.sha256` | 1038 | Single-source inventory (`source_post.sha256`), hashes from git tree at candidate |
| `deploy_production_source_88f23e4e_supplemental_v1.sha256` | 2 | Production modules added after `9cb5becb` inventory freeze: Trading Box V2 authority, terminal order chart retirement |

Verify from repository root:

```bash
sha256sum -c deploy_production_source_88f23e4e.sha256
sha256sum -c deploy_production_source_88f23e4e_supplemental_v1.sha256
```

## Deployment preflight

```bash
python3 hedge_line_manager_v1/tools/hlm_canonical_deployment_preflight_v1.py \
  --mode production \
  --candidate-sha 88f23e4e9f43afebeb42e6c16010c69ab01330c0 \
  --authorized-sha 88f23e4e9f43afebeb42e6c16010c69ab01330c0 \
  --checkpoint hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TRADING_BOX_GENERATION_AUTHORITY_PRODUCTION_ACTIVATION_20261219/CHECKPOINT.md \
  --manifest-sha256 hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TRADING_BOX_GENERATION_AUTHORITY_PRODUCTION_ACTIVATION_20261219/deploy_production_source_88f23e4e.sha256
```

Supplemental manifest is verified separately (`sha256sum -c`); not wired into deployment preflight tool v1.

## DEV_VERIFIED evidence (candidate binding)

| Artifact | Candidate binding |
|----------|---------------------|
| `../HLM_V2_TRADING_BOX_GENERATION_AUTHORITY_DEV_VERIFIED_20261219/CHECKPOINT.md` | Post-change tag → `88f23e4e`; integrated gates `INTEGRATED_GATE_FAIL_FLAG=0` |
| `../HLM_V2_TRADING_BOX_GENERATION_AUTHORITY_DEV_VERIFIED_20261219/VERIFICATION_EVIDENCE.txt` | Pytest run immediately before commit `88f23e4e` (evidence header records pre-commit HEAD `024a5559`; functional bytes match candidate) |

No automatic REAL test trades in this activation.