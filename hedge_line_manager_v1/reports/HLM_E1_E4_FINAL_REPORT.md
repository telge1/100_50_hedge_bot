# HLM-E1-E4-FINAL — Approved Decisions Integration & Verification

**Endstatus:** `HLM_E_FINAL_LOCAL_VERIFIED`  
**Datum (UTC):** 2026-11-30  
**Repository:** `/home/telgenbuescher/projects/spread_hlm_rebuild_dev`  
**Master-Plan SHA-256:** `98a292cd15bdea915f0753433e060b4676a6a3efbeebbdee6cf55a1caa59720d` (unverändert)

| Bestätigung | |
|-------------|--|
| Echte Exchange-Orders / Cancels | **Keine** |
| Orderausführung aktiviert | **Nein** |
| Production Port 3000 | **Unverändert** |
| Commit / Push | **Keine** |
| **EXCHANGE_VERIFICATION_PENDING** | **Ja** |
| **LIVE_FILL_PROCESSING_PENDING** | **Ja** |

**Regression:** `cd dashboard && python -m pytest research_charts/tests/test_hlm*.py -q` → **143 passed** (125 + 18 Decision-Tests).

**Hinweis Decision-Log-ID:** Im `DECISION_LOG.md` war **DL-006** bereits dem D-Worker (Architektur B) vorbehalten. Die drei **vom Auftrag als DL-006/007/008 bezeichneten Exit-Entscheidungen** sind im Log als **DL-007 / DL-008 / DL-009** erfasst (Alias-Tabelle unten).

---

## Verifikation HLM-E-DECISIONS (vorheriger Auftrag)

| Prüfpunkt | Ergebnis |
|-----------|----------|
| HLM-E-DECISIONS vollständig vor E1-E4-FINAL | **Nein** — nur E1–E4 Prepare ohne explizite DL-006/007/008-Exit-Logik |
| Nach diesem Auftrag | **Ja** — `hlm_exit_decisions_v1.py` + Integration + Tests |

---

## Entscheidungs-Matrix (Auftrag ↔ Log)

| Auftrag-ID | Fachinhalt | Decision Log |
|------------|------------|--------------|
| **DL-006** | BE überschritten + erwartetes Netto ≥ 0 → Full Market Close beider Legs | **DL-007** |
| **DL-007** | TP/SL ±1 Tick; Rest-Close nach finalem Exit | **DL-008** |
| **DL-008** | C&R Recovery / kritisch ohne Auto-Emergency | **DL-009** |

---

### DL-006 (Exit) — Full Close bei profitabler BE-Überschreitung

| Feld | Inhalt |
|------|--------|
| **Ursprünglicher Stand** | Nicht implementiert; E4 nutzte einheitliches BE für TP/SL |
| **Änderungen** | `plan_dl006_profitable_full_close` in `hlm_exit_decisions_v1.py`; Aufruf aus `plan_dynamic_be_exit_sync` bei `mark >= tradeable BE` und positivem `expected_net_pnl_at_exits` (Mark als Exit-Schätzer) |
| **Kanonisch** | `hlm_expected_exit_pnl_v1.expected_net_pnl_at_exits`, `hlm_combined_be_v1` (BE-Preis), keine neue BE-Formel |
| **Tests** | `test_dl006_*` in `test_hlm_e_decisions_v1.py` |
| **Worker** | `exit_prepare_internal.approved_decisions.DL-006` via `_publish_accounting` |
| **Status** | **LOCAL_VERIFIED** (prepare-only; Mark optional → `NOT_ARMED` ohne Mark) |

---

### DL-007 (Exit) — Tick-Offset TP/SL + Restpositions-Close

| Feld | Inhalt |
|------|--------|
| **Ursprünglicher Stand** | `tradeable_shared_be_price` für **beide** Legs gleich; kein Remainder-Close |
| **Änderungen** | `dl007_be_tick_exit_prices`; `bootstrap_be_exit_prices` liefert Long TP / Short SL getrennt; `plan_dl007_remainder_close` für finales Gegenseiten-Close (kein Partial-Hedge) |
| **Kanonisch** | `hlm_instrument_precision_v1` (tick, round), `tradeable_shared_be_price` (Zentrum), `hlm_setup_actions_v1` (Partial vs Final) |
| **Tests** | Tick-Offset, BNB/DOGE, BE zwischen Ticks, Short/Long zuerst, Partial, Doppel-Close, WS-Gate |
| **Worker / Dashboard** | `exit_sync` setzt `long_tp_price`/`short_sl_price`; Overlays unverändert über `hlm_exit_overlays_v1` (#60a5fa BE, grün TP, rot SL) |
| **Status** | **LOCAL_VERIFIED** |

---

### DL-008 (Exit) — Cancel & Replace Recovery

| Feld | Inhalt |
|------|--------|
| **Ursprünglicher Stand** | E3-State-Machine ohne Recovery-Pfad nach Replace-Fehler |
| **Änderungen** | `plan_dl008_cancel_replace_recovery`; Anbindung in `run_cancel_replace_prepare` wenn `replace_plan` fehlschlägt; `CRITICAL_SAFETY` mit `auto_emergency_execute=False` |
| **Kanonisch** | `build_e1/e2_full_*_trading_stop`, Ownership unverändert; **keine** erfundenen Retry-Timeouts |
| **Tests** | Restore, unknown exchange, critical ohne auto emergency; C&R mit invalid target |
| **Worker** | Über `exit_prepare_internal.legs.*.dl008` im Sync-JSON |
| **Status** | **LOCAL_VERIFIED** |

---

## Wiederverwendete Module (keine zweite Order-Engine)

`hlm_combined_be_v1`, `hlm_expected_exit_pnl_v1`, `hlm_instrument_precision_v1`, `hlm_exit_trading_stop_v1`, `hlm_exit_cancel_replace_v1`, `hlm_exit_sync_v1`, `hlm_exit_orders_v1`, `hlm_worker_engine_v1`, `hlm_emergency_v1` (nur Modus-Referenz bei DL-008).

**Neu:** `hlm_exit_decisions_v1.py`, `tests/test_hlm_e_decisions_v1.py`  
**Dokumentation:** `DECISION_LOG.md` DL-007–DL-009  
**Unverändert:** `MASTER_PLAN.md`, Pool/ATR/OPI/WIP.

---

## E5 — Developer Dashboard (Port 3001)

| Prüfung | Ergebnis |
|---------|----------|
| Prozess `127.0.0.1:3001` | **LISTEN** (uvicorn aktiv) |
| Authentifizierter Browser-Lauf | **`BROWSER_VERIFICATION_PENDING`** — `GET /live-charts/research` und HLM-APIs erfordern `require_auth`; in dieser Session kein gültiges Session-Cookie / kein Playwright-Lauf mit `sessions.json` ausgeführt |
| Statische/Unit-Nähe | `test_hlm_panel_ui_v1.py` + `test_hlm_dev_template_assets_v1.js` **PASS** (Panel-Template, Assets) |
| Overlay-Spezifikation (Code) | Mathematische BE `#60a5fa` dashed; Long TP oberhalb; Short SL unterhalb bei `short_open` |

### Manueller E5-Ablauf (nach Login)

1. `http://127.0.0.1:3001/live-charts/research` (oder Apache-Prefix `/developer-charts/`).
2. DOGE-Symbol → Hedge Manager Panel öffnen → blaue **COMBINED BREAK-EVEN**-Linie.
3. Long TP grün **oberhalb** BE; Short SL rot **unterhalb** BE (Tick-Offset sichtbar vs. BE).
4. TP/SL per Drag verschieben → nach simuliertem Hedge-Fill (Fixture/Dev-Ledger) automatische Rücksetzung prüfen.
5. Panel: erwarteter Long-/Short-P&L (`expected_exit_*`).
6. `GET /api/research/hlm/worker/status` → Accounting + `exit_prepare_internal` / `order_execution_disabled`.
7. Keine Live-Order-Buttons ohne Arming; Pools/Chart unverändert.

Optional: `node research_charts/tests/hlm_p6a_browser_v1.mjs --base=http://127.0.0.1:3001` mit gültiger `sessions.json`.

---

## Dev-Dashboard-Status

- **HLM_DEV_MODE** Pfad: Overlays + Dry-Exit-Orders + `exit_exchange_prepare` + `approved_decisions`.
- **Ausführungssperre:** `hlm_exit_execution_gate_v1`, Worker `assert_worker_orders_disabled`.

---

## Offene KI-003-Entscheidungen (unverändert, nicht improvisiert)

Close-Rest-Priorität, Partial TP/SL-Live-Verhalten, Timeout/Retry zwischen Cancel und Replace, Emergency-Fallback-Prioritäten — siehe `KNOWN_ISSUES.md` KI-003.

---

## Abschluss

**HLM_E_FINAL_LOCAL_VERIFIED** — DL-006/007/008 (Exit) lokal implementiert und getestet; E5 Browser ohne Auth **PENDING**; keine Exchange-Aktionen; STOP.