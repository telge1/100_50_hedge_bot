# HLM-A2 — Git & Workspace Audit

**Date (UTC):** 2026-11-30  
**Endstatus:** `PASS` (read-only Dokumentation)

## Repository

| | |
|--|--|
| Path | `/home/telgenbuescher/projects/spread_hlm_rebuild_dev` |
| Branch | `feature/hlm-recovery-rebuild-v1` |
| HEAD | `e2e2257c` |
| Remote | `origin/feature/hlm-recovery-rebuild-v1` (up to date) |

## Fremdes WIP (unberührt durch AUTO-V1)

**Modified (tracked):**

- `dashboard/research_charts/clickhouse_source.py`
- `dashboard/research_charts/tests/test_hlm_panel_ui_v1.py`
- `dashboard/static/research_trp/style.css`

**Untracked (Auszug):** Market-Activity (`market_activity_atr_v1.py`, `market_activity_pane.js`, Tests, cache), Checkpoints, `hedge_line_manager_v1/`, `.cursor/`

## HLM Runtime (committed, HEAD)

`dashboard/research_charts/hlm_*.py` (22 Module), P6/P7A Exit-Stack, `manual_long_box_orders_v1.py` Bridge, `hlm_hedge_manager_v1.js`.

## Dev / Prod

| | Port | Notiz |
|--|------|--------|
| Dev | 3001 | `scripts/run_hlm_dev_dashboard.sh`, `HLM_DEV_PUBLIC_PREFIX=/developer-charts` |
| Prod | 3000 | **nicht geändert** |

Orders-Worktree: `/home/telgenbuescher/projects/orders_hlm_dev`

## Integrationsstruktur

- **Spezifikation / Governance:** `hedge_line_manager_v1/docs/*`, `reports/*`
- **Laufzeit (unverändert in A2):** `dashboard/research_charts/`, `static/js/research/`, `workspace_session.py`
- Keine Module verschoben.

## Tests (Snapshot)

```bash
cd dashboard && python -m pytest research_charts/tests/test_hlm*.py -q
```

Ergebnis: **85 passed, 1 failed** — `test_dev_order_routes_still_blocked` (Router-Build mit `HLM_DEV_MODE=1` ohne `HLM_DEV_POOLS_ROOT` → RuntimeError, kein Nachweis Sandbox-Regression). Nicht in A2 behoben (kein Trading-Code).