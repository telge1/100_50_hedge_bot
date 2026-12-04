# HLM P1HF-D — Cancel outcome, WS fill RCA, worker lock contention

**Status:** `HLM_P1HFD_CANCEL_OUTCOME_AND_AUTONOMOUS_WORKER_REGRESSION_PASS`  
**Production baseline (unchanged deploy):** `a4d3b10f` — **no production restart in this phase**  
**Entry freeze:** `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204` @ `757911fd`  
**Autonomous worker:** observe-only preserved  
**WS-first live fill:** **LIVE_PENDING** (not VERIFIED — promotions in P1HF-C session were REST `pending_reconcile`; no attributed live WS execId in audit JSONL)

---

## A. Cancel outcome correction

| Item | Result |
|------|--------|
| API field `cancel_outcome` | `cancelled` \| `filled` \| `partially_filled` \| `still_open` \| `rejected` \| `unknown` |
| UX flags | `show_cancel_success`, `overlay_purge_allowed`, `user_message_key`, `exchange_cancel` |
| Backend | `hlm_cancel_outcome_v1.py` + `apply_entry_cancel_terminal_outcome` enrichment |
| Frontend | `hlm_hedge_manager_v1.js` — purge/status keyed on `cancel_outcome`, not bare `terminal_confirmed` |
| g13 regression class | Filled + retCode **110001** → `cancel_outcome=filled`, `show_cancel_success=false` (isolated test) |

**Operator note:** Deploy required before live re-test of REAL cancel UX.

---

## B. WS fill RCA + instrumentation

| Finding | Detail |
|---------|--------|
| Subscription ≠ processing | P1HF-C: WS connected/subscribed; audit lacked `meta.ws_hint` / execId on promotions |
| Code RCA (gen 13) | `resolve_tag_for_order_link` only brute-forced generations **1–5** — **g13 links could not resolve `live-entry` tag** → `not_main_long_open_tag` reject |
| Fix | Parse `:gN` suffix; try hinted generation first, then 1–31 |
| OrderLinkId optional | Fast exec match falls back to mapped `order_id` when `orderLinkId` empty |
| Passive telemetry | `hlm_ws_execution_telemetry_v1.py` counters persisted under `worker status.json` → `ws_execution_telemetry` |
| Live WS-first | **LIVE_PENDING** until post-deploy events show matched fast exec + promotion with ws_hint |

**Counters (no secrets):** `ws_messages_received`, `execution_fast_messages_received`, `parsed_executions`, `parser_rejected`, `duplicate_executions`, `matched_hlm_entries`, `unmatched_executions`, `worker_wake_events`, `promotion_via:ws_hint|rest_fallback`, `reconcile_deferred:setup_lock_busy`.

---

## C. Worker lock contention

| Change | Behavior |
|--------|----------|
| `serialized_setup(..., blocking=False)` | Autonomous `reconcile_owned_session` **defers** when interactive START/AMEND/CANCEL holds lock |
| Interactive paths | Default `blocking=True` (unchanged safety) |
| Cancel timing | `setup_lock_wait_ms` recorded on cancel scope via shared lock helper |
| Outcome | `reconcile_deferred=setup_lock_busy` — no poll storm, no lock removal |

---

## D. Isolated regression (fake exchange)

| Suite | Result |
|-------|--------|
| `test_hlm_p1hfd_cancel_outcome_ws_lock_v1.py` | **6/6 pass** |
| `test_hlm_p1hfb_autonomous_worker_v1.py` | **pass** |
| `test_hlm_p1hegf_entry_cancel_lifecycle_v1.py` | **pass** (+ `cancel_outcome=cancelled` assertion) |
| `test_hlm_p1hegl_entry_create_confirm_v1.py` | **pass** |
| `test_hlm_p1heg_real_entry_amend_fast_path_v1.py` | **1 fail** — Bybit ticker GET blocked by network guard (missing quote mock in that case; not P1HF-D regression) |

Network guard active via `conftest.py` — no live exchange writes from pytest.

---

## E. Observe-only safety

- No change to `HLM_AUTONOMOUS_OBSERVE_ONLY` semantics  
- Autonomous reconcile still `actual_exchange_writes: 0` in tests  
- **Cursor:** no exchange writes, no production restart

---

## F. Remaining risks

1. **Cancel UX** not live-verified until deploy + operator cancel re-test.  
2. **WS-first LIVE_PENDING** — telemetry will populate post-deploy; confirm with `ws_execution_telemetry` + audit `ws_hint`.  
3. **Autonomous defer** — one reconcile cycle skipped under lock; REST boost on periodic tick still applies (acceptable vs 2.5s cancel wait).  
4. **Amend fast-path test** ticker leak — pre-existing harness gap; track separately from P1HF-D.

---

## Recovery checkpoint

`hedge_line_manager_v1/reports/recovery_checkpoints/HLM_P1HFD_CANCEL_OUTCOME_AND_AUTONOMOUS_WORKER_REGRESSION_PASS_20261204/`

Tag: `HLM_P1HFD_CANCEL_OUTCOME_AND_AUTONOMOUS_WORKER_REGRESSION_PASS`