# HLM LIVE-P2 — SIM-to-LIVE Preview Implementation Report

**Status:** `HLM_LIVE_P2_PREVIEW_IMPLEMENTED_EXECUTION_LOCKED`  
**Date:** 2026-12-01  
**Scope:** Isolated worktree only — no production deploy, no commit, no exchange writes  

---

## 1. Isolated LIVE worktree and branch

| Item | Value |
|------|--------|
| Path | `/home/telgenbuescher/projects/spread_hlm_live_dev` |
| Branch | `feature/hlm-live-execution-v1` |
| Base HEAD | `35e3a1ee` (matches production simulator tree) |
| Production | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` — **not modified** (PID 1673988 on port 3000 unchanged) |

---

## 2. Verified production basis

- P1 recovery checkpoint: `hedge_line_manager_v1/reports/recovery_checkpoints/hlm_live_p1_prod_sim_checkpoint_20261201T112200Z/` (referenced; not re-run end-to-end browser).
- MASTER_PLAN SHA-256 unchanged: `98a292cd15bdea915f0753433e060b4676a6a3efbeebbdee6cf55a1caa59720d`.

---

## 3. Reused canonical modules

| Area | Modules |
|------|---------|
| Gates | `hlm_exit_execution_gate_v1`, `hlm_worker_guard_v1` |
| Schema / ownership | `hlm_hedge_schema_v1`, `hlm_drawing_ownership_v1` |
| Precision | `hlm_instrument_precision_v1.round_trade_price` |
| SIM lab | `hlm_manual_sim_lab_v1.ensure_bundle`, `sim_ledger_path` helper |
| Setup registry | `hlm_setup_registry_v1.setup_id_for_symbol` |
| Readiness (future) | `hlm_bybit_readonly_v1` pattern deferred; P2 uses mock |

No second accounting engine, exchange engine, or execution deduplicator introduced.

---

## 4. New files (P2)

| File | Role |
|------|------|
| `hlm_live_gate_v1.py` | `HLM_LIVE_PREVIEW_ENABLED`, `assert_live_execution_locked()`, blocked START payload |
| `hlm_live_store_v1.py` | Isolated preview JSON under `HLM_LIVE_PREVIEW_DATA_DIR` / `hlm_live_preview_v1` |
| `hlm_live_transfer_v1.py` | SIM config → PREVIEW doc (no fills) |
| `hlm_live_drawing_ref_v1.py` | Server-side `sim_drawing_id` ↔ `live_line_ref` |
| `hlm_live_order_plan_v1.py` | Non-executable P1 order matrix rows |
| `hlm_live_readiness_v1.py` | Mock readiness (`HLM_LIVE_READINESS_MOCK`) |
| `hlm_live_preview_drag_v1.py` | Preview-only drag price sync |
| `hlm_live_rules_v1.py` | Dynamic exit rule metadata (preview) |
| `hlm_live_service_v1.py` | Service façade |
| `tests/test_hlm_live_p2_v1.py` | Transfer, drag, START lock, store isolation |

**Touches (minimal):** `api.py`, `research_charts.html`, `hlm_hedge_manager_v1.js`, `test_hlm_router_registered_v1.py`.

---

## 5. Transfer schema

**Transferred:** symbol, bias, planned long qty (explicit, not inferred from sim remaining size), entry type/limit, hedge action lines (prices, directions, repeat-pair), `live_setup_id` = `{hedge_setup_id}-live`.

**Not transferred:** sim fills, execution IDs, positions, BE/TP/SL sim values, `SIM_FILLED` / `REARMED`, sim order IDs.

Idempotent: second `prepare` without `force_refresh` returns existing PREVIEW.

---

## 6. Drawing ownership and ID mapping

- SIM drawings remain `owner: HLM_SIM`; metadata unchanged on transfer.
- Each preview action line gets server-generated `live_line_ref` and records `sim_drawing_id`.
- Preview lines tagged `ownership: HLM_LIVE_PREVIEW` in JSON only (not on chart metadata).
- No MLB/MSB ownership changes; no automatic exchange order creation.

---

## 7. Separate preview persistence

- Dev/test: `HLM_LIVE_PREVIEW_DATA_DIR` or `user_data/hlm_live_preview_v1/`.
- Future prod path (documented): `user_data/hlm_live_prod_v1/` — **not wired in P2**.
- No live execution ledger initialized.

---

## 8. Preview API

| Route | Purpose |
|-------|---------|
| `GET /api/research/hlm/live/status` | Feature flag + lock status |
| `POST /api/research/hlm/live/preview/prepare` | Transfer SIM config |
| `GET /api/research/hlm/live/preview` | Fetch preview + validation |
| `POST /api/research/hlm/live/preview/validate` | Validate only |
| `POST /api/research/hlm/live/preview/update` | Strategy fields / readiness |
| `POST /api/research/hlm/live/preview/discard` | Delete preview file |
| `POST /api/research/hlm/live/preview/drag` | Preview price sync |
| `POST /api/research/hlm/live/start` | **Always blocked** |

Requires `HLM_LIVE_PREVIEW_ENABLED=1` (fail closed).

---

## 9. Readiness integration

- `build_readiness()` returns `MOCK` / variant A|B when `HLM_LIVE_READINESS_MOCK` ≠ `0`.
- Clearly labeled `exchange_verification: MOCK_READINESS` — not production account state.

---

## 10. Non-executable order plan

`build_order_plan_rows()` emits P1 matrix fields: kind, position idx, qty rule, placeable_at_start, prerequisites, safety_blockers, `executable_in_p2: false`.

---

## 11. START button and server lock

- UI: `START REAL TRADING 🔒` disabled + server `live_start()` always returns `blocked: true`.
- `assert_live_execution_locked()` blocks `HLM_LIVE_ARMED` / `HLM_EXIT_LIVE_ARMED` and reuses worker/exit write guards.
- Valid preview ≠ armed live.

---

## 12. Preview drag sync

- `POST .../preview/drag`: ownership + symbol checks, tick normalize, revision bump, order plan refresh.
- No SIM ledger writes; SIM drawing price not auto-synced (SIM chart state preserved).

---

## 13. Single/Multi compatibility

- Same research URL/panel; `onFocusSymbolChange` refreshes per-symbol preview.
- Feature gated by `__RESEARCH_HLM_LIVE_PREVIEW_ENABLED` template flag.
- Chart drag hook to preview API deferred to P3/P4 (API path ready).

---

## 14. Open LIVE safety blockers (unchanged)

Listed in preview `safety_blockers`: F0F, F0G, KI-003, MASTER_PLAN §50 partial TP/SL, START/STOP semantics, drawing ID policy (documented server-side refs), cancel/fill race, C&R errors, emergency, unknown order status, worker restart resume.

---

## 15. Regression results

| Suite | Result |
|-------|--------|
| `pytest research_charts/tests/test_hlm_*.py` | **195 passed**, 2 failed (known dev-only: nginx snippet, dash_path_shim) |
| `test_hlm_live_p2_v1.py` | 4 passed |
| `test_hlm_p5a_combined_be_v1.py` | 11 passed (golden accounting fixtures) |

---

## 16. Golden accounting parity

No accounting engine changes; P5A combined BE tests pass unchanged in live worktree.

---

## 17. Exchange write count

**0** — enforced in gates, tests, and preview document field `exchange_writes: 0`.

---

## 18. Production runtime isolation

- No edits under `spread_recovery_hedge_short_dev`.
- No port 3000/3001/3002 restart, no Apache change, no new public URL.

---

## 19. LIVE-P3 implementation plan (next)

1. Wire readonly `hlm_bybit_readonly_v1` into readiness (non-mock path).
2. Conditional order prepare using `bybit_order_manager` / `order_controller` (mock exchange tests).
3. Chart drag-end → preview API bridge (without MLB `amend_limit`).
4. Conditional C&R pipeline for hedge hlines (separate from exit C&R).
5. F0F / F0G / KI-003 user decisions before any arming.

---

## 20. User decisions required before P3

- F0F repeat-pair safety semantics.
- F0G short SL tick offset.
- KI-003 close-rest quantity rules.
- START/STOP lifecycle and emergency stop.
- Whether live drag should mirror SIM hline chart position visually.

---

## Verbindliche Abschlussmatrix

| Gate | Ergebnis |
|------|----------|
| SIM-Konfiguration übernehmen | **PASS** |
| SIM-Daten unverändert | **PASS** |
| LIVE Preview Store isoliert | **PASS** |
| Drawing Ownership | **PASS** (server refs) |
| Preview Orderplan | **PASS** |
| Preview Drag Sync | **PASS** (API) |
| START serverseitig gesperrt | **PASS** |
| Exchange Writes = 0 | **PASS** |
| Single/Multi Symbol-Isolation | **PASS** (design + API) |
| Golden Accounting | **PASS** (P5A) |
| Bestehende Simulator Regression | **PASS** (195/197; 2 dev-known) |
| Production unverändert | **PASS** |
| MASTER_PLAN unverändert | **PASS** |

**End status:** `HLM_LIVE_P2_PREVIEW_IMPLEMENTED_EXECUTION_LOCKED`  

STOP — await user approval for LIVE-P3 and for any commit/push.