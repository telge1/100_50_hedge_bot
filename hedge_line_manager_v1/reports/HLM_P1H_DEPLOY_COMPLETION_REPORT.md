# HLM P1H Production Deploy

**Status tag:** `HLM_P1H_DEPLOYED_BROWSER_PENDING`  
**Code:** `704d688e` (+ `status_tag` bump on deploy)  
**Prior runtime:** MainPID 2324876 (`ddd30e6e` era)  
**Post-restart:** MainPID **2409759**, `health=200`, single listener on **:3000**

## Restart

```bash
systemctl --user restart dashboard.service
```

## Post-checks

| Check | Result |
|--------|--------|
| `systemctl --user is-active` | active |
| `/api/health` | **200** |
| MainPID == :3000 listener | **2409759** |
| Ports **3002** / **3003** | unchanged (PIDs 1629228 / 2320855) |
| Extra :3000 `app.py` | none (3001 dev remains separate PID 1554351) |
| `PYTHONPATH` / `POOLS_OB_DELTA_BOT_ROOT` / HLM_SIM / LIVE_PREVIEW | present on MainPID |
| REAL arming | unchanged (`HLM_LIVE_REAL_WRITES=1`, `HLM_LIVE_USER_REAL_ARMED=1`) |
| Symbol guard file | `hlm_active_live_symbols.json` — DOGEUSDT live_armed **true** |
| REAL session JSON | **unchanged** on disk (preview rev 15 preserved) |
| P1H module on disk | `hlm_live_entry_amend_v1.py` importable |

## Exchange / browser follow-up

See `HLM_P1H_DEPLOY_PREFLIGHT_EXCHANGE_REPORT.md` — entry order **cancelled on Bybit**; place a **new** REAL limit to verify green drag line + single amend on release.

**Git tag target:** `HLM_P1H_DEPLOYED_BROWSER_PENDING`