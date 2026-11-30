# HLM-C-LIVE-READ — Private Bybit Read-only Verification

**Endstatus:** `HLM_C_LIVE_READ_VERIFIED`  
**Zeitpunkt (UTC):** 2026-11-30T13:33:07Z  
**Symbol:** DOGEUSDT  
**Master-Plan SHA-256:** `98a292cd15bdea915f0753433e060b4676a6a3efbeebbdee6cf55a1caa59720d` (unverändert)

---

## Methode

- **Serverseitiger Smoke** (kein ungesicherter HTTP-Test):  
  `hedge_line_manager_v1/scripts/hlm_c_live_read_smoke.py`
- **Credentials:** kanonisch `pools+ob+delta_bot/research/manual_long_box_live_sync_v1/order_settings/env/.env.local` via `load_dotenv_chain()` (keine Ausgabe von Secrets).
- **Pools root:** `HLM_DEV_POOLS_ROOT=/home/telgenbuescher/projects/pools+ob+delta_bot`
- **Gates:** `HLM_DEV_MODE=1`, `HLM_PRIVATE_READ_ENABLED=1`, `assert_orders_sandbox()` → **PASS**
- **Dashboard-Routen** `/api/research/hlm/exchange/*` bei diesem Lauf **nicht** extern exponiert (Auth erforderlich); Verifikation über Modulpfad.

---

## Sicherheitsgate

| Prüfung | Ergebnis |
|---------|----------|
| `private_read_enabled` | **true** |
| Order-Writes | **deaktiviert** (`order_writes_disabled: true`) |
| `MANUAL_LONG_BOX` prepare (Dev) | **403** (Regression `test_dev_order_routes_still_blocked`) |
| Credentials im Log/Report | **keine** |

**Kleinfix während C-LIVE:** `assert_private_read_allowed()` ruft vor Key-Check `load_dotenv_chain()` auf (sonst false BLOCKED trotz vorhandener `.env.local`).

**Open Orders:** Fallback-`_signed_get` entfernt; nur kanonisch `BybitOrderManager.fetch_open_orders_direct` mit `orderFilter=Order` + `StopOrder` (vorher Signaturfehler bei leerem Stop-only-Resultat).

---

## Ausgeführte Endpunkte (Live)

| Endpoint | retCode / ok | Notiz |
|----------|----------------|-------|
| GET `/v5/position/list` (via `fetch_positions_direct`) | **ok** | idx 1 + 2 getrennt |
| GET `/v5/order/realtime` (via `fetch_open_orders_direct`) | **ok** | 0 offene Orders |
| GET `/v5/market/instruments-info` (public) | **retCode 0** | HTTP 200 |
| GET `/v5/account/fee-rate` | **ok** | DOGEUSDT |
| GET `/v5/account/wallet-balance` | **ok** | UNIFIED |
| GET `/v5/account/info` | **ok** | — |

---

## DOGEUSDT Instrument (Live, public)

| Feld | Wert |
|------|------|
| status | Trading |
| priceScale | 5 |
| tickSize | 0.00001 |
| qtyStep | 1 |
| minOrderQty | 1 |
| minNotionalValue | 5 |
| maxMktOrderQty | 5991100 |

**HLM-Modul:** `hlm_instrument_precision_v1` — `tick_match: **true**` gegen Live.

---

## Fee Rates (Live)

| | |
|--|--|
| makerFeeRate | 0.0002 |
| takerFeeRate | 0.00055 |

---

## Account / Margin (Live)

| Feld | Wert |
|------|------|
| marginMode | REGULAR_MARGIN |
| accountType (wallet) | UNIFIED |
| totalAvailableBalance (USDT-äquivalent) | ~4.1036 |
| unifiedMarginStatus | 5 (Bybit-Enum; **kein** HLM-Setup daraus abgeleitet) |

**Hedge Mode:** Position-API liefert **beide** `positionIdx` 1 und 2 für DOGEUSDT (leere Slots bei size=0) → Account unterstützt Hedge-Index-Trennung; kein aktives HLM-Setup eröffnet.

---

## Positionen DOGEUSDT (Live)

| positionIdx | size | avgPrice | markPrice | positionStatus | isReduceOnly |
|-------------|------|----------|-----------|----------------|--------------|
| 1 (Long) | 0 | 0 | ~0.0582 | Normal | false |
| 2 (Short) | 0 | 0 | ~0.0582 | Normal | false |

**Zuordnung HLM:** `hlm_bybit_readonly_v1` Long/Short-Split **korrekt** (je eine Zeile pro Index). Keine Übernahme in Setup-Ledger.

---

## Open Orders (Live)

**Anzahl:** 0  
Keine Änderung an fremden Orders.

---

## Regression

```bash
cd dashboard && python -m pytest research_charts/tests/test_hlm*.py -q
```

**100 passed** (Referenz erfüllt).

---

## WebSocket-Architektur (READ-ONLY Audit)

### Option A — Vorhandener Fanout (Collector :8787)

- **publicTrade** Fanout (`/api/trade_fanout/*`) — z. B. `pools+ob+delta_bot/research/mc_alert_p2f/price_alert_monitor.py`
- **Nicht** geeignet für private `execution.fast.linear` oder Setup-Ledger (nur öffentliche Trades).

### Option B — Empfohlen: isolierter HLM-Worker (preferred)

| Baustein | Kanonischer Pfad | Rolle |
|---------|------------------|-------|
| Fast execution parsing | `mc_order_02_fast_execution_probe.py` (`classify_execution`, topic `execution.fast.linear`) | Observe-only Referenz |
| Full execution / position | `spread_hlm_rebuild_dev/core/websocket_client.py` (`BybitWebSocketClient` — topics `execution`, `position`, `order`, `stop_order`) | Bot/Runtime WS (nicht an HLM gebunden) |
| Accounting merge | `hlm_execution_merge_v1.py` | HLM-Ledger |
| Dedupe persistent | `hlm_recovery_v1.PersistedExecDedupe` | Restart-safe |
| REST Snapshot | `hlm_bybit_readonly_v1` | Reconcile / Freshness |

**Call-Chain (Zielbild, noch nicht implementiert):**

`HLM worker process` → lädt Credentials wie MLB → `BybitWebSocketClient` **oder** schlanker Adapter aus Probe-WS-Loop → Events → `hlm_execution_merge_v1` → `hlm_setup_ledger_v1` → optional REST-Refresh `fetch_positions` / `fetch_open_orders`.

**Keine** Änderung an Collector/systemd/Prod-Dashboard-WS in diesem Lauf.

---

## Offene Punkte

| ID | Thema |
|----|--------|
| WS-1 | Kein dauerhafter HLM-Worker-Prozess (nur REST verifiziert) |
| WS-2 | `execution.fast.linear` nicht an Dashboard-Prozess gebunden |
| HTTP-1 | Live-Read über HTTP nur mit Auth + gleichen Gates — separates Browser-E2E optional |

---

## Bestätigungen

| Claim | |
|-------|---|
| Keine Exchange-Orderaktionen | **Ja** |
| Production :3000 unverändert | **Ja** |
| Kein Commit/Push | **Ja** |
| Keine Fremd-WIP-Dateien geändert | **Ja** (nur `hlm_bybit_readonly_v1.py`, Smoke-Skript, dieser Report) |

---

## Artefakt

Sanitized JSON (ohne Secrets): `hedge_line_manager_v1/reports/.hlm_c_live_read_smoke_sanitized.json` (nur Server-Artefakt, nicht committen ohne Review).