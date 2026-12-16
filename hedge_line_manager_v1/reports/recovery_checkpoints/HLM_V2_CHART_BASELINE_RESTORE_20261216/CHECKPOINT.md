# HLM V2 Dec 15 chart baseline restore (2026-12-16)

| Field | Value |
|-------|--------|
| **Baseline commit** | `59a67b0a697a1a19ab83f5ff0e586e14c618478b` |
| **Baseline tag** | `recovery-hlm-v2-clean-start-ledger-retire-verified-20261215T1620Z` |
| **Deploy manifest** | `hlm_v2_cutover_deploy_DOGEUSDT_20261215T162013Z.sha256` |
| **Parent before restore** | `164d0b1bec3211bd31982b71d906956621cba16b` (Phase B) |
| **WIP archive** | `contract_correction_wip_unstaged.patch` (contract correction atop Phase B) |

## Restored file fingerprints (manifest / `59a67b0a`)

| File | SHA-256 |
|------|---------|
| `dashboard/static/js/research/research_charts.js` | `3b3e0248ed71487350918974465f9fc3719044860ba2ce9ee1deed1b7ca438e1` |
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `2bd9eb4d5beb0b0b4ec7aa696120ef8486c782badcea5ca1329776798c0f0c2b` |
| `dashboard/research_charts/hlm_live_preview_drag_v1.py` | `f9e3f8916bd711896f93272998d8938991496642d266a417774727badc82b0e7` |

## Policy

- Strict Dec 15 chart bytes for the three core files; decouple Dec 16 chart-sync + P1 client script loads.
- No Phase A/B/P1 hybrid in restoration commit.
- Preserve execution safety backend at HEAD; passive observability on assign/save retained.
- Phase A/B/P1 history remains in git; unloaded modules not deleted.

See `TEST_EXCLUSIONS.md` for deselected assertions.