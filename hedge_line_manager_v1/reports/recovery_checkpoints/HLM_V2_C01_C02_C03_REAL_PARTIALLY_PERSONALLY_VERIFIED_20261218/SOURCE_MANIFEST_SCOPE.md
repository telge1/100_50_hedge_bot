# 1038-file manifest scope (Phase 1)

**Production manifest at preservation:** `deploy_runtime.sha256`  
**Lineage baseline:** `manifests/source_frozen_pre_c01_baseline.sha256` in local backup (identical to chart recovery freeze).

## Phase 1 results (current production vs pre-C01 baseline)

| Metric | Count |
|--------|------:|
| Paths checked | 1038 |
| Identical to pre-C01 frozen baseline | 1035 |
| Approved differences (C01–C03) | 3 |
| Unexpected differences | 0 |
| Missing on production | 0 |

See `C01_C02_C03_SOURCE_DELTAS.tsv` for the three hashes.

## Closure review

No **additional** runtime source paths beyond the existing 1038-file closure were identified in this assignment. The manifest continues to cover the same dashboard + modular `src/hlm` runtime source set established at chart recovery freeze.

**Historical note (prior checkpoint):** one manifest path was documented as never present on production disk under the earlier 1039-path accounting (`SOURCE_IDENTITY_F1.md` in `HLM_V2_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218`). The authoritative chart freeze manifest in use here contains **1038** entries; all **1038** exist on production at preservation time.

## Manifest scope change policy

Do not expand or shrink the 1038-path closure in Git without explicit operator approval and a documented runtime closure audit.