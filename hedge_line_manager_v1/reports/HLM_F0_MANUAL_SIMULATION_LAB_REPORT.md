# HLM-F0 — Manual Fill Simulation Lab

**Endstatus:** `HLM_F0_MANUAL_SIMULATION_READY`  
**Datum (UTC):** 2026-11-30  
**Master-Plan SHA-256:** `98a292cd15bdea915f0753433e060b4676a6a3efbeebbdee6cf55a1caa59720d` (unverändert)

| Bestätigung | |
|-------------|--|
| Echtgeldorders / Cancels | **Keine** |
| Live-Orderausführung aktiviert | **Nein** |
| Production Port 3000 | **Unverändert** |
| Commit / Push | **Keine** |
| **EXCHANGE_VERIFICATION_PENDING** | **Ja** |
| **LIVE_FILL_PROCESSING_PENDING** | **Ja** |

**Regression:** `cd dashboard && python -m pytest research_charts/tests/test_hlm*.py -q` → **155 passed** (143 + 12 F0).

---

## Geänderte / neue Module

| Modul | Rolle |
|-------|--------|
| `hlm_manual_sim_lab_v1.py` | Isolierter SIM-Store, Fill-Ingest, Ledger-Replay, History, Order-Intent-Log |
| `hlm_manual_sim_service_v1.py` | API/Session-Brücke, Linien-Status `SIM_FILLED` |
| `hlm_sim_overlays_v1.py` | Actual Long/Short Avg-Linien (SIM) |
| `hlm_hedge_schema_v1.py` | `main_long_open`, `SIM_FILLED` |
| `hlm_simulation_accounting_v1.py` / `hlm_position_simulation_v1.py` | Manual-Lab-Ledger vor Szenario-Fixtures |
| `hlm_exit_service_v1.py` | DL-007 Bootstrap für Exit-State |
| `hlm_hedge_service_v1.py` | `manual_sim_lab` im Status |
| `api.py` | `/api/research/hlm/sim/*` |
| `research_charts.html` / `hlm_hedge_manager_v1.js` | Entry-UI, History, `HlmSimLab.simulateLineFill` |
| `tests/test_hlm_f0_manual_sim_v1.py` | Fixture-Cycle + Isolation |

**Decision Log:** DL-010 (Simulation Lab), DL-011 (Market/Limit Entry UI).

---

## Call-Chain manueller Simulations-Fill

```
UI Simulate Fill / Panel Entry
  → POST /api/research/hlm/sim/line/fill | entry/fill
  → hlm_manual_sim_service_v1.sim_line_fill
  → hlm_manual_sim_lab_v1.ingest_manual_sim_fill
       → resolve_canonical_qty (hlm_hedge_targets_v1)
       → validate_line_simulation
       → HlmSetupFill (synth exec/order id, data_source=SIMULATION)
       → replay_ledger / apply_fill (hlm_setup_ledger_v1)  [gleicher Endzustand wie Worker-Ledger]
       → _snapshot_from_accounting (hlm_position_model_v1)
       → compute_combined_be (hlm_combined_be_v1)
       → plan_dynamic_be_exit_sync (hlm_exit_sync_v1 + hlm_exit_decisions_v1)
  → hlm_hedge_service_v1.hlm_status → sync_exit_levels → enrich_status_with_exit_orders (SIM dry)
  → Chart-Overlays (BE + TP/SL + avg entries)
```

**Kein** `hlm_exit_execution_gate` Bypass, **kein** Worker-Write, **kein** Exchange-Adapter-Submit.

---

## Simulation-Isolation

- **sim_setup_id:** `{chart_setup_id}-manual-sim`
- **Persistenz:** `{HLM_DEV_USER_DATA_DIR}/sim_lab/{SYMBOL}_{sim_setup_id}.json`
- **Kennzeichnung:** `SIMULATED`, `data_source=SIMULATION`, `not_live_filled=true`
- Trennung: Manual-Lab-Fills nur wenn Ledger nicht leer; sonst bestehende Dev-Szenarien A–G

---

## Test-Fixture (DOGE, lokal)

| Schritt | Preis | Erwartung Short (Kern) |
|---------|-------|-------------------------|
| Long 10000 | 0.06000 | — |
| Hedge 50% | 0.05800 | 5000 |
| Close 25pp | 0.05600 | 2500 |
| Re-Hedge | 0.05489 | 5000 |
| Close 25pp | 0.05600 | 2500 |
| Re-Hedge | 0.05489 | 5000 |

Nach jedem Schritt: Long-Ø unverändert bei Short-Aktionen; Short-Ø gewichtet; Gebühren 0,00055 Notional; Combined BE + DL-007 TP/SL.

**KI-003:** `hedge_close_rest` → **BLOCKED** (kein Close-Rest improvisiert).

---

## UI (Developer Dashboard :3001)

- **Manual Simulation Lab** im Hedge Manager: Market/Limit, Qty, Preis, Notional/Fee-Schätzung, Prepare / Simulate Entry / Cancel / Reset, History-Liste.
- **API:** `GET sim/status`, `POST sim/entry/prepare|fill|cancel`, `POST sim/line/fill`, `POST sim/reset`.
- **Linien-Kontextmenü:** `window.HlmSimLab.simulateLineFill(drawingId, opts)` — Einbindung in TRP-Menü über bestehende Drawing-IDs (Browser-Verifikation manuell).

---

## Chart-Linien

| Linie | Quelle |
|-------|--------|
| Combined BE (blau gestrichelt) | `hlm_exit_overlays_v1` |
| Long TP / Short SL (±1 Tick) | `bootstrap_be_exit_prices` / exit sync |
| Actual Long Avg (grün) | `hlm_sim_overlays_v1` |
| Actual Short Avg (pink) | `hlm_sim_overlays_v1` |
| Effective Long BE (dotted, optional) | Ledger + `compute_combined_be` |

---

## Offen / Browser

- **E5:** Authentifizierter Lauf + Kontextmenü-Einträge „Simulate Fill“ im Chart noch vom Nutzer im Browser zu bestätigen (`BROWSER_VERIFICATION_PENDING` für vollständigen E2E).
- **Exchange-Verifikation:** unverändert pending.
- **Worker-Pfad:** Isolierter Worker unverändert; SIM ausschließlich Dashboard-Dev-Lab.

### Manueller Browser-Test (nach Login)

1. Port **3001** → Research Chart DOGE.
2. Hedge Manager → Simulation Lab: Long 10000 @ 0.06 Prepare + Simulate Entry Fill.
3. Aktionslinien (Hedge Open, Close 25%, …) zeichnen → Rechtsklick/`HlmSimLab.simulateLineFill` oder API.
4. BE/TP/SL-Linien und Panel-Accounting nach jedem Fill prüfen.
5. Reset mit Bestätigung.

---

**STOP.** Keine Live-Orders. Keine Aktivierung der Orderausführung.