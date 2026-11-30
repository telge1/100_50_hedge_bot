# HLM V1 — Canonical Code Map (B1/B2 Audit)

**Status:** Audit **PASS** (read-only, 2026-11-30 AUTO-V1). Keine Live-Order-Freigabe.  
**Regel:** R03/R04 — nur kanonische Pfade; keine Duplikate der Order-Engine.

## B1 — Kanonische Order-Engine (`orders_hlm_dev`)

Worktree: `/home/telgenbuescher/projects/orders_hlm_dev`

| Funktion / Concern | Modul | Call-Chain (Kurz) | Tests (Auszug) | Lücke vs Master-Plan |
|--------------------|-------|-------------------|----------------|----------------------|
| Prepare/confirm/cancel MLB | `order_settings/order_controller.py` | API → controller → adapter | MLB sync tests | HLM nutzt Bridge, nicht direkt in F-Phasen |
| Exchange REST | `order_settings/exchange_adapter.py` | controller → adapter | reconcile tests | Kein HLM-Wiring für Hedge-Stop-Market |
| Amend / drag gate | `order_amend.py`, `drag_sync.py` | drawing_watch → sync_engine | — | Exit Cancel&Replace noch HLM-dry |
| Reconcile | `reconcile.py` | sync_engine | — | C4/H: Setup-spezifisch offen |
| Tick / sizing | `price_tick.py`, `order_sizing.py` | adapter | — | C2: HLM `hlm_instrument_precision_v1` (public cache) |
| Dry-run | `exchange_dry_run.py` | adapter branch | — | P7A nutzt `hlm_exit_order_dry_v1`, nicht MLB dry |
| Sync engine | `sync_engine.py` | drawing → orders | — | Kein Fast-WS in MLB-Pfad |
| `trading-stop` (Referenz) | `backtester/.../bybit_order_manager.py` | **nicht** MLB-adapter | — | E: Full TP/SL Live **UNVERIFIED** für HLM |

**Fast Execution Listener:** kanonisch `pools+ob+delta_bot/research/mc_order_02_fast_execution_probe.py` (observe-only, nicht produktiv). HLM: `hlm_fast_execution_v1.py`, `hlm_execution_merge_v1.py` — siehe `FAST_EXECUTION_CANONICAL.md`. WS-Laufzeit **EXCHANGE_VERIFICATION_PENDING**.

## B1 — Dashboard-Bridge

| Modul | Pfad `spread_hlm_rebuild_dev` | Rolle |
|-------|-------------------------------|-------|
| MLB HTTP bridge | `dashboard/research_charts/manual_long_box_orders_v1.py` | Prepare/confirm zu orders worktree |
| Dev block | `api.py` → `_hlm_dev_order_block()` | 403 wenn `HLM_DEV_MODE=1` |
| Dev runtime | `hlm_dev_runtime_v1.py` | Pools root, banner |

## B2 — HLM Runtime (`dashboard/research_charts`)

| Modul | Originalfunktionen (Kurz) | Tests | Master-Plan-Bezug |
|-------|---------------------------|-------|-------------------|
| `hlm_setup_registry_v1.py` | Setup-ID, Symbol-Setups | test_hlm_* registry | S01 Ledger-Setup |
| `hlm_setup_ledger_v1.py` | Persistentes Ledger (JSON) | ledger tests | S01, D4 |
| `hlm_position_model_v1.py` | Long/Short Größenmodell | model tests | C1, D3 |
| `hlm_position_simulation_v1.py` | Sim-Fills ohne Exchange | simulation tests | F **sim only** |
| `hlm_simulation_accounting_v1.py` | Fee/PnL sim | accounting tests | D **sim only** |
| `hlm_combined_be_v1.py` | Combined BE Formel | `test_hlm_combined_be_v1.py` | S04, D5, E4 |
| `hlm_expected_exit_pnl_v1.py` | Exit P&L bei BE | expected exit tests | S04 UI |
| `hlm_instrument_precision_v1.py` | Tick/qty min (public API) | precision tests | C2 |
| `hlm_setup_actions_v1.py` | Hedge action taxonomy | hedge schema tests | F1–F5 schema |
| `hlm_hedge_service_v1.py` | Assign/list hedge lines | `test_hlm_hedge_v1.py` | F UI/arming |
| `hlm_hedge_schema_v1.py` | Validation, overlays | hedge tests | F |
| `hlm_exit_state_v1.py` | Exit level state | exit tests | E |
| `hlm_exit_service_v1.py` | Chart events → sync | exit service tests | E, S02 |
| `hlm_exit_orders_v1.py` | Exit order book enrich | P7A tests | E1/E2 **dry** |
| `hlm_exit_order_dry_v1.py` | Dry place/cancel | P7A tests | E **kein Live** |
| `hlm_exit_order_store_v1.py` | In-memory store | P7A tests | H persistence gap |
| `hlm_exit_overlays_v1.py` | Chart overlays | overlay tests | E5 |
| `hlm_panel_state_v1.py` | Panel JSON | panel tests | Dashboard I |
| `hlm_dev_*` | Dev fixtures, CH read-only | dev tests | C read-only dev |

**UI:** `dashboard/static/js/research/hlm_hedge_manager_v1.js`  
**Workspace:** `workspace_session.py` — `hlm-exit:` → `handle_exit_chart_event`, `append_hlm_exit_overlays`

## Requirement-Map (S01–S15 + Phasen)

| ID | Anforderung (Kurz) | Modul | Implementierung | Tests | Lücke |
|----|-------------------|-------|-----------------|-------|-------|
| S01 | Q0, Setup, Ledger | registry, ledger | Persistent JSON, sim | ja | Live Long Market aus HLM **fehlt** (S01 manuell) |
| S02 | Long TP Linie idx1 | exit_service, exit_overlays | Drag/state, dry orders | ja | Live Full TP **fehlt** |
| S03 | Initial hedge idx2 | hedge_service, sim | DRAFT/arming, **no exec** | ja | F1 Live Stop Market **BLOCKED** |
| S04 | Post-hedge BE, TP/SL sync | combined_be, exit_* | BE math + dry sync | ja | Exchange sync **fehlt** |
| S05 | Partial 25% pool edge | hedge actions schema | UI label only | partial | F2 execution **BLOCKED** |
| S06 | Close rest line | hedge actions | schema | partial | F3 + offene Priorität **BLOCKED** (KI-003) |
| S07 | Re-hedge 50% | hedge actions | schema/sim | partial | F4 Live **BLOCKED** |
| S08+ | Repeat pairs, emergency | schema | labels/sim | partial | F5, G **BLOCKED** |
| C* | Read-only exchange | instrument_precision, dev CH | public instrument; priv. **nicht** in AUTO | partial | C1/C3/C4 Live read **AUTO skip** |
| D* | Accounting realtime | ledger, combined_be, sim | keine WS fills | partial | D1–D4 **BLOCKED** ohne FE/Full |
| E* | Dynamic BE exits | P7A dry | cancel/replace local | P7A | E Live + Bybit sem. **UNVERIFIED** |
| F* | Normal hedge mgmt | sim + panel | execution_disabled | ja | **gesamt BLOCKED** |
| G* | Emergency | — | nicht implementiert | — | **BLOCKED** |
| H* | Recovery/cleanup | ledger partial | kein restart dedupe | — | **BLOCKED** |

## Wiederverwendungsentscheidung

- **Weiterverwenden ohne Fork:** `hlm_combined_be_v1`, `hlm_setup_ledger_v1`, `hlm_instrument_precision_v1`, MLB bridge + `order_controller` (später, mit Freigabe).
- **Nicht kopieren:** Bybit OM `trading-stop` — später über kanonischen `exchange_adapter` anbinden.
- **Keine zweite Order-Engine:** P7A dry bleibt bis E-Gate; kein Parallel-Stack in AUTO-V1.