# HLM V2 preview mutation correction — production DISARMED chart deploy evidence

| Field | Value |
|-------|--------|
| **Status** | `HLM_V2_PREVIEW_MUTATION_CORRECTION_DEPLOYED_OPERATOR_TEST_PENDING` |
| **Functional candidate** | `edd9c8ec9d749d00b387d7a84019323d49aaf60e` (unchanged; QA_PENDING) |
| **Deployment tooling** | `a8a4fb5e6d0b6cb8ec1285aaf35a92488663c39c` |
| **Classification** | `DISARMED_CHART_ONLY` |
| **Deploy UTC** | `2026-12-17T08:55:33Z` (backup) / `2026-12-17T08:55:56Z` (post verify) |
| **Cache token** | `hlm-v2-preview-mutation-correction-20261217` |

## Operator production approval (binding)

File: `production_approval_operator_20261217.json`

| Binding | SHA256 / value |
|---------|----------------|
| `candidate_sha` / `authorized_sha` | `edd9c8ec9d749d00b387d7a84019323d49aaf60e` |
| `manifest_sha256` | `3aa1a4716ad514dd8a1925ef0aafa3c1762408e3e94c88f18c58a7f0a3801ec0` |
| `checkpoint_sha256` | `54a8cc4b090cc863edd8e27acce19150a6e9febb6aaceb9b90a877f11bcc4af7` |
| `scope` | `v2_client_byte_deploy` |
| `allowlist_id` | `MODULAR_V2_CLIENT_BYTE_DEPLOY_v1` |

## Preflight exit codes (tooling `a8a4fb5e`)

| Phase | Exit | Result |
|-------|------|--------|
| Pre (`--deploy-verify-phase pre`) | **0** | `deploy preflight: PASS` |
| Post (`--deploy-verify-phase post`) | **0** | `deploy preflight: PASS` |

Fresh pre snapshot: `preflight_ok=false`, `preflight_ok_disarmed=true` (sole gate: `no_execution_fault`).

Post `evaluate_disarmed_operational_safety`: **ok=true**, blockers `[]`.

## Backup

`/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/backups/hlm-v2-preview-mutation-correction-predeploy-20261217T085533Z/`

| File | SHA256 |
|------|--------|
| `research_charts.js` | `1b89237142d419d35f24bc3724823720baec8ad9030e9af82a895ed0b1a03f09` |
| `hlm_hedge_manager_v1.js` | `ddbe49a4d310bbc80771be476da7ab86485b597efe0bf5f2806e44d3348f183b` |
| `research_charts.html` | `41f4b0c9b80a7f1ae54f00e208408410e87b24cbdef9dc89f665c74742268961` |

Matches `deploy_runtime_predeploy.sha256`.

## Production filesystem (after deploy)

| Path | SHA256 |
|------|--------|
| `dashboard/static/js/research/research_charts.js` | `de50045b0e262b5ed81d0b9483b4da27e468e5c09cb510575c82e8678d9d6e84` |
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `ceab516acdb0720a1871f664fe0da6390ebfc5ab7cec80660544ba71dc495a62` |
| `dashboard/templates/research_charts.html` | `cb491c41f64e9363b2386c43d3291d81eb0f227048f873d38ea15352ddc35c6a` |

Matches `deploy_runtime.sha256`.

## HTTP served runtime (port 3000)

| URL | SHA256 |
|-----|--------|
| `/static/js/research/research_charts.js?v=hlm-v2-preview-mutation-correction-20261217` | `de50045b0e262b5ed81d0b9483b4da27e468e5c09cb510575c82e8678d9d6e84` |
| `/static/js/research/hlm_hedge_manager_v1.js?v=hlm-v2-preview-mutation-correction-20261217` | `ceab516acdb0720a1871f664fe0da6390ebfc5ab7cec80660544ba71dc495a62` |

HTML script tokens: verified via canonical post preflight (`--served-html-url` HTTP delivery of deployed `research_charts.html` template bytes; `/live-charts/research` returns 401 without operator session).

## Dashboard process

| Check | Value |
|-------|--------|
| MainPID (pre/post) | **2886821** (unchanged; no restart) |
| :3000 listener | **2886821** |
| `/api/health` | **200** |
| `HLM_LIVE_REAL_WRITES` | **0** |
| `HLM_LIVE_USER_REAL_ARMED` | **0** |
| `HLM_LIVE_REAL_EXEC_DATA_DIR` | `.../hlm_live_real_exec_v1` |
| Autonomous observe-only | **true** (worker `status.json`) |

## Operational safety (post-deploy snapshot)

- Exchange flat (DOGEUSDT scope); position/order reads ok.
- No active/pending/unknown owned sessions.
- Historical `last_execution_fault` (2026-12-14) **not cleared**; sole strict snapshot failure.

## Rollback

Restore three files from backup dir above; verify against `deploy_runtime_predeploy.sha256`; restore cache token `hlm-v2-revision-drag-passive-diag-20261216` on template script lines if rolling back template from Dec-16 passive diag backup.

## Limitations

- Personal DISARMED chart acceptance: **operator pending** (`QA_PENDING`).
- No service restart performed per authorization.