# Fast Execution — Canonical Source (HLM-AUTO-V2)

**Status:** DOCUMENTED — **EXCHANGE_VERIFICATION_PENDING** for HLM wiring

## Original (Multi-Coin / Trading Box)

| | |
|--|--|
| **Pfad** | `/home/telgenbuescher/projects/pools+ob+delta_bot/research/mc_order_02_fast_execution_probe.py` |
| **Typ** | Observe-only CLI probe (kein Dauerprozess im Dashboard) |
| **Topic** | `execution.fast.linear` (auch `execution.fast`) |
| **WS** | `wss://stream.bybit.com/v5/private` (mainnet) |
| **Auth** | `auth_payload()` — HMAC wie bestehender Bybit WS |
| **Dedupe** | `seen_exec_ids: set[str]` in `classify_execution()` |
| **Box-Match** | `match_box(order_id, registry)` gegen MLB `BoxSyncState` |
| **Tests** | eingebautes `self_test()` im Probe; BNBUSDT-Fill manuell dokumentiert in `mc_order_02_fast_execution_probe_report.md` |
| **Produktiv** | **Nein** — explizit „Never places, amends, or cancels orders“ |

## MLB Order Engine (orders_hlm_dev)

Kein eingebauter `execution.fast`-Listener in `manual_long_box_live_sync_v1/`. Fills über REST `reconcile.wait_for_order_rest` — **langsamer**, kanonisch für Entry-Sync.

## Dashboard / HLM Runtime

Kein Live-WS-Listener committed. HLM V1 nutzt für AUTO-V2:

- `dashboard/research_charts/hlm_fast_execution_v1.py` — Event-Parsing + Dedupe-Regeln **kompatibel** zum Probe (execType=Trade, execId).
- `dashboard/research_charts/hlm_execution_merge_v1.py` — Fast + Full Zusammenführung für Ledger.

## Wiederverwendungsregel

- **Nicht** zweite WS-Infrastruktur im Dashboard starten ohne Freigabe.
- Phase D: lokale Fixtures + optionale read-only REST; WS-Anbindung = nächster Schritt nach Exchange-Verifikation.