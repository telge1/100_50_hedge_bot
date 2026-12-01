# HLM LIVE P7A — Persönlicher REAL-Funktionstest (Production Chart)

**Ziel:** Keine separate Probe-Engine. Test auf dem normalen Dashboard  
`http://dash.immotel.de:8080/live-charts/research?`

## Readiness Gate (vor erstem REAL START)

1. Ownership/Cancel-Konflikte: `BybitOrderManager.cancel_all_orders` → selektiv wenn HLM-Guard aktiv.
2. Dual Consent auf dem Server:
   - `HLM_LIVE_PREVIEW_ENABLED=1`
   - `HLM_LIVE_USER_REAL_ARMED=1`
   - `HLM_LIVE_REAL_WRITES=1`
3. `POST /api/research/hlm/live/real/preflight` — Mindestmenge für 25 %-Teilorders, bestehende Long-Position, Margin-Hinweis.
4. Production-Dashboard mit P7A-Branch neu starten (Code auf Disk ≠ laufender Prozess).

## Start (Variant B — bestehende Long-Position)

1. Kleine Long-Position manuell auf Bybit.
2. LIVE-Preview im Chart vorbereiten (`planned_long_qty` ≥ Preflight-Minimum).
3. START REAL mit Body:
   - `adopt_existing_long_confirmed: true`
   - `user_confirm_adopt: true`
4. Audit: `POST /api/research/hlm/live/real/audit/tail`

## Funktionssequenz (horizontal lines, persönlich)

| Schritt | Aktion | API / Verhalten |
|--------|--------|-----------------|
| Hedge-Open-Linie | Linie zuweisen + Order | `POST …/real/line/submit` mit `live_line_ref` |
| Linie verschieben | Drag im Chart | `POST …/live/preview/drag` → `real_cancel_replace` wenn Session aktiv |
| Linie löschen | Cancel | `POST …/real/line/cancel` |
| Linie neu | Submit erneut | `…/real/line/submit` |
| Fills / Close / Re-Hedge | Worker + Exchange | Nach Fill Reconcile; Mock-Engine unverändert für Regression |

## Audit-Felder (JSONL)

Symbol, setup_id, drawing_id, order_link_id, order_id, order_params, exchange_confirm, cancellation, replacement, positions (snapshots), actual_exchange_writes.

## Rollback

- Guard: `write_guard_symbol(..., live_armed=False)` bzw. Eintrag in `hlm_active_live_symbols.json` entfernen.
- Env: `HLM_LIVE_REAL_WRITES` und `HLM_LIVE_USER_REAL_ARMED` zurück auf leer/0.
- Session-Dateien: `user_data/hlm_live_real_exec_v1/`, Audit: `hlm_live_real_audit_v1/`.

## Grenzen (unverändert)

- Keine Exchange-Writes während Cursor-Implementierung (CI ohne Consent-Flags).
- Kein automatischer Echtgeldtest durch Cursor.
- Simulator/Mock-Pipeline vollständig erhalten.