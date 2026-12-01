# HLM-INTEGRATION-P4 — Isolated Browser Verification Report

**Status:** `HLM_INTEGRATION_P4_SERVER_READY_BROWSER_ACCESS_PENDING`

**Checkpoint:** `hedge_line_manager_v1/reports/recovery_checkpoints/hlm_integration_p4_20261201T090639Z`

**Basis:** P3A `HLM_INTEGRATION_P3A_POOL_PARITY_VERIFIED_READY_FOR_P4`  
**MASTER_PLAN SHA-256:** `98a292cd15bdea915f0753433e060b4676a6a3efbeebbdee6cf55a1caa59720d` (15732 B, unverändert)

---

## Executive Summary

Der **Integration Candidate** läuft auf **127.0.0.1:3002** mit `HLM_SIM_ENABLED=1` (ohne `HLM_DEV_MODE`). Preflight-Safety-Gates (HLM-Regression, Accounting-Hashes, Pool-A/B aus P3A) sind bestanden. **Lesende Pool-API-Parity** DOGEUSDT (historisches Oracle-Fixture) zwischen Production **:3000** und P4 **:3002** ist **byte-identisch** (`rows_hash`, `pool_count`).

**Kein öffentlicher Browser-Zugang** eingerichtet (Apache **nicht** geändert, Port **nicht** öffentlich exponiert). Cursor-Browser erreicht Server-`127.0.0.1` nicht → **manuelle Browser-Verifikation durch den Benutzer ausstehend** (SSH-Tunnel oder freigegebener Apache-Prefix).

**Keine Production-/Developer-Neustarts.** Prod/Dev-PIDs unverändert.

---

## 1. Integration Candidate PID & Port

| Feld | Wert |
|---|---|
| **PID** | **1629228** (nach Session-Seed-Neustart; vorher 1628545) |
| **PPID** | 1 (detached `nohup`) |
| **Port** | **3002** |
| **Bind** | **127.0.0.1 only** (`ss -tlnp`) |
| **CWD** | `/home/telgenbuescher/projects/spread_hlm_integration_dev/dashboard` |
| **Log** | `.../hlm_integration_p4_20261201T090639Z/integration_server_3002.nohup.log` |

**Stop (nur P4):** `recovery_checkpoints/hlm_integration_p4_20261201T090639Z/stop_integration_p4_3002.sh`

---

## 2. Startbefehl

Launcher (nicht-destruktiv, außerhalb des App-Sources):

```bash
hedge_line_manager_v1/reports/recovery_checkpoints/hlm_integration_p4_20261201T090639Z/start_integration_p4_3002.sh
```

Intern:

```bash
cd /home/telgenbuescher/projects/spread_hlm_integration_dev/dashboard
/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/.venv/bin/python -m uvicorn app:app \
  --host 127.0.0.1 --port 3002 --log-level info --access-log
```

**Hinweis:** Erster Start scheiterte ohne vollständiges `PYTHONPATH` (`pool_pattern`); korrigiert analog Production (siehe §4).

---

## 3. Runtime Guards (sanitized)

| Variable | Zweck |
|---|---|
| `HLM_SIM_ENABLED=1` | Simulator + HLM-API aktiv |
| `HLM_DEV_MODE` | **unset** |
| `POOLS_OB_DELTA_BOT_ROOT` | `/home/telgenbuescher/projects/pools+ob+delta_bot` |
| `HLM_CANONICAL_POOLS_ROOT` | `/home/telgenbuescher/projects/orders_hlm_dev` (`f911d2ce`) |
| `HLM_SIM_USER_DATA_DIR` | Checkpoint `.../hlm_sim_user_data` (isoliert) |
| `DASHBOARD_PORT` | `3002` |
| `PYTHONPATH` | `$WT:$ROOT:$POOLS:$POOLS/backtester/short` |

Vollständige Maskierung: `recovery_checkpoints/.../sanitized_runtime_env.txt`

---

## 4. Health Checks

| Check | Ergebnis |
|---|---|
| `GET http://127.0.0.1:3002/api/health` | **200**, `status: healthy` |
| `GET /static/research_trp/pane.html` | **200** |
| `GET /live-charts/research` (ohne Session) | **401** (Auth aktiv) |
| Production :3000 / Developer :3001 health | **200** (PIDs **2364395**, **1554351** unverändert) |

**HLM SIM API (mit Session-Cookie, siehe §9):**

- `GET /api/research/hlm/status?symbol=DOGEUSDT` → **200**, `success: true`
- `GET /api/research/hlm/exchange/readiness` → **200**, `order_execution_disabled: true`, `private_read_enabled: false`

Production :3000: `GET /api/research/hlm/status` → **404** (erwartet, kein SIM dort).

---

## 5. Pool Root & Canonical Imports

| Rolle | Pfad |
|---|---|
| Production pools (Rendering/PD1) | `/home/telgenbuescher/projects/pools+ob+delta_bot` |
| HLM canonical tick | `/home/telgenbuescher/projects/orders_hlm_dev` @ `f911d2ce` |
| HLM JSON / sim lab | `.../hlm_sim_user_data/` (nur P4) |

**SHA-256 (unverändert vs. P3A):**

- `hlm_setup_ledger_v1.py` → `08ccf0df…` (Freeze-identisch)
- `frozen_pool_kernel_v1.py` → `0129ee8f…`
- `hlm_simulation_accounting_v1.py` → `37f51108…` (nur `sim_mode`-Guard vs. Freeze)

---

## 6. Isolierte User-Data-Stores

| Store | Pfad | Production-Zugriff |
|---|---|---|
| HLM SIM JSON | `HLM_SIM_USER_DATA_DIR` unter Checkpoint | **kein** Schreiben in Prod-`user_data` |
| Integration `sessions.json` | `spread_hlm_integration_dev/dashboard/logs/` | Seed **kopiert** von Prod `sessions.json` (nur Integration-Tree; Prod-Datei **unverändert**, mtime `drawings.json` Nov 30) |
| Production `drawings.json` | Prod-Worktree | **nicht** modifiziert in P4 |

**Regel:** Zeichnungen im SIM-Pfad ohne `HLM_DEV_MODE` bleiben am Integrations-`dashboard/research_charts/user_data/` (nicht am Prod-Worktree).

---

## 7. Preflight Safety Gate (Phase A)

| Nachweis | Ergebnis |
|---|---|
| Recovery-Tag Prod `de66ba81` | verifiziert |
| Freeze-Tag Simulator `b001978f` | verifiziert |
| P3A Pool 60 Tests | dokumentiert 42/18; **keine** neue Integration-Regression |
| `test_hlm_*.py` (ohne Dev-Nginx-Zwang) | **169 passed**, 3 failed (2× Dev-Nginx/Apache-Artefakte, 1× assign flake ohne Dev-Env) |
| HLM SIM Gate-Subset (`P3`+F0+P5a+E1-E4) | **45 passed** |
| Accounting setup ledger hash | **Parity** Freeze |
| SIM exchange write gate | `assert_exit_exchange_writes_forbidden` **PASS** |
| 18 Pool-Baseline-Fehler | **unverändert dokumentiert**; keine Algorithmus-Fixes |

**STOP-Kriterium Exchange-Gesamtruntime:** HLM-Pfad **gesperrt** (`exchange/readiness`). **MLB live routes** bleiben theoretisch aktiv (P2/P3-Spezifikation). P4-Betrieb: **keine** MLB-Confirm-Aktionen; nur HLM-SIM-Fills.

---

## 8. Browser-Zugangsweg

| Option | Status |
|---|---|
| Direkt `http://127.0.0.1:3002/...` auf Server | **möglich** (Loopback) |
| Öffentlich `dash.immotel.de:8080` | **nicht** konfiguriert (Vorgabe: keine Apache-Änderung ohne Freigabe) |
| Vorschlag Prefix | `/integration-charts/` → `127.0.0.1:3002` |

**Vorbereiteter Konfig-Diff (nicht angewendet):**  
`recovery_checkpoints/.../apache_integration_charts.inc.conf.proposed`  
(mirror von `developer-charts` / :3001, Ziel :3002)

**Rollback:** Include nicht einbinden — kein Produktions-Diff.

**Cursor-Browser:** `chrome-error` auf `127.0.0.1:3002` → **kein** automatisierter UI-Test.

---

## 9. Pool API Parity (automatisiert, lesend)

**Fixture:** DOGEUSDT, `decision_close=2026-06-11T12:00:00+00:00`, `15m`  
**Endpoint:** `POST /api/research/scanner-pools-common`  
**Auth:** bestehende Prod-Session-ID als Cookie (gleiche Login-Datenbasis)

| Metrik | :3000 Prod | :3002 P4 |
|---|---:|---:|
| HTTP | 200 | 200 |
| `pool_count` | 102 | **102** |
| `rows_hash` | `27a10b31…e5b0` | **identisch** |
| `namespace` | `SCANNER_COMMON` | **identisch** |

Zusätzlich: `GET /api/research/scanner-pool-engine` → **200** auf P4 (frozen engine payload).

**Nicht verifiziert (Browser):** Live-`NOW`-Pools, PD1-Landscape, Overlay-Pixel, TF/Symbol-Wechsel-UI.

---

## 10. Pool Rendering / Chart-Funktionen (Browser)

**Status:** **AUSSTEHEND — Benutzer** (kein PASS aus HTTP allein).

Checkliste für manuellen Test: siehe §21.

---

## 11. HLM Simulator Funktionen (Browser)

**Status:** **AUSSTEHEND — Benutzer.**

Technisch verifiziert (Server):

- HLM-Routen unter SIM erreichbar (401 ohne Auth → 200 mit Session).
- `exchange/readiness`: Execution **deaktiviert**.
- Prod ohne HLM-SIM-Routen (404).

---

## 12. Golden Accounting (11-Fill-Tabelle)

| Ebene | Ergebnis |
|---|---|
| **Automatisiert** | `test_hlm_p5a_combined_be_v1.py`, `test_hlm_auto_v2_matrix_v1.py`, `test_hlm_e1_e4_exit_integration_v1.py`, F0-Manual-Sim-Suite — **PASS** im P4-Preflight |
| **Browser (elf-Fill-Tabelle aus Auftrag)** | **MANUELL AUSSTEHEND** (Preise/BE in UI) |
| **F0F/F0G** | bewusst **nicht** in P4 |

Taker-Fee `0.00055`, Tick `0.00001` — in Ledger-Tests abgedeckt, nicht erneut im Browser gemessen.

---

## 13. Gemeinsamer Pool/HLM Lifecycle (Browser)

**Status:** **AUSSTEHEND — Benutzer** (12 Szenarien aus Auftrag §12).

---

## 14. Browser Console Errors

**Nicht erfasst** (kein Browser-Zugang aus Agent-Umgebung).

---

## 15. Exchange Write Count

| Pfad | Nachweis |
|---|---|
| HLM SIM fills | `hlm_exit_execution_gate_v1` + Lab-Tests → **0 Exchange-Writes** |
| Laufender Server | `exchange/readiness`: `order_execution_disabled: true` |
| Gesamt-Runtime MLB | **Nicht** hart deaktiviert (Design P2); **Betriebsregel:** keine MLB-Confirm in P4 |

Kein Spy auf Live-Bybit während P4-Server-Lauf (keine Order-Aktionen ausgeführt).

---

## 16. Production Isolation (Nach P4-Start)

| Check | Ergebnis |
|---|---|
| PID 2364395 | unverändert |
| :3000 health | **200** |
| Prod Git @ `de66ba81` | unverändert |
| Prod `drawings.json` mtime | Nov 30 (keine P4-Änderung) |
| Kein zweiter :3000-Prozess | bestätigt |

---

## 17. Developer Isolation

| Check | Ergebnis |
|---|---|
| PID 1554351 | unverändert |
| :3001 health | **200** |
| Freeze `b001978f` | unverändert |
| Kein Schreiben in Dev HLM-Stores | keine P4-Aktion auf :3001 |

---

## 18. Bekannte Einschränkungen / Blocker

1. **18 Pool-Pytest-Fehler** (CH `PANE_FROM` drift) — unverändert, nicht behoben.
2. **Kein öffentlicher Browser-Prefix** — Apache-Freigabe ausstehend.
3. **MLB-Order-Routen** bei SIM ohne `HLM_DEV_MODE` weiterhin **theoretisch** live-fähig — P4 nur lesend/SIM; dokumentiertes Risiko bis späterem Hard-Gate.
4. **Manuelle UI-Verifikation** (Pools+HLM gemeinsam, Golden-UI, Lifecycle) — **offen**.

**Keine** neuen Integrations-Pool-Regressions gegenüber P3A.

---

## 19. Manuelle Browser-Testanleitung (Benutzer)

### A) SSH-Tunnel (empfohlen, kein Apache)

```bash
ssh -L 3002:127.0.0.1:3002 <user>@<server-host>
```

Lokal öffnen: `http://127.0.0.1:3002/login` → gleiche Credentials wie Production-Charts.

Navigieren: `/live-charts/research?symbol=DOGEUSDT` (ggf. Timeframe 15m).

### B) Nach optionaler Apache-Freigabe

`http://dash.immotel.de:8080/integration-charts/live-charts/research?symbol=DOGEUSDT`  
(nur nach Einbindung von `apache_integration_charts.inc.conf.proposed`)

### C) Pools

1. Vergleich mit Production-URL (gleiches Symbol/TF/Fenster).
2. Reload, TF-Wechsel, Symbol-Wechsel → Pool-Overlays stabil.

### D) HLM Simulator

1. Panel öffnen / verschieben / minimieren.
2. Prepare Long → Simulate Entry → Hedge 50 % → Rechtsklick-Fills gemäß Golden-Tabelle.
3. Prüfen: Combined BE, TP/SL-Linien, Execution History, Reset.
4. **Pools sichtbar** während HLM aktiv; Reset entfernt **nicht** normale User-Zeichnungen.

### E) Verboten in P4

- MLB **Confirm** / echte Orders.
- HLM Live Execution aktivieren.

### F) Nach Test

Optional Server stoppen: `stop_integration_p4_3002.sh`

---

## 20. P4 Endstatus-Begründung

| Kriterium | Erfüllt |
|---|---|
| Isolierter Server 3002 loopback | **Ja** |
| HLM_SIM ohne HLM_DEV | **Ja** |
| Pool-Root Prod | **Ja** |
| API-Pool-Parity (DOGE-Fixture) | **Ja** |
| HLM-SIM API + exchange lock | **Ja** |
| Vollständige Browser-Gates | **Nein** (User pending) |
| Öffentlicher Zugang | **Nein** (by design) |

**Empfohlener Status:**  
`HLM_INTEGRATION_P4_SERVER_READY_BROWSER_ACCESS_PENDING`

Nach erfolgreicher manueller Browser-Prüfung durch den Benutzer →  
`HLM_INTEGRATION_P4_USER_BROWSER_VERIFICATION_PENDING` → bei vollständigem Pass → `HLM_INTEGRATION_P4_BROWSER_VERIFIED`.

---

## 21. Referenzen

- `HLM_INTEGRATION_P3A_POOL_REGRESSION_AUDIT.md`
- `HLM_INTEGRATION_P3_IMPLEMENTATION_REPORT.md`
- P3A Artefakte: `recovery_checkpoints/hlm_integration_p3a_20261201T085100Z/`
- P4 Artefakte: `recovery_checkpoints/hlm_integration_p4_20261201T090639Z/`

**STOP — Kein Production-Deployment. Kein Integration-Commit/Push. Keine Apache-Änderung ohne Freigabe.**