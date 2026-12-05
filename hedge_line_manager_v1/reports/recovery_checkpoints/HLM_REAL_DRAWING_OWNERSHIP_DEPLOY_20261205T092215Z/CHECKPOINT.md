# HLM_REAL_DRAWING_OWNERSHIP_DEPLOY — 2026-12-05T092215Z

**Code:** `5d9492da`  
**Prior MainPID:** `2744106`  
**Post-restart MainPID:** `2756339`

## Preflight

- `files/exchange_readonly_snapshot.json` — flat, 0 orders, no active session, WS ok
- `state_backup/` — drawings, preview, real_exec, worker status
- Exchange writes: **0**

## Post-deploy automatic recovery

`live_real_state` → `stale_real_drawing_repair` released `d-6b9d95c75afa`:

- `HLM_REAL` → **`HLM_SIM`**, `execution_status` → **DRAFT**
- Exchange metadata cleared, **price 0.04557** preserved
- Audit: `hlm_real_drawing_ownership_released` @ 2026-12-05T09:22:59Z

`live_get` hydrated `strategy.limit_price` → **0.04591** from SIM-lab pending entry.