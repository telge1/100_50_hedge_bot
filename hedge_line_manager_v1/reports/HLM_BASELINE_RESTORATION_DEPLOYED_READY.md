# HLM — baseline restoration — deployed ready

**Status:** `HLM_BASELINE_RESTORATION_DEPLOYED_READY`  
**Date (UTC):** 2026-12-06  

## Verbindliche Referenzen

| Referenz | SHA / Wert |
|----------|------------|
| Ursprüngliche Baseline (docs) | `1c16683a` |
| Baseline-Tag (unverändert) | `stable-hlm-real-execution-lifecycle-20261205` |
| Backend-Recovery | `3606c161` |
| Operator-Workflow | `a8f80c80` |
| Scalar-Sync-Fix (deployed) | **`a6b67d2a`** |
| Recovery-Tag | `stable-hlm-baseline-restoration-deployed-ready-20261206` |
| Production MainPID | **`3123776` → `3157530`** |

## Regression — PASS

**246 passed**, **13 deselected** — `recovery_checkpoints/HLM_BASELINE_RESTORATION_DEPLOY_20261206T1808Z/files/regression_full_bundle.txt`

Operator + scalar browser E2E (ohne zweites PREPARE LONG): `HLM_BASELINE_OPERATOR_SCALAR_SYNC_VERIFIED` — post-deploy pytest in checkpoint `files/browser_e2e_pytest.txt`

## Preflight — PASS

Flat DOGEUSDT, **0** open orders, keine REAL/pending Sessions, kein UNKNOWN reconcile, Worker online, Private WS authentifiziert, **0** Exchange-Writes während Preflight/Deploy.

Snapshot: `recovery_checkpoints/HLM_BASELINE_RESTORATION_DEPLOY_20261206T1808Z/files/exchange_readonly_snapshot.json`

## Production runtime

| Item | Value |
|------|--------|
| Restart | `systemctl --user restart dashboard.service` |
| **MainPID** | **3157530** |
| Health | **200** |
| Worker / private WS | Online, connected, authenticated |
| HLM gates | Unverändert vs. pre-restart (siehe `pre_post_hlm_env.diff`) |
| Cache buster | **`hlm-baseline-restoration-scalar-sync-20261206`** |
| Served JS | Enthält Scalar-Queue + Drift-Guard (`post_restart_scalar_sync_asset_hits.txt`) |
| Ports 3001/3002/3003 | Unverändert |
| Monitor | `monitor_post_baseline_restoration_deploy.txt` |

State backup: checkpoint `files/state_backup/` + SHA256 (pre-restart).

## Deployed behaviour (baseline restoration)

- Strukturelles Prepare/Transfer (`3606c161`) + Operator-UI-Pfad (`a8f80c80`)
- Scalar-Sync nach full hedge ohne erneutes **PREPARE LONG** (`a6b67d2a`)
- Keine Änderung an Hedge-Ausführungslogik, Pools oder Order Engine

**Cursor hat auf Production keine PREPARE-, RESET-, Assign-, Drag- oder START-Aktionen ausgeführt.**

## Operator

1. Hard refresh mit Cache-Buster `hlm-baseline-restoration-scalar-sync-20261206`.
2. Persönliche Browser-Abnahme: Full-Hedge-Setup → Qty/Limit/Close-Rest-% ändern → automatischer Sync ohne strukturelles PREPARE.

## Checkpoint

`recovery_checkpoints/HLM_BASELINE_RESTORATION_DEPLOY_20261206T1808Z/CHECKPOINT.md`