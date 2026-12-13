# HLM PLMA — DISARMED production static deploy (2026-12-13)

**Limited status:** `HLM_PLMA_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST`

**Immutable candidate:** `56aedc90ea68423208ef0d7d3ae2ddd48407ae97`

**Prior production on-disk frontend (pre):** `067f4ff5` family — `b7ed694c` / `84dd35c1` / `49bdf323` (barrier JS + template)

**Prior production backend reference:** `bac86f2aa1db975e1eba88134625af101d06b88c` (Python unchanged this deploy)

**Development checkpoint:** `HLM_PREPARED_LOCAL_PREVIEW_MUTATION_AUTHORITY_20261213/CHECKPOINT.md`

**VM recovery reference:** `HLM_PLMA_VM_VERIFIED_PERSONAL_BROWSER_TEST_PENDING_20261213`

| MainPID | Role |
|---------|------|
| Pre / Post | **1094843** (unchanged — static byte-deploy only) |

## Authorized runtime delta (3 files)

Manifest: `deploy_runtime_production.sha256`

| File | SHA-256 |
|------|---------|
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `2ab628fb6ada53514843ee66ff6e7d8cac53feb32bc6ed65bbe44e2b906a13e0` |
| `dashboard/static/js/research/research_charts.js` | `6e37fe9019f1c3b8b656e41e5d91d17d361d698b4bd9f5db32fe6898fc45aa2d` |
| `dashboard/templates/research_charts.html` | `913ee5cbbdc5ca364b47b4eba2c424e0f7d5ec0d56c62e6ea9d6078464a7ca4c` |

Cache token: `hlm-prepared-local-preview-mutation-authority-20261213`

## Deployment guard

`post_deploy/evidence/byte_deploy_preflight_production.txt` — **PASS**

## E2E diagnostic hooks

`__RESEARCH_E2E_MINIMAL_HOST` gates `boot()` only when set externally; production HTML does not set it. Remaining exports are passive unless called by tests.

## Pool protection

`pd1_exact_origin_density_research_v1.js` + `mc_load_diag_v1.js` unchanged pre/post (`pool_integrity_diff.txt`).

## Operator delivery

HTTP JS SHA-256 verified on **127.0.0.1:3000** and **dash.immotel.de:8080** (see `http_*_sha256.txt`). Disk template contains new cache token. **Unauthenticated** HTML curls do not prove logged-in page cache; existing browser tabs may still hold old JS until hard refresh.

## Recovery tags

| Tag | Role |
|-----|------|
| `recovery-pre-hlm-plma-production-deploy-disarmed-20261213T1235Z` | Pre-byte-deploy backup reference (barrier on-disk bytes in `pre_deploy/runtime_backup/`) |
| `HLM_PLMA_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST_20261213` | Post-deploy DISARMED personal browser test authorization (limited) |

## Limitations

Not full browser acceptance. Not REAL authorization. No Playwright evidence. P6B scenario A still pending. Personal operator verification requires **fresh authenticated** document load.