# HLM V1 — Decision Log

Einträge nur bei ausdrücklicher Nutzerfreigabe oder dokumentierter Klärung. **MASTER_PLAN.md** nicht ohne Nutzerfreigabe ändern.

## 2026-11-30 — DL-001 — A1 Projektinitialisierung

- **Entscheidung:** Fachlicher Ordner `hedge_line_manager_v1/` am Repository-Root von `spread_hlm_rebuild_dev` angelegt (nicht unter `dashboard/`), damit Spezifikation und Reports unabhängig vom Runtime-Code bleiben.
- **Grundlage:** Master-Plan Abschnitt „Ablage und Ausgangslage“.
- **Master-Plan:** unverändert übernommen als `docs/MASTER_PLAN.md` (Rev. 1.1, Text aus Nutzerlieferung HLM-A1).
- **Live-Test:** Master-Plan Rev. 1.1 — kein verpflichtendes Testnet; Echtgeld nur mit expliziter Freigabe (in A1 keine Orders).

## 2026-11-30 — DL-003 — A1B Spec-Integrität

- **Befund:** Referenz-Original `HLM_MASTER_PLAN_V1.md` (15732 B, SHA `98a292cd15bdea915f0753433e060b4676a6a3efbeebbdee6cf55a1caa59720d`) auf Server/Worktrees nicht auffindbar; gespeicherte Kopie 15620 B, SHA `8244625a204b8166ac0faa536176b97a40f8221289ed1160254f686ebac6ae08`.
- **Entscheidung:** Keine Rekonstruktion aus Chat; A1 als PARTIAL; Korrektur erst nach Nutzer-Lieferung der Originaldatei + Freigabe.

## 2026-11-30 — DL-006 — HLM-D isolierter Worker (Architektur B)

- **Entscheidung:** Separater **HLM-Worker-Prozess** (`hedge_line_manager_v1/worker/`) — private WS **read-only**, Accounting über `hlm_execution_merge_v1` / Ledger; Status via `hlm_worker/status.json`; Dashboard nur **authenticated** `GET /api/research/hlm/worker/status`.
- **Nicht:** keine Order-Writes, kein Collector/Fanout-Eingriff, kein Produktions-WS-Client-Umbau.
- **Credentials:** kanonisch pools `order_settings/env/.env.local`; Run-Script fallback wenn `orders_hlm_dev` keine Cred-Datei hat.

## 2026-11-30 — DL-005 — HLM-AUTO-V2 Implementierung + private Reads

- **Entscheidung:** Ein autonomer Implementierungsdurchlauf mit dependency-aware Fortsetzung; erlaubt sind eindeutig spezifizierte Code-Änderungen, lokale Tests, isoliertes Dev-Dashboard, **private Bybit-REST-Reads** nur bei `HLM_DEV_MODE=1`, `HLM_PRIVATE_READ_ENABLED=1`, Sandbox (`HLM_DEV_ORDERS_ENABLED` verboten), vorhandene Credentials via pools `order_settings`.
- **Nicht erlaubt:** Echtgeldorders, Commit/Push, MASTER_PLAN-Edit, fremdes WIP, Production/Nginx/Firewall.
- **Statusmodell:** NOT_STARTED | IMPLEMENTED | LOCAL_VERIFIED | EXCHANGE_VERIFICATION_PENDING | BLOCKED | FULLY_VERIFIED.

## 2026-11-30 — DL-004 — HLM-AUTO-V1 temporäre Phasen-Fortsetzung

- **Entscheidung:** Nutzer erlaubt für **einen** autonomen Durchlauf die automatische Fortsetzung zwischen Teilphasen **nur** wenn jeweilige Acceptance Gates **PASS** sind.
- **Unverändert:** Keine Live-Orders, kein Commit/Push ohne Nutzer, MASTER_PLAN nicht editieren, offene Strategiefragen nicht improvisieren.
- **Gültigkeit:** Nur Session HLM-AUTO-V1; keine dauerhafte Änderung der Governance in AGENTS.md oder Cursor Rule.

## 2026-11-30 — DL-002 — A1 kein Commit ohne Freigabe

- **Entscheidung:** HLM-A1-Artefakte bleiben bis zur Nutzerprüfung **uncommitted** (Nutzeranforderung STOP / kein Push ohne Freigabe).
- **Grundlage:** HLM-A1 Abschnitt 8 + STOP.