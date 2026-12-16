# HLM V2 P1 — RESET post-ack drawing removal + timing

| Field | Value |
|-------|-------|
| **Functional baseline** | `recovery-hlm-v2-chart-functional-baseline-operator-verified-20261216T131947Z` → `65ce0224` |
| **Pre-P1 recovery tag** | `recovery-pre-hlm-v2-p1-reset-perf-20261216T133000Z` |
| **P1 verified tag (pre-correction)** | `recovery-hlm-v2-p1-reset-perf-dev-verified-20261216T140000Z` → `deed94f9` |
| **Scope** | Strict `body.ok === true` + setup context; local purge result contract; symbol overlay refresh (no deferred `setTimeout` full reload) |

## Dec 15 baseline fingerprints (frozen reference — do not overwrite tag)

| Path | SHA-256 (pre-P1) |
|------|------------------|
| `research_charts.js` | `3b3e0248ed71487350918974465f9fc3719044860ba2ce9ee1deed1b7ca438e1` |
| `hlm_hedge_manager_v1.js` | `2bd9eb4d5beb0b0b4ec7aa696120ef8486c782badcea5ca1329776798c0f0c2b` |
| `hlm_live_preview_drag_v1.py` | `f9e3f8916bd711896f93272998d8938991496642d266a417774727badc82b0e7` |

## Authorized P1 deltas after targeted correction (SHA-256)

| Path | Hash |
|------|------|
| `research_charts.js` | `7afd678d6708eb420d76155fa2e09ed654b0f5114f4c486f696a4f59fd748c08` |
| `hlm_hedge_manager_v1.js` | `8d90fe147e26fc5d821cd810275bfc5d40aeb7e5d7ee79cd54ee6ca990c0ba09` |
| `hlm_safe_reset_client_v1.js` | `a9a7ec498f8c43bb32002fe1e6dca39ca7709f262fe4246b8778e1735766cfb8` |
| `research_charts.html` | `9050db28f2971fd88ea16b3374ce7481ca43239bfc02fa7d92a5b920b59d38a5` |
| `hlm_safe_reset_setup_v1.py` | `39865ad6576db41c9a7ac9fedd3bbae87903c615cd244b74991a95d5984734a1` (unchanged) |

Template cache buster: `research_charts.js?v=hlm-v2-p1-reset-correction-20261216`.

Dec 15 drag baseline unchanged: `hlm_live_preview_drag_v1.py` → `f9e3f891…b0e7`.

## Correction notes (from `deed94f9` review)

1. Acknowledgment requires explicit `body.ok === true`; `live_setup_id` validated against `__HLM_LAST_STATUS_SNAPSHOT` before Trading Box purge.
2. `purgeResearchChartDrawingsLocal` returns `{ ok, api_available, removed_ids, failed_ids }`; fallback `reloadVisible` only when local purge incomplete and `chart_reload_recommended`.
3. Removed `__researchScheduleDeferredReloadVisible`; RESET uses `__researchRefreshOverlaysForSymbol` only; `refreshOverlaysVisible()` restored to no-arg contract.

## Verification (2026-12-16 correction)

| Check | Result |
|-------|--------|
| Node `hlm_safe_reset_productive_path_v1.test.js` | 9/9 pass |
| Focused P1 pytest (fingerprints + server timing + chart baseline drag) | 9 pass |
| `tests/hlm_v2/` under `unshare -rn` | 768 pass, 5 skipped |
| Mandatory legacy gates | 111 + 62 + 49 pass |
| `test_operator_dev_dashboard_mock_readiness` @ `65ce0224` | pass |
| Same test @ correction HEAD | pass (pre-existing error not reproduced in isolated run) |

## Out of scope

P2 assignment optimization; production deploy/restart; full Phase B epoch wiring.