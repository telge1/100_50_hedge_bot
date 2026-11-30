# HLM-A1 — Master Specification Report

**Phase:** A1  
**Master-Plan Revision:** 1.1  
**Status:** `HLM_A1_MASTER_SPECIFICATION_COMPLETE`  
**Date (UTC):** 2026-11-30  
**STOP:** Kein Commit/Push in A1. Keine Fortsetzung A2 ohne Nutzerfreigabe.

---

## 1. Repository, Branch, HEAD

| Feld | Wert |
|------|------|
| Repository | `telge1/100_50_hedge_bot` (lokal: `/home/telgenbuescher/projects/spread_hlm_rebuild_dev`) |
| Branch | `feature/hlm-recovery-rebuild-v1` |
| HEAD (verifiziert) | `e2e2257cc8aa98a6dbf14f5d0f304c662a992a3b` |
| Letzter Commit | `e2e2257c` — HLM-P7A: dry-run sync for long TP and short SL exit orders |
| Tracking | `origin/feature/hlm-recovery-rebuild-v1` (up to date at verification time) |

**Orders-Worktree (Referenz, nicht geändert):** `/home/telgenbuescher/projects/orders_hlm_dev`

---

## 2. Absoluter Pfad HLM-Ordner

`/home/telgenbuescher/projects/spread_hlm_rebuild_dev/hedge_line_manager_v1/`

---

## 3. Erstellte Dateien

```
hedge_line_manager_v1/AGENTS.md
hedge_line_manager_v1/README.md
hedge_line_manager_v1/docs/MASTER_PLAN.md
hedge_line_manager_v1/docs/PHASE_TRACKER.md
hedge_line_manager_v1/docs/DECISION_LOG.md
hedge_line_manager_v1/docs/KNOWN_ISSUES.md
hedge_line_manager_v1/docs/CANONICAL_CODE_MAP.md
hedge_line_manager_v1/docs/BYBIT_API_SPEC.md
hedge_line_manager_v1/docs/ACCEPTANCE_TESTS.md
hedge_line_manager_v1/reports/HLM_A1_MASTER_SPECIFICATION_REPORT.md
.cursor/rules/hedge-line-manager-v1.mdc
```

---

## 4. SHA-256 Master-Plan

```
8244625a204b8166ac0faa536176b97a40f8221289ed1160254f686ebac6ae08  hedge_line_manager_v1/docs/MASTER_PLAN.md
```

Größe: 15620 Bytes (Text aus Nutzerlieferung HLM-A1, unverändert übernommen).

---

## 5. Cursor Project Rule

| Feld | Inhalt |
|------|--------|
| Pfad | `.cursor/rules/hedge-line-manager-v1.mdc` |
| Geltung | `hedge_line_manager_v1/**`, `dashboard/research_charts/hlm_*`, zugehörige Tests/JS/Template |
| `alwaysApply` | `false` (nur bei passenden Dateien) |
| Pflicht-Lektüre | MASTER_PLAN, PHASE_TRACKER, DECISION_LOG, KNOWN_ISSUES |
| Master-Plan-Änderung | Nur mit ausdrücklicher Nutzerfreigabe |
| Bestehende Regeln | Keine überschrieben (neue Datei nur) |

---

## 6. Git-Diff-Übersicht (A1-Scope)

**Neu (untracked):** gesamter `hedge_line_manager_v1/` und `.cursor/rules/hedge-line-manager-v1.mdc`.

**Nicht von A1 geändert (weiterhin lokales WIP):**

- `dashboard/research_charts/clickhouse_source.py`
- `dashboard/research_charts/tests/test_hlm_panel_ui_v1.py`
- `dashboard/static/research_trp/style.css`
- diverse Market-Activity-/Checkpoint-Untracked-Dateien

**Handels-/Runtime-Module:** keine Änderungen an Python/JS-HLM-Implementierung in A1.

---

## 7. Acceptance Gates

| Gate | Ergebnis |
|------|----------|
| Neuer HLM-Projektordner | PASS |
| Master-Plan vollständig, unverändert | PASS (SHA oben) |
| SHA-256 dokumentiert | PASS |
| Cursor-Regel HLM | PASS |
| Phase Tracker (A–J) | PASS |
| Decision Log | PASS |
| Known Issues | PASS |
| Branch/HEAD dokumentiert | PASS |
| Keine Handelslogik geändert | PASS |
| Keine Indikatoren/Pool geändert | PASS |
| Keine Module verschoben | PASS |
| Keine Production-Änderungen | PASS |
| Keine Exchange-Orders | PASS |
| Fremdes WIP nicht überschrieben | PASS |

---

## 8. Konflikte / Blocker

- **KI-002:** Paralleles uncommitted WIP im Worktree — vor künftigen Commits Allowlist.
- **KI-001 / KI-005:** Vorherige HLM-Codephasen (P7A dry) nicht als V1-abgenommen; Audit B1/B2 ausstehend.
- **Offene Entscheidungen** im Master-Plan — keine Implementierungsfreigabe.

Kein A1-Blocker für Speicherung der Spezifikation.

---

## 9. Handelslogik

**Bestätigung:** In HLM-A1 wurde **keine** Handelslogik, **kein** Order-Code und **kein** bestehendes `hlm_*`-Modul geändert. Nur Dokumentation und Cursor-Regel.

---

## 10. Exchange-Orderaktionen

**Bestätigung:** Keine privaten Bybit-Aufrufe, keine Order Create/Amend/Cancel in A1.

---

## Nächste Phase (nur Vorschlag — keine Freigabe)

**HLM-A2:** Read-only Git/Workspace-Audit und sichere Baseline dokumentieren.

**STOP.**