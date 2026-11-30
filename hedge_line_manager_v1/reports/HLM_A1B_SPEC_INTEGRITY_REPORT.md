# HLM-A1B — Master Specification Integrity Report

**Phase:** A1B  
**Date (UTC):** 2026-11-30  
**Endstatus:** `HLM_A1B_SPEC_MISMATCH` (bytegenaue Gleichheit **nicht** nachgewiesen; Originalfile auf Disk **nicht** auffindbar)

**STOP.** Kein Commit. Kein Push. Keine Änderung an `MASTER_PLAN.md`.

---

## 1. Gespeicherte Datei (erneut verifiziert)

| Feld | Wert |
|------|------|
| Pfad | `/home/telgenbuescher/projects/spread_hlm_rebuild_dev/hedge_line_manager_v1/docs/MASTER_PLAN.md` |
| Größe | **15620** Bytes |
| SHA-256 | `8244625a204b8166ac0faa536176b97a40f8221289ed1160254f686ebac6ae08` |
| Encoding | UTF-8 (file(1)) |
| Zeilen | 43 |
| Zeilenenden | nur LF (0× CRLF) |
| Abschluss-Newline | **nein** (Datei endet ohne `\n`) |

---

## 2. Referenz-Original (vom Nutzer, unabhängige Prüfung)

| Feld | Wert |
|------|------|
| Dateiname | `HLM_MASTER_PLAN_V1.md` |
| Größe | **15732** Bytes |
| SHA-256 | `98a292cd15bdea915f0753433e060b4676a6a3efbeebbdee6cf55a1caa59720d` |

**Differenz Metadaten:** Δ = **112** Bytes; SHA-256 **ungleich**.

---

## 3. Lokalisierung Originaldatei

**Ergebnis:** `HLM_MASTER_PLAN_V1.md` wurde **nicht** gefunden.

Suchraum (Auszug):

- `/home/telgenbuescher/projects/spread_hlm_rebuild_dev`
- `/home/telgenbuescher/projects/pools+ob+delta_bot`
- `/home/telgenbuescher/projects/orders_hlm_dev`
- `find /home/telgenbuescher -name 'HLM_MASTER_PLAN_V1.md'` → **kein Treffer**
- Glob `HLM_MASTER_PLAN*` in Projects, Downloads, Agent-Stores → **kein Treffer**

Damit ist **kein** vollständiger Byte-zu-Byte-Vergleich möglich (Vorgabe: keine Rekonstruktion aus Chat).

**Teilstatus:** `HLM_A1B_BLOCKED` für den Vergleichsschritt „Original auf Disk“.

---

## 4. Inhaltliche Stichprobe (nur gespeicherte Datei)

Ohne Original können **inhaltliche** Abweichungen nicht vollständig ausgeschlossen werden. In der gespeicherten Kopie sind folgende vom Nutzer geforderte Themen **textuell vorhanden** (Grep/Stichprobe):

| Prüfpunkt | In `MASTER_PLAN.md` |
|-----------|---------------------|
| R03 kanonische Funktionen wiederverwenden | Ja (R03) |
| Funding aus V1 ausgeschlossen | Ja (Accounting + API „Funding/Transaction Log nicht V1“) |
| Emergency S12–S15 | Ja |
| Bybit Live, kein Testnet-Pflicht | Ja (Rev. 1.1 Kopfzeile + Phasenabsatz) |
| Offene Entscheidungen | Ja (eigener Abschnitt, unverändert offen) |
| Cancel & Replace / kein Amend (S11, API) | Ja |

**Einschränkung:** Stichprobe ≠ bytegenaue Identität mit Original.

---

## 5. Vermutete Abweichungsart (Hypothese, nicht belegt)

- Δ **112 B** und fehlende trailing newline passen zu **Formatierung/Layout** (z. B. zusätzliche Leerzeilen, Überschriften, Markdown-Struktur in der Attachment-Datei), nicht zwingend zu inhaltlichen Kürzungen.
- A1-Übernahme erfolgte aus dem **Chat-Text** der Nutzernachricht (wo der Master-Plan als Fließtext eingebettet war), nicht aus einer auf Disk liegenden `HLM_MASTER_PLAN_V1.md` (siehe DL-003).

**Ohne Original:** keine diff-Liste einzelner Zeilen/Bytes.

---

## 6. Zusätzliche Prüfungen

### 6.1 Cursor Project Rule

| Frage | Ergebnis |
|-------|----------|
| Pfad | `.cursor/rules/hedge-line-manager-v1.mdc` |
| Liest MASTER_PLAN vor HLM-Arbeit? | **Ja** („Before any HLM task“, vier Docs) |
| Nur freigegebene Phase? | **Ja** (PHASE_TRACKER) |
| Runtime-Module abgedeckt? | **Teilweise** — `globs` umfassen `hedge_line_manager_v1/**`, `dashboard/research_charts/hlm_*`, `test_hlm_*`, `hlm_*.js`, `research_charts.html` |
| Lücken | **Ja** — z. B. `manual_long_box_orders_v1.py`, `workspace_session.py` (HLM-Routen), `api.py` HLM-Endpoints **nicht** in globs; Regel greift nur bei passenden offenen Dateien (`alwaysApply: false`) |
| AGENTS.md | Fordert dieselbe Lektüre; gilt bei Agent-Nutzung des Ordners |

**Fazit:** Pflichtlektüre ist **textlich** verankert, aber **nicht automatisch bei jeder Session** (nicht global always-on); HLM-Arbeit außerhalb der globs kann ohne Regel-Treffer laufen.

### 6.2 Satellite-Docs vs. Master-Plan

| Dokument | Live-Test Bybit | Funding | Offene Entscheidungen |
|----------|-----------------|---------|------------------------|
| README.md | Ja, kein Testnet-Pflicht | — | — |
| PHASE_TRACKER.md | Ja | — | — |
| KNOWN_ISSUES.md | — | — | KI-003 referenziert Master-Plan |
| CANONICAL_CODE_MAP.md | — | — | R03/Wiederverwendung (Audit pending) |

Kein Widerspruch zur gespeicherten Kopie; Master-Plan selbst ist nicht verifiziert identisch.

---

## 7. Acceptance Gates A1B

| Gate | Ergebnis |
|------|----------|
| Gespeicherte Prüfsumme unabhängig bestätigt | PASS |
| Originaldatei lokalisiert | **FAIL** |
| Byte-Vergleich | **FAIL** (blockiert) |
| Abweichung dokumentiert | PASS (Metadaten + Hypothese) |
| Keine Handels-/Runtime-Änderungen in A1B | PASS |
| Keine Master-Plan-Korrektur in A1B | PASS |

---

## 8. Konsequenzen

1. **HLM-A1** im Phase Tracker: **PARTIAL** (nicht spec-intakt).  
2. **KI-006** in KNOWN_ISSUES ergänzt.  
3. Nächster Schritt (nur mit Nutzer): Original `HLM_MASTER_PLAN_V1.md` an Pfad legen oder Pfad nennen → erneuter A1B-Lauf oder A1-Korrekturphase mit Freigabe.  
4. **HLM-A2** nicht starten, bis Spec-Integrität geklärt.

---

## 9. Bestätigungen

- Keine Handelslogik geändert.  
- Keine Exchange-Orders.  
- Keine Änderung an `MASTER_PLAN.md` in A1B (nur Tracker/Log/Issues/Report).  
- Kein Commit/Push.

**STOP.**