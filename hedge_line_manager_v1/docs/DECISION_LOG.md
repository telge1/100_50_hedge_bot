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

## 2026-11-30 — DL-007 — E-Exit: Combined BE überschritten, profitabler Full Close (Nutzerlabel DL-006 Exit)

- **Entscheidung:** Wenn Mark ≥ tradeable Combined BE **und** erwarteter Gesamt-Netto-P&L nach Schließungsgebühren (Mark als Exit-Preis) ≥ 0 → **prepare** vollständiger Reduce-only Market Close beider Positionen (`hlm_exit_decisions_v1.plan_dl006_profitable_full_close`). Kein Submit ohne separate Live-Freigabe.
- **Nicht:** keine Schließung bei negativem Erwartungswert; keine Schätzung ohne `accounting_status=ok`.

## 2026-11-30 — DL-008 — E-Exit: Tick-offset TP/SL + Restpositions-Close (Nutzerlabel DL-007 Exit)

- **Entscheidung:** Long TP = tradeable BE + 1 Tick; Short SL = tradeable BE − 1 Tick (`dl007_be_tick_exit_prices`). Nach **WS-bestätigtem** finalem Exit einer Seite (nicht `HEDGE_CLOSE_25` / Re-Hedge-Partials) → **prepare** Reduce-only Market für verbleibende Seite; Duplicate-Guard via `prior_close_order_id`.
- **Integration:** `hlm_exit_sync_v1`, `bootstrap_be_exit_prices`.

## 2026-11-30 — DL-010 — F0 Manual Fill Simulation Lab

- **Entscheidung:** Developer Chart (Port 3001) erhält **Manual Simulation Lab** — isolierte `sim_setup_id` (`*-manual-sim`), persistente SIM-Ledger-Dateien, synthetische Exec-/Order-IDs, Einspisung über `replay_ledger` / `apply_fill` (gleiche End-State-Pipeline wie Worker-Ledger). UI: Market/Limit-Entry-Prepare, Simulate Fill per Aktionslinie, Reset, History — **keine** Exchange-Writes.
- **Nachweis:** `hlm_manual_sim_lab_v1.py`, API `/api/research/hlm/sim/*`, Panel-Erweiterung.

## 2026-11-30 — DL-011 — F0 Market/Limit Entry UI (genehmigt)

- **Entscheidung:** Hedge Manager Panel zeigt Order-Typ, Qty, Preis, Notional-/Gebührenschätzung (Taker 0,00055), Prepare / Simulate Entry Fill / Cancel / Reset. Market: Benutzer setzt angenommenen Fill-Preis explizit.

## 2026-11-30 — DL-009 — E-Exit: Cancel-Replace Recovery (Nutzerlabel DL-008 Exit)

- **Entscheidung:** Fehlgeschlagenes Cancel & Replace → Reconciliation-Schritte, kontrollierter Wiederherstellungsversuch der vorherigen Schutzorder (Trading-Stop prepare), sonst `CRITICAL_SAFETY` mit `emergency_user_release_required` — **keine** automatische Emergency-Orderausführung (`auto_emergency_execute=False`).
- **Integration:** `hlm_exit_cancel_replace_v1` + `plan_dl008_cancel_replace_recovery`.