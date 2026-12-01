# HLM-INTEGRATION-P5B — Restore HLM Horizontal Line Context Menu

**Endstatus:** `HLM_INTEGRATION_P5B_CONTEXT_MENU_FIX_READY`

**Scope:** Integration worktree only (`spread_hlm_integration_dev`). **No** Production commit, push, or restart in dieser Phase.

**Referenzzustände (verifiziert):**

| Rolle | Worktree | HEAD | Port |
|--------|----------|------|------|
| Integration (Fix) | `spread_hlm_integration_dev` | `82bb0cf7` + uncommitted P5B | 3002 |
| Production (unverändert) | `spread_recovery_hedge_short_dev` | `606aa37b` | 3000, PID `1656134` |
| Freeze Dev | `spread_hlm_rebuild_dev` | Tag `stable-hlm-v1-simulator-browser-verified` → `b001978f` | 3001 |

---

## 1. Nachgewiesene Root Cause

### 1.1 Code-Parität vor Fix

`chart.js` in Production, Integration und Freeze-Worktree war **byte-identisch** (8803 Zeilen). Die vollständige Freeze-Menülogik (`appendHlmContextMenu`, `hlmContextTargetFromEvent`, `appendHlmSimFillMenu`) war also **bereits** in Production deployed.

Production liefert `chart.js` inkl. `Hedge-Funktion zuweisen` (HTTP 200, Strings verifiziert).

**Folge:** Fehlerursache B („Hunk nicht übernommen“) und G („veraltete Assets auf dem Server“) **ausgeschlossen** für den aktuellen Server-Stand.

### 1.2 Tatsächliche Ursache (Source-Nachweis)

**Hauptursache — Hit-Testing / Zielauswahl (Kategorie C/D, teils F):**

`hlmContextTargetFromEvent` und `hlmSimFillTargetFromEvent` nutzten `hitTestXY()`, das **zuerst** `hitTestHlmExitXY()` aufruft (`chart.js` ~5820–5823). Nach aktivem HLM-SIM erscheinen auf dem Chart zahlreiche HLM-Exit-Horizontalen (`combined_be`, `actual_long_avg`, `long_tp`, …) **ohne** `drawing_id`, aber mit `hlm_exit_kind`.

Bei Rechtsklick:

1. `hitTestXY` liefert oft eine **HLM-Exit-Overlay-ID** (oder keinen Treffer auf User-`drawing_id`).
2. `hlmContextTargetFromEvent` bricht bei `isHlmExitOverlay(p)` mit `null` ab (~6910).
3. `onChartContextMenu` zeigt nur **Preis-basierte** Einträge (`Preisalarm`, `Kopieren`) — exakt der gemeldete Browser-Befund.

**Nebenbefund — Prod-SIM-Flag nicht im iframe (Kategorie A, schwach):**

Es gab **keine** explizite `HLM_SIM_ENABLED`-Weitergabe ans Chart-iframe. Menü war nicht an `HLM_DEV_MODE` gekoppelt, aber ohne SIM-Flag auch nicht **explizit** für Prod-SIM freigeschaltet. Ergänzend: Flag vom Host → iframe für `HLM_SIM_ENABLED=1` / `HLM_DEV_MODE` off.

### 1.3 Ausgeschlossen

| Hypothese | Befund |
|-----------|--------|
| A: Nur `HLM_DEV_MODE` | Kein Dev-Guard in `chart.js` vor Fix |
| E: Ownership blockiert unassigned hlines | Server `assign_hedge_action` akzeptiert normale `hline` |
| HLM Live Execution | Unverändert gesperrt |
| Pool / Accounting / Manual Sim Lab | Unverändert |

---

## 2. Vergleich mit Freeze (`b001978f`)

| Aspekt | Freeze | P5B-Fix |
|--------|--------|---------|
| Menü-Labels, Aktionen, Farben | `hlmCtxBtn`, `HLM_CTX_COLORS`, `Hedge-Funktion zuweisen` | **Unverändert** |
| Simulate Fill | `appendHlmSimFillMenu`, `data-act="hlm-sim-fill"` | **Unverändert** |
| Hit-Testing | `hitTestXY` + `isHlmExitOverlay` → null | **`pickUserHlineAtXY`** priorisiert User-`hline` |
| SIM-Gate | implizit (Dev immer an) | `__HLM_SIM_ENABLED` vom Host |
| Bridge | `on_hlm_hedge_assign` / `on_hlm_sim_fill` | **Unverändert** |

Keine zweite Menü-Implementierung; gleiche Freeze-Aktionsmenge.

---

## 3. Minimaler Fix

1. **`pickUserHlineAtXY`** — scannt `overlayRegistry` nur für User-`hline` mit `drawing_id`, ohne `hitTestHlmExitXY`-Vorlauf, etwas großzügigere vertikale Toleranz für Kontextmenü.
2. **`hlmContextTargetFromEvent` / `hlmSimFillTargetFromEvent`** — nutzen Pick-Logik; Sim-Fill behält `hitTestXY` für `long_tp` / `long_limit_prepared` (Exit-Overlays).
3. **`hlmSimContextMenusEnabled()`** — Menü nur wenn `window.__HLM_SIM_ENABLED !== false`.
4. **Host:** `api.py` → `hlm_sim_enabled`; Template → `window.__RESEARCH_HLM_SIM_ENABLED`; `attachBridge` → `win.__HLM_SIM_ENABLED`.
5. **Cache-Buster** — siehe §4.

---

## 4. Geänderte Dateien und Funktionen

| Datei | Funktion / Änderung |
|-------|---------------------|
| `dashboard/static/research_trp/chart.js` | `pickUserHlineAtXY`, `hlmSimContextMenusEnabled`, `hlmContextTargetFromEvent`, `hlmSimFillTargetFromEvent`, `onChartContextMenu` |
| `dashboard/static/research_trp/pane.html` | `chart.js?v=hlm-p5b-ctx-menu-v1` |
| `dashboard/static/js/research/research_charts.js` | `ASSET_V=research-hlm-p5b-ctx-v1`, `win.__HLM_SIM_ENABLED` in `attachBridge` |
| `dashboard/templates/research_charts.html` | `__RESEARCH_HLM_SIM_ENABLED`, `research_charts.js?v=research-hlm-p5b-ctx-v1` |
| `dashboard/research_charts/api.py` | Template-Context `hlm_sim_enabled` |
| `dashboard/research_charts/tests/test_hlm_context_menu_production_v1.py` | **neu** |

**Diff-Stat (uncommitted):** 5 geänderte + 1 neue Testdatei, **+78 / −21** Zeilen (ohne Report).

---

## 5. Kontextmenü-Zuweisung

Unveränderte Freeze-Aktionen über `appendHlmContextMenu`:

- Hedge Open 50 %, Close 25 % ↑/↓, Close Rest ↑/↓, Re-Hedge 50 %, Combined Take Profit, Emergency Exit
- Hedge-Funktion entfernen, Linie löschen  
- Preisalarm / Preis kopieren bleiben darunter

Server: `POST /api/research/hlm/hedge/assign` mit Ownership `owner: HLM_SIM` — **kein** MLB/MSB-Write.

---

## 6. Simulate-Fill-Funktion

`appendHlmSimFillMenu` unverändert; Fallback-Pick für zugewiesene User-hlines wenn `hitTestXY` auf Exit-Overlay zeigt.

---

## 7. Single / Multi

Fix liegt im **TRP-iframe** (`chart.js`); `attachBridge` pro Pane. Symbolbinding weiter über `paneSymbol` / `hlmFocusSymbol()` im Host — **keine** Änderung an Multi-Architektur.

**Browser:** Single/Multi weiterhin **Benutzer-Verifikation** nach Prod-Deploy.

---

## 8. Symbol-Isolation

Unverändert; bestehende Tests (`test_symbol_isolation_*`) unverändert grün.

---

## 9. Ownership Safety

Keine Änderung an `hlm_drawing_ownership_v1`, Exit-Gates oder Exchange-Writes. Nur Client-Hit-Testing + SIM-Flag-Propagation.

---

## 10. Regressionsergebnisse

Integration worktree (`HLM_SIM_ENABLED=1`, `HLM_DEV_MODE` off, isoliertes `HLM_SIM_USER_DATA_DIR=/tmp/...`):

| Suite | Ergebnis |
|-------|----------|
| P5B neue Tests + delete_context + hedge + p3_sim + f0d | **29 passed** |
| Vollständig `test_hlm_*.py` | **175 passed, 2 failed** (bekannte Dev-only: nginx snippet, dash_path_shim) |
| Golden / Manual Sim / Assign (Stichprobe) | inkludiert in obige Läufe |

**Keine** Tests abgeschwächt. **Kein** F0F/F0G.

---

## 11. Exchange Write Count

**0** — nur Frontend + Template-Flag; keine neuen Write-Pfade.

---

## 12. Production-Deployment-Plan (nach Freigabe)

1. Regression Gate + Pre-Deploy Checkpoint auf `606aa37b` (oder dann aktuellem HEAD).
2. Cherry-pick / Merge P5B-Commit aus Integration nach `feature/ema-touch-structure-v2`.
3. Push gemäß Freigabe.
4. **Dashboard-Restart** (siehe §13) — Template + `api.py` benötigen Prozess-Neustart.
5. Hartes Browser-Reload Single + Multi: horizontale Linie → Rechtsklick → HLM-Zuweisung → Simulate Fill.
6. **Nicht** anfassen: laufende Prod-Sim-Ledger `hlm_sim_prod_v1/`, `drawings.json` des Benutzers.

**Rollback:** Git auf `606aa37b`; Restart; Cache-Buster zurück.

---

## 13. Restart erforderlich

| Komponente | JA/NEIN |
|------------|---------|
| Nur statisches `chart.js` (ohne Template) | **NEIN** (Hard-Refresh iframe reicht theoretisch) |
| **Gesamtes P5B-Paket** (Template + `api.py` + Host-JS) | **JA** — `dashboard.service` Restart nötig, damit `hlm_sim_enabled` gerendert und Host-JS geladen wird |
| Trading-Worker / Collector | **NEIN** |

**Empfehlung für Prod-Rollout:** **JA** (ein kontrollierter Dashboard-Restart).

---

## 14. Benutzer-Hinweis (aktueller Prod ohne P5B)

Bis zum Deploy: Rechtsklick **direkt auf die gezeichnete Linie** (nicht nur auf Preisnähe); bei vielen HLM-Exit-Linien kann das Menü ohne P5B-Fix ausbleiben — konsistent mit Root Cause §1.2.

---

**STOP** — Warten auf Deployment-Freigabe. Kein Commit/Push in P5B ausgeführt.