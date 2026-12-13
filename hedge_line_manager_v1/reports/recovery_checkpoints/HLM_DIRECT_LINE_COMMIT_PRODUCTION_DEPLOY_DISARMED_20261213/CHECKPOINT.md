# HLM Direct Line Commit — DISARMED production deploy (2026-12-13)

**Limited status:** `HLM_DIRECT_LINE_COMMIT_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST`

**Immutable candidate:** `71ad32aa2ac12f2ac6ac2b2b78c75ba6b8dee2b1`

**Prior production backend (pre):** `bac86f2aa1db975e1eba88134625af101d06b88c`

**Production frontend (unchanged):** `56aedc90ea68423208ef0d7d3ae2ddd48407ae97`

**Development checkpoint:** `HLM_DIRECT_LINE_COMMIT_P1_20261213/CHECKPOINT.md`

| MainPID | Role |
|---------|------|
| Pre | **1094843** |
| Post | **1141055** (restart after Python byte-deploy) |

## Authorized runtime delta (10 Python modules)

Manifest: `deploy_runtime_production.sha256`

No static JS, template, pool, or test harness files deployed.

## Deployment guard

`post_deploy/evidence/byte_deploy_preflight_production.txt` — must be **PASS**

## Persistence audit (pre-deploy, no code change)

- **Protected prepared-local path:** `_preview_drag_update_price_unlocked` → `serialized_setup` lock + `save_preview(..., expected_revision=)` before optional chart projection (`hlm_live_preview_drag_v1.py`).
- **Remaining lost-update class (documented limitation):** `hlm_live_sync_coordinator_v1.schedule_full_validate` / `run_full_validate_now` — background thread loads preview, runs `finalize_preview_from_session`, then `save_preview` **without** `expected_revision` or setup serialization. A stale in-memory preview can overwrite a newer on-disk revision if debounced FULL validate overlaps a prepared-local drag commit. Same class applies to several `hlm_live_service_v1` request-path `save_preview` callers without revision guards (lower concurrency risk than coordinator thread).

## Pool protection

`pd1_exact_origin_density_research_v1.js` + `mc_load_diag_v1.js` unchanged pre/post (`post_deploy/evidence/pool_integrity_diff.txt`).

## Operator delivery

Personal browser verification only — **not** claimed VERIFIED. No REAL arming, RESET, START, or exchange writes during deploy.

## Recovery tags

| Tag | Role |
|-----|------|
| `recovery-pre-hlm-direct-line-commit-production-deploy-disarmed-20261213T1335Z` | Pre-byte-deploy backup (`pre_deploy/runtime_backup/`) |
| `HLM_DIRECT_LINE_COMMIT_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST_20261213` | Post-deploy DISARMED personal browser test authorization (limited) |

## Limitations

- Coordinator / debounced FULL validate `save_preview` race (above).
- Frontend unchanged; drag POST still requires client `type: drag` (PLMA).
- Not full browser acceptance; not REAL authorization.