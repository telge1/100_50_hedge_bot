# HLM — Prepared drawing preview lifecycle sync — deployed

**Status:** `HLM_PREPARED_DRAWING_PREVIEW_LIFECYCLE_SYNC_DEPLOYED_READY`  
**Date:** 2026-12-06 (UTC)  
**Fix commit:** `0900af21` (`HLM_PREPARED_DRAWING_PREVIEW_LIFECYCLE_SYNC_FIXED`)  
**Tag:** `stable-hlm-prepared-drawing-preview-lifecycle-sync-deployed-ready-20261206`

## Regression — PASS

**230 passed**, 8 deselected — `recovery_checkpoints/HLM_PREPARED_LIFECYCLE_SYNC_DEPLOY_20261206T1145Z/files/regression_full_bundle.txt`

## Preflight — PASS

`files/exchange_readonly_snapshot.json` — flat DOGEUSDT, **0** open orders, no active REAL/pending sessions, no UNKNOWN/inflight reconcile, worker online, private WS authenticated, no execution fault.

## Production runtime

| Item | Value |
|------|--------|
| Restart | `systemctl --user restart dashboard.service` ([DASHBOARD_RESTART.md](../../DASHBOARD_RESTART.md)) |
| MainPID | **3064596 → 3072276** |
| Health | **200** |
| Gates | Unchanged — Partial TP, Close Rest (+ native), Re-Hedge (+ native), `HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg`, hedge cancel position confirmation (`c561deab`) |
| Cache busters | `hlm-prepared-lifecycle-sync-v1` (drag rollback in `research_charts.js`) |
| Monitor | `monitor_post_prepared_lifecycle_sync_deploy.txt` — existing COLS monitor + `hedge_cancel_position_decision` |

State + drawings + preview: checkpoint `files/state_backup/` + SHA256.

## Deployed behaviour (no new flags)

- **Initial Long TP** drag via `strategy.initial_long_tp_price` (no `preview line not found`)
- Post-flat prepared drags persist without blind chart rebind overwrite
- Rejected preview drags → chart + trading-box rollback (`revert_price` / `sim_drawing_id`)
- Prepare qty **400→500** syncs existing SIM `pending_entry` with LIVE preview
- Close Rest trigger from confirmed hedge open + offset; ladder validation retained

## Operator browser acceptance (hard refresh required)

Use existing drawing IDs (unchanged on disk):

| drawing_id | hedge_action |
|------------|----------------|
| `d-386e2576b5b1` | `initial_long_tp` |
| `d-6b9d95c75afa` | `hedge_open_50` |
| `d-779b91ecd15c` | `hedge_close_25` |
| `d-a08f046955cd` | `re_hedge_50` |

After **Ctrl+Shift+R** (cache buster `hlm-prepared-lifecycle-sync-v1`):

- Long limit **price + qty** aligned across chart overlay, SIM lab, LIVE preview
- All listed lines draggable; no `preview line not found`
- Close Rest / Combined BE follow confirmed prices
- Invalid drag → consistent rollback; START only when validations pass
- **No** automatic operator price changes

No test drags or START REAL on this deploy step — acceptance is operator-driven.

## References

- Fix report: `HLM_PREPARED_DRAWING_PREVIEW_LIFECYCLE_SYNC_FIXED.md`
- Audit: `HLM_PREVIEW_LINE_NOT_FOUND_AFTER_REAL_CYCLE_AUDITED.md` (`bf07b8e1`)