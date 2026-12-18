# F1 — Current production source identity (2026-12-18)

## Reference payload

| Role | Location |
|------|----------|
| Existing chart recovery backup | `/home/telgenbuescher/backups/hlm-v2-chart-recovery-personally-verified-20261218T063716Z` |
| Manifest | `manifests/source_path_list.txt` (1039 lines), `manifests/source_post.sha256` (1038 hashed files) |
| Git recovery commit | `8d224e4d` on `recovery/hlm-v2-chart-personally-verified-20261218` |
| Tag (existing) | `HLM_V2_CHART_RECOVERY_PERSONALLY_VERIFIED_20261218` |

## Production sweep result

Swept production root `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` against `source_path_list.txt` at freeze time **2026-12-18T09:25:10Z**.

| Metric | Count |
|--------|------:|
| Manifest paths listed | 1039 |
| Paths present on production with **matching** SHA256 | **1038** |
| Paths **missing** on production | **1** |
| Paths **changed** vs manifest | **0** |
| **New** production paths inside closure (not in manifest) | **0** detected (hlm_*.py set symmetric) |

### Missing path (documented at chart backup)

| Path | Notes |
|------|--------|
| `dashboard/static/js/research/dash_path_shim_v1.js` | Listed in manifest; **never present** on production or in backup `source/` (`preservation_notes.txt`) |

### `api.py` (explicit check)

| Location | SHA256 |
|----------|--------|
| Production | `8bd4dc1a24e4dfa8630b168b7952c335607a54569ab13d3fcdc051feab3e2c3f` |
| Recovery manifest / backup | `8bd4dc1a24e4dfa8630b168b7952c335607a54569ab13d3fcdc051feab3e2c3f` |

**Conclusion:** Reuse existing **1038-file** verified source archive; **no duplicate source tarball** required for this freeze.

## Verification artifact

`manifests/production_verify_20261218T092510Z.sha256` in freeze backup:

`/home/telgenbuescher/backups/hlm-v2-real-partially-verified-freeze-20261218T092510Z`