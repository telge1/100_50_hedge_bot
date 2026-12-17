# HLM V2 preview mutation lifecycle — PM correction checkpoint (2026-12-17)

## Recovery references

| Role | Ref |
|------|-----|
| Preserved baseline | `7a152dd1` / `recovery-hlm-v2-preview-mutation-lifecycle-dev-20261216T203500Z` |
| Pre-correction tag | `recovery-pre-hlm-v2-preview-mutation-correction-20261217T080504Z` → `630d9e89` |
| Functional correction | `edd9c8ec` |
| Post-correction tag | `recovery-hlm-v2-preview-mutation-correction-dev-20261217T081200Z` → `edd9c8ec` |
| Branch | `feature/hlm-modular-v2-v1` |

## Correction summary

- Removed `_hlmPreviewMutationInnerDepth` / `nested_enqueue` rejection.
- Failed stale recovery: `invalidateLivePreviewClientState(symU, { clear_discarded_preview_id: true })` without `discarded_preview_id`.
- Single drag recovery path inside mutation job; acceptance-gated mutation results.
- Canonical sync: UI timeout decoupled from worker await; `refreshRealStateLight` after tail.
- Assign/clear identity captured before first async work.

## Verified (Node VM)

See `dashboard/static/js/research/tests/hlm_preview_mutation_lifecycle_v1.test.js` (M01–M10).

## Production byte-deploy preparation (`edd9c8ec`, DISARMED chart-only)

| Item | Value |
|------|--------|
| Classification | **QA_PENDING** — not DEV_VERIFIED |
| Manifest (post-deploy) | `deploy_runtime.sha256` in this directory |
| Rollback manifest | `deploy_runtime_predeploy.sha256` |
| Staged bytes (reference) | `deploy_artifacts/` (JS from `edd9c8ec`; template = production + cache bump only) |
| Cache token | `hlm-v2-preview-mutation-correction-20261217` on both host script `?v=` lines |

### Artifact SHA256

| Production path | SHA256 |
|-----------------|--------|
| `dashboard/static/js/research/research_charts.js` | `de50045b0e262b5ed81d0b9483b4da27e468e5c09cb510575c82e8678d9d6e84` |
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `ceab516acdb0720a1871f664fe0da6390ebfc5ab7cec80660544ba71dc495a62` |
| `dashboard/templates/research_charts.html` | `cb491c41f64e9363b2386c43d3291d81eb0f227048f873d38ea15352ddc35c6a` |

Template change vs live production: only `?v=` from `hlm-v2-revision-drag-passive-diag-20261216` → `hlm-v2-preview-mutation-correction-20261217` (lines 1075 and 1078). **Do not** rsync full V2 `templates/` (preserves unrelated production template state and dirty-tree overlays).

### Authorized deployment procedure (limited client runtime)

**Not** `hlm_v2_production_cutover_deploy_v1.sh` (full cutover: stops service, rsyncs `src/hlm`, entire `research_charts/`, `static/`, `templates/` — overwrites unrelated production bytes and uncommitted runtime overlay).

**Use** operator V2 **client byte-deploy** (same class as [HLM_V2_REVISION_DRAG_PASSIVE_DIAGNOSTICS_PROD_DEPLOY_20261216](../HLM_V2_REVISION_DRAG_PASSIVE_DIAGNOSTICS_PROD_DEPLOY_20261216/CHECKPOINT.md)):

1. **Gates (read-only):** exchange flat; `HLM_LIVE_REAL_WRITES=0`; `HLM_LIVE_USER_REAL_ARMED=0`; no pending entry; autonomous `observe_only`. `hlm_deploy_flat_preflight_snapshot_v1.py` may report `preflight_ok: false` due to sticky Dec-14 `last_execution_fault` — permitted for DISARMED preview-only client overlay per Dec-16 deploy policy (fault **not** cleared).
2. **Preflight (mandatory, fail-closed):** use `--v2-client-byte-deploy --deploy-verify-phase pre|post` with operator production approval JSON. See `HLM_V2_CLIENT_BYTE_DEPLOY_AUTHORITY_20261217/POLICY.md` and `AGENTS.md`.
3. **Backup:**  
   `…/dashboard/backups/hlm-v2-preview-mutation-correction-predeploy-<UTC>/`  
   Copy current three paths + verify against `deploy_runtime_predeploy.sha256`.
4. **Deploy:** copy `deploy_artifacts/` bytes to `HLM_PRODUCTION_ROOT` paths in manifest. **Do not** modify `dashboard/research_charts/api.py`, `AGENTS.md`, or other unrelated dirty files.
5. **Service restart:** **not required** for static JS + template-only change (Flask serves updated files from disk). Restart only if systemd env changes (`systemctl --user restart dashboard.service`).
6. **Post-deploy verify:** `sha256sum` on production paths vs `deploy_runtime.sha256`; hard browser reload; `/api/health` 200; MainPID env still disarmed; personal DISARMED chart script.
7. **Rollback:** restore backup three files; `?v=hlm-v2-revision-drag-passive-diag-20261216`; verify `deploy_runtime_predeploy.sha256`.

deploy_candidate_sha: edd9c8ec
deploy_candidate_sha_full: edd9c8ec9d749d00b387d7a84019323d49aaf60e
deploy_cache_token: hlm-v2-preview-mutation-correction-20261217
predeploy_production_template_sha256: 41f4b0c9b80a7f1ae54f00e208408410e87b24cbdef9dc89f665c74742268961
staged_artifacts_root: deploy_artifacts