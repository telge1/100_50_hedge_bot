# HLM P1H-E Production Deploy — `082c8a2e`

**Code tag:** `HLM_P1HE_PREPARED_AND_REAL_ENTRY_DRAG_PASS`  
**Deploy status:** `HLM_P1HE_DEPLOYED_BROWSER_PENDING`  
**Restart:** `systemctl --user restart dashboard.service` (canonical per `DASHBOARD_RESTART.md`)

| | Pre (2426236) | Post (2429138) |
|--|---------------|----------------|
| `dashboard.service` | active | **active** |
| `/api/health` | 200 | **200** |
| `:3000` listener = MainPID | yes | **yes** |
| Git on host | `082c8a2e` | `082c8a2e` |
| Pool `:3002` | 1629228 | **1629228** |
| Pool lab `:3003` | 2320855 | **2320855** |

## P1H-E loaded

- `research_charts/hlm_prepared_entry_drag_v1.py` — import OK
- `_parse_exit_overlay_id(…long_limit_prepared)` — OK
- `chart.js` — `long_limit_prepared` in drag/hit paths (7 refs)

## Exchange read-only (DOGEUSDT)

| Check | Pre | Post |
|--------|-----|------|
| Open orders | 0 | **0** |
| Long / Short | 0 / 0 | **0 / 0** |
| Exchange writes | 0 | **0** |

## REAL session (`hlm-dogeusdt-baee881d-live`)

| Field | Pre | Post |
|--------|-----|------|
| `entry_submit_status` | `ENTRY_TERMINAL_CANCELLED` | same |
| `pending_entry_session_active` | false | **false** |
| `real_session_active` | false | **false** |
| `order_map` | `{}` | **{}** |
| `preview_revision` | 17 | **17** |

No open entry order — prepared-drag browser test: **Prepare Long** path; REAL amend test after new START.

## Runtime ENV (unchanged)

- `HLM_LIVE_PREVIEW_ENABLED`, `HLM_LIVE_V1_POLICY`, `HLM_PRIVATE_READ_ENABLED`, `HLM_SIM_ENABLED`
- `HLM_LIVE_REAL_WRITES=1`, `HLM_LIVE_USER_REAL_ARMED=1` (operator tuple)
- `POOLS_OB_DELTA_BOT_ROOT`, `HLM_CANONICAL_POOLS_ROOT`, `HLM_SIM_USER_DATA_DIR`
- **Not set:** `HLM_DEV_MODE`, `HLM_LIVE_MOCK_EXECUTION`

## Drawings

- SHA-256 pre/post: **`e266d35b923108edbcd8f3fa4e9a2f7e9afb9a226774c4be4c84afae857873db`**

## Browser pending (operator)

- Hard refresh → Prepare Long → dashed **LONG LIMIT (PREPARED)** draggable, panel + LIVE preview sync, **writes 0** on drag.
- After REAL START (when intended): solid green line, single amend on release.