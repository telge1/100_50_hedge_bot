# Recovery checkpoint — stable HLM REAL entry **fast** lifecycle (browser verified)

**Tag:** `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204`  
**Status:** `HLM_P1HEGM_REAL_ENTRY_FAST_LIFECYCLE_LIVE_VERIFIED_AND_FROZEN`  
**Date (UTC):** 2026-12-04  
**Git commit (runtime):** `757911fd` (`HLM_P1HEGL_REAL_LIMIT_ENTRY_CREATE_FAST_PATH_PASS`)

## Preserved tags

| Tag | Role |
|-----|------|
| `stable-hlm-real-entry-lifecycle-browser-verified-20261204` | GI-era verified baseline |
| `HLM_P1HEGL_REAL_LIMIT_ENTRY_CREATE_FAST_PATH_PASS` | GL implementation marker |

## Production runtime

| Item | Value |
|------|--------|
| Restart | `systemctl --user restart dashboard.service` |
| MainPID (post-GL, at GM verify) | `2502313` |
| Health | `http://127.0.0.1:3000/api/health` → **200** |
| Listener | single `python app.py` on **:3000** (= MainPID) |
| Sibling dev ports | **3001/3002/3003** unchanged |

## Canonical HLM / pool env (MainPID sample)

- `HLM_LIVE_PREVIEW_ENABLED=1`
- `HLM_LIVE_REAL_WRITES=1`
- `HLM_LIVE_USER_REAL_ARMED=1`
- `HLM_LIVE_V1_POLICY=1`
- `HLM_PRIVATE_READ_ENABLED=1`
- `HLM_SIM_ENABLED=1`
- `HLM_CANONICAL_POOLS_ROOT=/home/telgenbuescher/projects/orders_hlm_dev`
- `HLM_SIM_USER_DATA_DIR=…/user_data/hlm_sim_prod_v1`
- `POOLS_OB_DELTA_BOT_ROOT=/home/telgenbuescher/projects/pools+ob+delta_bot`
- `PYTHONPATH` includes `spread_recovery_hedge_short_dev` + `pools+ob+delta_bot` (see `/proc/$MainPID/environ`)
- Drop-ins: `~/.config/systemd/user/dashboard.service.d/` per `DASHBOARD_RESTART.md`

## Code artifacts (P1HE-GL)

- `confirm_entry_limit_create` + `live_start_timing` / `entry_start_frontend`
- GTC limit: create confirm only (no 8 s terminal poll on **New**)
- Cache buster: `hlm-p1hegl-create-fast-path-v1`
- Amend/cancel/light poll: **unchanged** vs GI

## Personal live verification (generation 9 session)

Order `9510f534-489a-41aa-af8c-1a1ed2962615` · link `h:bb600d70:6be5bdce:g9`  
**1× create · 2× amend · 1× cancel** — START HTTP **~3.73 s**; terminal released, gen **10**, guard `{}`.

## SHA references

| Artifact | SHA256 |
|----------|--------|
| `drawings.json` | `e266d35b923108edbcd8f3fa4e9a2f7e9afb9a226774c4be4c84afae857873db` |
| `hlm_active_live_symbols.json` | `44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a` |
| GL deploy preflight bundle | `…/HLM_P1HEGL_DEPLOY_20261204T121555Z/sha/preflight_sha256.txt` |

Post-session `real_exec.json` SHA changed vs idle preflight (**expected** after terminal cancel persistence): `ce68c90a275b9c7b17f7a452586308fe5d18a0afa5bb2804c2dc6747b19605e1`

## Rollback

```bash
git checkout HLM_P1HEGL_REAL_LIMIT_ENTRY_CREATE_FAST_PATH_PASS
# prior lifecycle stable: stable-hlm-real-entry-lifecycle-browser-verified-20261204 → 76f65cdf
systemctl --user restart dashboard.service
```

## Reports

- `hedge_line_manager_v1/reports/HLM_P1HEGM_REAL_ENTRY_FAST_LIFECYCLE_LIVE_VERIFIED_AND_FROZEN.md`
- `hedge_line_manager_v1/reports/HLM_P1HEGL_DEPLOYED_LIVE_AUDIT_READY.md`
- `hedge_line_manager_v1/reports/HLM_ENTRY_LIFECYCLE_FREEZE.md`
- `hedge_line_manager_v1/reports/HLM_HEDGE_DEVELOPMENT_PREREQUISITES.md`