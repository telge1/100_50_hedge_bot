# HLM V1 — Known Issues

Einträge dokumentieren Blocker; keine stillen Workarounds in der Spezifikation.

## KI-001 — Vor A2 unverifizierter Code-Stand

- **Beschreibung:** Vorherige Phasen (P6/P7A u. a.) sind im Branch vorhanden, aber laut Master-Plan **nicht** als V1-abgenommen markiert.
- **HEAD bei A1:** `e2e2257c` (zu verifizieren in A2).
- **Aktion:** B2 Canonical Code Audit.

## KI-002 — Parallele WIP im Worktree (nicht von A1 berührt)

- **Beschreibung:** Uncommitted/geändert u. a. `dashboard/research_charts/clickhouse_source.py`, `dashboard/static/research_trp/style.css`, Market-Activity-WIP (untracked).
- **Risiko:** Fremde Session-Arbeit; A1 hat diese Dateien nicht geändert.
- **Aktion:** Vor Commits strikte Allowlist; siehe A2-Baseline.

## KI-003 — Offene Master-Plan-Entscheidungen

- **Beschreibung:** Abschnitt „Offene Entscheidungen — nicht improvisieren“ (Close-Rest-Priorität, Partial TP/SL, ungültiger BE, Timeouts, Emergency-Fallback, …).
- **Aktion:** Vor betroffener Implementierungsphase Nutzerfreigabe (Decision Log).

## KI-004 — Apache-Browser-E2E ohne Session

- **Beschreibung:** Integrations-Drag-Tests gegen `dash.immotel.de:8080` erfordern Auth; nicht als PASS ohne Beleg.
- **Aktion:** E5 / Phase I mit dokumentierten Lauf.

## KI-006 — Master-Plan-Integrität (A1B) — **geschlossen A1C**

- **Stand A1C:** `docs/MASTER_PLAN.md` 15732 B, SHA `98a292cd15bdea915f0753433e060b4676a6a3efbeebbdee6cf55a1caa59720d` verifiziert.

## KI-007 — Regressionstest Dev-Sandbox (AUTO-V1)

- **Beschreibung:** `test_dev_order_routes_still_blocked` benötigt `HLM_DEV_POOLS_ROOT` im Test (403-Payload ruft `dev_runtime_banner()`).
- **Aktion:** Test-Fix in `test_hlm_hedge_v1.py` (uncommitted); erneut `pytest research_charts/tests/test_hlm*.py`.

## KI-005 — P7A nur Dry-Run

- **Beschreibung:** `hlm_exit_orders_v1` nutzt In-Memory-Book, nicht kanonisches `exchange_adapter` / `trading-stop`.
- **Aktion:** E-Phasen + B1; kein Live bis Sicherheitsgates.