# HLM post–RESET epoch hydration and assignment serialization (2026-12-13)

## Scope

Close confirmed gaps after `e7a07079` post–RESET chart assign bootstrap:

1. Authoritative server `setup_reset_epoch` exposed on HLM status + live preview GET; client hydrates on init/reload/symbol change/RESET (no localStorage authority; stale-response guard).
2. Live prepared-local `hedge/assign` uses same epoch validation + `serialized_setup` before drawing mutation.
3. RESET durability: `reset_complete=false` recorded before purge; final `reset_complete=true` fails closed on persist error.

**Frozen RESET gate:** tag `HLM_V1_PREPARED_LOCAL_RESET_PERSONALLY_VERIFIED_20261213` → `b01f3144259cdeb9867f691337c560e12d786fb8` (unchanged semantics).

## Deployed baseline

| Role | SHA |
|------|-----|
| Production (DISARMED) | `b01f3144259cdeb9867f691337c560e12d786fb8` |
| Prior candidate | `e7a0707969eeef09baaad2fe27d4725dfc5c414d` |
| Pre-change recovery tag | `recovery-pre-hlm-post-reset-epoch-serialization-20261213T1218Z` → `e7a07079` |

## Changed functions / files

| File | Functions / behavior |
|------|---------------------|
| `hlm_live_setup_reset_state_v1.py` | `record_setup_reset_state` (`reset_complete`), `live_setup_reset_authority_payload`, `attach_live_setup_reset_authority`, `prepared_local_reset_epoch_guard_active`, `assert_live_setup_reset_epoch` |
| `hlm_safe_reset_setup_v1.py` | Early incomplete epoch record; final complete record with OSError → validation error |
| `hlm_hedge_service_v1.py` | `assign_hedge_action` (`assign_body`, serialized live assign), `hlm_status` authority attachment |
| `hlm_live_service_v1.py` | `live_get` includes `live_setup_reset_authority` |
| `api.py` | `api_hlm_hedge_assign` passes full POST body as `assign_body` |
| `hlm_hedge_manager_v1.js` | `applyAuthoritativeSetupResetEpoch`, refresh/preview/init hydration, `setup_reset_epoch` on hedge assign POST |
| `test_hlm_post_reset_chart_assign_v1.py` | +5 cases (status authority, stale/missing hedge assign, in-progress, failed final record) |

## Focused tests

See `focused_test_results.txt`. **33 passed** (post-reset epoch suite + safe-reset prepared-local gate + overlay pool isolation).

Note: 4 parametrized cases in `test_hlm_native_amend_latency_p3a_position_authority_v1.py` fail on `e7a07079` baseline as well (environment/timing; not introduced here).

## Protected pool integrity

| Asset | SHA-256 |
|-------|---------|
| `research_charts.js` | `73ae3161e1f90ee3617602688b7568340709c9e20bcc9e29267f85b19dd3dbdb` |
| `pd1_exact_origin_density_research_v1.js` | `42b4b58aba1a12e7cec2ebea4d165cfd84381b745214a122d1e99f1af0271e07` |

## Deployment

**Not deployed.** No production restart, staging, or REAL arming from this checkpoint.

## Remaining limitations

- Epoch hydration requires `HLM_SIM_ENABLED=1` (or dev mode) for `/api/research/hlm/status`; live preview GET also carries authority when preview is enabled.
- Mid-RESET crash after purge but before final epoch record leaves `reset_complete=false` (assign/chart blocked) until operator completes RESET or manual state repair.
- Client stale guard is lexicographic on UTC stamp format; server remains sole authority.