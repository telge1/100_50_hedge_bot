# HLM P1H-B — Real Entry Preparation / SIM-LIVE Sync

## Root cause

1. **STALE preview could persist** across `LIVE-Setup übernehmen` when `force_refresh: false` returned idempotent without re-transfer, even when `sync_state` was STALE or entry qty/price differed from the panel.
2. **`LIVE-Setup prüfen`** fetched preview via a separate GET (`finalize=light`) and nested validation incorrectly; stale blockers could remain visible while backend had not rebound chart action lines.
3. **Chart action lines** in production `drawings.json` lacked `hedge_action` metadata — panel “Aktionslinien” empty while LIVE preview still referenced deleted `sim_drawing_id`s. **Fix requires chart hedge assign** (no auto line creation); transfer now rebinds from current chart on prepare/validate.
4. **`live_start`** must **not** silently rebind chart lines (STALE must block until explicit prepare/validate).

## Fix (targeted)

- `build_action_lines_from_chart` / `rebind_preview_action_lines_from_chart` — preserve `live_line_ref` by `hedge_action`, bump revision on change.
- `prepare_live_preview` — auto force refresh when STALE or strategy mismatch; keep `preview_id`, rebuild lines from chart.
- `live_prepare` — apply entry fields + rebind + full finalize; expose `ready_for_start`.
- `finalize_preview_from_session` — rebind on SYNC/FULL only; **`rebind_chart_lines=False` on `live_start`**.
- Frontend — `hlmLiveStartButtonEnabled()` mirrors START button; validate uses validate response directly.

## Browser acceptance (after deploy)

With valid hedge hlines on chart and REAL gates armed:

1. Prepare Long (Limit qty/price) **without** Simulate Entry Fill.
2. LIVE-Setup übernehmen → revision increases, qty/price in preview, `sync_state=SYNCED`, no `PREVIEW_SIM_SYNC_STALE`.
3. LIVE-Setup prüfen → START REAL TRADING enabled (`__RESEARCH_HLM_REAL_START_ALLOWED` + `ready_for_start`).

If Aktionslinien list is empty, assign hedge actions on chart lines first — STALE remains correct until chart metadata exists.

## Tests

`test_hlm_p1hb_real_entry_preparation_sync_v1.py` (+ P1C/P1H/P1H-A regression): **19 passed**.

## Production

- **Not restarted** (per constraint). Deploy: pull + `systemctl --user restart dashboard.service` when approved.
- Tag: `HLM_P1HB_REAL_ENTRY_PREPARATION_SYNC_PASS`