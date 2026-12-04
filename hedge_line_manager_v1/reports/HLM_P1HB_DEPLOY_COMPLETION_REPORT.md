# HLM P1H-B Production Deploy — `e1d67fd4`

**Recovery tag (code):** `HLM_P1HB_REAL_ENTRY_PREPARATION_SYNC_PASS`  
**Deploy status tag:** `HLM_P1HB_DEPLOYED_BROWSER_PENDING`  
**Restart:** `systemctl --user restart dashboard.service` @ 2026-12-04T07:47:12Z UTC  

## Restart matrix

| Check | Pre (2412394) | Post (2418973) |
|--------|----------------|----------------|
| `systemctl --user is-active dashboard.service` | active | active |
| Listener `:3000` PID = MainPID | yes | yes |
| `GET /api/health` | 200 | 200 |
| Pool `:3002` PID | 1629228 | **1629228** (unchanged) |
| Pool lab `:3003` PID | 2320855 | **2320855** (unchanged) |
| Dev `app.py` `:3001` PID | 1554351 | 1554351 (untouched) |

## Runtime ENV (post — unchanged vs pre)

Present on MainPID:

- `HLM_LIVE_PREVIEW_ENABLED=1`, `HLM_LIVE_V1_POLICY=1`, `HLM_PRIVATE_READ_ENABLED=1`
- `HLM_SIM_ENABLED=1`, `HLM_CANONICAL_POOLS_ROOT`, `HLM_SIM_USER_DATA_DIR`
- `HLM_LIVE_REAL_WRITES=1`, `HLM_LIVE_USER_REAL_ARMED=1` (operator-armed production tuple)
- `POOLS_OB_DELTA_BOT_ROOT`, `PYTHONPATH`, `RESEARCH_PANE_GZIP_ENABLED=1`

**Not set:** `HLM_DEV_MODE`, `HLM_LIVE_MOCK_EXECUTION`

## P1H-B loaded

- Git tree at **`e1d67fd460c6fa185b08c0af1e0acd7ca28e59cd`**
- `research_charts.hlm_live_preview_sync_v1.rebind_preview_action_lines_from_chart` importable from service venv
- `hlmLiveStartButtonEnabled` in `hlm_hedge_manager_v1.js`

## Exchange read-only (DOGEUSDT)

| Field | Value |
|--------|--------|
| Long size | **0** |
| Short size | **0** |
| Open orders | **0** |
| `order_writes_disabled` | **true** (read-only path) |

## REAL / pending session (DOGE `baee881d`)

- `real_session_active`: **false**
- `pending_entry_session_active`: **false**
- `entry_submit_status`: **ENTRY_TERMINAL_CANCELLED** (reconciled P1H-A)
- `order_map`: **{}**
- Secondary orphan-recovered file `621beba0`: `real_session_active` **false**

## Chart drawings preserved

- `drawings.json` SHA-256 pre/post: **`e266d35b923108edbcd8f3fa4e9a2f7e9afb9a226774c4be4c84afae857873db`**
- Total drawings: **22** (unchanged)

### Legacy three HLM hedge hlines (read-only audit)

Original preview IDs / prices:

| Legacy ID | hedge_action | price |
|-----------|--------------|-------|
| `d-0de6247751d9` | hedge_open_50 | 0.05270 |
| `d-50fa1a7df849` | hedge_close_25 | 0.05200 |
| `d-8ed178a3e7dd` | hedge_close_rest | 0.05235 |

**On disk today:** none of these IDs exist; **no DOGEUSDT `hline`** in `drawings.json`.  
Existing `hline` rows: SOLUSDT ×2, LINKUSDT ×1 (no `hedge_action` metadata).

**Operator:** redraw or restore DOGE hedge horizontals, then assign hedge actions (no auto-recreate by deploy).

## Browser pending

Operator flow: Prepare Long (no SIM fill) → LIVE übernehmen → LIVE prüfen → START enabled when chart hedge lines + sync OK.

**No exchange writes during deploy.**