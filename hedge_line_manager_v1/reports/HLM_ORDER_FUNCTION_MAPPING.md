# HLM_ORDER_FUNCTION_MAPPING

**Zweck:** Bestehende Order-Funktionen der State Machine zuordnen — **wiederverwenden**, nicht neu bauen.

---

## 1. Exchange Transport (kein HLM-State, Infrastruktur)

| Funktion | Modul | Input | Output | Writes | Erlaubte Hauptzustände |
|----------|-------|-------|--------|--------|------------------------|
| `_get` / `_post` | `order_manager.BybitOrderManager` | path, params/body | JSON or **None** | HTTP | alle (von Executor aufgerufen) |
| `fetch_positions` | order_manager | symbol | list (leer bei None) | HTTP GET | Reconcile-Phasen |
| `fetch_open_orders` | order_manager / CCXT | symbol | orders | HTTP GET | S2–S8 |
| `maybe_wrap_order_manager_for_trace` | `hlm_execution_trace_v1` | om | patched om | — | Trace only |

**SM-Anpassung (später):** Kein Verhalten ändern; Authority interpretiert `None` nicht als Flat.

---

## 2. Preparation (Plan only, 0 Writes)

| Funktion | Modul | Input | Output | Writes |
|----------|-------|-------|--------|--------|
| `rebuild_order_preparation` | `hlm_live_order_prepare_v1` | preview, line ref | prep dict | 0 |
| `prepare_line_order` | `hlm_live_conditional_prepare_v1` | action, prices | prep | 0 |
| `*_prepare_v1` (partial tp, close rest, rehedge) | jeweiliges Modul | session, preview | prep | 0 |
| `*_amend_preflight_v1` | amend preflights | drag target | allow/block | 0 |
| `build_place_request` | `HlmLiveRealExecutor` | prep, setup_id | place request | 0 |

**Erlaubte Zustände:** S1–S8 je nach Gate des Prepare-Moduls.

---

## 3. Execution (Exchange Writes)

| Funktion | Modul | Input | Output | Writes | Zustände |
|----------|-------|-------|--------|--------|----------|
| `submit_prepared_order` | `HlmLiveRealExecutor` | prep, symbol, setup_id | submit result | POST create | S2, S4–S8 |
| `submit_entry_limit_amend` | HlmLiveRealExecutor | amend prep | result | POST amend | S2–S3 |
| `submit_hedge_conditional_trigger_amend` | HlmLiveRealExecutor | prep | result | POST amend | S4–S8 |
| `submit_hedge_conditional_qty_amend` | HlmLiveRealExecutor | prep | result | POST amend | S8 RH |
| `submit_trading_stop_prep` | HlmLiveRealExecutor | prep | result | POST trading-stop | TP/exit |
| `execute_exit_drag` | HlmLiveRealExecutor | drawing event | workspace + amend | POST amend | S2–S8 |
| `submit_dl007_remainder_close` | HlmLiveRealExecutor | plan | result | POST | exit |
| `reconcile_positions` | HlmLiveRealExecutor | symbol | `{ok, positions}` | GET (0 writes) | alle |
| `dispatch_trading_stop_prep` | `hlm_central_order_ops_bridge_v1` | prep | central result | POST | S6–S8 |

**Gates:** `assert_p6_exchange_writes_forbidden` wenn nicht armed; Executor prüft intern.

---

## 4. Cancel

| Funktion | Modul | Input | Writes | Position gate |
|----------|-------|-------|--------|----------------|
| `execute_open_hedge_cancel_batch` | `hlm_hedge_open_cancel_v1` | session, open orders | POST cancel | **P1HF-H:** `resolve_long_position_for_hedge_tick` |
| `plan_open_hedge_cancels` | hlm_hedge_open_cancel_v1 | session, preview | 0 | — |
| Entry cancel flows | `hlm_live_entry_cancel_v1` | session | POST | entry status |
| Close-rest cancel (rehedge) | `hlm_live_rehedge_coordination_v1` | plan | POST | lifecycle |
| Rehedge long≤0 cancel | `process_rehedge_coordination_tick_v1` | accounting | POST | **nur accounting (Finding 4)** |

**SM-Anpassung:** Rehedge-Pfad an Position Authority koppeln (Migration Phase 2).

---

## 5. Lifecycle / Phase drivers

| Funktion | Modul | Rolle | Writes (indirekt) |
|----------|-------|-------|-------------------|
| `process_p1hfg_tick` | `hlm_hedge_execution_v1` | Hedge open, TP plan, cancel batch | über Executor |
| `process_rehedge_coordination_tick_v1` | `hlm_live_rehedge_coordination_v1` | CR/RH ordering | über Executor |
| `sync_dynamic_exits_to_real_exchange` | `hlm_live_real_exit_sync_v1` | BE/exit sync | ggf. amend |
| `reconcile_pending_entry_session` | `hlm_live_pending_entry_v1` | S2→S3 promotion | reconcile GET |
| `reconcile_flat_position_lifecycle_session` | `hlm_live_flat_position_reconcile_v1` | S9 | GET + session |
| `maybe_flat_reconcile_at_worker_tick` | flat reconcile | early flat | GET |

**SM-Anpassung:** Ticks fragen SM „authorized intents“ ab statt Lifecycle direkt zu mutieren (Phase 3).

---

## 6. WebSocket / Accounting

| Funktion | Modul | Output | Writes |
|----------|-------|--------|--------|
| `ingest_ws_message` | `hlm_fast_execution_v1` | HlmRawExecution list | 0 |
| `match_execution_to_owned_session` | `hlm_live_ws_entry_fill_v1` | verdict | 0 |
| `analyze_ws_message_for_sessions` | hlm_live_ws_entry_fill_v1 | wake hints | 0 |
| `ExecutionMergeBook.ingest_message` | `hlm_execution_merge_v1` | merge status | 0 |
| `apply_merged_to_ledger` | hlm_execution_merge_v1 | ledger change | 0 |
| `HlmWorkerEngine.ingest_ws_message` | `hlm_worker_engine_v1` | apply/quarantine | 0 |
| `process_real_worker_tick` | `hlm_live_real_worker_bridge_v1` | worker + P1HFG | indirekt |

**SM-Anpassung:** Merge/Apply nur bei SM-freigegebenem `accounting_advance` Event (Phase 3).

---

## 7. Position Authority (bestehend, zentralisieren)

| Funktion | Modul | Input | Output |
|----------|-------|-------|--------|
| `normalize_reconcile_positions_bundle` | `hlm_reconcile_positions_normalize_v1` | reconcile dict | long/short qty, ok/reason |
| `resolve_long_position_for_hedge_tick` | `hlm_hedge_cancel_position_confirm_v1` | accounting, executor, session | CONFIRMED_* / STALE / READ_FAILED |

**Zuständigkeit Ziel:** Einzige Policy-API für „darf opening hedge cancel“ und „ist long confirmed“.

---

## 8. Session / Persistence

| Funktion | Modul | Notes |
|----------|-------|-------|
| `save_real_session` | `hlm_live_real_store_v1` | Full doc write |
| `load_real_session` | hlm_live_real_store_v1 | |
| `persist_lifecycle` | `hlm_hedge_lifecycle_v1` | Nested in session |
| `HlmLiveRealSession` | `hlm_live_real_session_v1` | Orchestrates entry submit + order_map |

**SM-Anpassung:** Single writer für session mutation (Phase 2).

---

## 9. UI / API (kein Exchange, triggert Events)

| Endpoint / Aktion | Effekt |
|-------------------|--------|
| POST live/start | S1→S2 event |
| POST preview/drag | Preview revision |
| POST drawings/event | Amends, prepared drags |
| POST prepare/orders | S1 prepare |
| POST real/line/submit | bind + submit |

---

## 10. Notwendige Anpassungen (minimal, über Migration Plan)

| Funktion | Anpassung | Priorität |
|----------|-----------|-----------|
| `reconcile_positions` + Normalize | READ_FAILED bei leerem Erfolg nach Transport-Fehler | P0 Design → P2 Code |
| `process_rehedge_coordination_tick_v1` | Position Authority statt accounting-only cancel | P1 |
| `process_p1hfg_tick` | Lifecycle-Mutation nur via SM snapshot | P2 |
| `hlm_worker_engine_v1._try_apply` | SM token für ledger apply | P3 |
| Session saves | `trade_generation` + monotonic updated_at | P2 |

**Keine** Änderung an `order_engine` Payload-Buildern oder Bybit-Semantik in P1.