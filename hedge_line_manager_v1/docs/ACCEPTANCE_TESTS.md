# HLM V1 — Acceptance Tests (Index)

**Verbindliche Quelle:** `MASTER_PLAN.md` Abschnitt **„Akzeptanztests“**.

## Prinzipien

- Lokale Unit-/Regression-/Fehlerinjektion: **Pflicht** für jede implementierte Teilphase (R09).
- Praktische Exchange-Tests: **Bybit Live**, nur mit dokumentierter Freigabe (Symbol, Größe, Aktionen, Verlust-/Zeitlimit, Cleanup).
- Kein PASS ohne Beleg (R16): Befehle, Resultate, anonymisierte IDs bei Live-Tests.

## A1 Acceptance (Specification)

| ID | Kriterium | Nachweis |
|----|-----------|----------|
| A1-01 | Ordner `hedge_line_manager_v1/` | Dateisystem |
| A1-02 | `MASTER_PLAN.md` vollständig, unverändert | SHA-256 in A1-Report |
| A1-03 | Phase Tracker, Decision Log, Known Issues | `docs/` |
| A1-04 | Cursor-Regel HLM | `.cursor/rules/hedge-line-manager-v1.mdc` |
| A1-05 | Keine Handelslogik geändert | Git-Diff-Scope A1 |
| A1-06 | Keine Exchange-Orders | A1-Report Bestätigung |

## Folgephasen

Detaillierte Testfälle (S01–S15, Cancel-Fill-Race, Emergency, Browser, Restart, …) werden phasenweise in `reports/` und nach Master-Plan „Akzeptanztests“ ergänzt — **nicht** in A1 vorausimplementiert.

Bestehende automatiserte Tests (z. B. `dashboard/research_charts/tests/test_hlm_*`) bleiben erhalten; Abnahme gegen Master-Plan erst nach B2/E–I.