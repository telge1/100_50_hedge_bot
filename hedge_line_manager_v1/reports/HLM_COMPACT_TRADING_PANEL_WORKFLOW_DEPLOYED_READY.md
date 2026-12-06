# HLM — Compact trading panel workflow — deployed ready

**Status:** `HLM_COMPACT_TRADING_PANEL_WORKFLOW_DEPLOYED_READY`  
**Date:** 2026-12-06 (UTC)  
**Deploy commit (code):** `94670a34`  
**Deploy artifact commit:** (this checkpoint push)  
**Tag:** `stable-hlm-compact-trading-panel-workflow-deployed-ready-20261206`

## Regression — PASS

**242 passed**, **11 deselected** — `recovery_checkpoints/HLM_COMPACT_TRADING_PANEL_WORKFLOW_DEPLOY_20261206T1305Z/files/regression_full_bundle.txt`

## Preflight — PASS

Flat DOGEUSDT, **0** open orders, no REAL/pending, worker online, private WS authenticated, **0** exchange writes during preflight.  
Snapshot: `.../files/exchange_readonly_snapshot.json`

## Production runtime

| Item | Value |
|------|--------|
| Restart | `systemctl --user restart dashboard.service` |
| **MainPID** | **3086863 → 3096738** |
| Health | **200** |
| Worker / private WS | Online, connected, authenticated |
| HLM gates | Unchanged vs pre-restart |
| Cache busters | `hlm-compact-trading-panel-workflow-v1` |
| Monitor | `monitor_post_compact_panel_workflow_deploy.txt` |

State backup: checkpoint `files/state_backup/` + SHA256 (pre-restart).

## Deployed behaviour

- **PREPARE LONG** in compact Entry (`#hlmTradePrepareLong`) — canonical LIVE prepare/sync, no exchange orders.
- **RESET SETUP** unchanged; post-reset idle UI fix (no scenario-A fallback).
- Dev sections collapsed under **Details & Diagnose** by default.

**Cursor did not press PREPARE LONG or RESET SETUP on production.**

## Operator

1. Hard refresh `hlm-compact-trading-panel-workflow-v1`.
2. If needed: flat check → **RESET SETUP** (operator only) → redraw lines.
3. Entry fields → **PREPARE LONG** → assign/sync → **START REAL** when valid.

## References

- Candidate: `HLM_COMPACT_TRADING_PANEL_WORKFLOW_READY.md`
- Checkpoint: `recovery_checkpoints/HLM_COMPACT_TRADING_PANEL_WORKFLOW_DEPLOY_20261206T1305Z/CHECKPOINT.md`
- Prior: `HLM_SAFE_RESET_SETUP_DEPLOYED_READY.md`