# HLM P1H-C Production Deploy — `60459e73`

**Code tag:** `HLM_P1HC_INDEPENDENT_REAL_ENTRY_PREPARATION_PASS`  
**Deploy status:** `HLM_P1HC_DEPLOYED_BROWSER_PENDING`  
**Restart:** `systemctl --user restart dashboard.service` @ **2026-12-04T07:56:45Z** UTC  

## Restart matrix

| Check | Pre (2418973) | Post (2422043) |
|--------|----------------|----------------|
| `dashboard.service` | active | active |
| `:3000` listener = MainPID | yes | yes |
| `/api/health` | 200 | 200 |
| Pool `:3002` | 1629228 | **1629228** |
| Pool lab `:3003` | 2320855 | **2320855** |
| Dev `:3001` `app.py` | 1554351 | 1554351 (untouched) |

## Runtime ENV (post = pre)

- `HLM_LIVE_PREVIEW_ENABLED`, `HLM_LIVE_V1_POLICY`, `HLM_PRIVATE_READ_ENABLED`, `HLM_SIM_ENABLED`
- `HLM_LIVE_REAL_WRITES=1`, `HLM_LIVE_USER_REAL_ARMED=1` (operator tuple unchanged)
- `POOLS_OB_DELTA_BOT_ROOT`, `PYTHONPATH`, `RESEARCH_PANE_GZIP_ENABLED`
- **Not set:** `HLM_DEV_MODE`, `HLM_LIVE_MOCK_EXECUTION`

## P1H-C loaded

- Git: **`60459e73f21c34f9f1c71477c3e7212e618e1144`**
- Module: `hlm_live_entry_preparation_v1.py` (`is_entry_only_preview`, `resolve_preparation_mode`)
- UI: `hlmLiveEntryValid`, Entry-only warn, `user_confirmed_entry_only_no_hedge`

## Exchange read-only (DOGEUSDT)

| | Pre | Post |
|--|-----|------|
| Long / Short | 0 / 0 | 0 / 0 |
| Open orders | 0 | 0 |
| Writes | disabled | disabled |

## REAL session (`baee881d`)

- `real_session_active`: **false**
- `pending_entry_session_active`: **false**
- `entry_submit_status`: **ENTRY_TERMINAL_CANCELLED**
- `order_map`: **{}**

## Drawings

- SHA-256 unchanged: `e266d35b923108edbcd8f3fa4e9a2f7e9afb9a226774c4be4c84afae857873db`
- Count: **22**

## Browser pending (operator)

Prepare Long → LIVE übernehmen → prüfen → Entry-only Modus, Entry gültig **JA**, START aktiv (mit Entry-only-Bestätigung beim Klick). **No automated orders during deploy.**