# HLM-E1-E4 — Canonical Exchange Exit Order Integration (Prepare-Only)

**Endstatus:** `HLM_E1_E4_LOCAL_VERIFIED`  
**Datum (UTC):** 2026-11-30  
**Branch (uncommitted worktree):** `feature/hlm-recovery-rebuild-v1` @ Basis `ac401c11` / `54ba62a8`  
**Master-Plan SHA-256:** `98a292cd15bdea915f0753433e060b4676a6a3efbeebbdee6cf55a1caa59720d` (verifiziert, unverändert)

| Bestätigung | Wert |
|-------------|------|
| Echte Exchange-Orderaktionen | **Keine** |
| Echte Cancel-/Trading-Stop-Requests | **Keine** |
| Production Deployment | **Unverändert** |
| Commit / Push in diesem Auftrag | **Keine** |
| **EXCHANGE_VERIFICATION_PENDING** | **Ja** (Full vs Partial `tpslMode`, WS-Order-ID) |
| **LIVE_FILL_PROCESSING_PENDING** | **Ja** (unverändert von D-Worker) |

## Ziel (erreicht lokal)

Vorbereitung der Exchange-Orderintegration für E1–E4 ohne Submit-Pfad: Parameterbuilder, Cancel-&-Replace-Zustandsmaschine, dynamische Combined-BE-Synchronisation, Worker-/Dashboard-Anbindung, Ausführungssperre, Tests.

**Nicht bearbeitet:** Phasen F, G, H · keine Live-Freigabe.

---

## Wiederverwendete kanonische / bestehende HLM-Funktionen

| Quelle | Funktion / Modul | Verwendung in E1–E4 |
|--------|------------------|---------------------|
| `orders_hlm_dev/.../bybit_order_manager.py` | `set_tp_long_order`, `set_sl_short_order` | **Referenz** für Endpoint `POST /v5/position/trading-stop` (OM nutzt `tpslMode: Partial` + Größenfelder — HLM Master-Plan **Full** → Gap dokumentiert) |
| `orders_hlm_dev/.../exchange_adapter.py` | TPSL auf Create/Amend | Nicht dupliziert; HLM-Exit-Pfad bleiben Trading-Stop-Calls |
| `hlm_combined_be_v1` | `compute_combined_be` | E4 BE nach Ledger/Position |
| `hlm_exit_orders_v1` | `tradeable_shared_be_price`, `enrich_status_with_exit_orders` | Tick-Rundung + Dashboard-Prepare |
| `hlm_instrument_precision_v1` | `round_trade_price`, `get_instrument_meta` | E1/E2 Trigger-Validierung |
| `hlm_order_ownership_v1` | `setup_order_link_id`, `order_belongs_to_setup` | E3 Ownership / Fremdschutz |
| `hlm_emergency_v1` | `plan_emergency_hedge` | E4 Block bei 100:100 |
| `hlm_setup_ledger_v1` | `HlmAccountingState`, `replay_ledger` | Worker-Ledger → E4 |
| `hlm_exit_adapter_prepare_v1` | Legacy prepare payloads | Unverändert für AUTO-V2-Matrix; neuer Pfad über Trading-Stop-Builder |

**Keine zweite Order-Engine.** Keine Kopie der OM-Cancel-Schleifen in HLM — E3 dokumentiert gezieltes Cancel + `gate_blocked_payload`.

---

## Exakte Call-Chains (Prepare-Only)

### Worker (D → E Anschluss)

```
hlm_worker_engine_v1.WorkerEngine._publish_accounting
  → compute_combined_be(accounting, position_snapshot)
  → hlm_exit_sync_v1.plan_dynamic_be_exit_sync(...)
       → plan_emergency_hedge (BLOCK 100:100)
       → tradeable_shared_be_price
       → pro Leg:
            build_e1_full_long_tp_trading_stop | run_cancel_replace_prepare
            build_e2_full_short_sl_trading_stop | run_cancel_replace_prepare
  → save_worker_status(..., exit_prepare_internal=...)
```

### Dashboard

```
hlm_exit_service_v1 → hlm_exit_orders_v1.enrich_status_with_exit_orders
  → sync_exit_orders (Dry-Book P7A)
  → plan_worker_exit_sync_from_state → plan_dynamic_be_exit_sync
  → exit_exchange_prepare im Status-JSON (nur Anzeige/Bedienung, kein Submit)
```

### E3 Cancel & Replace (10 Schritte → `CrPhase`)

```
run_cancel_replace_prepare(CancelReplaceContext)
  1 VALIDATE_TARGET → 2 CHECK_POSITION → 3 RESOLVE_ORDER_ID (foreign block)
  → 4 CANCEL_TARGETED (gate_blocked_payload, kein HTTP)
  → 5 AWAIT_TERMINAL (REST-ACK-ohne-WS blockiert)
  → 6 RECONCILE_FILLS (cancel_fill_race blockiert)
  → ambiguous status ohne WS blockiert
  → 7 RE_EVAL_NEED → 8 PREPARE_REPLACE (E1/E2 body)
  → 9 VERIFY_NEW_ID (Pending) → 10 PERSIST
```

Jeder Builder ruft `hlm_exit_execution_gate_v1.assert_exit_exchange_writes_forbidden()` auf.

---

## Neue / geänderte Dateien (nur E-Scope)

| Datei | Rolle |
|-------|--------|
| `hlm_exit_execution_gate_v1.py` | Absolute Schreib-Sperre (`HLM_EXIT_LIVE_ARMED`, `HLM_WORKER_ALLOW_ORDER_WRITES`) |
| `hlm_exit_trading_stop_v1.py` | E1/E2 REST-Body + `parameter_matrix()` |
| `hlm_exit_cancel_replace_v1.py` | E3 State Machine |
| `hlm_exit_sync_v1.py` | E4 `plan_dynamic_be_exit_sync`, `plan_worker_exit_sync_from_state` |
| `hlm_worker_engine_v1.py` | Worker publish → E4 prepare |
| `hlm_exit_orders_v1.py` | `exit_exchange_prepare` im enrich |
| `tests/test_hlm_e1_e4_exit_integration_v1.py` | E1–E4 lokale Matrix |

---

## API-Parameter-Matrix (HLM Prepare — Full, Market)

| Phase | HTTP | Body-Felder (linear) | positionIdx | Verbot explizit |
|-------|------|----------------------|-------------|-----------------|
| **E1** | `POST /v5/position/trading-stop` | `category`, `symbol`, `positionIdx`, `tpslMode=Full`, `takeProfit`, `tpOrderType=Market`, `tpTriggerBy` (Default `LastPrice`) | **1** | Long-SL nicht setzen (`do_not_set_stop_loss`) |
| **E2** | `POST /v5/position/trading-stop` | `category`, `symbol`, `positionIdx`, `tpslMode=Full`, `stopLoss`, `slOrderType=Market`, `slTriggerBy` | **2** | Short-TP nicht setzen; **skip** bei `short_qty<=0` |

### Abweichung Kanonisch OM vs Master-Plan (UNVERIFIED)

| Feld | HLM (Master-Plan) | BybitOrderManager (orders_hlm_dev) |
|------|-------------------|-------------------------------------|
| `tpslMode` | `Full` | `Partial` (+ `tpSize`/`slSize` in Payloads) |
| `tpTriggerBy` | `LastPrice` (konfigurierbar) | oft `MarkPrice` (Long TP) |

Live-Test muss bestätigen, ob Full-Market-TP/SL ohne ungewollte Gegenpositionen und ohne Long-SL-Mutation funktioniert.

### E3 Cancel (Prepare)

| Aktion | Endpoint (nur Plan) | Hinweis |
|--------|----------------------|---------|
| Gezieltes Cancel | `POST /v5/order/cancel` mit Setup-`orderId` | Kein Cancel-All |
| SL detach (Referenz OM) | Trading-Stop mit leerem `stopLoss` idx2 | Nur wenn Kanon bestätigt |

---

## Worker-Integration

- **Server:** `hedge_line_manager_v1/worker/hlm_worker_main.py` (unverändert bezüglich Submit) schreibt Accounting + `exit_prepare_internal`.
- **Dashboard:** liest Worker-Status / `enrich_status_with_exit_orders`; **keine** konkurrierende Orderverwaltung im Browser.
- **Multi-Coin-Cancel-Regeln:** nicht angefasst.

---

## Persistente Order-Zuordnung

- Dry-run / lokal: `hlm_exit_order_store_v1` Leg-Records (`order_id`, `order_link_id`, `sync_status`, `ws_confirmed`, `confirmed_price`).
- E3 erwartet Setup-prefix `hlm-setup:{setup_id}:long-tp|short-sl` (`hlm_order_ownership_v1`).
- Fremde `order_link_id` → **BLOCKED** (`foreign_order_ownership`).

---

## Lokale Testergebnisse

```bash
cd dashboard && python -m pytest research_charts/tests/test_hlm*.py -q
```

**125 passed** (110 Baseline + 15 E1–E4)

Abgedeckt u.a.: E1/E2 Parameter, Short-SL bei Size 0, Ownership, REST-ACK ohne WS, C&R Prepared, Cancel-Fill-Race, ambiguous status, foreign orders, Tick/invalid trigger, E4 nach Fills, 100:100 Block, execution gate armed.

---

## Weiterhin offene Exchange-Verifikation

- `tpslMode=Full` vs OM `Partial` auf DOGEUSDT linear.
- Order-ID aus WS `order.linear` / REST nach Trading-Stop (REST-ACK ≠ erstellt).
- Partial-Fill während Cancel & Replace (nur Prepare-Logik; kein Live-Lauf).
- Full-/Partial-Kompatibilität Bybit für kombinierte Hedge-Setups.

Statusflags: **EXCHANGE_VERIFICATION_PENDING**, **LIVE_FILL_PROCESSING_PENDING**.

---

## Offene Sicherheitsentscheidungen (nicht improvisiert)

- KI-003 (F3/F5-Prioritäten, Timeout/Retry zwischen Cancel und Replace) — **keine** erfundenen Retry-Regeln in Code.
- Gewählter `tpTriggerBy`/`slTriggerBy` für Produktion (Last vs Mark vs Index).
- Minimale Margin für vollständige Notfallabsicherung bei ~4.10 USDT beobachteter Margin.

---

## Vorgeschlagener kontrollierter Bybit-Live-Testplan (NICHT AUSFÜHREN)

**Symbol:** DOGEUSDT · **category:** linear  

| Parameter | Planwert / Quelle |
|-----------|-------------------|
| minNotional | 5 USDT |
| tickSize | 0.00001 |
| qtyStep / minOrderQty | aus `GET /v5/market/instruments-info` unmittelbar vor Test |
| Taker Fee | 0.00055 (Ledger-Default) |
| Beobachtete Margin (stale) | ~4.10 USDT — **nicht** als aktuell annehmen |
| Hebel | **keine** automatische Erhöhung |

**Schritte (manuell, nach expliziter Freigabe außerhalb E):**

1. Read-only: Position idx1/idx2, offene Orders, Wallet — Gleichstand mit Worker-Reconcile.
2. `HLM_EXIT_LIVE_ARMED` **bleibt 0** bis separates Live-Ticket; Gate-Test nur in Staging.
3. Kleinstes Setup mit Notional ≥ 5 USDT und Hedge-Ratio laut Master-Plan — **nur** wenn Margin für Long+Short+Emergency ausreicht (separat berechnen).
4. E1 nur Long idx1 TP Market @ tradeable BE ±1 tick; REST + WS Order-ID vergleichen.
5. E2 nur wenn Short-Size > 0; idx2 SL Market; verifizieren kein Short-TP geändert.
6. E3 manuelles Drag → gezieltes Cancel einer Setup-Order → Terminalstatus WS → Replace.
7. Abort-Kriterien: fremde Orders, ambiguous ownership, Cancel-Fill-Race, 100:100 Lock.

**Aktuelle Sperren:** `assert_exit_exchange_writes_forbidden`, Worker `assert_worker_orders_disabled`, Dashboard Dev-Routen blockiert.

---

## Minimale kanonische Adapter-Lücke

Für den **Full**-Modus ohne direkten Python-Import aus `orders_hlm_dev` in den HLM-Runtime-Pfad: Live-Phase benötigt entweder (a) einen dünnen Wrapper um `BybitOrderManager.set_tp_long_order` / `set_sl_short_order` mit explizitem Full-Override **nach** Verifikation, oder (b) bestätigte Bybit-Doku, dass Partial+Size äquivalent zu Full Market für idx1/2 ist. Bis dahin nur Prepare-Builder in HLM.

---

**STOP.** Keine Aktivierung der echten Orderausführung. Kein Commit/Push in diesem Auftrag.