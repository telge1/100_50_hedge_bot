# HLM V2 P1 — RESET post-ack drawing removal + timing

| Field | Value |
|-------|-------|
| **Functional baseline** | `recovery-hlm-v2-chart-functional-baseline-operator-verified-20261216T131947Z` → `65ce0224` |
| **Pre-P1 recovery tag** | `recovery-pre-hlm-v2-p1-reset-perf-20261216T133000Z` |
| **Scope** | Immediate post-ack purge of `removed_drawing_ids`; deferred full reload fallback; passive RESET timing |

## Dec 15 baseline fingerprints (frozen reference — do not overwrite tag)

| Path | SHA-256 (pre-P1) |
|------|------------------|
| `research_charts.js` | `3b3e0248ed71487350918974465f9fc3719044860ba2ce9ee1deed1b7ca438e1` |
| `hlm_hedge_manager_v1.js` | `2bd9eb4d5beb0b0b4ec7aa696120ef8486c782badcea5ca1329776798c0f0c2b` |
| `hlm_live_preview_drag_v1.py` | `f9e3f8916bd711896f93272998d8938991496642d266a417774727badc82b0e7` |

## Authorized P1-only deltas (SHA-256)

| Path | Hash |
|------|------|
| `research_charts.js` | `87ddcb030fab1328ed1b233ccb95fcc9f3b6eef0c34e6b4e82dbc9bfb43e04d9` |
| `hlm_hedge_manager_v1.js` | `3f40661cf81ea5e6bb70e651e091190500ed6296d58d85c3bb67a9018f17d69f` |
| `hlm_safe_reset_client_v1.js` | `d62064cde2dca262a89f9b26784f4eca323a18d7d1d9fde4e421d2b24a9c071e` |
| `research_charts.html` | `b6361a0bb3393650ced37c510cbc99de423082b1c4946ec9b5544aea70f48c8a` |
| `hlm_safe_reset_setup_v1.py` | `39865ad6576db41c9a7ac9fedd3bbae87903c615cd244b74991a95d5984734a1` |

Dec 15 drag baseline unchanged: `hlm_live_preview_drag_v1.py` → `f9e3f891…b0e7`.

## Out of scope

P2 assignment optimization; Dec 16 chart-sync / P1 client modules; full Phase B epoch wiring.