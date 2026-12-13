# Lightweight verification — HLM overlay pool isolation

**Functional candidate:** `e8bdcbcda1546f4af1678d079fa83e9b77270f3f`  
**Deployed baseline:** `5cde9a7bb9ccb5eebca5cfb199761de03d669b62`  
**Verified:** 2026-12-13 (local)

## Node regressions

- **Node:** `/home/telgenbuescher/.nvm/versions/node/v22.12.0/bin/node` (`HLM_E2E_NODE`, same family as prior `e2e-node`/Playwright browser runs)
- `dashboard/tests/test_hlm_prepared_drawing_overlay_authority_v1.js` → **ok**
- `dashboard/tests/test_hlm_native_amend_overlay_authority_v1.js` → **ok**

## Python wiring (HLM_E2E_NODE set)

- `test_hlm_overlay_pool_isolation_v1.py` + `test_hlm_native_amend_overlay_rebound_v1.py` → **12 passed**

## Protected pool paths (byte-identical `5cde9a7b` → `e8bdcbcd`)

| Path | Diff |
|------|------|
| `dashboard/static/js/research/pd1_exact_origin_density_research_v1.js` | 0 bytes |
| `dashboard/static/js/research/pd1_landscape_research_poc_host.js` | 0 bytes |
| `dashboard/pd1_landscape_viewer_v1/historical_window_v1.py` | 0 bytes |
| `dashboard/app.py` (concurrency) | 0 bytes |

## Runtime manifest (two files)

See `deploy_runtime.sha256` in this directory.

## Not verified (browser)

- Multi-pane symbol-scoped overlay fan-out in live UI
- Cold-cache assign without prior pane EO load
- End-to-end window API absence under HLM assign