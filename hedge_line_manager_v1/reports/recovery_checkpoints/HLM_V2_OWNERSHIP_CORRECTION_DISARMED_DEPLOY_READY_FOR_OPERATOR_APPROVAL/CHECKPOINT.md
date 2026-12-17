# HLM V2 ownership correction — DISARMED mixed deploy ready for operator approval

**Classification:** `DEPLOY_READY_QA_PENDING` — tooling and staged bytes prepared; **no** operator production approval JSON included.

**Functional candidate (immutable):** `b935c510d08abda68e96502cb530d5087a410a6a`  
**DEV verification tag:** `HLM_V2_READ_MUTATION_PRESENTATION_OWNERSHIP_DEV_VERIFIED` → `b935c510`  
**Mixed deploy allowlist:** `MODULAR_V2_MIXED_BYTE_DEPLOY_v1` / scope `v2_mixed_byte_deploy`

## Six-path mixed runtime

| Production path | Predeploy SHA256 | Candidate staged SHA256 |
|-----------------|------------------|-------------------------|
| `dashboard/research_charts/hlm_live_service_v1.py` | `a83e27f84f2970ecf6456ea53d68d27b8adaa0c56e9a45afbd7ef389381ab163` | `1e181a859430e32dd675750fd1c1daa63209c091ed3cbf1316f8d61445ec4c97` |
| `dashboard/research_charts/hlm_live_preview_sync_v1.py` | `8f9af1b52c273ecbf95b50a1941a6cf075496ab5dd0f5a609ea8610a5ff6446e` | `72ff9f6c6bbe70c8dc674869d2680a14babd6df958e74e629a0addf0b794e149` |
| `dashboard/research_charts/hlm_live_setup_reset_state_v1.py` | `05ed89682e9ab904741404510c0e22dd95fc65fc22f4728ed61f54d4c609943c` | `2dceac8de40dccc7c725a16b5a26e6a7feb7e342aca8db7077cf05f690904914` |
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `ceab516acdb0720a1871f664fe0da6390ebfc5ab7cec80660544ba71dc495a62` | `9bd40d1a9cd4545bf805f13540f47c27bf2fbf5ab961be7d2968387683a27f44` |
| `dashboard/static/js/research/research_charts.js` | `de50045b0e262b5ed81d0b9483b4da27e468e5c09cb510575c82e8678d9d6e84` | `42b4ef43e98b5a6975421caef9e540404051c2deaa7caa39a37437aadb8cff94` |
| `dashboard/templates/research_charts.html` | `cb491c41f64e9363b2386c43d3291d81eb0f227048f873d38ea15352ddc35c6a` | `72ef70cc863fe6b77a5634f34d003e4ea9fdfe1dbb9cff0793e4ab4da5d6950f` |

Template delta vs live production: only `hlm-v2-preview-mutation-correction-20261217` → `hlm-v2-read-mutation-presentation-ownership-20261217` on both HLM script `?v=` lines.

`hlm_live_setup_reset_state_v1.py` production delta vs `b935c510`: **additive only** (`stamp_setup_reset_epoch_on_preview`).

Manifests: `deploy_artifacts/deploy_runtime.sha256`, `deploy_artifacts/deploy_runtime_predeploy.sha256`, archive `deploy_artifacts/predeploy_production_template.html`.

**Materialize full staged tree (includes large JS via Git):** run `./stage_deploy_artifacts_from_candidate_v1.sh` before preflight pre-phase. Git tracks Python, template, manifests, and this script only (repository hygiene — JS bytes match `b935c510` Git objects).

## Deploy procedure (operator — after separate production approval)

1. Preflight pre: `hlm_canonical_production_byte_deploy_preflight_v1.sh --v2-mixed-byte-deploy --deploy-verify-phase pre` with approval JSON, manifest, checkpoint, staged root.
2. Backup six production paths; verify `deploy_runtime_predeploy.sha256`.
3. Copy staged bytes to production paths in candidate manifest.
4. `systemctl --user restart dashboard.service` — verify per `DASHBOARD_RESTART.md` (MainPID, `:3000`, env `HLM_LIVE_REAL_WRITES=0`, `HLM_LIVE_USER_REAL_ARMED=0`, pools, health 200).
5. Preflight post with `--served-base-url` (served JS + HTML tokens).
6. Personal DISARMED chart acceptance. Do **not** clear historical `last_execution_fault`.

**Rollback:** restore six files from backup; verify `deploy_runtime_predeploy.sha256`; restore template tokens `hlm-v2-preview-mutation-correction-20261217`; restart dashboard; re-verify DISARMED gates and health.

## Checkpoint keys (preflight provenance)

```
deploy_candidate_sha_full: b935c510d08abda68e96502cb530d5087a410a6a
deploy_cache_token: hlm-v2-read-mutation-presentation-ownership-20261217
predeploy_production_template_sha256: cb491c41f64e9363b2386c43d3291d81eb0f227048f873d38ea15352ddc35c6a
staged_artifacts_root: deploy_artifacts
mixed_deploy_requires_dashboard_restart: true
```

deploy_candidate_sha: b935c510
manifest_sha256_file: deploy_artifacts/deploy_runtime.sha256