# HLM V1 P6-WS-6B — Trace-driven functional verification

**Acceptance:** `HLM_V1_P6_WS6B_FUNCTIONAL_VERIFICATION_PARTIAL`

Isolated integration only. **No production deploy, restart, REAL exchange writes, rollback, or SHORT branch changes.**

Architecture implementation remains frozen. One demonstrated overflow-recovery concurrency gap was corrected; no redesign.

## Identities

| Role | Ref |
|------|-----|
| Integrated starting HEAD | `b56c2520` (`feature/hlm-p6-ws6-integration-v1`) |
| Pre-verification tag | `recovery-pre-hlm-p6-ws6b-trace-verify-20261211T1535Z` → `b56c2520` |
| Overflow concurrency correction | `2e8ead9e` |
| Verification tests + checkpoint | `2be26b2e` |
| Final tested HEAD | this docs commit (parent `2be26b2e`) |
| Final recovery tag | `recovery-hlm-p6-ws6b-trace-verify-20261211T1548Z` → final tested HEAD |
| Worktree | `/home/telgenbuescher/git_worktrees/hlm-p6-ws6-integration-dev` |
| Protected production | `05cb76dc` |
| Frozen personally verified LONG baseline | `0bc512921e5fec1934159dabde467fc3e5766864` |

Source branches `hlm-p6/latency-development-10c46061`, `feature/hlm-p6-ws-observability-v1`, and `feature/hlm-short-s2-v1` were not modified.

## Environment (all scenarios)

- FULL `hlm_execution_trace_v1`
- Topics: `position.linear`, `order.linear`, `execution.linear`
- Fast Execution off (`HLM_WS_FAST_EXECUTION_ENABLED=0`)
- Cooperative Yield off (`HLM_COOPERATIVE_YIELD_ENABLED=0`)
- Coordinator enforcement on (`HLM_TRADE_COORDINATOR_ENFORCEMENT=1`)
- Isolated `P5IncidentFakeOM` + `apply_hlm_test_isolation`
- Timeline CLI: `dashboard/research_charts/scripts/hlm_execution_trace_timeline_v1.py`
- Fixture symbol `DOGEUSDT`, live setup `hlm-dogeusdt-ws6b-live`, generation **18**
- Physical legs: idx **1 = LONG**, idx **2 = SHORT**

Tests: `dashboard/research_charts/tests/test_hlm_p6_ws6b_trace_driven_verification_v1.py`

Joint regressions after the overflow correction: **44 passed** (6B + 6A overflow + WS1 + 6A integration + 5A + 5B).

Diagnostic limitation: process-level `bind_trace_context` can reuse one `trace_id` across sequential tests in a single pytest process. Per-scenario JSONL files remain distinct.

---

## A. Overflow recovery concurrency safety — **PASS** (narrow correction)

**Fixture / paths:** `hlm-ws-overflow-resync` → `recover_after_message_queue_overflow` → `_recover_owned_sessions_after_overflow`; `maybe_finalize_flat_accounting_recovery_at_worker_tick`.

**Expected:** GET-only pump; Position/Order Authority under existing serialization; generation-scoped REST; no stale REST overwrite of newer WS; exactly-once ledger; newer overflow not cleared by older recovery; retirement blocked while overflow unresolved; missing terminal evidence cannot restore READY; no extra workers.

**Actual:**

| Check | Result |
|-------|--------|
| Pump cannot submit create/amend | `_post` spy: no `/order/create` or `/order/amend` |
| Stale overflow generation ignored | `skipped: stale_overflow_generation` |
| Newer overflow not cleared by older recovery | `message_queue_overflow_unresolved` remains True |
| Filled WS then REST New without `updatedTime` | `terminal_state_regression` / Filled retained |
| Missing terminal evidence (filled owned order, empty open book, no execution list) | **before correction:** READY could restore; **after:** overflow unresolved, `overall=NOT_READY` |
| Session retirement while overflow unresolved | `skipped: message_queue_overflow_unresolved`, `finalized=False` |
| Extra workers | none; still one daemon pump |

**First failing stage (demonstrated):** overflow REST recovery ingested **open orders only**. A filled owned order that had already left the open book produced no terminal execution evidence, so `mark_exchange_sync_complete` could clear overflow and restore READY.

**Root cause:** `_recover_owned_sessions_after_overflow` did not reuse `try_recover_session_accounting_deficits` / remaining-deficit conflict, and two-phase retirement could run while overflow was still unresolved. Mutations were not wrapped in `serialized_setup`.

**Narrow correction (`2e8ead9e`):** wrap each owned session in `serialized_setup`; ingest REST positions via `update_position_authority_from_reconcile` and open-order rows via `ingest_ws_order_row`; reuse `try_recover_session_accounting_deficits`; remaining deficits → `conflict=True` so READY is not restored; `maybe_finalize_flat_accounting_recovery_at_worker_tick` returns without retiring when `message_queue_overflow_unresolved`. Pump remains GET-only.

**Remaining limitation:** pump constructs a fresh `HlmWorkerEngine()` then `ensure_setup` hydrates the on-disk ledger; concurrent live apply stays exactly-once via existing dedupe. Not REAL-exchange verified.

---

## B. Central private WS readiness — **PASS**

**Fixture / paths:** real `HlmWorkerWsClient.run` + `_FakeWs` (auth/subscribe/pong). `on_private_ws_subscribed_sync` and `assert_ready_for_primary_entry` are **not** mocked. REST uses patched `fetch_positions` / `fetch_open_orders` only.

**Timeline:** `timelines/scenario1_private_ws_readiness.json`

| Identity | Value |
|----------|-------|
| Trace ID | `hlm-tr-05a5644db3e34280b08710c3352e09ae` |
| Connection instance | `hlm-ws-inst-760dfa3018564d4c` |
| Epoch | 1 |

**Expected:** one connection; auth ack; three-topic subscribe ack; initial REST sync; valid heartbeat; READY; primary-entry gate.

**Actual:** `ws_auth_result.success=true`; subscribe args and ack `position.linear`, `order.linear`, `execution.linear`; `ws_topics_ready`; `ws_rest_resync_started/completed` for `DOGEUSDT` (`rest pos>=1`, `ord>=1`); ping/pong (`kind=pong_valid`); `ws_primary_entry_readiness.ok=true`; `assert_ready_for_primary_entry().ok=True`.

**First failing stage:** none after the owned-session REST fixture (without an owned session, `_run_rest_exchange_sync` skipped with `no_symbols` — harness, not a mocked READY flag).

**Remaining limitation:** fake WS transport; not a live Bybit private socket.

---

## C. Primary entry and execution recovery — **PASS**

**Fixture / paths:** `HlmLiveRealExecutor.submit_prepared_order` Market 500 idx 1 through `P5IncidentFakeOM`; owned fill; `ingest_ws_order_row` Filled; REST position; `recover_owned_order_executions`; delayed `execution.linear`.

**Timeline:** `timelines/scenario2_entry_missing_execution.json`

| Identity | Value |
|----------|-------|
| Trace ID | `hlm-tr-05a5644db3e34280b08710c3352e09ae` |
| Message correlation | `hlm-mc-0-7194640332054887-e980296e88` (prior dump; latest JSONL in pytest tmp) |
| Order | `p5-oid-7001` / `h:d327e44f:87dae684:g18` |
| Execution | `p5-oid-7001-exec` (fake-exchange `add_simulated_execution` keyed to returned orderId; not fabricated into the ledger) |
| Generation | 18 |

**Expected:** owned ack; Order Filled; confirmed physical LONG; missing execution WS; targeted REST execution recovery; exact ledger; delayed WS duplicate; same generation/ownership.

**Actual:** `actual_exchange_writes=1`; accounting `long_qty=500`; REST recovery phases `recovery_trigger` → `recovery_completed`; `ledger_persist_result`; `accounting_apply` once; delayed WS `applied=duplicate`; idx 2 position size 0 ingested. Same generation 18 and order ownership retained.

**First failing stage:** none.

**Remaining limitation:** fake exchange; fees/execId come from `P5IncidentFakeOM.add_simulated_execution`, not Bybit.

---

## D. Actual Initial TP submission and confirmation — **PASS**

**Fixture / paths:** continues canonical entry from C; `persist_initial_long_tp(0.055)`; `evaluate_trade_coordinator` (enforcement on); `process_real_worker_tick(observe_only=False)`. Coordinator not bypassed; no gate patch.

**Timeline:** `timelines/scenario3_initial_tp_s9.json`  
**Eval dump:** `timelines/scenario3_s9_eval.json`

**Expected:** worker submits Initial TP to fake exchange; ack; confirmed exchange TP object; chart/status projection.

**Actual:** coordinator after confirmed entry allowed `INITIAL_LONG_TP_SYNC` (`main_state=S3_LONG_CONFIRMED`, `opening_writes_blocked=false`). Worker tick `actual_exchange_writes=1`. Trace `initial_long_tp_decision` with `submitted=true`. Fake exchange: 1 `/position/trading-stop` post and 1 conditional TP row.

An earlier tick emitted `initial_long_tp_auth_denied` / `reason=coordinator_initial_long_tp_sync_not_allowed` at `S3_LONG_CONFIRMED` before the session snapshot was durable; the subsequent tick submitted. That deny is not a patched pass.

**First failing stage:** none for submission. Confirmation is fake-exchange conditional state, not Bybit `order.linear`.

**Remaining limitation:** not REAL; overlay projection of TP is not a browser render.

---

## E. S9 lifecycle — **PARTIAL**

**Fixture / paths:** same as D, plus `evaluate_trade_coordinator` on a qty-zero copy of the verified entry session. Coordinator not forced into S9.

**Expected:** exact S9 state and blockers after the verified entry lifecycle.

**Actual:** after confirmed entry + Initial TP, `derive_hlm_main_state` and coordinator remain **`S3_LONG_CONFIRMED`**. `s9_state=false`, `s9_blockers=null`, `opening_writes_blocked=false`. That is the correct current state; S9 is an exit-reconciliation state, not the post-entry state.

A qty-zero copy **did not** enter S9. Coordinator evaluated **`S2_ENTRY_PENDING`** (`primary_reason=entry_phase_s2_wait`, blocker `MAIN_LONG_OPEN` / `entry_pending_no_duplicate_submit`). Flattened qty is not a valid S9 session.

**First failing stage:** S9 is not the current processing stage after Initial TP. No demonstrated S9 worker tick on this continuation.

**Root cause:** S9 requires the actual long-flat / exit-reconcile chain. Zeroing snapshot qty is not that chain. No coordinator patch was applied.

**Narrow correction:** none (not a defect in S9 predicates).

**Remaining limitation:** full S9 worker lifecycle (long flat, blockers, retirement) was not exercised. Do not claim S9 complete.

---

## F. Native amendment acceptance — **PASS**

**Fixture / paths:** existing `execute_hedge_native_trigger_amend`; P5 create hedge conditional `0.04600` → amend `0.04550`.

**Timeline:** `timelines/scenario4_native_hedge_amend.json`

| Identity | Value |
|----------|-------|
| Live setup | `hlm-dogeusdt-ws6b-live` |
| Generation | 18 |
| Drawing / line | `draw-hedge-1` / `ll-hedge-1` |
| Order | `p5-oid-7001` |
| Action | `tc-ORDER_TRIGGER_AMEND-bd7f58e66046` (latest) |
| Requested / confirmed | `0.0455` / `0.0455` |

**Expected:** coordinator authorization; actual amend submit; ack; confirmed trigger; Order Authority; overlay projection.

**Actual:** `out.ok=True`; `order_amend_confirmed`; `native_amend_price` `price_confirmed=true`, requested=confirmed `0.0455`. No second amendment mechanism.

**First failing stage:** none.

**Remaining limitation:** fake exchange; not REAL native amend.

---

## G. Native amendment rejection and price restoration — **PASS** (fixture class A)

**Fixture / paths:** `resolve_preview_drag_target` / `_assert_drawing_setup_matches_preview`; LIVE-owned drawing `draw-wrong` with `hedge_setup_id=hlm-other-setup-live` vs expected `hlm-dogeusdt-ws6b-live`. Validation **not** weakened. P5 `configure_amend_control(reject_next)` separately returns `retCode != 0`.

**Timeline:** `timelines/scenario5_amend_reject_mismatch.json`

| Field | Value |
|-------|-------|
| drawing_id | `draw-wrong` |
| drawing_setup_id | `hlm-other-setup-live` |
| expected_setup_id | `hlm-dogeusdt-ws6b-live` |
| live_setup_id | `hlm-dogeusdt-ws6b-live` |
| trade_generation | 18 |
| prepared_preview | false |
| preview_vs_real | REAL |
| rejection_reason | `hedge setup mismatch on drawing` |
| kind | `stale_generation` |

**Classification:** **A — incorrect / intentional test-harness drawing identity.** The drawing is LIVE-owned but bound to a different setup than the current live preview. That is the same predicate as the previous browser error string. **B** is excluded (`prepared_preview=false`, REAL routing). **C** (production current-generation binding defect) is **not demonstrated** in 6B; no original browser drawing dump was replayed. **D** not indicated.

**Expected:** genuine reject; last confirmed exchange price restored.

**Actual:** `HlmHedgeValidationError` **before** amend submit. Last confirmed `0.04600` was never overwritten. Exchange reject_next also non-zero.

**First failing stage:** drawing-identity validation (intended).

**Narrow correction:** none.

**Remaining limitation:** coordinator-authorized native amend that is then rejected **by the exchange** (post-submit restore) was not the mismatch path. At most one focused browser after identities: **not opened** (see H). If a live chart drawing still carries a foreign `hedge_setup_id`, that would be C — re-run with the captured drawing IDs.

---

## H. Browser refresh restoration — **PARTIAL**

**Fixture / paths:** `build_real_market_entry_fill_overlay` + `append_real_hedge_open_overlay` + `ingest_rest_reconcile` on the fake-exchange session. Canonical `overlay_restore` emit. No new restoration architecture. No isolated dashboard process and **no browser/iframe refresh** (production :3000 not used).

**Timeline:** `timelines/scenario6_overlay_restore.json`

**Expected:** refresh restores current-generation overlays; no exchange writes; user drawings protected.

**Actual (in-process):** `overlay_restore` `restore_source=browser_session_refresh`, overlay kind `entry_fill`, `rendered_price=0.04711`, generation 18, `hedge_setup_id=hlm-dogeusdt-ws6b`. `om.posts` unchanged (no exchange writes).

**First failing stage:** browser/iframe restoration was not executed. Backend overlay builders passed.

**Root cause:** pytest fake-exchange session is not a dashboard page. Spinning an isolated UI runtime would be a new campaign.

**Narrow correction:** none.

**Remaining limitation:** rendered drawing identity in a browser DOM was not observed. Panel projection after refresh was not observed.

---

## Shared LONG / SHORT contract

- idx 1 LONG / idx 2 SHORT preserved.
- Scenario C ingested `position.linear` idx 2 size 0 through the same authority path.
- Overflow, accounting, and trace infrastructure remain direction-neutral.
- **SHORT REAL strategy execution was not activated and is not claimed complete.**

Remaining SHORT integration (unchanged): controlled SHORT REAL path, SHORT-specific coordinator/S9/Initial TP/hedge amend browser verification, and any SHORT branch work still on `feature/hlm-short-s2-v1`.

---

## Tests

| Suite | Result |
|-------|--------|
| `test_hlm_p6_ws6b_trace_driven_verification_v1.py` | 10 passed |
| `test_hlm_p6_ws6a_queue_overflow_safety_v1.py` | 6 passed |
| WS1 + 6A integration + 5A + 5B (joint with 6B) | 44 passed total |

---

## Rollback

- Pre-6B: `recovery-pre-hlm-p6-ws6b-trace-verify-20261211T1535Z` (`b56c2520`).
- Overflow-only: `2e8ead9e`.
- 6A complete: `recovery-hlm-p6-ws6a-missing-deliverables-20261211T1529Z`.
- Do not move production `05cb76dc` or personally verified `0bc51292`.

No production deployment. No REAL exchange verification claimed.
