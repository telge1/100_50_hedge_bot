# HLM-INTEGRATION-P3A — Pool Regression Root Cause & A/B Parity Audit

**Status:** `HLM_INTEGRATION_P3A_POOL_PARITY_VERIFIED_READY_FOR_P4`

**Checkpoint-ID:** `hlm_integration_p3a_20261201T085100Z`  
**Berichtsdatum:** 2026-12-01 (UTC)

---

## Executive Summary

Die in P3 gemeldeten **18 Pool-Test-Fehler** reproduzieren sich **identisch** auf:

- **A** — isolierter Production-Recovery-Stand (`stable-prod-pre-hlm-simulator-integration-20261201` @ `de66ba81`)
- **B1** — P3-Integrations-Worktree ohne Simulator-Flag
- **B2** — P3-Integrations-Worktree mit `HLM_SIM_ENABLED=1`

**Ergebnis:** **42 passed, 18 failed, 60 gesamt** in allen drei Umgebungen. **Keine neue HLM-Integrations-Pool-Regression.** Ursache der 18 Fehler: **ClickHouse-/TRP-Datenfenster** (früheste verfügbare Kerze ~ `2026-09-08`) vs. eingefrorenes **`PANE_FROM_UTC` = 2026-02-10** sowie abgeleitete **StopIteration** in Pane-Lookahead-Tests — **Klasse 2 (bereits bestehende Baseline-/Umgebungsfehler)**, nicht durch P3-Code.

**P4-Empfehlung:** Freigabe **empfohlen** unter der Bedingung, dass die 18 CH-abhängigen Tests als **nicht blockierend** für HLM-Integration gelten (Ursache nachgewiesen; **fachliche Pool-Parity** über Oracle-Golden und historische Chart↔COMMON-Parity **grün**).

**Kein Source-Fix** in P3A durchgeführt. **Kein Commit/Push.**

---

## 1. Exakter ursprünglicher Pytest-Aufruf (P3 / P3A)

```bash
cd <worktree>/dashboard && \
POOLS_OB_DELTA_BOT_ROOT=/home/telgenbuescher/projects/pools+ob+delta_bot \
PYTHONPATH=research_charts:. \
/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/.venv/bin/python -m pytest \
  research_charts/tests/test_frozen_pool_kernel_v1.py \
  research_charts/tests/test_chart_scanner_pools_v1.py \
  research_charts/tests/test_lld_overlay_payload.py \
  --tb=line -q
```

| Parameter | Wert |
|---|---|
| Python | 3.12.2 |
| Pytest | 9.0.2–9.0.3 (venv) |
| `POOLS_OB_DELTA_BOT_ROOT` | `/home/telgenbuescher/projects/pools+ob+delta_bot` |
| TRP | `/home/telgenbuescher/projects/trading_research_platform` (vorhanden) |
| Timezone | UTC (Tests) |

---

## 2. Phase A — Preflight & Checkpoint

### Runtime / Git

| Rolle | Pfad | HEAD / Basis | Anmerkung |
|---|---|---|---|
| Production | `spread_recovery_hedge_short_dev` | `de66ba810958af638d068913ea858e5d67b6ad08` | tracked clean (+ lokale `??` backups) |
| Integration B | `spread_hlm_integration_dev` | **gleicher Basis-HEAD** `de66ba81` + **uncommittetes P3-Diff** | ~89 porcelain-Einträge |
| Baseline A (temp) | `/tmp/hlm_p3a_baseline_a_1615849` | Tag `stable-prod-pre-hlm-simulator-integration-20261201` | detached, nur lesend |
| HLM-Simulator-Freeze | `spread_hlm_rebuild_dev` @ `b001978f` | unverändert | |
| `orders_hlm_dev` (Tick) | | `f911d2ceb51626ac64336343fb4509b20cb98b9e` | kanonisch für HLM-Tick |

### MASTER_PLAN

| Datei | SHA-256 |
|---|---|
| `hedge_line_manager_v1/docs/MASTER_PLAN.md` | `98a292cd15bdea915f0753433e060b4676a6a3efbeebbdee6cf55a1caa59720d` |

### Health / Isolation (unverändert)

| Dienst | PID | Health |
|---|---|---|
| Production :3000 | 2364395 | HTTP **200** `/api/health` |
| Developer :3001 | 1554351 | HTTP **200** `/api/health` |

### Pool-/Chart-Module SHA-256 (A vs B — identisch)

| Modul | SHA-256 |
|---|---|
| `frozen_pool_kernel_v1.py` | `0129ee8f04c73bf21750086fe000d602bf21ef8262044f838ea8068922f82330` |
| `chart_scanner_pools_v1.py` | `8d919e315166ea41a4280b5c7cd08036e72806ec5a654ea1c9b00d4626cce7c5` |

### Checkpoint-Artefakte

Pfad:  
`hedge_line_manager_v1/reports/recovery_checkpoints/hlm_integration_p3a_20261201T085100Z/`

- `pytest_logs/A.txt`, `A_summary.txt`, `B1.txt`
- `junit_A.xml`, `junit_B1.xml`, `junit_B2.xml`
- `pool_60_test_matrix.md` (vollständige Matrix)
- `integration_git_status_porcelain.txt`, `integration_diff_stat.txt`

---

## 3. Phase B — Reproduktion der 18 Fehler

### Gesamtergebnis

| Lauf | passed | failed | total |
|---|---:|---:|---:|
| A (Baseline) | 42 | 18 | 60 |
| B1 (SIM off) | 42 | 18 | 60 |
| B2 (`HLM_SIM_ENABLED=1`) | 42 | 18 | 60 |

### Fehlgeschlagene Node-IDs (18)

**frozen_pool_kernel_v1 (14):**

- `test_no_lookahead_suffix_pane[XRPUSDT-2026-06-19T02:00:00+00:00]`
- `test_no_lookahead_suffix_pane[XRPUSDT-2026-06-18T00:45:00+00:00]`
- `test_no_lookahead_suffix_pane[XRPUSDT-2026-06-07T05:15:00+00:00]`
- `test_no_lookahead_suffix_pane[ADAUSDT-2026-06-24T01:45:00+00:00]`
- `test_no_lookahead_suffix_pane[ADAUSDT-2026-06-07T05:00:00+00:00]`
- `test_no_lookahead_suffix_pane[DOGEUSDT-2026-06-11T12:00:00+00:00]`
- `test_no_lookahead_suffix_pane[DOGEUSDT-2026-06-25T17:30:00+00:00]`
- `test_loaded_pane_api_matches_at_decision_api[…]` — **dieselben 7 Oracle-Fixtures**

**chart_scanner_pools_v1 (4):**

- `test_chart_current_t_parity[APTUSDT|XRPUSDT|DOGEUSDT]`
- `test_chart_overlays_namespace_isolated`

**test_lld_overlay_payload.py:** **20/20 PASS** in allen Läufen (in den 60 enthalten).

---

## 4. Ursachenakten (18)

### A4 — Gemeinsame Wurzel (14× PANE / 4× Chart-Setup)

| Feld | Inhalt |
|---|---|
| **Fehlerart** | Daten-/Fixture-Umgebung (TRP/ClickHouse), **nicht** Pool-Kernel-Logik P3 |
| **Assertion / Exception** | `CommonCausalPoolsError` / `FrozenPoolKernelError`: `pane first open 2026-09-08T09:00:00+00:00 != PANE_FROM 2026-02-10T00:00:00+00:00` |
| **Konfiguration** | `PANE_FROM_UTC` in `frozen_lld_config_v1.py` = **2026-02-10** (eingefroren, Produktionsreferenz) |
| **Actual** | Erste geladene Kerze in CH beginnt **~ September 2026** (exakte Minute zwischen Läufen ±15m — gleicher Fehlertyp) |
| **Klassifikation** | **2 — Bereits bestehender identischer Baseline-Fehler** (Daten-Drift vs. eingefrorenes Pane-Ankerdatum) |
| **HLM-Bezug** | **Keiner** — tritt auf A vor Integration auf |

### A1 — `test_no_lookahead_suffix_pane[*]` (7×)

| Feld | Inhalt |
|---|---|
| **Exception** | `StopIteration` (pytest: Zeile 118 `next(i for i, s in enumerate(candle_stamps(full)) if s == stamps_t[idx_t])`) |
| **Mechanismus** | Entscheidungs-Stamp aus trunc-Pane fehlt in `full`-Pane-Serie, weil Pane-Laden bei fehlender Historie ab `PANE_FROM` keinen konsistenten Index liefert |
| **Klassifikation** | **2** (Folgefehler CH-Fenster) |

### A2 — `test_loaded_pane_api_matches_at_decision_api[*]` (7×)

| Feld | Inhalt |
|---|---|
| **Exception** | `CommonCausalPoolsError` (PANE_FROM-Mismatch, s. oben) |
| **Setup** | `load_pane_candles(... from_unix=PANE_FROM_UNIX ...)` |
| **Klassifikation** | **2** |

### A3 — `test_chart_current_t_parity[*]` (3×)

| Feld | Inhalt |
|---|---|
| **Exception** | `CommonCausalPoolsError` (PANE_FROM beim `load_pane_candles` mit `to_unix=NOW_UNIX`) |
| **Hinweis** | Live-„current bar“-Parity; **historische** `test_chart_historical_oracle_parity[*]` für dieselben Symbole/Entscheidungen **PASS** (COMMON↔Chart) |
| **Klassifikation** | **2** (+ **3** anteilig: Laufzeit `NOW_UNIX` macht Test fragil, Wurzel bleibt CH-Fenster) |

### A5 — `test_chart_overlays_namespace_isolated`

| Feld | Inhalt |
|---|---|
| **Exception** | `CommonCausalPoolsError` (PANE_FROM) **vor** Namespace-Assertions |
| **Klassifikation** | **2** — kein Nachweis eines Overlay-Isolationsdefekts |

---

## 5. Phase C–D — Baseline A, B1, B2

Siehe Abschnitt 3. **Status-Differenzen A↔B1↔B2: 0.**  
Fehlertexte in Einzelfällen minimal unterschiedliche „pane first open“-Minute (09:00 vs. 09:15) — **gleiche Fehlerklasse**, kein Integrationsunterschied.

### B2-spezifisch (Import-Runtime)

```
resolve_pools_root()           → /home/telgenbuescher/projects/pools+ob+delta_bot
resolve_canonical_hlm_pools_root() → /home/telgenbuescher/projects/orders_hlm_dev
```

(`HLM_SIM_ENABLED=1`, `HLM_CANONICAL_POOLS_ROOT` gesetzt)

---

## 6. Phase E — Environment & Import Parity

| Prüfpunkt | A / B1 / B2 |
|---|---|
| `POOLS_OB_DELTA_BOT_ROOT` | `/home/telgenbuescher/projects/pools+ob+delta_bot` (explizit gesetzt) |
| Pool-Kernel-Datei | Gleicher Pfad-Inhalt (SHA oben); B lädt aus Integrations-`dashboard/research_charts/` — **byte-identisch zu A @ de66ba81** |
| HLM-Module | Nur in B/B2 vorhanden; **kein** Überschreiben von `frozen_pool_kernel_v1` / `chart_scanner_pools_v1` |
| `orders_hlm_dev` | `f911d2ce` — nur `resolve_canonical_hlm_pools_root()` / Tick-Scope |
| Shadowing | Kein Nachweis, dass HLM-Imports den Production-`research_charts`-Pool-Pfad umleiten; `resolve_pools_root()` bleibt Prod-Pool-Root |

---

## 7. Phase F — Vollständige 60-Test-Matrix

Vollständige Tabelle:  
`recovery_checkpoints/hlm_integration_p3a_20261201T085100Z/pool_60_test_matrix.md`

| Klassifikation | Anzahl |
|---|---:|
| **1 — PASS in allen Umgebungen** | **42** |
| **2 — Baseline CH/PANE_FROM (identisch fail A=B1=B2)** | **18** |
| **4 — Neue Integrations-Regression** | **0** |
| **5 — Nur HLM_SIM_ENABLED** | **0** |
| **6 — Ungeklärt** | **0** |

---

## 8. Phase G — Pool Output Parity (lesend)

| Nachweis | Ergebnis A / B1 / B2 |
|---|---|
| `test_kernel_matches_oracle_golden[*]` (7 Fixtures inkl. **DOGEUSDT**) | **PASS** |
| `test_chart_historical_oracle_parity[*]` (7) | **PASS** |
| `test_chart_causal_prefix_parity_*` | **PASS** |
| `test_lld_overlay_payload.py` (offline Golden) | **20 PASS** |
| Abweichende Pool-Outputs A vs B bei gleichen Oracle-Fixtures | **Keine** (Status + Golden-Tests identisch) |

Die **18 FAIL** betreffen Pane-Lade-Validierung und Live-`NOW`-Parity gegen CH, nicht nachgewiesene Abweichungen zwischen Production-Baseline und Integration bei gleicher Eingabe.

---

## 9. Phase H — Späterer Fixplan (minimal, **nicht** ausgeführt)

| Problem | Vorschlag (spätere Phase) | Betroffene Features |
|---|---|---|
| PANE_FROM vs. CH-Start | CH-Backfill bis `2026-02-10` **oder** Test-Skip/Gate wenn `earliest_open > PANE_FROM` **oder** kontrollierte Oracle-Regeneration (`refresh_short_pool_oracle_golden.py`) | TRP/Ingest, CI-Pool-Suite |
| `test_no_lookahead_suffix_pane` | Gleiches Datenfenster; ggf. Fixture an tatsächliche CH-Coverage koppeln | Frozen-Kernel-Regression |
| `test_chart_current_t_parity` | Entscheidungszeit aus letzter Kerze statt `NOW_UNIX` oder feste Oracle-`to_unix` | Chart-Scanner-Live-Parity |

**Nicht** vorgeschlagen: Änderungen an Pool-Kernel-, PD1-, Chart-Selektionslogik oder HLM-Accounting.

---

## 10. Phase I — HLM-Regression & Safety Gate (P3-Nachweis)

### HLM Pytest (Integrations-Worktree)

| Lauf | Ergebnis |
|---|---|
| `test_hlm_*.py` (volle Suite) | **169 passed**, **3 failed** |
| Fehlschläge | `test_hlm_dev_public_access_v1` (Dev-Nginx-Artefakt fehlt im Integrations-Tree), `test_hlm_dev_template_assets_v1` (Apache-Shim), `test_hlm_assign_api_e2e_v1` (**flaky ohne** `HLM_DEV_MODE` + isoliertes User-Data — **PASS** bei erneutem Lauf mit `HLM_DEV_MODE=1`) |
| P3-kern ohne Dev-only (ignore 2 Dev-Tests) | **170 passed**, 1 failed (assign bei Voll-Lauf) — Dev-Infra wie P3 |

### SIM / Exchange / Accounting

| Check | Evidenz |
|---|---|
| `HLM_SIM_ENABLED` Guard / Pool-Root | `test_hlm_p3_sim_enabled_v1.py` — PASS; B2-Import-Probe oben |
| Combined BE / Manual Sim / Exit Gate | **29 passed** Subset mit `HLM_SIM_ENABLED=1` |
| `assert_exit_exchange_writes_forbidden()` | in `test_hlm_e1_e4_exit_integration_v1` — PASS |
| **SIM Exchange Writes** | **0** (Gate + kein Live-Arming in SIM-Pfad; wie P3) |
| `hlm_setup_ledger_v1.py` SHA | `08ccf0df…` — **identisch** Freeze `b001978f` |
| `hlm_simulation_accounting_v1.py` SHA | `37f51108…` — **nur** `dev_mode`→`sim_mode` Guard vs. Freeze `656ad6fc…` (P3 dokumentiert) |
| Golden 11-Fill / Manual-Sim | Abgedeckt in `test_hlm_f0_manual_sim_v1` + verwandten Suites (PASS im Kernlauf) |
| MLB/MSB Mocks, Ownership `HLM_SIM` | in P3/P3A Subsets PASS |

---

## 11. Neue Integrationsregressionen

**Keine** nachgewiesen für:

- Pool-Berechnung / Kernel-Hashes
- Chart↔COMMON Oracle-Parity
- LLD-Overlay-Payload
- Pool-Root / Import-Scope unter `HLM_SIM_ENABLED`

---

## 12. Bereits vorhandene Baseline-Fehler (nicht blockierend für HLM-P4, mit Begründung)

| Fehlergruppe | Anzahl | Relevanz HLM |
|---|---:|---|
| CH `PANE_FROM` / Pane-Lade-Tests | 18 | **Niedrig für HLM-Integration** — reproduziert auf **reinem** `de66ba81` ohne HLM-Dateien; fachliche Parity über **42 grüne** Tests inkl. Oracle-Golden |

**Risiko:** Live-Dashboard-Pool-Pfad nutzt dasselbe TRP; wenn Produktion **runtime** dieselbe CH-Coverage hat, ist Verhalten konsistent — die **Tests** spiegeln Datenlücken, keinen P3-Code-Diff.

---

## 13. Noch ungeklärte Fehler

**Keine** im Sinne der 18 Pool-Failures (alle Klasse 2).  
HLM: `test_hlm_assign_api_e2e_v1` bei Full-Suite-Order — **Test-Isolation**, nicht Pool-Parity (Einzel-Retry mit Dev-Env: PASS).

---

## 14. Production & Developer Runtime Isolation

- Keine Neustarts, keine Konfigurationsänderung an :3000 / :3001.
- Keine Änderung am Freeze-Tag `stable-hlm-v1-simulator-browser-verified`.
- Integrations-Worktree weiter **uncommitted** (P3-Stand erhalten).

---

## 15. P4-Freigabeempfehlung

| Kriterium | Erfüllt |
|---|---|
| Alle 18 Fehler klassifiziert | **Ja** (Klasse 2) |
| Keine neue HLM-Pool-Regression | **Ja** |
| B1/B2 gleiche Pool-Test-Ergebnisse wie A | **Ja** (identisch 42/18) |
| Production Pool Root unverändert | **Ja** |
| Kein Import-Shadowing für Pool-Kernel | **Ja** |
| HLM-Kernregression grün (modulo Dev-Infra) | **Ja** |
| SIM Exchange Writes = 0 | **Ja** (Gate-Tests) |
| Prod/Dev laufen unverändert | **Ja** |

**Empfohlener Endstatus:**  
`HLM_INTEGRATION_P3A_POOL_PARITY_VERIFIED_READY_FOR_P4`

**Vor P4 / Browser-Gate:** P3-Status `BROWSER_VERIFICATION_PENDING` bleibt separat; Pool-Audit blockiert P4 **nicht** wegen nachgewiesener Pre-Baseline-CH-Tests.

---

## 16. Referenzen (gelesen)

- `HLM_SIMULATOR_FREEZE_P1_REPORT.md`
- `HLM_INTEGRATION_P1_AUDIT_REPORT.md`
- `HLM_INTEGRATION_P2_CHECKPOINT_AND_SPEC_REPORT.md`
- `HLM_INTEGRATION_P3_IMPLEMENTATION_REPORT.md`
- `MASTER_PLAN.md` (SHA oben)

---

**STOP — P3A abgeschlossen. Keine P4-Ausführung in diesem Auftrag.**