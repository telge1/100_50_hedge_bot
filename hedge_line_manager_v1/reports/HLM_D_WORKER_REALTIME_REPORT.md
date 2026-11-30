# HLM-D-WORKER — Realtime Worker Report

**Endstatus:** `HLM_D_WORKER_WS_VERIFIED`  
**Zusatz:** `LIVE_FILL_PROCESSING_PENDING` (DOGEUSDT ohne offene Positionen / keine Setup-Fills)  
**Master-Plan SHA-256:** `98a292cd15bdea915f0753433e060b4676a6a3efbeebbdee6cf55a1caa59720d`  
**Datum (UTC):** 2026-11-30

---

## Architektur

| Baustein | Pfad |
|----------|------|
| Worker-Einstieg | `hedge_line_manager_v1/worker/hlm_worker_main.py` |
| Start-Script | `hedge_line_manager_v1/scripts/run_hlm_worker_dev.sh` |
| WS (read-only) | `dashboard/research_charts/hlm_worker_ws_v1.py` |
| Accounting | `dashboard/research_charts/hlm_worker_engine_v1.py` |
| Ownership / Quarantine | `dashboard/research_charts/hlm_worker_ownership_v1.py` |
| Status (persist) | `dashboard/research_charts/hlm_worker_status_v1.py` |
| Write-Sperre | `dashboard/research_charts/hlm_worker_guard_v1.py` |
| Singleton-Lock | `dashboard/research_charts/hlm_worker_runtime_v1.py` |
| Dashboard API | `GET /api/research/hlm/worker/status` (auth) |

**Wiederverwendet:** `hlm_fast_execution_v1`, `hlm_execution_merge_v1`, `hlm_recovery_v1`, `hlm_setup_ledger_v1`, `hlm_combined_be_v1`, `hlm_exit_adapter_prepare_v1` (intern), `hlm_bybit_readonly_v1` (REST reconcile), Auth-Muster aus `core/websocket_client.py`, Topics-Referenz `mc_order_02_fast_execution_probe.py`.

---

## WebSocket (Live-Probe)

**Befehl:**

```bash
export HLM_DEV_MODE=1 HLM_PRIVATE_READ_ENABLED=1
export HLM_DEV_POOLS_ROOT=/home/telgenbuescher/projects/pools+ob+delta_bot
export HLM_DEV_USER_DATA_DIR=/home/telgenbuescher/projects/spread_hlm_rebuild_dev/dashboard/research_charts/user_data_hlm_rebuild
./hedge_line_manager_v1/scripts/run_hlm_worker_dev.sh --probe-seconds 15
```

**Verification-Flags (status.json):**

| Flag | Ergebnis |
|------|----------|
| WS_CONNECTION_VERIFIED | **ja** |
| WS_SUBSCRIPTION_VERIFIED | **ja** (alle vier Topics) |
| LOCAL_EVENT_PROCESSING_VERIFIED | **ja** (Handler + Status) |
| LIVE_FILL_PROCESSING_PENDING | **ja** (keine Setup-owned Fills während Probe) |

**Subscriptions:** `execution.fast.linear`, `execution.linear`, `position.linear`, `order.linear`  
**Reconnect:** implementiert (Backoff); **Order writes:** **verboten** (`HLM_WORKER_ALLOW_ORDER_WRITES` → Exception).

---

## Runtime-Isolation

- Eigener Prozess, **fcntl**-Lock `hlm_worker.lock` (Doppelstart blockiert).
- Status/ Ledger unter `{HLM_DEV_USER_DATA_DIR}/hlm_worker/`.
- **Kein** systemd/Prod-Deploy in diesem Auftrag.
- Run-Script: nach `dashboard/.env.hlm_dev` Fallback auf pools-Root wenn `orders_hlm_dev` keine `.env.local` hat.

**Stop:** SIGINT/SIGTERM; Probe-Modus `--probe-seconds N`.

---

## Accounting (lokal verifiziert)

- Fast→Full und Full→Fast Merge mit Fee-Upgrade.
- `execId`-Dedupe persistent (`hlm_recovery_v1`).
- Nur `hlm-setup:{setup_id}:{tag}` → Ledger; fremde Links → **Quarantine**.
- Nach bestätigtem Full-Fill: Ledger → Combined BE → **internes** exit_prepare (kein Bybit-Submit).
- Funding: ausgeschlossen.

---

## Tests

```bash
cd dashboard && python -m pytest research_charts/tests/test_hlm*.py -q
```

**110 passed** (inkl. `test_hlm_worker_realtime_v1.py`, Router worker/status).

---

## Dashboard

- Route registriert; liest `status.json` (keine privaten Kontodaten ohne Auth).
- Production **:3000** unverändert; Dev **:3001** unverändert.

---

## Kanonische WS-Integrationspfad (Dokumentation)

**Empfehlung B (umgesetzt):** HLM-Worker-Prozess + schlanke WS-Schicht (`hlm_worker_ws_v1`) — **kein** Umbau des globalen `BybitWebSocketClient` für MLB/Bots.

**Nicht genutzt:** Collector `trade_fanout` (nur public trades).

---

## Blocker / Pending

| ID | Beschreibung |
|----|------------|
| LIVE_FILL | Kein echter Setup-Fill ohne Order-Ausführung |
| KI-003 | Unbekannte Tags / Close-Rest-Priorität weiterhin nicht auto-mapped |
| ORDERS_POOLS | Dev-`.env.hlm_dev` zeigt default `orders_hlm_dev` — Script-Fallback erforderlich |

---

## Bestätigungen

| Claim | |
|-------|---|
| Keine Exchange-Orderaktionen | **Ja** |
| Production unverändert | **Ja** |
| Kein Commit/Push | **Ja** |
| Master-Plan unverändert | **Ja** |
| Collector/Prod-WS unverändert | **Ja** |

---

## STOP

Keine Aktivierung der Orderausführung. Keine automatische Phase E.