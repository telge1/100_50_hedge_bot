# Recovery checkpoint — stable HLM REAL entry lifecycle (browser verified)

**Tag:** `stable-hlm-real-entry-lifecycle-browser-verified-20261204`  
**Status:** `HLM_P1HEGJ_REAL_ENTRY_LIFECYCLE_LIVE_VERIFIED`  
**Date (UTC):** 2026-12-04  
**Git commit:** `76f65cdf` (`HLM_P1HEGI_EXECUTION_PRIORITY_AND_LIGHT_STATE_POLLING_PASS`)

## Production runtime

| Item | Value |
|------|--------|
| Restart | `systemctl --user restart dashboard.service` |
| MainPID (post-GI) | `2495834` |
| Health | `http://127.0.0.1:3000/api/health` → **200** |
| Listener | single `python app.py` on **:3000** (= MainPID) |
| Sibling dev ports | **3001/3002/3003** unchanged |

## Canonical HLM / pool env (MainPID sample)

- `HLM_LIVE_PREVIEW_ENABLED=1`
- `HLM_LIVE_REAL_WRITES=1`
- `HLM_LIVE_USER_REAL_ARMED=1`
- `HLM_LIVE_V1_POLICY=1`
- `HLM_SIM_ENABLED=1`
- `HLM_CANONICAL_POOLS_ROOT=/home/telgenbuescher/projects/orders_hlm_dev`
- `HLM_SIM_USER_DATA_DIR=…/hlm_sim_prod_v1`
- Drop-ins: `~/.config/systemd/user/dashboard.service.d/hlm-live-p7-production.conf` (+ pool batch confs per `DASHBOARD_RESTART.md`)

## Code artifacts (P1HE-GI)

- Light `live/real/state` default (`ui_poll` / `state_mode: light`)
- `execution_timing` audit rows
- Client `purgeHlmRealEntryOverlays` on terminal cancel
- Cache busters: `research-hlm-p1hegi-priority-v1`, `hlm-p1hegi-priority-v1`

## Personal live verification (generation 8 session)

Order `7198b2a4-fdc8-4ff4-833d-1990df625727` · link `h:bb600d70:0eac0af7:g8`  
**1× create · 2× amend (same order id) · 1× cancel** — terminal released, gen **9**, guard `{}`.

## SHA references (deploy preflight)

`hedge_line_manager_v1/reports/recovery_checkpoints/HLM_P1HEGI_DEPLOY_20261204T115843Z/sha/preflight_sha256.txt`  
`drawings.json` unchanged across deploy + session: `e266d35b923108edbcd8f3fa4e9a2f7e9afb9a226774c4be4c84afae857873db`

## Rollback

```bash
git checkout HLM_P1HEGI_EXECUTION_PRIORITY_AND_LIGHT_STATE_POLLING_PASS
# or prior: ef0031a9 / HLM_P1HEGG_COMPLETE_REAL_ENTRY_CANCEL_LIFECYCLE_PASS
systemctl --user restart dashboard.service
```

## Reports

- `hedge_line_manager_v1/reports/HLM_P1HEGJ_REAL_ENTRY_LIFECYCLE_LIVE_VERIFIED_REPORT.md`
- `hedge_line_manager_v1/reports/HLM_P1HEGI_DEPLOYED_LIVE_AUDIT_READY.md`