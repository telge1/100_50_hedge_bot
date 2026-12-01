# HLM V1 — Verbindliches Decision Log (P5B Benutzerfreigabe)

**Datum:** 2026-12-01  
**Status:** BINDING — KEEP IT SIMPLE V1  
**Worktree:** `/home/telgenbuescher/projects/spread_hlm_live_dev` (mock / execution-locked)

---

## DL-V1-001 — Oberster Grundsatz

Strategie ausschließlich durch horizontale HLM-Orderlinien. Bot = technische Orderverwaltung. Keine Pool-Auto-Auswahl, keine Optimierung, keine Extra-Buttons (insb. kein STOP/PAUSE in V1), keine zusätzlichen Indikatoren/Statistiken.

## DL-V1-002 — Bedienung nur über Linien

START REAL = einmalige Aktivierung (bis gesonderte LIVE-Freigabe **serverseitig gesperrt**). Linie hinzufügen / verschieben (C&R nach Drag End) / löschen (cancel + aus Plan entfernen, kein Auto-Restore).

## DL-V1-003 — Initial Hedge & Re-Hedge

Max Short = 50 % von Q₀. Re-Hedge = **Ziel** 50 %, nicht +50 %. Re-Hedge aus Short 0 % → 50 % **erlaubt**, wenn Linie definiert.

## DL-V1-004 — Zweistufige Short-Reduzierung

1) Close 25 % fallend: 50 % → 25 %. 2) Close Rest steigend: 25 % → 0 % (nicht vor Schritt 1). Weiterer Re-Hedge per Benutzerlinie (25→50 oder 0→50).

## DL-V1-005 — Exchange-seitige Orders

Zulässige Orders auf Bybit (in V1: Mock), Trigger statisch bis User verschiebt; Platzierung zustandsabhängig; nicht alle konkurrierenden blind aktiv.

## DL-V1-006 — Combined BE & Exits

Nach relevantem Fill: Accounting + DL-007 Dynamic TP/SL. Long TP / Short SL **jederzeit manuell verschiebbar**; mathematischer BE unverändert; nach nächstem Fill wieder Auto-DL-007. Schutzlinien nicht versehentlich löschbar bei offener Position.

## DL-V1-007 — Tick-Regel (Korrektur Dokumentation)

**DL-007:** `dl007_be_tick_exit_prices` — Long TP = tradeable BE + 1 tick; Short SL = tradeable BE − 1 tick (`round_trade_price`).  
**DL-008:** `plan_dl008_cancel_replace_recovery` — **nur** Failed C&R Recovery; **nicht** Tick-Offset. F0G_PREVIEW_BLOCKER in älteren Texten verwies fälschlich DL-008 auf Tick.

## DL-V1-008 — Fallback

Aktive unfilled Conditional = kein Fehler. Replace fehlgeschlagen → DL-008 Restore prior protection wenn gültig; unknown status → kein blind resend.

## DL-V1-009 — Emergency Hedge 100:100

Normale Order + Fallback endgültig scheitern → Emergency Short = Long − Short (nur Lücke).

## DL-V1-010 — Emergency Lock

Long qty = Short qty bestätigt → alle HLM-Setup-Orders canceln + confirm → EMERGENCY_LOCK; keine Auto-Reaktivierung; BE UI „nicht regulär“; manuelle Weiterführung.

## DL-V1-011 — Emergency Close

Emergency Hedge endgültig scheitern → reduce-only market close beide Legs; keine Doppel-Orders; unknown → CRITICAL, kein Fake-Success.

## DL-V1-012 — Funding

V1: **Funding ignorieren**. Combined BE Kennzeichnung „ohne Funding“. Keine WS-Funding-Integration in V1.

## DL-V1-013 — Bot-Isolation

HLM ändert keine fremden Orders; fremde Bots ändern keine HLM-Orders (`orderLinkId` / ownership). Kein globaler Cancel-All für HLM ohne Klärung außerhalb Worktree.

---

*MASTER_PLAN unverändert. Production Simulator unverändert.*