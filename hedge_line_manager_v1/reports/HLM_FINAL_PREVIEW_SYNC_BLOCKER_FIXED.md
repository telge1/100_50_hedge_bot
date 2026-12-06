# HLM_FINAL_PREVIEW_SYNC_BLOCKER_FIXED

**Status:** `HLM_FINAL_PREVIEW_SYNC_BLOCKER_FIXED`  
**Date:** 2026-12-06

## Erbleibender Fehler 1 — Root Cause

| Layer | Verhalten |
|-------|-----------|
| `build_action_lines_from_chart` | Überspringt `initial_long_tp` (Exit-Phase → `strategy.initial_long_tp_price`) |
| `sim_action_line_fingerprint` **(vor Fix)** | Zählte **alle** `collect_sim_hlines` inkl. Initial TP → **4 SIM vs 3 Preview** |
| `assess_preview_sync` | `action_line_count_mismatch` + `sim_drawing_id_replaced_or_added` → `PREVIEW_SIM_SYNC_STALE` |

**Warum Rebind nicht half:** Rebind schrieb korrekte **3** `action_lines`, aber die Sync-Bewertung verglich gegen ein **4-zeiliges** SIM-Fingerprint.

## Fix 1 (minimal)

- Gemeinsamer Filter `PREVIEW_ACTION_LINE_EXCLUDED_ACTIONS` / `chart_hline_in_preview_action_lines()`
- `sim_action_line_fingerprint` nutzt dieselbe Menge wie `build_action_lines_from_chart`
- **Keine** Entfernung der Initial-TP-Linie vom Chart; **keine** Validierungsabschwächung

## Erbleibender Fehler 2 — Root Cause

| Beobachtung | Ursache |
|-------------|---------|
| Hedge Open Box **0.04532**, Trigger **0.04511** (alt von **0.04525**) | Nach `preview/drag` lieferte API **kein** `close_rest_offset`; UI behielt `window.__HLM_LAST_CLOSE_REST_OFFSET` |
| Live-Drag-Pfad `research_charts.js` | `renderLivePreviewState` ohne `close_rest_offset` |

0.04511 ≈ tick(`0.04525 × 0.997`) — bestätigt veralteten Hedge-Open-Bezug, nicht falschen Offset.

## Fix 2 (minimal)

- `preview_drag_update_price` → `close_rest_offset` via `close_rest_offset_status_for_preview(session=…)`
- Drag-Handler übergibt `close_rest_offset` an UI + `scheduleCloseRestTriggerPreviewRefresh` bei Hedge Open
- UI: Drift-Erkennung Box-Preis vs. `off.hedge_open_price`; Refresh nach Drag-Confirm

**Erwartung 0.04532 / Offset 0.3:** Trigger **0.04518** (Tests).

## Regression

**220 passed**, 8 deselected — inkl. `test_hlm_final_preview_sync_blocker_v1.py` (4 Chart-Linien, 3 Preview-`action_lines`).

## Deploy-Hinweis

**Kein Restart** in diesem Schritt. Nach Freigabe: `dashboard.service` restart + Hard-Refresh Cache `hlm-final-preview-sync-v1`.

**Unverändert (Operator bestätigt):** Entry Qty 400→500, Hedge/Re-Hedge Mengen, Re-Hedge Box, `RE_HEDGE_BELOW_MIN_NOTIONAL` weg.