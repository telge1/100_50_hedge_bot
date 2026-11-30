# HLM-AUTO-V2 — Implementation Report

**Datum:** 2026-11-30  
**Gesamtstatus:** `HLM_AUTO_V2_PARTIAL_COMPLETE` (lokal verifiziert; Exchange-Live weiterhin pending)  
**Master-Plan SHA-256:** `98a292cd15bdea915f0753433e060b4676a6a3efbeebbdee6cf55a1caa59720d` (unverändert)

---

## Priorität 1 — Fast Execution (ORIGINAL)

| Feld | Wert |
|------|------|
| Originalpfad | `pools+ob+delta_bot/research/mc_order_02_fast_execution_probe.py` |
| Produktiv | **Nein** (observe-only CLI) |
| Topic | `execution.fast.linear` |
| Dedupe | `seen_exec_ids` / `execId` |
| HLM Runtime | `hlm_fast_execution_v1.py`, `hlm_execution_merge_v1.py` |
| Status | **LOCAL_VERIFIED** (Unit); WS-Laufzeit **EXCHANGE_VERIFICATION_PENDING** |
| Doku | `hedge_line_manager_v1/docs/FAST_EXECUTION_CANONICAL.md` |

---

## Phase C — Read-only

| ID | Implementierung | Status |
|----|-----------------|--------|
| C1 | `hlm_bybit_readonly_v1.fetch_positions` | **IMPLEMENTED** — Gate: `HLM_PRIVATE_READ_ENABLED=1` |
| C2 | bestehendes `hlm_instrument_precision_v1` | **LOCAL_VERIFIED** |
| C3 | `fetch_fee_rate`, `fetch_wallet_balance`, `fetch_account_info` | **IMPLEMENTED** |
| C4 | `fetch_open_orders` + `hlm_order_ownership_v1` | **LOCAL_VERIFIED** (Filter); Live-Read **EXCHANGE_VERIFICATION_PENDING** |

**API (Dev, auth):** `/api/research/hlm/exchange/readiness|positions|orders|account` — 403 wenn Gate fehlt.

---

## Phase D — Realtime Accounting

| Komponente | Modul | Status |
|------------|-------|--------|
| Fast parse/dedupe | `hlm_fast_execution_v1` | **LOCAL_VERIFIED** |
| Fast+Full merge | `hlm_execution_merge_v1` (upgrade on duplicate execId) | **LOCAL_VERIFIED** |
| Ledger | `hlm_setup_ledger_v1` (wiederverwendet) | **LOCAL_VERIFIED** |
| Combined BE | `hlm_combined_be_v1` (wiederverwendet) | **LOCAL_VERIFIED** |
| Persistent dedupe | `hlm_recovery_v1.PersistedExecDedupe` | **LOCAL_VERIFIED** |
| Live WS feed | — | **BLOCKED** bis WS-Anbindung freigegeben |

---

## Phase E — Exit Orders

| Teil | Status |
|------|--------|
| P7A dry (bestehend) | **LOCAL_VERIFIED** |
| Adapter prepare payloads | `hlm_exit_adapter_prepare_v1` + `exit_adapter_prepare` in `enrich_status_with_exit_orders` | **LOCAL_VERIFIED** |
| Kanonischer `exchange_adapter` submit | **EXCHANGE_VERIFICATION_PENDING** / Writes **BLOCKED** |

---

## Phase F — Hedge Management (Math / Planung)

| ID | Modul | Status |
|----|-------|--------|
| F1 | `initial_hedge_qty` | **LOCAL_VERIFIED** |
| F2 | `partial_close_25_qty` | **LOCAL_VERIFIED** |
| F4 | `re_hedge_target_qty` | **LOCAL_VERIFIED** |
| F3/F5 | Close-Rest vs Repeat-Pair Priorität | **BLOCKED** (KI-003) |
| F6 | Ledger + BE nach Fill (Fixtures) | **LOCAL_VERIFIED** |
| Live Ausführung | — | **BLOCKED** (Order-Sperre) |

---

## Phase G — Emergency

| Teil | Modul | Status |
|------|-------|--------|
| Hedge gap qty | `hlm_emergency_v1` | **LOCAL_VERIFIED** |
| Lock 100:100 | `plan_emergency_hedge` | **LOCAL_VERIFIED** |
| Close All prepare | `plan_emergency_close_all` | **LOCAL_VERIFIED** |
| Cancel competing entries / Live | **EXCHANGE_VERIFICATION_PENDING** |

---

## Phase H — Recovery

| Teil | Status |
|------|--------|
| Persistente execId-Dedupe | **LOCAL_VERIFIED** |
| Cancel-Fill-Race (voll) | **EXCHANGE_VERIFICATION_PENDING** |
| WS reconnect | **NOT_STARTED** (kein WS in Dev) |

---

## Tests

```bash
cd dashboard && python -m pytest research_charts/tests/test_hlm*.py -q
```

**Ergebnis:** **100 passed** (inkl. `test_hlm_auto_v2_matrix_v1.py`, Router-Registration erweitert).

Kein Anspruch auf Live-Exchange-PASS.

---

## Geänderte / neue Dateien (Auszug)

**Neu (untracked bis Commit):**

- `dashboard/research_charts/hlm_fast_execution_v1.py`
- `dashboard/research_charts/hlm_execution_merge_v1.py`
- `dashboard/research_charts/hlm_bybit_readonly_v1.py`
- `dashboard/research_charts/hlm_hedge_targets_v1.py`
- `dashboard/research_charts/hlm_emergency_v1.py`
- `dashboard/research_charts/hlm_order_ownership_v1.py`
- `dashboard/research_charts/hlm_recovery_v1.py`
- `dashboard/research_charts/hlm_exit_adapter_prepare_v1.py`
- `dashboard/research_charts/tests/test_hlm_auto_v2_matrix_v1.py`
- `hedge_line_manager_v1/docs/FAST_EXECUTION_CANONICAL.md`

**Geändert:**

- `dashboard/research_charts/api.py` (read-only HLM exchange routes)
- `dashboard/research_charts/hlm_exit_orders_v1.py` (`exit_adapter_prepare`)
- `dashboard/research_charts/tests/test_hlm_router_registered_v1.py`

**Nicht angefasst:** Market Activity WIP, `clickhouse_source.py`, Prod :3000, fremdes CSS.

---

## Dev Dashboard

| | |
|--|--|
| Port 3001 | Backend-Routen registriert (Router-Test) |
| Orderausführung | **gesperrt** (`HLM_DEV_ORDERS` / MLB block) |
| Browser | **BROWSER_VERIFICATION_PENDING** |

---

## Blocker / Entscheidungen

1. **KI-003** — Close-Rest vs Repeat-Pair (F3/F5 Aktivierung).
2. **WS Fast/Full Listener** im Dashboard-Prozess (D) — nur nach Freigabe + Verifikation.
3. **E Live Cancel&Replace** — Bybit-Semantik **EXCHANGE_VERIFICATION_PENDING**.
4. **Private Live Reads** — Code ready; nutzerseitig `HLM_PRIVATE_READ_ENABLED=1` + Credentials in pools `order_settings` setzen.

---

## Bestätigungen

| Claim | |
|-------|---|
| Keine Exchange-Orderaktionen | **Ja** |
| Kein Commit/Push | **Ja** |
| Production unverändert | **Ja** |
| Master-Plan unverändert | **Ja** |
| Fremdes WIP unverändert | **Ja** |

---

## Nächster Schritt

1. Dev :3001 manuell öffnen (Hedge Panel + `exchange/readiness`).
2. Mit Freigabe: ein kontrollierter private GET `positions` + `orders` (ein Symbol).
3. WS-Bridge: gekapselter Import der Probe-Logik **ohne** parallele Infrastruktur — oder dedizierter Sidecar-Prozess (Entscheidung Nutzer).
4. KI-003 klären, dann F3/F5 Aktivierung.