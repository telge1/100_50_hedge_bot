# HLM LIVE P7D — Final Production Runtime Report

**End status:** `HLM_LIVE_P7D_PRODUCTION_RUNTIME_READY_EXECUTION_LOCKED`  
**Actual exchange writes during P7D:** `0`

## P7D Implementierung

| Lücke | Ergebnis |
|--------|----------|
| **A. Fallback + Emergency** | `hlm_live_real_fallback_v1` (DL-008 → Restore → Emergency Hedge → Close-all) + `hlm_live_real_emergency_v1`; in `submit_line_order` verdrahtet; **gated** wenn nicht armed |
| **B. Exit-Drag** | `HlmLiveRealSession.execute_exit_drag` + Hook in `hlm_exit_service_v1.handle_exit_chart_event`; Chart `hlm-exit:*` → `real_exit_drag` in Response; JS-Status in `research_charts.js` |

## Git

| Repo | Branch | Commit |
|------|--------|--------|
| Dev | `feature/hlm-live-execution-v1` | `f5f38987` (+ P7C `c0cb7e31`) |
| Dev tag | `recovery-pre-hlm-p7d-20261201` | pushed |
| Production | `feature/ema-touch-structure-v2` | **`11efc1d0`** (fast-forward merge `feature/hlm-live-p7a-production`) |
| Production candidate | `feature/hlm-live-p7a-production` | `11efc1d0` |
| Production tag | `recovery-pre-hlm-p7d-production-20261201` | pushed |

**Rollback:** checkout `recovery-pre-hlm-p7a-20261201` / `recovery-pre-hlm-p7c-production-20261201` auf `feature/ema-touch-structure-v2`; Dashboard neu starten.

## Regression

| Suite | Result |
|-------|--------|
| `test_hlm_*.py` (dev) | **268 passed**, 2 failed (dev-only: nginx snippet, dash_path shim) |
| P7D fallback test | 1 passed |

## Production Runtime

| Item | Value |
|------|--------|
| **Alter PID** | 1673988 (beendet) |
| **Neuer PID** | **1771844** |
| **Listen** | `0.0.0.0:3000` |
| **Git @ runtime** | `11efc1d0676ce8d255fe46d86469203d8ba45254` |
| **Öffentliche URL** | http://dash.immotel.de:8080/live-charts/research? |

### Aktive Flags (Prozess-Env, Neustart)

| Variable | Wert |
|----------|------|
| `HLM_LIVE_PREVIEW_ENABLED` | `1` |
| `HLM_PRIVATE_READ_ENABLED` | `1` |
| `HLM_SIM_ENABLED` | `1` |
| `HLM_LIVE_USER_REAL_ARMED` | *(unset — locked)* |
| `HLM_LIVE_REAL_WRITES` | *(unset — locked)* |
| `HLM_EXIT_LIVE_ARMED` | *(unset)* |
| `HLM_LIVE_MOCK_EXECUTION` | *(unset — SIM bleibt über `HLM_SIM_ENABLED`)* |

**START REAL:** Button sichtbar wenn Server armed — mit obigen Flags **serverseitig gesperrt** (`real_start_allowed=false`).

## DOGEUSDT Read-only Preflight

- **API/Code:** `build_real_preflight('DOGEUSDT')` + `fetch_positions` / `fetch_open_orders`
- **Lauf in dieser Session:** Python-Preflight **timeout** (>8s) beim Instrument-/Qty-Schleifenlauf (Netzwerk/Meta-Fetch) — **keine Live-Positionsdaten in diesem Report persistiert**
- **Empfehlung:** Im eingeloggten Chart `POST /api/research/hlm/live/real/preflight` mit Body `{"symbol":"DOGEUSDT"}` ausführen (read-only, keine Orders)

## Ownership Runtime

| Komponente | Nachweis |
|-----------|----------|
| `order_manager.cancel_all_orders` | Git @ `11efc1d0` — selektiv |
| `fixed_cycle_strategy` | `cancel_symbol_orders_for_bot_safety` |
| Watchdogs `short_hedge` / `100_50_hedge` | `cancel_open_orders_preserving_hlm` in **Repo-Code** |
| Laufende Hedge-Bots auf Host | **keine** lokalen `hedge_bot`/`fixed_cycle` Prozesse zum Zeitpunkt des Neustarts |

**Hinweis:** Voller Ownership-Laufzeit-Nachweis erfordert aktive Bots mit `PYTHONPATH` auf dieses Repo — bei nächstem Bot-Start prüfen.

## Verbleibende Blocker

1. DOGE Preflight-Zahlen (Margin, Min-Q0) — erst nach erfolgreichem Private-Read im UI/Server
2. Emergency-Pfad nur bei `real_execution_armed()` — personal test gated
3. Browser UAT auf dash.immotel.de — Benutzer

## Call-Chain Checkliste (Code vorhanden, nicht Bybit-live-verifiziert)

START REAL, Adopt, Line Assign/Clear/Drag, Worker Tick, Exit Drag, Fallback/Emergency, Audit — **implementiert und regression-getestet (0 writes)**.