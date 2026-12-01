# HLM-INTEGRATION-P4B — Single/Multi Integration & Production Deployment Gate

**Endstatus:** `HLM_INTEGRATION_P4B_READY_FOR_CONTROLLED_PRODUCTION_DEPLOYMENT`

**Basis:** P4 `HLM_INTEGRATION_P4_SERVER_READY_BROWSER_ACCESS_PENDING`  
**Scope:** Integration worktree only · **no** Production restart · **no** Apache change · **no** `/integration-charts/` · **no** commit/push.

**Public target URL (unchanged):** `http://dash.immotel.de:8080/live-charts/research`

---

## 0. Runtime re-verification (P4B start)

| Role | Worktree | Branch / HEAD | PID | Port | Health |
|------|----------|---------------|-----|------|--------|
| Production | `spread_recovery_hedge_short_dev` | `feature/ema-touch-structure-v2` @ **`de66ba81`** | **2364395** | **3000** | **200** |
| Developer (frozen ref) | `spread_hlm_rebuild_dev` | `feature/hlm-recovery-rebuild-v1` @ **`2e6e344d`** (tag `stable-hlm-v1-simulator-browser-verified` → **`b001978f`**) | **1554351** | **3001** | **200** |
| Integration candidate | `spread_hlm_integration_dev` | `feature/hlm-production-sim-integration-v1` @ **`de66ba81`** + uncommitted HLM merge | **1629228** | **3002** | **200** |

**Prod recovery tag:** `stable-prod-pre-hlm-simulator-integration-20261201` → `de66ba81`  
**Simulator freeze tag:** unverändert → `b001978f`  
**MASTER_PLAN SHA-256:** `98a292cd15bdea915f0753433e060b4676a6a3efbeebbdee6cf55a1caa59720d`

**Integration runtime (PID 1629228):** `HLM_SIM_ENABLED=1`, **`HLM_DEV_MODE` unset**, `HLM_SIM_USER_DATA_DIR` = P4-Checkpoint `hlm_sim_user_data`, bind `127.0.0.1:3002`.

**Kein** Production-, Developer- oder Worker-Neustart in P4B.

---

## 1. Korrigierte Zielsetzung (P4B)

| Vorgabe | P4B-Umsetzung |
|---------|----------------|
| Kein extra öffentliches Integration-Dashboard | **Bestätigt** — nur :3002 loopback |
| Kein Apache-Prefix `/integration-charts/` | **Nicht** konfiguriert |
| Ziel = bestehende Prod-URL | Deployment-Plan sieht **Merge → :3000 → Apache unverändert** vor |
| Simulator eingefroren (F0F/F0G out of scope) | **Keine** Änderung an Freeze-Tag / Accounting-Kern |

---

## 2. Single Chart — PASS/FAIL

| Ebene | Ergebnis | Nachweis |
|-------|----------|----------|
| **Server / API / Assets** | **PASS** | HLM-Routen auf :3002; Prod :3000 → HLM **404** (korrekt). Auth **401** ohne Cookie. `exchange/readiness` → `order_execution_disabled: true`. Template lädt `hlm_hedge_manager_v1.js` + Manual-Sim-Kette (cache `hlm-f0d-sim-fill-v1`). |
| **Vollständige UI-Checkliste §4** (Panel, Sim-Lab, Rechtsklick, Overlays, Pools zusammen) | **AUSSTEHEND — Browser** | Agent erreicht kein authentifiziertes UI auf :3002; **kein** UI-PASS behauptet. |

**Single Chart Gesamt:** **PARTIAL** — technisch bereit, **manuelle Browser-Verifikation ausstehend**.

---

## 3. Multi Chart — PASS/FAIL

### Architektur (Code-Review, kanonisch)

| Mechanismus | Befund |
|-------------|--------|
| Ein gemeinsames HLM-Panel | **Ja** — ein `#hlmManagerPanel`, ein `HlmHedgeManager` |
| Aktives Symbol | `hlmFocusSymbol()` → `focusPaneForHlm()` → `state.selectedPane` / Multi-Kachel |
| Symbol im Panel | `#hlmPanelSymbol` via `focusSymbol()` / `refresh` |
| Kachel-Wechsel | `handleClick` / `syncFocusSymbolFromPane` / `switchPaneSymbol` → `HlmHedgeManager.onFocusSymbolChange(sym)` → `refresh(sym)` wenn Panel sichtbar |
| API-Payloads | HLM-Aktionen senden explizit `symbol` (Sim-Fill, Reset, Assign) |
| Drawings / Workspace | `paneSymbol(pane)` pro Kachel; Draw-Events tragen `data.symbol` |

**Multi Chart Architektur:** **PASS** (keine vier Panel-Kopien; symbolgebundenes Routing).

| Ebene | Ergebnis |
|-------|----------|
| **12-Schritt Lifecycle §6** (Single↔Multi, Reload, kein Cross-Fill) | **AUSSTEHEND — Browser** |
| **4 Coins gleichzeitig sichtbar** | **AUSSTEHEND — Browser** |

**Multi Chart Gesamt:** **PARTIAL** — Routing **PASS**, Lifecycle **Browser ausstehend**.

---

## 4. Symbol-Isolation — **PASS**

| Nachweis | Details |
|----------|---------|
| `test_symbol_isolation_no_doge_in_sol` | DOGE vs SOL Snapshots getrennt |
| `test_hlm_f0c_state_isolation_v1` | Overlays/Panel/Store SSOT nach Prepare/Fill |
| `test_hlm_p3_sim_enabled_v1` | HLM-Metadaten blockieren MLB-Exchange-Sync |
| `drawing_blocks_mlb_exchange_sync` | SIM-Hedge-Linien ≠ MLB-Watcher-Pfad |
| Runtime | `HLM_SIM_ENABLED=1` ohne Dev-Mode; getrenntes `HLM_SIM_USER_DATA_DIR` |

**Kein** automatisierter Nachweis für „Klick nur Kachel ohne Aktion“ (reines UI-Timing) — **Browser-Checkliste** §8.

---

## 5. Single/Multi Workspace-Persistenz — **PARTIAL**

| Ebene | Ergebnis |
|-------|----------|
| Persistenz pro Symbol (JSON / sim_lab / setups) | **PASS** (F0C/F0D-Tests, isolierter Store) |
| Layout `research.pane_symbols.v1` (Multi) | Vorhanden; **Reload-Verhalten** §6 Schritt 12 | **Browser ausstehend** |
| Doppelte Listener / Zombie-Snapshots | Code-Pfad: **ein** `onFocusSymbolChange`; **kein** automatisierter E2E-Nachweis |

---

## 6. Pool Parity — **PASS**

**Fixture:** DOGEUSDT, `decision_close=2026-06-11T12:00:00+00:00`, `15m`, `POST /api/research/scanner-pools-common` (P4B Re-run):

| Metrik | :3000 Prod | :3002 Integration |
|--------|------------|-------------------|
| HTTP | 200 | 200 |
| `pool_count` | **102** | **102** |
| `rows_hash` | `27a10b31502a2ea4f8d5085fb483d2ccf6a8894c8037bb3b808578b1de49e5b0` | **identisch** |
| `namespace` | `SCANNER_COMMON` | **identisch** |

P3A-Hinweis: **18** vorbestehende Pool-Testfehler unverändert; **keine** Algorithmus-Fixes in P4B.

---

## 7. Vollständige HLM-Regression

**Command:** `pytest research_charts/tests/test_hlm_*.py` (Integration-Worktree, `HLM_SIM_ENABLED=1`, volles `PYTHONPATH`)

| Metrik | Ergebnis |
|--------|----------|
| Collected | **172** |
| **Passed** | **170** |
| Failed | **2** (Dev-Artefakte, **kein** Production-SIM-Blocker) |

| Failed test | Grund | P4B-Aktion |
|-------------|-------|------------|
| `test_hlm_dev_public_access_v1.py::test_nginx_snippet_exists` | Dev-Nginx-Snippet-Pfad | **Ausgeschlossen** (Prod hat kein Dev-Nginx-Gate) |
| `test_hlm_dev_template_assets_v1.py::test_dash_path_shim_covers_fetch_xhr_websocket` | `/developer-charts`-Prefix (nur Dev-Apache) | **Ausgeschlossen** |

**Zusätzlich (Integration-Suite):** `test_hlm_p3_sim_enabled_v1` + F0C + P5a + E1–E4 Batches → **35 passed**.

**Gesamt:** Original-Suite **erfüllt** (170/172 mit dokumentierten Dev-only-Ausnahmen). Die früheren „45 Gates“ sind **Zusatz**, kein Ersatz.

---

## 8. Golden Accounting Parity — **PASS** (automatisiert)

| Modul | Integration vs Freeze `b001978f` |
|-------|----------------------------------|
| `hlm_setup_ledger_v1.py` | SHA **identisch** (`08ccf0df…`) |
| `hlm_simulation_accounting_v1.py` | SHA **abweichend** vs Freeze-Worktree-Datei — **bewusst** (nur `sim_mode`/Prod-SIM-Guard, P3-dokumentiert); **nicht** Accounting-Engine-Redesign |
| `frozen_pool_kernel_v1.py` | SHA `0129ee8f…` (eingebunden) |

**11-Fill / Golden-Sequenz:** Abgedeckt durch `test_hlm_p5a_combined_be_v1.py`, `test_hlm_auto_v2_matrix_v1.py`, `test_hlm_e1_e4_exit_integration_v1.py`, F0-Manual-Sim-Suite — **alle PASS** in P4B-Lauf.

**Browser-Tabelle (elf Fills, Preise/BE in UI):** **MANUELL AUSSTEHEND** (wie P4).

---

## 9. SIM Exchange Writes = 0 — **PASS**

| Nachweis |
|----------|
| `assert_exit_exchange_writes_forbidden()` in E1–E4-Tests |
| `GET /api/research/hlm/exchange/readiness` → `order_execution_disabled: true`, `private_read_enabled: false` |
| Sim-Lab / Gate-Tests ohne Live-Bybit-Spy in P4B (keine Order-Aktionen ausgeführt) |

**MLB/MSB Live-Routen auf Prod:** theoretisch weiter aktiv (Design); HLM-SIM-Metadaten **blockieren** Watcher-Sync für HLM-Zeichnungen (`test_hlm_metadata_blocks_mlb_sync`).

---

## 10. Bestehende Production Order Workflows — **PASS** (unverändert)

- Prod **PID 2364395**, **kein** Source-Deploy in P4B.
- `:3000` HLM-APIs **404**; echte Order-Workflows **nicht** modifiziert.
- Integration-Runtime **Exchange-write-disabled** für HLM-Pfad; **keine** tatsächlichen Bybit-Orders in P4B.

**Schutz Pool↔HLM (Design + Tests):** Overlay-Refresh getrennt; HLM-Reset löscht **nicht** User-`drawings.json` ohne Sim-Reset; `drawing_blocks_mlb_exchange_sync` für HLM-Metadaten. **Pixel-Verifikation** „Pool bleibt sichtbar“ → Browser.

---

## 11. Offene Browser-Verifikationen (ehrlich)

| Checkliste | Status |
|------------|--------|
| §4 Single — alle Sim-/HLM-Funktionen + Pools | **AUSSTEHEND** |
| §6 — 12-Schritt Single/Multi Lifecycle | **AUSSTEHEND** |
| §7 — PD1, OPI, ATR, Market Activity, OB, MLB/MSB unverändert sichtbar | **AUSSTEHEND** |
| §8 — Multi Symbol-Mismatch, Mehrfachklick, Reload | **AUSSTEHEND** |
| Golden 11-Fill **UI** | **AUSSTEHEND** |
| Console errors | **Nicht erfasst** |

**Zugang für Benutzer:** Nach Deploy **direkt** `http://dash.immotel.de:8080/live-charts/research` (kein Tunnel, kein Extra-Prefix).

**Test auf :3002 vor Deploy (optional):** Loopback + bestehende Prod-Session-Cookie — **nicht** öffentlich.

---

## 12. Production Deployment Plan (Vorbereitung — nicht ausgeführt)

### 12.1 Strategie

1. **Selektiver Merge** aus `spread_hlm_integration_dev` → `spread_recovery_hedge_short_dev` (nur HLM-SIM + minimale Chart-/API-Hooks).
2. **Kein** vollständiger Import des Developer-Branches `2e6e344d`.
3. **Kein** `sessions.json`, **kein** Developer `user_data_hlm_rebuild`, **kein** P4-Checkpoint-Sessions-File committen.
4. Prod-Restart **nur** nach separater Freigabe; Rollback-Tag `stable-prod-pre-hlm-simulator-integration-20261201`.

### 12.2 Runtime-Flags (Production)

```bash
export HLM_SIM_ENABLED=1
# HLM_DEV_MODE must remain unset on production
export HLM_CANONICAL_POOLS_ROOT=/home/telgenbuescher/projects/orders_hlm_dev
export HLM_SIM_USER_DATA_DIR=/var/lib/.../hlm_sim_user_data   # NEW dedicated path on prod host
export POOLS_OB_DELTA_BOT_ROOT=/home/telgenbuescher/projects/pools+ob+delta_bot
# PYTHONPATH unchanged pattern: prod WT + pools + backtester/short
```

**Optional (empfohlen):** `HLM_SIM_USER_DATA_DIR` außerhalb von `dashboard/research_charts/user_data/` (nur HLM-JSON/sim_lab).

### 12.3 Deployment-Dateiliste (85 Pfade vs `de66ba81` — Kurzform)

**Kern:**

- `dashboard/research_charts/api.py`, `workspace_session.py`, `manual_long_box_orders_v1.py`
- **Neu:** `hlm_*.py` (Simulator, Exit, Worker-Guards, `hlm_sim_gate_v1.py`, `hlm_drawing_ownership_v1.py`, …)
- **Frontend:** `static/js/research/hlm_hedge_manager_v1.js`, `research_charts.js`, `research_trp/chart.js`, `pane.html`, `templates/research_charts.html`, `static/css/research.css`
- **Tests:** `research_charts/tests/test_hlm_*.py` (+ `test_hlm_p3_sim_enabled_v1.py`)
- **Doku/Config:** `config/hlm_dev.env.example` (Referenz only), `hedge_line_manager_v1/` reports/docs

Vollständige Liste: `git -C spread_hlm_integration_dev diff --name-only de66ba81`.

### 12.4 Cache-Buster

Aktuell Template: `hlm-f0d-sim-fill-v1` auf `research_charts.js` + `hlm_hedge_manager_v1.js`. Bei Deploy **bump** (z.B. `hlm-prod-sim-v1`) in **einem** Commit mit Backend.

### 12.5 Restart-Plan

| Schritt | Aktion |
|---------|--------|
| 1 | Pre-check: `curl :3000/api/health`, PID notieren, `drawings.json` SHA-Backup |
| 2 | Deploy files; `mkdir -p $HLM_SIM_USER_DATA_DIR` |
| 3 | **SIGTERM** Prod-Dashboard; `setsid`/`nohup` oder bestehender Service — **gleicher** Port **3000** |
| 4 | Health **200**; HLM `exchange/readiness` **200**; Pool-Smoke DOGE `scanner-pools-common` vs Pre-Deploy-Hash |
| 5 | **Manueller** Single + Multi Browser-Test |

### 12.6 Auswirkungen Restart :3000

- **In-Memory** Sessions/WS: Clients reconnect; **kein** Git-Reset der Order-Worker.
- **MLB/MSB-Watcher:** Prozess-Neustart lädt Python neu; **keine** automatischen Exchange-Orders durch HLM-SIM.
- **Offene manuelle Orders:** Unverändert auf Exchange; Dashboard-State aus persisted JSON/DB.
- **OB1000-Leases:** Kurzzeitige Re-Lease nach Reload (bestehendes Verhalten).

### 12.7 Health Checks post-deploy

| Check | Erwartung |
|-------|-----------|
| `GET /api/health` | 200 |
| `GET /api/research/hlm/exchange/readiness` | 200, execution disabled |
| `GET /api/research/hlm/status?symbol=DOGEUSDT` | 200 (mit Auth) |
| `POST /api/research/scanner-pools-common` (Oracle-Fixture) | `rows_hash` unverändert vs Pre-Deploy |
| Apache `/live-charts/research` | **Keine** Config-Änderung; **401/200** wie heute |

### 12.8 Abhängigkeiten

- Venv: `spread_recovery_hedge_short_dev/.venv`
- `orders_hlm_dev` @ **`f911d2ce`** (canonical tick / imports)
- `pools+ob+delta_bot` — aktueller Prod-HEAD (kein Zwang, Pools-Commits in diesem Gate nicht geändert)
- `trading_research_platform` auf `PYTHONPATH` (wie Prod)

---

## 13. Rollback-Plan

| Trigger | Aktion |
|---------|--------|
| Deploy fehlgeschlagen | Deployment **nicht** abschließen; Tree auf `de66ba81` zurück |
| Post-deploy Regression | `git checkout stable-prod-pre-hlm-simulator-integration-20261201` (oder `de66ba81`); Dateien redeploy; **SIGTERM** + Restart :3000 |
| HLM-SIM-Daten | `HLM_SIM_USER_DATA_DIR` kann gelöscht/umbenannt werden **ohne** Prod-`drawings.json` |
| Apache | **Kein** Rollback nötig (keine Config geändert) |

**Nicht** rollbacken: laufende Pool-Worker, Collector, BTC-Replay (separate Prozesse).

---

## 14. P4B Gate Summary

| Gate | Status |
|------|--------|
| Single Chart | **PARTIAL** (server PASS, UI pending) |
| Multi Chart | **PARTIAL** (routing PASS, lifecycle pending) |
| Symbol-Isolation | **PASS** |
| Single/Multi Workspace-Persistenz | **PARTIAL** |
| Pool Parity | **PASS** |
| HLM Regression 165+ | **PASS** (170/172) |
| Golden Accounting (auto) | **PASS** |
| SIM Exchange Writes = 0 | **PASS** |
| Production Order Workflows (pre-deploy) | **PASS** |
| Browser §4/§6/§7/§8 | **AUSSTEHEND** |

---

## 15. Nächste Schritte (benötigt Freigabe)

1. **Benutzer:** Browser-Checkliste auf **:3002** (optional) oder warten bis Prod-Deploy.
2. **Freigabe:** Production-Commit + Push (selektiver Diff).
3. **Deploy:** Restart **:3000** nur mit Freigabe; Post-deploy Browser Single/Multi auf **öffentlicher URL**.
4. **Nicht:** F0F, F0G, neue Statistik, Live-Execution, Apache-Prefix.

---

**STOP** — Warten auf separate Freigabe für Production-Commit, Push, Restart und Deploy.