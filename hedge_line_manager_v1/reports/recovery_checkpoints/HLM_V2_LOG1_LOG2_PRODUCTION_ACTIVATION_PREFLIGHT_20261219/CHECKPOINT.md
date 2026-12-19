# HLM V2 LOG-1 + LOG-2 — production activation preflight (Pattern A)

**Date:** 2026-12-19  
**Branch:** `hlm-v2`  
**Operating mode:** CONTROLLED  
**Production deployment / restart:** none (preflight record only)

## Functional activation candidate (fixed)

| Field | Value |
|-------|--------|
| **Authorized functional activation SHA** | `8c0db432e20369bd669e885e0827aa88f021fd02` |
| **Scope** | LOG-1 hedge_line_submit timing trace + LOG-2 productive component logs |
| **DEV tag** | `HLM_V2_LOG2_PRODUCTIVE_COMPONENT_LOGS_DEV_VERIFIED_8C0DB432_20261219T0833Z` |

Production restart must load **this** SHA for functional observability bytes. A separate **tooling HEAD** commit may exist for deploy-gate alignment; tooling must not change any path in `deploy_production_source_8c0db432.sha256`.

## Deploy lineage gate (single-source)

| Field | Value |
|-------|--------|
| **Lineage branch** | `hlm-v2` |
| **Immutable anchor tag** | `HLM_V2_SINGLE_SOURCE_BASELINE_20261218` |
| **Pinned anchor SHA** | `f5c7c08a30fa161b90a91b4d6a961359f812ff15` |

## Code rollback reference (unchanged)

| Tag | SHA |
|-----|-----|
| `HLM_V2_MODULAR_RUNTIME_ACTIVATION_VERIFIED` | `0b09d9a2674e316d117da648a56bd7b9fe5ee36f` |

Do not move historical recovery tags or frozen baselines (`0bc51292`, `b6240277`, pool freeze).

## Byte manifest

- **File:** `deploy_production_source_8c0db432.sha256`
- **Paths:** complete production-source inventory (1038 paths, same set as single-source `source_post.sha256`), **hashes from git tree at** `8c0db432e20369bd669e885e0827aa88f021fd02`
- **Verify disk:** `sha256sum -c deploy_production_source_8c0db432.sha256` from repository root

## Preflight commands (activation candidate)

```bash
python3 hedge_line_manager_v1/tools/hlm_canonical_deployment_preflight_v1.py \
  --mode production \
  --candidate-sha 8c0db432e20369bd669e885e0827aa88f021fd02 \
  --authorized-sha 8c0db432e20369bd669e885e0827aa88f021fd02 \
  --checkpoint hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_LOG1_LOG2_PRODUCTION_ACTIVATION_PREFLIGHT_20261219/CHECKPOINT.md \
  --manifest-sha256 hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_LOG1_LOG2_PRODUCTION_ACTIVATION_PREFLIGHT_20261219/deploy_production_source_8c0db432.sha256
```