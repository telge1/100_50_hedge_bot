# HLM Simulator Freeze P1 — Abschlussbericht

**Status:** `HLM_SIMULATOR_FREEZE_P1_REMOTE_RECOVERY_VERIFIED`

---

## Git Recovery

| Parameter | Ergebnis |
|---|---|
| Repository | `git@github.com:telge1/100_50_hedge_bot.git` |
| Branch | `feature/hlm-recovery-rebuild-v1` |
| HEAD vor Freeze | `ac401c11a05a5d71cb019856bbe90ceaddb87afb` |
| Neuer Commit | `b001978f2020d4de41ae5bdd2a53edda9061d49d` |
| Remote Commit | `b001978f2020d4de41ae5bdd2a53edda9061d49d` (verifiziert via `git ls-remote`) |
| Neuer Tag | `stable-hlm-v1-simulator-browser-verified` |
| Remote Tag Commit | `b001978f2020d4de41ae5bdd2a53edda9061d49d` (`refs/tags/...^{}`) |
| Push verifiziert | Ja |
| Recovery aus Remote verifiziert | Ja (isolierter Worktree am Tag; 165/165 HLM-Tests mit dokumentierter Runtime) |

---

## Source Code

### Committete Dateien (61)

HLM Backend/Service: `hlm_dev_runtime_v1.py`, `hlm_manual_sim_*`, `hlm_sim_overlays_v1.py`, `hlm_exit_*` (E1–E4 + Sync), `hlm_hedge_*`, `hlm_setup_ledger_v1.py`, `hlm_simulation_accounting_v1.py`, `hlm_worker_*`, `hlm_position_simulation_v1.py`, `hlm_instrument_precision_v1.py`, `hlm_bybit_readonly_v1.py`, `manual_long_box_orders_v1.py`, `api.py` (HLM SIM-Routen).

Frontend/Bridge: `hlm_hedge_manager_v1.js`, `research_charts.js`, `chart.js` (F0D Rechtsklick-SIM-Fill), `pane.html`, `research_charts.html` (Manual Simulation Lab).

Tests: F0/F0A–F0D, E-Decisions, E1–E4, angepasste P6A/Delete-Context; `conftest.py`.

Launcher/Docs: `scripts/run_hlm_dev_dashboard.sh`, `DECISION_LOG.md`, Phase-E/F-Berichte, Recovery-Checkpoint-Manifest (ohne User-Snapshots).

### Bewusst ausgeschlossen

| Pfad / Bereich | Grund |
|---|---|
| `dashboard/research_charts/user_data_hlm_rebuild/` | Private Simulations-/Benutzerdaten |
| `dashboard/research_charts/cache/` | Generierte ATR-Cache-Artefakte |
| `market_activity_atr_v1.py`, `market_activity_pane.js`, `test_market_activity_atr_v1.py`, DLR `*.mjs` | Parallele DLR-P5E-Market-Activity-Arbeit, nicht Teil des HLM-Freezes |
| `clickhouse_source.py`, `style.css` (uncommitted) | Nur Market-Activity / `get_1m_ohlc_arrays`; nicht für Simulator-Funktion nötig (165 HLM-Tests grün ohne diese Änderungen) |
| `.dlr_p5e_*`, `.p6c_runtime_backup_*` | Temporäre lokale Checkpoints |
| `reports/.hlm_c_live_read_smoke_sanitized.json` | Runtime-Smoke (enthält Live-Account-Metadaten) |
| Checkpoint `user_data_snapshots/` | Nur lokal unter `recovery_checkpoints/.../` (Permissions `go-rwx`) |

### Kanonische Dependencies

| Dependency | Repo / Pfad | Commit / Ref | GitHub |
|---|---|---|---|
| `price_tick` (canonical) | `/home/telgenbuescher/projects/orders_hlm_dev` → `research/manual_long_box_live_sync_v1/order_settings/price_tick.py` | `f911d2ceb51626ac64336343fb4509b20cb98b9e` | Ja (`feature/hedge-line-manager-orders-v1`) |
| Import scope | `HLM_DEV_POOLS_ROOT` → `orders_hlm_dev` | siehe `hlm_dev_runtime_v1.py` | Separates Repo; **nicht** Teil von `100_50_hedge_bot` |
| Optionaler Regression-Pfad | `POOLS_OB_DELTA_BOT_ROOT` → `pools+ob+delta_bot` | Server-lokal | Nur für wenige Workspace-Snapshot-Tests in der Suite |

**Lokale Abhängigkeit:** Vollständige Dashboard-Regression inkl. `test_hlm_p6f_*` / `p7a_*` erfordert `POOLS_OB_DELTA_BOT_ROOT` gesetzt (oder Geschwister-Worktree-Pfad). HLM-Kern (F0, Accounting, Imports) ist ohne Exchange-Credentials aus dem Freeze-Commit wiederherstellbar.

### MASTER_PLAN

| | SHA-256 | Größe |
|---|---|---|
| Vor Freeze | `98a292cd15bdea915f0753433e060b4676a6a3efbeebbdee6cf55a1caa59720d` | 15732 B |
| Nach Freeze | unverändert | 15732 B |

---

## Simulation

### Historische Browser-Referenz (01.12.2026)

DOGEUSDT, 100 DOGE, Taker 0.00055, Tick 0.00001 — 11 Fills wie im Auftrag dokumentiert.

**Unabhängige Prüfung:** Persistiertes Ledger `user_data_hlm_rebuild/sim_lab/DOGEUSDT_hlm-dogeusdt-9b9746d2-manual-sim.json`, Feld `history`: alle 11 `combined_be_after`- und `short_avg_after`-Werte stimmen mit der Golden-Referenz überein (`persisted_golden_ok True`).

### Aktueller Simulationszustand (unverändert durch Freeze)

- **Fills:** 11 (`updated_at` Ledger: `2026-12-01T08:03:36Z`)
- **Long:** 100 @ 0.05920
- **Short:** 0 (Hedge 0 %)
- **Combined BE:** 0.05855551
- **Long TP (exit levels):** 0.05857, Short SL INACTIVE
- **order_execution_disabled:** true, **data_source:** SIMULATION

### Recovery-Snapshot (lokal)

`hedge_line_manager_v1/reports/recovery_checkpoints/hlm_simulator_freeze_p1_20261201T082134Z/` (inkl. privater `user_data_snapshots/`).

---

## Tests

| Metrik | Wert |
|---|---|
| Testanzahl (`test_hlm_*.py`) | 165 |
| Passed (Lauf 1, aktiver Worktree) | 165 |
| Passed (Lauf 2, aktiver Worktree) | 165 |
| Recovery-Worktree am Tag | 165 (mit `HLM_DEV_MODE=1`, isoliertem `HLM_DEV_USER_DATA_DIR`, `POOLS_OB_DELTA_BOT_ROOT` gesetzt) |
| Failed | 0 (unter obiger Runtime) |
| Skipped | 0 |

Keine Tests geändert oder abgeschwächt. Bekannte F0F/F0G-Themen nicht als behoben markiert.

---

## Runtime

| Komponente | Ergebnis |
|---|---|
| Developer PID | 1554351 (`127.0.0.1:3001`, `HLM_DEV_MODE=1`, `HLM_DEV_PUBLIC_PREFIX=/developer-charts`) |
| Production PID | 2364395 (`0.0.0.0:3000`, `/api/health` → 200) |
| Developer neu gestartet | Nein |
| Simulations-Ledger nach Freeze | Unverändert (mtime Ledger unverändert durch Git-Operationen) |
| Live Execution | Disabled (`order_execution_disabled: true` im Ledger) |
| Production-Code durch Freeze-Commit | Nur Feature-Branch; Production-Prozess läuft weiter auf separatem Worktree |

---

## Known Limitations (unverändert dokumentiert)

- **F0F — Repeat-Pair Execution Safety:** erneutes Close-25 kann Rest-Short schließen; kein Fix in diesem Freeze.
- **F0G — Short SL Tick-Rundung:** ±1 Tick vs. DL-008 möglich.
- **P&L-Darstellung:** USDT-Rundung auf 2 Dezimalstellen.
- **Simulation Mark Price:** teils statisch während manueller Fills.
- **Developer Pools:** nicht identisch zu Production Live Charts.
- **Live Order Execution:** nicht freigegeben; bleibt deaktiviert.

---

## Nächster möglicher Schritt (nur dokumentiert)

**HLM-INTEGRATION-P1** — Read-only Integration Audit für Production Live Charts (Port 3000), ohne Änderung an Pools/Orderbook/Indikatoren.

---

*Freeze abgeschlossen. Keine Weiterentwicklung im Rahmen dieses Auftrags.*