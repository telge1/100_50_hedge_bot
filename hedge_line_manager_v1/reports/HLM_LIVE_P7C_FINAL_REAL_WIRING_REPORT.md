# HLM LIVE P7C — Final REAL Wiring Report

**End status:** `HLM_LIVE_P7C_PRODUCTION_READY_FOR_PERSONAL_REAL_TEST_LOCKED`  
**Actual exchange writes during P7C:** `0`

## Recovery

| Item | Value |
|------|--------|
| Dev commit | `e3a1a00a` — `feature/hlm-live-execution-v1` |
| Dev recovery tag | `recovery-pre-hlm-p7c-20261201` |
| Remote | `github.com:telge1/100_50_hedge_bot.git` (pushed) |

## Fertiggestellte REAL-Verbindungen

### Execution / Session
- `HlmLiveRealSession`: START, Adopt (Variant B), line submit/cancel, cancel-replace on drag
- `HlmLiveRealExecutor`: conditional orders, trading-stop Full TP/SL, position reconcile
- `cancel_all_orders` → `cancel_symbol_orders_for_bot_safety` (HLM guard)

### Worker / Fills (kanonische Kette)
```
Bybit WS execution (fast/full)
  → hlm_live_real_worker_bridge_v1 (queue + optional listener)
  → HlmWorkerEngine.ingest_ws_message
  → hlm_execution_merge_v1 (dedupe)
  → hlm_worker_ownership_v1
  → setup ledger / accounting
  → compute_combined_be
  → hlm_live_real_exit_sync_v1 → plan_dynamic_be_exit_sync → submit_trading_stop (when armed)
```

### Chart (ohne Terminal)
- START REAL Button (frei wenn `real_execution_armed()` serverseitig)
- Linie zuweisen → `/live/real/chart/assign` (+ submit wenn Session aktiv)
- Linie löschen → `/live/real/chart/clear`
- Drag → `/live/preview/drag` + `real_cancel_replace`
- Status-Poll → `/live/real/state` (3s, bestätigte Orders/BE)

### Audit
- JSONL `hlm_live_real_audit_v1.py` — Start, Adopt, Submit, Cancel, CR, Worker, Trading-Stop

## Production Integration

| Item | Value |
|------|--------|
| Repo | `spread_recovery_hedge_short_dev` |
| Branch | `feature/hlm-live-p7a-production` (commit folgt nach Staging-Commit) |
| Base prod | `feature/ema-touch-structure-v2` (merge separat nach Review) |
| Pre-deploy tag (existing) | `recovery-pre-hlm-p7a-20261201` |

### Feature Flags (Deployment-Ziel, **nicht** in diesem Auftrag gesetzt)
- `HLM_LIVE_PREVIEW_ENABLED=1`
- `HLM_LIVE_USER_REAL_ARMED` **leer/0**
- `HLM_LIVE_REAL_WRITES` **leer/0**
- `HLM_LIVE_MOCK_EXECUTION` **leer/0**

**Dashboard restart Port 3000:** Nur nach expliziter Freigabe — siehe Runtime-Abschnitt.

## Regression (Dev)

| Suite | Result |
|-------|--------|
| `test_hlm_live_p*.py` + worker | **86 passed** |
| P7C wiring | **1 passed** (worker ingest, writes=0) |

## DOGEUSDT Preflight (read-only Meta, keine Position)

Instrument-basierte Min-Qty-Analyse (ohne live Private Read wenn Credentials fehlen):

- Siehe `build_real_preflight(symbol='DOGEUSDT')` → `min_qty_analysis.min_planned_long_qty`, `hedge_50_qty`, `close_25_qty`
- Margin-Hinweis: `planned_qty_checks` + `margin_notes` (Emergency ≈ 2× normal hedge qty Schätzung)

**Live Private Read (Hedge Mode, offene Positionen, Margin):** `HLM_PRIVATE_READ_ENABLED=1` + Credentials — **in diesem Auftrag nicht auf Production ausgeführt** (0 Writes Policy).

## Ownership Runtime

- Code-Pfad verifiziert: `order_manager.cancel_all_orders`, `fixed_cycle_strategy` exit-cancel, selective HLM preserve
- **Offen:** Live-Prozess-Parity (watchdog/fast execution) auf Port 3000 gegen deployed SHA — manuell nach Restart

## Verbleibende Blocker

1. **Emergency/Fallback REAL-Executor** — Mock-Pfad (`hlm_live_mock_emergency_v1`) nicht vollständig auf REAL gemappt; DL-008 Fallback bei fehlgeschlagenem Submit nur teilweise.
2. **HLM exit drag im Chart** (`hlm-exit:` Overlays) — REAL `execute_exit_drag` vorhanden, Chart-Hook noch über bestehenden Exit-Pfad (nicht P7C-Hauptpfad).
3. **Browser UAT** auf `dash.immotel.de` — benutzerseitig.
4. **Production Dashboard PID** — Restart ausstehend (Code auf Disk ≠ laufender Prozess ohne Deploy).

## Personal REAL Test

Nach **dual consent** + Dashboard-Restart: Checkliste `HLM_LIVE_P7A_PERSONAL_REAL_TEST_CHECKLIST.md`.

**Keine Echtgeld-Aktivierung durch Cursor.**