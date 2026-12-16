# HLM V2 chart functional baseline — operator verified (2026-12-16)

| Field | Value |
|-------|-------|
| **Verified DEV commit** | `65ce02246e6aa4e7561979c42d1db27217d1a69c` |
| **Chart runtime restoration** | `db3d7cb4247803718b835b3d46f71d661f05b6d6` |
| **Production deploy (byte)** | `2026-12-16T13:15:49Z` → backup `…/hlm_v2_chart_baseline_restore_deploy_20261216T131549Z/` |
| **Recovery tag** | `recovery-hlm-v2-chart-functional-baseline-operator-verified-20261216T131947Z` |
| **Operator verify (UTC)** | ~`2026-12-16T13:19:47Z` — DOGEUSDT, LONG_PRIMARY, qty 500, DISARMED |

## Production runtime fingerprints (Dec 15 chart bytes + restore template)

| Path | SHA-256 |
|------|---------|
| `dashboard/static/js/research/research_charts.js` | `3b3e0248ed71487350918974465f9fc3719044860ba2ce9ee1deed1b7ca438e1` |
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `2bd9eb4d5beb0b0b4ec7aa696120ef8486c782badcea5ca1329776798c0f0c2b` |
| `dashboard/research_charts/hlm_live_preview_drag_v1.py` | `f9e3f8916bd711896f93272998d8938991496642d266a417774727badc82b0e7` |
| `dashboard/templates/research_charts.html` | `641052576431f8b7cbd52db70392fbc7cad5268bfe3a16f85ca0c3fa07d812df` |

Cache buster: `hlm-v2-chart-baseline-restore-20261216`

## Operator-accepted functionality

- Chart drawing.
- Manual line dragging (DISARMED).
- Chart prices and Trading Box prices consistent (reference: Hedge Open 0.04347, Partial TP 0.04340, Rehedge 0.04309, Close Rest 0.04382).

## Explicitly not accepted (performance)

- RESET perceived latency (post-ack visible line clear vs full pane reload).
- Drawing assignment / preview preparation latency.

## Prior recovery references (do not move)

- `recovery-hlm-v2-chart-baseline-restore-dev-verified-20261216T1200Z` → `65ce0224`
- Dec 15 chart baseline `59a67b0a` / manifest `hlm_v2_cutover_deploy_DOGEUSDT_20261215T162013Z.sha256`