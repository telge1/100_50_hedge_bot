# HLM — PREPARE LONG from empty setup — deployed ready

**Status:** `HLM_PREPARE_LONG_FROM_EMPTY_SETUP_DEPLOYED_READY`  
**Date:** 2026-12-06 (UTC)  
**Deploy commit (code):** `824b79c9`  
**Tag:** `stable-hlm-prepare-long-empty-setup-deployed-ready-20261206`

## Regression — PASS

**244 passed**, **12 deselected** — `recovery_checkpoints/HLM_PREPARE_LONG_EMPTY_SETUP_DEPLOY_20261206T1608Z/files/regression_full_bundle.txt`

Browser: `HLM_PREPARE_LONG_FROM_EMPTY_SETUP_BROWSER_VERIFIED` (candidate + post-deploy pytest subprocess)

## Preflight — PASS

Flat DOGEUSDT, **0** open orders, no REAL/pending, worker online, private WS authenticated, **0** exchange writes during preflight.  
Snapshot: `recovery_checkpoints/HLM_PREPARE_LONG_EMPTY_SETUP_DEPLOY_20261206T1608Z/files/exchange_readonly_snapshot.json`

## Production runtime

| Item | Value |
|------|--------|
| Restart | `systemctl --user restart dashboard.service` |
| **MainPID** | **3096738 → 3123776** |
| Health | **200** |
| Worker / private WS | Online, connected, authenticated |
| HLM gates | Unchanged vs pre-restart |
| Cache busters | `hlm-prepare-long-empty-setup-v1` |
| Handler | Served JS contains `simEntryPrepareRequest` + `runOperatorLivePrepareLong` (SIM prepare path, optional LIVE preview prepare only) |
| Monitor | `monitor_post_prepare_long_empty_setup_deploy.txt` |

State backup: checkpoint `files/state_backup/` + SHA256 (pre-restart).

## Deployed behaviour

- **PREPARE LONG** (`#hlmTradePrepareLong`) from empty DRAFT: SIM `entry/prepare` → green prepared overlay; feedback in `#hlmTradePrepareLongErr`.
- Full hedge validation still required for **START REAL** / explicit sync.
- **RESET SETUP** unchanged.

**Cursor did not press PREPARE LONG, RESET SETUP, or START REAL on production.**

## Operator

1. Hard refresh `hlm-prepare-long-empty-setup-v1`.
2. After RESET if needed: set Entry fields → **PREPARE LONG** → assign hedge lines → sync → START when valid.

## References

- Fix report: `HLM_PREPARE_LONG_FROM_EMPTY_SETUP_FIXED.md`
- Checkpoint: `recovery_checkpoints/HLM_PREPARE_LONG_EMPTY_SETUP_DEPLOY_20261206T1608Z/CHECKPOINT.md`
- Prior: `HLM_COMPACT_TRADING_PANEL_WORKFLOW_DEPLOYED_READY.md`