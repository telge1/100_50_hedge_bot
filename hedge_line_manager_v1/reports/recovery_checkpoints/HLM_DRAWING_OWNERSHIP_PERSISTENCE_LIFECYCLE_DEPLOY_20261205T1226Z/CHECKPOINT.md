# HLM_DRAWING_OWNERSHIP_PERSISTENCE_LIFECYCLE_DEPLOY — 2026-12-05T1226Z

**Code:** `1929e31f`  
**Prior MainPID:** `2802036`  
**Post-restart MainPID (deploy):** `2812786`  
**Post-sync MainPID (drawings reload):** `2813828`

## Preflight

- `files/exchange_readonly_snapshot.json` — DOGEUSDT **0/0**, **0** open orders, `real_session_active` **false**, `ENTRY_POSITION_FLAT_RECONCILED`
- `files/state_backup/` — drawings, preview, real_exec, worker status
- `files/sha/backup_sha256.json`
- Exchange writes: **0**

## Post-deploy automatic recovery

Pre-repair: `d-6b9d95c75afa` **HLM_REAL** @ **0.04501** (stale `hlm_exchange_order_id`).

`maybe_repair_stale_real_hedge_drawings_light` (read-only terminal proof, cached flat session + fresh preflight flat book):

- `HLM_REAL` → **`HLM_SIM`**, `execution_status` → **DRAFT**
- Exchange metadata cleared, **price 0.04501** preserved, drawing id unchanged
- Audit: `hlm_real_drawing_ownership_released` @ **2026-12-05T12:30:23Z**
- `d-779b91ecd15c` already **HLM_SIM** @ **0.04327** (prepared)

Follow-up `systemctl --user restart dashboard.service` so MainPID workspace hydrates repaired `drawings.json` (**2813828**).