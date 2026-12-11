# HLM V1 native amend latency P2 — cooperative yield

Status: `HLM_V1_NATIVE_AMEND_LATENCY_P2_COOPERATIVE_YIELD_MOCK_VERIFIED`

Mock transports only. No production restart, no deployment, no real exchange writes. Cooperative yield is not a measured production latency improvement. The free-lock production HTTP wall of 1334–1347 ms is unchanged by these tests, and sub-2-second production latency is not an acceptance result.

P1 remains `a2650c1e0394e06266533bc7ba1d7cfb04ee7e26`. The branch had also advanced to `7f501e54364f9f38e1ce2af9b58cb7b4cf7e1bdd` (unrealised P&L panel only) before this phase. The recovery tag below is that commit. The hedge-gate fixture correction is the separate commit `21d4e5781d642c0583a55b13308c421b5496a502`.

## 1. Architecture

A personal native amend registers a numbered request for one setup before it takes the setup lock, then clears that same request after the lock is released. Request ids are monotonic per setup. Closing one id cannot drop another. Cancelled requests stay out of the handoff.

The periodic tick may release the setup lock once. It selects the oldest live request, waits only for that request, then takes the lock back. Other personal amends stay on a condition variable during the handoff, so a stream of amends cannot keep the gap open. Priority WebSocket fills do not use that condition. They still call blocking `serialized_setup` and can take the lock during the gap.

After the tick holds the lock again it reloads the session and preview, discards the pre-yield position and order snapshots, and the next phase refetches. If the reloaded session is inactive, completed, or `trade_lifecycle_status` is `closed`, `terminated`, or `cancelled`, the tick stops. A pending-entry session is still continued. If the selected amend does not finish within 30 seconds, or the lock cannot be taken back, or the post-yield position read fails, the tick stops with `continuation=safe_reconcile_recovery` and does not apply the pre-yield decision. The default wait is `yield_wait_timeout_s()` (30 seconds). Tests replace that function. No production unit file was edited.

`cooperative_yield_enabled()` defaults to true. The “without yield” measurements replace that function in the test process. Production configuration was not changed.

## 2. Yield boundaries

Checked only on `background_periodic`, and only while `write_inflight` is zero. The first pending amend wins. Later checks in the same tick do nothing.

| Boundary | Where |
|----------|--------|
| `before_pending_entry` | After the session load, before pending-entry reconcile |
| `after_pending_entry` | After that reconcile has returned |
| `after_flat_reconcile` | After flat reconcile has returned |
| `after_position_confirmation` | After the position read, before open-order fetch and the worker tick. This boundary refetches positions |
| `before_p1hfg` | Before hedge dispatch authorization |
| `before_deferred_activation` | Before deferred order activation |
| `before_initial_tp` | Before initial long-TP authorization |
| `before_dynamic_be` | Before dynamic BE authorization |
| `before_full_trade_closure` | After dynamic BE has persisted, before closure |
| `before_initial_tp_completion` | Before initial-TP completion |

A yield is refused inside `protected_exchange_section`:

- `p1hfg_tick` for the whole hedge-dispatch call
- `deferred_activation` for `activate_deferred_orders`
- `dynamic_be_legs` for the dynamic BE `sync_dynamic_exits_to_real_exchange` call, which still runs both legs before it returns

Priority WebSocket reconcile does not bind a yield context and does not call these boundaries.

## 3. Failure cleanup

| Case | Result |
|------|--------|
| Amend rejection or body exception | The request is closed in `finally` after the lock is released. The periodic tick continues on reloaded state |
| Cancel before the handoff | The request does not acquire. Exchange writes stay 0. The tick is not left waiting |
| Wait past `yield_wait_timeout_s` | `yield_recovery=amend_wait_timeout`. Later phases do not run. The amend still finishes and releases the lock. The request is gone and the lock can be acquired again |
| Reacquire hook failure | `yield_recovery=reacquire_failed`. Same cleanup. The tick does not continue |
| Worker exception while an amend is waiting | The setup lock is released with the `with` block. The amend then runs once. The request is cleared |
| Post-yield position read not `ok` | `post_yield_position_refresh_failed`. No continuation on the old snapshot |

## 4. Timing

Same controlled workload. Phase 1 is the pending-entry reconcile. Phase 2 is the later `reconcile_positions` read. The amend transport is a local 40 ms sleep. That 40 ms is not the production 1334–1347 ms free-lock wall.

| Workload | Lock wait with yield | Lock wait without yield | Reduction | Later phase writes | Amend writes |
|----------|----------------------|-------------------------|-----------|--------------------|--------------|
| 1.5 s + 2.5 s, three runs | 1505.34, 1505.33, 1505.39 ms (median 1505.34, max 1505.39) | 4006.53 ms | 2501.19 ms versus the median | 1 | 1 |
| 4.0 s + 7.0 s | 4005.33 ms | 11006.20 ms | 7000.87 ms | 1 | 1 |

With yield, the handoff boundary is `after_pending_entry`. The yield gap after the amend acquired the lock was about 40.2 ms (the mock transport). Reacquire wait was 0.00–0.01 ms. The 2.5 s and 7 s phases ran after the amend, once each.

| Scenario | Result |
|----------|--------|
| A. Amend holds the lock first | Periodic reconcile still returns `setup_lock_busy`. Worker writes 0. Amend writes 1 |
| C. Amend arrives during the position write | The write finishes and clears its in-write flag before the amend runs. No overlapping flags. Each side writes once |
| D. Priority WS during the gap | The WS acquire blocks, then runs. It is not `setup_lock_busy`. The session shows `ws_fill_applied` |
| E. Pre-yield trigger `0.04790`, amend confirms `0.04810` | The post-yield read submits nothing from `0.04790` |
| F. Manual `long_tp` override `0.04850` during the gap | `manual_override_map` sees it. Automatic writes 0. The dynamic BE section suppresses an in-section yield and still records both legs before the handoff |
| G. Three amends in one tick | One yield. Order is first amend, then phase 2, then the other amends. All three complete. No request left pending |
| I. Session closed, completed, or terminated during the gap | Tick stops. The later position read does not run. A hedge-filled or flat flag on a still-active session is what the next read sees |
| J. Entry, hedge, partial TP, rehedge, close rest | Each kind is the selected request. The post-yield read sees that kind’s new price, not `0.04790` |

## 5. Regression

`dashboard/` as root, `.venv` Python:

`88 passed, 0 failed, 0 skipped` in 68.03 s.

That run is the P2 module, P1 telemetry, P1 baseline, clean-start full backend lifecycle, three-trade clean start, worker generation reset, tg8 BE path, dynamic BE lifecycle, order identity and initial TP, P1HFD lock hold, P1HFD cancel/WS lock, and P1HFE priority fill.

The two P1 failures are fixed as test configuration only, in `21d4e578`. `HLM_HEDGE_EXECUTION_WRITES` is not read by the gate. Those tests now set `HLM_HEDGE_EXECUTION_ENABLED=1`, which is what `hedge_execution_writes_allowed` reads. The gate function was not changed. tg8 still requires two trading-stop posts. The panel test still requires `hedge_rejected` rather than `hedge_waiting_long_fill` when the gate is on and the hedge is rejected.

## 6. Remaining concerns

- An amend that arrives during a protected write still waits for that write and its confirmation. The 4 s and 11 s reductions above are the later phase, not a removed exchange round trip.
- Only one yield is allowed per periodic tick. A second amend waits for the rest of that tick.
- After a yield the tick refetches positions and open orders. That adds REST reads.
- These timings are mock sleeps. They do not change the production free-lock floor of 1334–1347 ms.
- `workspace_snapshot_ms` on the exit HTTP path can still be scaled twice. P1 left that field alone, and this phase did not change it.

## 7. Files

- `dashboard/research_charts/hlm_setup_cooperative_yield_v1.py`
- `dashboard/research_charts/hlm_live_worker_queue_v1.py`
- `dashboard/research_charts/hlm_autonomous_worker_v1.py`
- `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py`
- `dashboard/research_charts/hlm_live_hedge_native_trigger_amend_v1.py`
- `dashboard/research_charts/hlm_live_partial_tp_native_amend_v1.py`
- `dashboard/research_charts/hlm_live_rehedge_native_amend_v1.py`
- `dashboard/research_charts/hlm_live_close_rest_native_amend_v1.py`
- `dashboard/research_charts/hlm_live_real_session_v1.py`
- `dashboard/research_charts/tests/test_hlm_native_amend_latency_p2_yield_v1.py`
- `dashboard/research_charts/tests/test_hlm_tg8_real_be_execution_path_v1.py` (fixture only, commit `21d4e578`)
- `dashboard/research_charts/tests/test_hlm_real_order_identity_and_initial_tp_fix_v1.py` (fixture only, commit `21d4e578`)

## 8. Git, freeze, and production

| Item | Value |
|------|--------|
| Recovery tag | `recovery-pre-hlm-native-amend-latency-p2-yield-20261211T0813Z` → `7f501e54364f9f38e1ce2af9b58cb7b4cf7e1bdd` |
| Fixture commit | `21d4e5781d642c0583a55b13308c421b5496a502` |
| Frozen tag | `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` still peels to `0bc512921e5fec1934159dabde467fc3e5766864` |
| Production MainPID | `275824`, active, not restarted |
| Real exchange writes | 0 |

The implementation commit SHA is written in the following commit on this branch.

Stop. Cooperative yield is not deployed. No further phase starts from this report.
