# Production runtime composition — TG5 REAL authority

Verified on production disk **2026-12-17** (`sha256sum -c` against `manifests/deploy_runtime_golden_six.sha256` → **6/6 PASS**).

## GOLDEN six (mixed byte-deploy from Git `b935c510`)

| Path | SHA256 |
|------|--------|
| `dashboard/research_charts/hlm_live_service_v1.py` | `1e181a859430e32dd675750fd1c1daa63209c091ed3cbf1316f8d61445ec4c97` |
| `dashboard/research_charts/hlm_live_preview_sync_v1.py` | `72ff9f6c6bbe70c8dc674869d2680a14babd6df958e74e629a0addf0b794e149` |
| `dashboard/research_charts/hlm_live_setup_reset_state_v1.py` | `2dceac8de40dccc7c725a16b5a26e6a7feb7e342aca8db7077cf05f690904914` |
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `9bd40d1a9cd4545bf805f13540f47c27bf2fbf5ab961be7d2968387683a27f44` |
| `dashboard/static/js/research/research_charts.js` | `42b4ef43e98b5a6975421caef9e540404051c2deaa7caa39a37437aadb8cff94` |
| `dashboard/templates/research_charts.html` | `72ef70cc863fe6b77a5634f34d003e4ea9fdfe1dbb9cff0793e4ab4da5d6950f` |

Deploy manifest file: **`03716a82cee27d12c5f0db057e82592c534a79bf6620379174d2ff6aca2e5661`**.

## Execution-critical integration modules (production `4bcf1f15` tree — sample)

| Module | SHA256 |
|--------|--------|
| `hlm_live_exit_order_coordination_v1.py` | `1ef06f5306d8f6b3ccefc84e936396a53d87df166f2c83203a3ef26c170251b2` |
| `hlm_live_rehedge_coordination_v1.py` | `59af43fcd35bfb9844d2c1ae79177ed802afdc217763f583181ac8094accd6f4` |
| `hlm_hedge_execution_v1.py` | `a8f57d7aeeefad64fe2cfa4cdec249efb2c38852879d3da58111ae4b049795c0` |
| `hlm_autonomous_worker_v1.py` | `ba074eeefc067be578e6ffeb78bcb469ab89665131461f9ece660c17b8e1c4eb` |
| `hlm_live_flat_position_reconcile_v1.py` | `efe541f6795ac606503d460f01c820bb0564d18fda5a3d9e2c76b699585c1825` |

Full inventory: `manifests/production_integration_research_charts_hlm.sha256` (274 files).

## Modular package (`src/hlm/` on production)

248 Python files — `manifests/production_modular_src_hlm.sha256`.  
Example: `flat_position_lifecycle.py` → `8deef95987f0b384838cc8c9d52927a886025728f97c39c92d1649fae57f8125`.

## Bundle checksum

`manifests/RUNTIME_MANIFEST_BUNDLE.sha256` — SHA256 of the three manifest files (integrity of manifest set).