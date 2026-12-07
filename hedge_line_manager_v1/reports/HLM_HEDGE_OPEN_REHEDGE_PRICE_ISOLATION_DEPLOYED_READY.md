# HLM — hedge open / re-hedge price isolation — deployed ready

**Status:** `HLM_HEDGE_OPEN_REHEDGE_PRICE_ISOLATION_DEPLOYED_READY`  
**Date (UTC):** 2026-12-07  

## Verbindliche Referenzen

| Referenz | SHA / Wert |
|----------|------------|
| Prior drag recovery | `49ac89f6` · `hlm-hedge-close-25-drag-recovery-20261206` (research_charts.js **unverändert**) |
| Scalar sync lineage | `a6b67d2a` |
| Price isolation (deployed) | **`8b932585`** |
| Recovery-Tag | `stable-hlm-hedge-price-isolation-deployed-ready-20261207` |
| Production MainPID | **`3185124` → `3285076`** |

## Cache buster

| Asset | Buster |
|-------|--------|
| `research_charts.js` | **`hlm-hedge-close-25-drag-recovery-20261206`** (unchanged) |
| `hlm_hedge_manager_v1.js` | **`hlm-hedge-open-rehedge-price-isolation-20261207`** |
| `research_trp/chart.js` (pane) | **`hlm-hedge-open-rehedge-price-isolation-20261207`** |

## Regression — PASS

**249 passed**, **13 deselected** — `recovery_checkpoints/HLM_HEDGE_OPEN_REHEDGE_PRICE_ISOLATION_DEPLOY_20261207/files/regression_full_bundle.txt`

Browser (pre-deploy): operator workflow + close-25 recovery pytest — **PASS** (`files/browser_e2e_pytest.txt`)

Trading-box isolation: per-line drag assertions in `hlm_baseline_prepare_transfer_workflow_browser_e2e.mjs`.

## Preflight — PASS (pre + post)

Flat DOGEUSDT, **0** open orders, keine REAL/pending auf Disk, kein UNKNOWN reconcile, Worker online, Private WS authentifiziert, **0** Exchange-Writes während Preflight/Deploy.

- `files/exchange_readonly_snapshot_pre.json`
- `files/exchange_readonly_snapshot_post.json`

## Production runtime

| Item | Value |
|------|--------|
| Restart | `systemctl --user restart dashboard.service` ([DASHBOARD_RESTART.md](../../DASHBOARD_RESTART.md)) |
| **MainPID** | **3285076** |
| Health | **200** |
| Worker / private WS | Online, connected, authenticated (`post_restart_worker_check.txt`) |
| HLM env | Unverändert (`pre_post_hlm_env.diff` empty) |
| Served manager | `re_hedge_50` → `hlmReHedgePx`, scalar sync symbols (`post_restart_manager_asset_hits.txt`) |
| Served chart.js | `re_hedge_50` role isolation (`post_restart_chart_asset_hits.txt`) |
| Close-25 served JS | `dispatchHlmLivePreviewDrag` / stale recovery (`post_restart_research_charts_close25_hits.txt`) |

State backup: `files/state_backup/` + `files/sha/backup_sha256.json` (pre-restart).

## Operator

Hard refresh with new manager + pane chart busters. Re-Hedge drag must update **only** `#hlmReHedgePx`; Hedge Open **only** `#hlmHedgeOpenPx`.

**Cursor:** keine PREPARE-, RESET-, Assign-, Drag- oder START-Aktionen auf Production.

## Checkpoint

`recovery_checkpoints/HLM_HEDGE_OPEN_REHEDGE_PRICE_ISOLATION_DEPLOY_20261207/CHECKPOINT.md`