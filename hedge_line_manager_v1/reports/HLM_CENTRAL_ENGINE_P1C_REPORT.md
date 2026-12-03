# HLM Central Engine P1C — SIM/LIVE Preview Sync

**Status:** `HLM_CENTRAL_ENGINE_P1C_PREVIEW_SYNC_READY_BROWSER_PENDING`  
**Base:** `98b1058e` (P1B) → P1C commit on `feature/ema-touch-structure-v2`

## Changes

### Aufgabe 1 — LIVE Setup übernehmen
- Ohne aktive REAL-Session: erneutes **Prepare** setzt implizit `force_refresh` (außer explizit `force_refresh: false`).
- Aktuelle Chart-Hedge-Hlines → `action_lines` (Drawing-IDs, exchange-gerundete Preise).
- `revision`++, volles `refresh_preview_exchange_state` + `rebuild_order_preparation` mit **Exchange-Snapshot** aus Readiness.
- Bei aktiver REAL-Session: **Transfer blockiert** (`real_session_active — SIM transfer blocked`).

### Aufgabe 2 — Stale Preview Guard
- Modul `hlm_live_preview_sync_v1.py`: Fingerprint SIM vs. Preview (`STALE` | `SYNCED`).
- Gelöschte/ersetzte `sim_drawing_id`, Preisabweichung → `PREVIEW_SIM_SYNC_STALE`.
- `live_get` / `live_validate` / `live_start` finalisieren Readiness + Re-Prepare + Sync-Check.
- **START REAL** nur bei `ready_for_start` und `sync_state == SYNCED`.

### Aufgabe 3 — Existing Long Adoption
- `resolve_action_qty`: bei `adopt_existing_long` Hedge-Sizing auf **Exchange-Long** (`0.5*adopted_long`), nicht SIM-Q0 400.
- Konflikt `existing_hedge_position` (Long+Short) unverändert.

### P1B
- REAL CR 2s LastPrice unverändert; Regression-Tests grün.

## Browser (nach Deploy-Restart)

1. **Keine REAL-Session** → „SIM → LIVE“ erneut: Preview-Preis = Chart-Linie (z. B. 0.05564).
2. Linie verschieben **ohne** erneutes Übernehmen → Readiness/Validate zeigt **STALE**; START blockiert.
3. Übernehmen + Validate → **SYNCED**, prepared_orders/start_plan frisch.
4. Variant B + Long+Short auf Exchange → weiterhin **EXCHANGE_POSITION_OR_ORDER_CONFLICT**.

## Tests

```bash
PYTHONPATH=. .venv/bin/python -m pytest \
  dashboard/research_charts/tests/test_hlm_p1c_preview_sync_v1.py \
  dashboard/research_charts/tests/test_hlm_p1a_cr_safety_v1.py \
  dashboard/research_charts/tests/test_hlm_p1b_lastprice_freshness_v1.py -q
```

## Deploy

Production lädt Code erst nach `systemctl --user restart dashboard.service` (nur nach Operator-Freigabe).

Recovery: Tag `HLM_CENTRAL_ENGINE_P1C_POST`; Rollback-Base `HLM_CENTRAL_ENGINE_P1B_POST`.