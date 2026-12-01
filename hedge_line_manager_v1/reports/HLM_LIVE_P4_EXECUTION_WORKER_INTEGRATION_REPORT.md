# HLM LIVE-P4 — Execution Worker Integration Report

**Endstatus:** `HLM_LIVE_P4_WORKER_INTEGRATION_MOCK_VERIFIED_EXECUTION_LOCKED`  
**Date:** 2026-12-01  
**Worktree:** `/home/telgenbuescher/projects/spread_hlm_live_dev` — branch `feature/hlm-live-execution-v1`  
**P4 commit/push:** **not performed** (per spec — only P2/P3 recovery committed)  
**Production / ports 3000–3002 / Apache:** unchanged  

---

## 1. P2/P3 Recovery Commit

| Item | Value |
|------|--------|
| Commit | `5b607160` — `HLM LIVE P2-P3: isolated setup preview and conditional order preparation` |
| Remote branch | `origin/feature/hlm-live-execution-v1` |
| Candidate tag | `candidate-hlm-live-p3-preparation-execution-locked-20261201` |
| Pre-recovery HEAD | `35e3a1ee` |
| Regression at commit | 209/211 `test_hlm_*` + Golden 11/11 |

---

## 2. Remote Candidate Tag

Verified pushed: `candidate-hlm-live-p3-preparation-execution-locked-20261201` on `feature/hlm-live-execution-v1`.

---

## 3. Browser Acceptance (P2 Preview)

| Result | Detail |
|--------|--------|
| **BLOCKED** | No isolated browser/iframe test runtime was started in this phase (no free loopback dashboard process for manual drag). |
| Manual test plan | 1) Set `HLM_LIVE_PREVIEW_ENABLED=1` on isolated port. 2) Transfer SIM → LIVE preview. 3) Drag horizontal hedge line only when preview active; confirm SIM ledger/hash unchanged. 4) Verify MLB/MSB lines still use normal event path. 5) START REAL remains disabled in UI and API. |

**Not claimed:** full browser sign-off.

---

## 4. Wiederverwendete kanonische Module

| Module | P4 use |
|--------|--------|
| `hlm_worker_engine_v1` | WS fast/full ingest, dedupe, fill ledger, action mapping via `orderLinkId` |
| `hlm_execution_merge_v1` | (via engine) merge semantics |
| `hlm_setup_ledger_v1` / `hlm_combined_be_v1` | Accounting + combined BE after fills |
| `hlm_live_conditional_prepare_v1` | Same prepared bodies → mock place |
| `hlm_live_order_prepare_v1` | Rebuild matrix after mock position changes |
| `hlm_live_hedge_line_drag_sync_v1` | Hedge-line C&R prepare |
| `hlm_exit_cancel_replace_v1` | Exit drag prepare (`hlm_live_exit_cr_mock_v1`) |
| `hlm_exit_sync_v1` / `hlm_exit_trading_stop_v1` | Dynamic BE exit sync prepare on fill |
| `hlm_live_gate_v1` | Preview + `HLM_LIVE_MOCK_EXECUTION=1` + execution lock |
| `orders_hlm_dev` @ `f911d2ce` | Parameter alignment (reference only; no live OM calls) |

No new order engine, accounting engine, or WebSocket stack.

---

## 5. Neue P4-Module (lokal, uncommitted)

| File | Role |
|------|------|
| `hlm_live_execution_store_v1.py` | Isolated mock execution persistence (`HLM_LIVE_MOCK_EXEC_DATA_DIR`) |
| `hlm_live_worker_queue_v1.py` | Per-setup `threading.Lock` serialization |
| `hlm_live_mock_exchange_adapter_v1.py` | `MockExchangeBook` place/cancel/fill + canonical WS tags |
| `hlm_live_mock_session_v1.py` | `LiveMockSession`: START mock, fills, hedge C&R, persist |
| `hlm_live_exit_cr_mock_v1.py` | Exit-line drag C&R prepare wrapper |
| `tests/test_hlm_live_p4_e2e_v1.py` | Mock E2E scenarios |

**Touches:** `hlm_live_gate_v1.py`, `hlm_live_service_v1.py`, `api.py`, `test_hlm_router_registered_v1.py`.

---

## 6. START Execution Call-Chain (Mock)

```
POST /api/research/hlm/live/mock/start
  → require_live_preview_enabled + require_mock_execution_enabled + assert_live_execution_locked
  → open_mock_session → LiveMockSession.start_mock
      → rebuild_order_preparation(preview)
      → prepare_main_long_open + MockExchangeBook.place_prepared (main only at START)
      → save_session (mock store)
```

`POST /api/research/hlm/live/start` remains **blocked** (`test_start_real_still_blocked`).

---

## 7. Conditional Order Execution Call-Chain (Mock)

```
P3 prepared_orders (hedge_*, re_hedge, close_25)
  → MockExchangeBook.place_prepared (same body as canonical adapter would send)
  → POST /api/research/hlm/live/mock/fill
      → book.fill → fast + full WS payloads
      → HlmWorkerEngine.ingest_ws_message (×2, dedupe on repeat)
      → compute_combined_be + plan_dynamic_be_exit_sync (prepare_only)
```

Hedge/defers not placed at START — placed explicitly after long fill / state rebuild (per user requirement: not all lines at once).

---

## 8. Hedge-Line Drag C&R Call-Chain (Mock)

```
POST /api/research/hlm/live/mock/drag-cr
  → serialized_setup lock
  → prepare_hedge_line_cancel_replace (P3)
  → MockExchangeBook.cancel(terminal)
  → preview revision + rebuild with mock_long/mock_short qty
  → place replacement conditional via place_prepared
```

Test: `test_hedge_drag_cr_mock`.

---

## 9. Exit-Line Drag C&R Call-Chain

```
prepare_exit_drag_mock (hlm_live_exit_cr_mock_v1)
  → run_cancel_replace_prepare (E3)
  → prepare_only; no mock book placement yet
```

**Partial in P4:** dynamic exit **prepare** after fill; mock exchange does not yet hold TP/SL orders for drag C&R E2E.

---

## 10. Fill Processing Call-Chain

```
MockExchangeBook.fill
  → execution.fast.linear + execution.linear (same execId)
  → HlmWorkerEngine: merge + single ledger apply
  → Mock book position mirrors engine snapshot
```

Tests: `test_fast_full_dedupe_single_apply`, `test_worker_ledger_action_mapping`, hedge/long cycle.

---

## 11. Dynamic Combined BE

After each mock fill: worker accounting → `compute_combined_be` → returned in API response.  
Close 25 % + re-hedge qty path: `test_close_25_and_re_hedge_qty` (with `rebuild_order_preparation` + mock qty).

---

## 12. Dynamic Long TP und Short SL

On fill: `plan_dynamic_be_exit_sync` + `build_e1_full_long_tp_trading_stop` / `build_e2_full_short_sl_trading_stop` in `dynamic_exit_prepare` (prepare_only, `F0G` blocker flag).  
**Not done:** mock cancel/replace of live exit orders on book; chart sync of confirmed exit levels.

---

## 13. Zustandsabhängige Folgeorders

Reuses P3 `hlm_live_qty_state_v1` + reprepare with `mock_long_qty` / `mock_short_qty`.  
Re-hedge adds only gap to 50 % target (not +50 %).

---

## 14. Worker Queue und Event-Serialisierung

`hlm_live_worker_queue_v1.serialized_setup` wraps START, fill, drag-cr per `(symbol, live_setup_id)`.

**Not explicitly tested:** drag during fill race at queue level (book-level cancel/fill race covered).

---

## 15. Worker Lifecycle

- Session persist: `hlm_live_execution_store_v1`  
- Reload: `LiveMockSession.load` + `test_session_persistence_reload`  
- Registry hook for worker setup id on session open  
- **Not claimed:** full browser disconnect + continued WS ingestion (mock fill API suffices for headless path)

---

## 16. Mock End-to-End Ergebnisse

| Spec test | P4 automated | Notes |
|-----------|--------------|-------|
| 1 START | ✅ | `start_mock` + long place |
| 2 Initial hedge | ✅ | long fill + hedge place/fill |
| 3 Close 25 % | ✅ | with reprepare |
| 4 Re-hedge | ✅ | short 25→50 |
| 5 Drag C&R | ✅ | hedge line |
| 6 Cancel-fill race | ✅ | `fill_on_cancelled` on cancelled order |
| 7 Browser-unabhängig | ✅ (partial) | persist/reload; no live browser |
| 8 Golden 11 fills via mock worker | ⚠️ | Golden suite **11/11** unchanged; full 11-step mock replay **not** wired in P4 |

`test_hlm_live_p4_e2e_v1.py`: **8 passed**.

---

## 17. Regression

```
pytest research_charts/tests/test_hlm_*.py
→ 217 passed, 2 failed (known dev-only: nginx snippet, dash_path_shim)
→ 217/219 effective (prior baseline 209/211 + 8 P4 tests)
test_hlm_p5a_combined_be_v1.py: 11/11
```

---

## 18. Mock Exchange Write Count

Counted in `MockExchangeBook.mock_write_count` (place + cancel per mock operation).  
Typical hedge cycle: 1 long place + N hedge/close places + cancel on drag.  
Documented per API response `mock_write_count`.

---

## 19. Actual Exchange Write Count

**0** — enforced by `assert_live_execution_locked`, no `exchange_adapter` calls, `actual_exchange_writes: 0` on mock APIs, `hlm_live_mock_exchange_v1` spy unchanged for real writes.

---

## 20. Production Runtime Isolation

| Check | Result |
|-------|--------|
| MASTER_PLAN SHA-256 | `98a292cd15bdea915f0753433e060b4676a6a3efbeebbdee6cf55a1caa59720d` unchanged |
| P4 uncommitted | local modifications only |
| `HLM_EXIT_LIVE_ARMED` | not activated |
| `assert_worker_orders_disabled()` | not removed |
| Simulator freeze | untouched |

---

## 21. Offene Benutzerentscheidungen

See: [`HLM_LIVE_P4_OPEN_USER_DECISIONS.md`](HLM_LIVE_P4_OPEN_USER_DECISIONS.md)

---

## 22. Minimal LIVE-P5 Plan

1. **Browser acceptance** — isolated loopback runtime + documented drag/event path audit.  
2. **Mock exit book** — place/sync Long TP + Short SL via mock adapter after `dynamic_exit_prepare`.  
3. **Exit drag C&R mock** — wire `hlm_live_exit_cr_mock_v1` to `MockExchangeBook` terminal cancel/create.  
4. **Golden 11-fill mock replay** — drive `HlmWorkerEngine` from recorded/mock WS; accounting parity table per fill without weakening safety gates.  
5. **Worker lifecycle** — STOP/Resume semantics (user decisions), reconcile stub → real read-only positions.  
6. **Queue stress** — drag-during-fill serialized scenarios.  
7. **User gates** — F0F, F0G, KI-003, START/STOP before any new arm flag (not in P5 without explicit approval).

---

## Verbindliche Abschlussmatrix

| Gate | Ergebnis |
|------|----------|
| P2/P3 Recovery Commit und Push | **PASS** (`5b607160` + tag) |
| Preview Browser Acceptance | **BLOCKED** (manual plan only) |
| START Mock Pipeline | **PASS** |
| Conditional Order Execution Mock | **PASS** |
| Hedge-Line Drag C&R Mock | **PASS** |
| Exit-Line Drag C&R Mock | **PARTIAL** (prepare only) |
| Fill Processing | **PASS** |
| Fast/Full Deduplizierung | **PASS** |
| Weighted Average Entry | **PASS** (close/re-hedge test) |
| Combined BE Golden 11/11 | **PASS** (simulator tests); mock 11-replay **not done** |
| Dynamic Long TP | **PARTIAL** (prepare on fill) |
| Dynamic Short SL | **PARTIAL** (prepare on fill; F0G open) |
| Zustandsabhängige Folgeorders | **PASS** |
| Worker Event-Serialisierung | **PASS** (lock; limited race tests) |
| Cancel-Fill-Race | **PASS** (book) |
| Browser-unabhängiger Betrieb | **PARTIAL** (persist/reload) |
| SIM Store unverändert | **PASS** (design: separate mock/preview dirs) |
| START REAL weiterhin gesperrt | **PASS** |
| Actual Exchange Writes = 0 | **PASS** |
| Production unverändert | **PASS** |
| MASTER_PLAN unverändert | **PASS** |

---

**Env flags (isolated mock tests only):**  
`HLM_LIVE_PREVIEW_ENABLED=1`, `HLM_LIVE_MOCK_EXECUTION=1`, `HLM_LIVE_MOCK_EXEC_DATA_DIR`, `HLM_LIVE_READINESS_MOCK=1`

**STOP** — P4 mock worker integration verified under execution lock; no LIVE readiness claimed. Await separate approval for P5 and for any P4 commit/push.