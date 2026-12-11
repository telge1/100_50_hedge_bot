# HLM V1 — Native amend latency: safe correction design

**Status:** `HLM_V1_NATIVE_AMEND_LATENCY_SAFE_CORRECTION_DESIGN_READY`  
**Mode:** read-only analysis and documentation. No functional source change, no Bybit write, no restart, no deployment.  
**Protected functional baseline:** `0bc512921e5fec1934159dabde467fc3e5766864`  
**Immutable tag:** `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` (annotated tag object `27497c8e…`, peeled commit `0bc51292`). Not moved.  
**RCA:** [HLM_V1_NATIVE_ORDER_AMEND_LATENCY_ROOT_CAUSE_20261210.md](HLM_V1_NATIVE_ORDER_AMEND_LATENCY_ROOT_CAUSE_20261210.md)  
**Pre-change recovery tag:** `recovery-pre-hlm-native-amend-latency-safe-design-20261211T0725Z` → `ac868db0fa46ae26be2d0be7f69fba244351a37d`  
**Running production process at review:** `dashboard.service` MainPID `275824` (same PID recorded at personal verification). Not restarted.  
**Lock code vs baseline:** `hlm_autonomous_worker_v1.py` and `hlm_live_worker_queue_v1.py` are identical to `0bc51292`.

Rollback of this documentation commit is `git checkout recovery-pre-hlm-native-amend-latency-safe-design-20261211T0725Z`. That does not move the frozen functional tag.

---

## 1. Option A does not fix the observed contention ordering

### What the code already does

```269:278:dashboard/research_charts/hlm_autonomous_worker_v1.py
        lock_blocking = priority_ws
        with serialized_setup(sym, live_setup_id, blocking=lock_blocking) as lock_acquired:
            if not lock_acquired:
                from .hlm_ws_execution_telemetry_v1 import record_reconcile_deferred

                record_reconcile_deferred("setup_lock_busy")
                out["reconcile_deferred"] = "setup_lock_busy"
                out["ok"] = True
                timing.mark("setup_lock_busy")
                return out
```

`priority_ws` is true only when `wake_hint` contains `exec_id`. A background periodic call is `reconcile_owned_session(symbol, live_setup_id)` with `wake_hint is None`, so `priority_ws` is false and `blocking` is already false.

`lock.acquire(blocking=False)` returns immediately when the lock is free, and returns false when another thread already holds it. It does not interrupt a holder. Native amend handlers call `serialized_setup(...)` with the default `blocking=True` (`hlm_live_hedge_native_trigger_amend_v1.py` and the partial-TP, re-hedge, and close-rest siblings).

### The two orderings

| Ordering | Who arrives second | What `blocking=False` on the periodic tick does | Demonstrated in tg15 |
|----------|--------------------|--------------------------------------------------|----------------------|
| **Scenario A** | Periodic worker, while an amend (or any other blocking holder) already has the lock | Worker defers (`reconcile_deferred: setup_lock_busy`). Amend is not delayed by the worker. | Not the slow drags. Already covered by `test_worker_defers_when_personal_holds_lock`. |
| **Scenario B** | Operator amend, while the periodic worker already holds the lock | Nothing. The worker’s acquire already succeeded. The amend blocks until the worker finishes the 4–11 s critical section and releases. | **Yes.** 19:24:53 hedge amend waited ~3.9 s inside a 3902 ms hold. The 19:25:34–46 hold of **11402.95 ms** is the same mechanism. |

Option A in the RCA is “call `serialized_setup(..., blocking=False)` for background periodic reconciliation.” That call is already present. Applying it again does not shorten Scenario B. It cannot produce sub-2-second amendment latency for an amend that arrives after the worker has acquired the lock. Uncontended hedge amends in the same session were **1334 ms** and **1347 ms** total HTTP wall. Those numbers are the free-lock case. They are not evidence that a contended amend becomes that fast.

### The `lock_blocking = priority_ws` inconsistency

The RCA said `lock_blocking = priority_ws` means periodic ticks always block. The boolean is the other way around:

| Caller | `priority_ws` | `blocking` | If the lock is busy |
|--------|---------------|------------|---------------------|
| Periodic tick (`wake_hint is None`) | false | **false** | Defer. Do not wait. |
| Wake without `exec_id` | false | **false** | Defer. |
| Priority WS fill (`exec_id` set) | true | **true** | Wait, then run. Must stay this way. |
| Native amend / REAL start | n/a (default) | **true** | Wait, then run. |

Production multi-second amend waits happened because the periodic tick **acquired** the free lock and then **held** it. They did not happen because the periodic acquire itself blocked.

Existing tests already split the two orderings:

- `test_worker_defers_when_personal_holds_lock` — Scenario A, periodic path, expects `reconcile_deferred == setup_lock_busy`.
- `test_slow_worker_reconcile_blocks_personal_cancel_wait` — Scenario B, worker holds the lock, the other thread’s blocking acquire waits (≥150 ms in that test).

---

## 2. Breakdown of the 11,403 ms critical section

Audit row: `autonomous_fill_timing` at **2026-12-10T19:25:46Z**, correlation `hlm-auto-fill:DOGEUSDT:cf748ef9ebfe`, `reconcile_mode: background_periodic`, `setup_lock_hold_ms: 11402.95`, `actual_exchange_writes: 4`, `rest_calls_inside_setup_lock: 2`.

`wall_utc` is second-resolution (`lock_acquired` 19:25:34Z, `lock_released` 19:25:46Z). Finer times below are from the FULL execution trace, anchored so that the traced `worker_tick` event at **19:25:38.065Z** falls **9753 ms** before `worker_tick_done`. That places lock acquisition at about **19:25:34.773Z**, which matches the truncated `wall_utc` second.

### Coarse spans (authoritative for the hold)

| Span | ms | Share of 11403 |
|------|----|----------------|
| Wake, lock acquire, session load | 0.6 | ~0% |
| `flat_reconcile_done` | **1194.84** | 10.5% |
| `position_confirmation` | **454.38** | 4.0% |
| `worker_tick_done` | **9753.05** | **85.5%** |
| Hedge readiness, persistence marks, release | 0.1 | ~0% |

The counter `rest_calls_inside_setup_lock: 2` only increments for the flat snapshot and `executor.reconcile_positions`. It does not count open-order reads, execution history, trading-stop, or order create inside `process_real_worker_tick`. The trace shows **19** `bybit_transport` rows from 19:25:36.423Z through 19:25:46.170Z, plus the untraced flat snapshot and the untraced pre-tick open-order fetch.

### Inside the 9753 ms worker-tick span

| Interval (UTC) | ms | Operation | Exchange write? | Local state mutation? |
|----------------|----|-----------|-----------------|------------------------|
| 36.423 → 38.065 | **1641** | Gap from position-list return to `worker_position_probe`. Code path is `fetch_worker_open_orders` → `executor.fetch_open_orders` (`GET /v5/order/realtime`, one call). No `bybit_transport` row in that gap, so RTT vs local time is not split. | No | No |
| 38.065 → 39.702 | **1637** | WS ingest (`worker_ingest` `results_count: 10`), post-fill position read **435.7 ms**, snapshot confirm, session save rev 1332 | No | Yes — accounting, position authority, session |
| 39.709 → 40.343 | **634** | Hedge-fill reference: `execution/list` **243.29 + 207.74 ms**, `order/history` **181.10 ms** for order `ee27d982-…` | No | Session save rev 1333 |
| 40.354 → 40.850 | **496** | `instruments-info` **233.06 ms** (read) then `POST /v5/position/trading-stop` **261.08 ms**: partial short TP `0.04771`, `positionIdx` 2 | **Yes (1)** | Session save rev 1334; coordinator authorized |
| 41.297 → 42.990 | **1693** | Fresh position list **439.47** then **457.52 ms**, open orders **400.08** then **379.09 ms**, before the next write | No | Coordinator gate at 42.137 |
| 43.000 → 43.767 | **767** | `POST /v5/order/create` **429.54 ms** (Sell conditional, qty 125, trigger `0.04723`, link tail `h:bb600d70:830a6c6c`, `positionIdx` 2) plus confirm `order/realtime` **334.70 ms** | **Yes (2)** | Session save rev 1336 |
| 44.213 → 44.604 | **391** | Position list **437.94 ms** and open orders **377.74 ms**, overlapping the start of dynamic BE authorization (three `dynamic_be_exit_auth_granted` events, all authorized) | No | Coordinator gates; session rev 1337–1338 |
| 44.611 → 46.176 | **1565** | Long full TP trading-stop **301.80 ms** (`takeProfit 0.04812`, `positionIdx` 1), position list **443.97 ms**, short full SL trading-stop **335.29 ms** (`stopLoss 0.0481`, `positionIdx` 2), trailing position list **450.84 ms**, session revs 1339–1342, `real_be_exit_sync_applied` | **Yes (3 and 4)** | Exit legs and session |

Audit `trading_stop_sync` rows at 19:25:45Z (`long_tp`, write 1) and 19:25:46Z (`short_sl`, write 1) are the last two trading-stop calls. Combined BE price on those rows is `0.04810852`.

### Where the time went

Traced transport `wall_ms` from the position-confirmation read through the final position list sums to **6796 ms** (~60% of the hold). Of that:

| Bucket | Calls | Transport ms | Class |
|--------|------:|-------------:|-------|
| `GET /v5/position/list` | 7 | **3111** | Read. Each successful read is followed by a local position-authority update. |
| `GET /v5/order/realtime` | 4 traced | **1492** | Read. |
| `GET /v5/execution/list` | 2 | **451** | Read. |
| `GET /v5/order/history` | 1 | **181** | Read. |
| `GET /v5/market/instruments-info` | 1 | **233** | Read. |
| `POST /v5/position/trading-stop` | 3 | **898** | **Exchange writes** (partial short TP, full long TP, full short SL). |
| `POST /v5/order/create` | 1 | **430** | **Exchange write** (conditional hedge-family order). |

Exchange-write transports are **1328 ms** (about **12%** of the hold). The four writes match `actual_exchange_writes: 4`.

Untraced portions, still inside the lock:

| Portion | ms | Class |
|---------|---:|-------|
| Flat lifecycle snapshot | **1195** | Read-only. `needs_flat_position_lifecycle_reconcile` is true for every active session whose `entry_submit_status` is `ORDER_CONFIRMED`. `prefetch_exchange_snapshot` then calls readonly `fetch_positions` plus `fetch_open_orders` (`Order` and `StopOrder`). Those calls do not emit `bybit_transport` on the executor trace. No `entry_position_flat_reconciled` event followed; the position was not flat. The priority-WS skip `can_skip_flat_reconcile_on_priority_confirmed_long` does not apply to periodic ticks. |
| Pre-tick open-order gap | **1641** | Read-only interval. Not split further by the trace. |
| Gaps between traced transports after 38.065Z (persist, coordinator, accounting) | **~1760** | Local. Eleven `session_saved` events (revs 1332–1342). Coordinator decisions are same-millisecond as the persist that precedes them. They are not the long pole. |

**Majority of the 11.4 s is repeated REST reads plus the flat snapshot and the open-order fetch, all while the setup lock is held.** P1HFG and dynamic BE are the phases that issue the four writes; their wall time is the reads around those writes, not CPU. Persistence marks after the tick are ~0.01 ms; the session writes that matter are the ones inside the tick (~1.8 s of inter-call local time, not a separate multi-second fsync span).

Read-only work can be reasoned about as a candidate to shorten. Exchange writes, and the confirm read that belongs to a write already sent, cannot be dropped or split away from the lock.

---

## 3. Existing architecture versus the four ideas

None of these is an existing switch. None is implemented by this document.

### A. REST snapshot outside the lock, validate generation inside

Not supported as a current path. `reconcile_owned_session` performs every REST call after `serialized_setup` succeeds. `HlmSessionRevisionStaleError` can reject a stale **session file** write. It does not reject a stale REST body that the same tick then turns into `trading-stop` or `order/create`. Moving reads outside the lock would be a new critical-section design. A stale position or order list taken before an operator amend must not be applied afterward.

### B. Shorter existing critical sections at safe boundaries

The lock is one scope from acquire to `setup_lock_released`. Phases inside `process_real_worker_tick` (post-fill reconcile, P1HFG, initial TP, dynamic BE, full-trade closure) are sequential in that scope. There is no yield between them. `fresh_positions_from_confirmed_snapshot` and the caller-supplied `open_orders` argument are reuse hooks. This tick still issued seven position lists and repeated open-order reads, so those hooks did not collapse the hold.

### C. Prioritize a waiting operator amend before the next reconcile step

The lock is a per-setup `RLock` with no waiter priority and no “amend pending” latch. A different thread cannot enter while the worker holds it. `blocking=False` only affects the worker’s own acquire. Prioritization requires a new cooperative check at a boundary where no exchange write is in flight.

### D. Skip redundant REST or redundant trading-stop sync

Partly visible, not safe to delete wholesale.

- The flat snapshot on this open position (~1.2 s, read-only, then “not flat”) repeats position and open-order reads that the same tick performs again. The priority path already knows how to skip that snapshot when a confirmed long is non-flat. The periodic path does not.
- Later position and open-order pairs sit immediately before coordinator authorization of a write. Those reads are the freshness check for that write. Removing them without a post-amend revision check would let a stale book drive `trading-stop` or `order/create`.
- The four exchange writes are distinct: partial short TP `0.04771`, conditional create trigger `0.04723`, full long TP `0.04812`, full short SL `0.0481`. They are not duplicates of one call.
- `instruments-info` (233 ms) is a read that does not change with an operator drag. Caching it is a latency trim, not a fix for Scenario B.

Skipping the periodic flat snapshot when the same tick’s position read shows a non-flat book would shorten every periodic hold by about a second. An amend that arrives at the start of the tick would still wait for the remaining ~10 s. That is not a solution to Scenario B.

---

## 4. Smallest safe correction that addresses Scenario B

**Cooperative single yield on the periodic path, at a confirmed-write boundary, with an explicit one-yield bound.** Not Option A. Not a lock removal. Not a coordinator bypass.

The worker already holds the lock when the amend arrives. The amend can run before the rest of the tick only if the worker releases the lock. The release is safe only when no exchange write is outstanding.

### Mechanism (design only)

1. Native amend handlers set an in-process per-setup latch **before** `serialized_setup` and clear it after they release the lock. The amend still uses `blocking=True`, still loads the session under the lock, and still goes through the existing coordinator and order-identity checks.
2. Only `reconcile_mode == background_periodic` consults the latch. Priority WS fills keep `blocking=True` and do not yield.
3. The worker checks the latch only at a **safe boundary**:
   - the previous exchange write is confirmed or faulted and its session revision is persisted, or no write in this phase has been sent;
   - coordinator authorization for the **next** write has not been issued yet;
   - dynamic BE is not half-applied (do not yield between the long-TP trading-stop and the short-SL trading-stop of the same BE sync).
4. On yield: release the setup lock, wait until the latched amend has acquired and released, then re-acquire. While the worker is waiting it does not hold the lock, so a priority WS fill can acquire it first. After re-acquire the worker reloads the session and **discards every REST snapshot taken before the yield**.
5. **Bound:** at most one yield per periodic tick. After that yield the tick finishes even if another amend is waiting. Required hedge or exit work is delayed by at most one operator amend’s lock hold, and never by dropping the work. A write that is already authorized is finished before any yield.
6. After re-acquire, dynamic BE authorization and manual-override checks run again. A manual exit override that landed during the yield suppresses the automatic BE write. A pre-yield trading-stop body is not replayed.

This preserves one writer at a time: the lock is never held by two threads, and it is not released between authorize and the matching exchange response.

### What this does not do

- It does not make the amend run during an in-flight `trading-stop` or `order/create`.
- It does not move periodic REST outside the lock (idea A).
- It does not change the 15 s reconcile interval, pool loading, or order-link identity.
- It does not claim a measured sub-2-second contended amend. That remains a test target, not a result.

---

## 5. Expected latency, and the wait that remains

| Case | Today (measured) | After Option A | After the single yield (expected, not measured) |
|------|------------------|----------------|--------------------------------------------------|
| Scenario A: amend holds the lock, periodic tick arrives | Periodic tick defers. Amend wall **1334–1347 ms** when uncontended. | No change. Already the code. | No change. |
| Scenario B: worker holds the lock, amend arrives | Amend waits for the **rest of the hold**. Observed hedge amend **4566 ms** wall during a **3902 ms** hold. A drag during the 11.4 s tick would wait up to that remainder plus ~0.7 s of amend work. | **No reduction.** | Extra wait beyond an uncontended amend equals the remainder of the **current** phase until the next safe boundary. |
| Amend arrives during a read-only gap, next boundary is immediate | Waits for all later phases. | No reduction. | One in-flight read RTT (observed position/order transports **181–458 ms**) then the amend’s own post-lock work (**654–737 ms** in the two free hedge amends). Total can still exceed 2 s. |
| Amend arrives after a write is sent and before it is confirmed | Waits for the rest of the tick. | No reduction. | Unavoidable wait is that write plus its confirm read. Observed write transports **261–430 ms**. The create’s confirm `order/realtime` was **335 ms**. Later phases do not add to the amend wait. |
| Priority WS fill during an amend | WS path blocks on the same lock until the amend releases, then runs. | Unchanged if priority stays `blocking=True`. | Unchanged. The yield must leave the lock free so the WS path can run before the worker continues. |
| Continuous dragging | Each periodic tick still runs to completion once it has the lock, so amends keep waiting 4–11 s whenever they overlap a tick. | Periodic ticks would keep deferring for the whole drag (starvation risk the RCA already named) and would not help the overlap that already started. | One yield per tick, then the tick completes. Reconciliation is delayed by one amend, not skipped. A second amend in the same tick waits for the remainder. |

Do not use “sub-2-second amend” as an acceptance criterion until Scenario B is measured on the mock tests below. The free-lock **1.3 s** figure is the floor for hedge amend HTTP once the lock is held by the amend itself (coordinator + Bybit + confirm). The yield does not remove that floor.

---

## 6. Regression risks

| Risk | Why it is real | Bound in the design |
|------|----------------|---------------------|
| Stale REST overwrites a price the operator just amended | The 11.4 s tick keeps position and order snapshots and then posts trading-stop / create | Discard pre-yield snapshots. Reload session. Re-run authorization. Do not replay a pre-yield body. |
| Lock released mid-write | A yield between `POST` and confirm leaves two writers | Yield only before authorization of the next write, or after confirm and persist. |
| Dynamic BE split | This tick applied long TP at 44.913Z and short SL at 45.712Z | No yield between those two legs. Re-check manual override after any earlier yield. |
| Hedge or exit delayed | A yield before P1HFG create postpones that create | At most one yield. A write already authorized runs first. The postponed work still runs in the same tick. |
| Priority WS fill stuck behind the continuation | Worker re-acquires before the fill | Worker waits off the lock until the latched amend finishes. WS uses `blocking=True` and may take the lock during the gap. |
| Reconciliation starvation | Repeated yields | One yield per periodic tick, then finish. Next interval runs again. |
| Initial TP ownership / clean start / full-trade cleanup | Those paths share the lock and the session revision | No yield on the priority fill path. No yield across an unresolved write. Generation and revision checked after re-acquire. |
| Option A starvation, if someone still “implements” it | Continuous drag would defer every periodic tick | Do not change periodic `blocking`. It is already false. |

Pool runtime, coordinator rules, order-link identity, and idempotent amend confirmation stay as they are. The frozen tag stays on `0bc51292`.

---

## 7. Deterministic validation plan

Mock executor only. No production flags, no Bybit, no dashboard restart. Extend the style of `dashboard/research_charts/tests/test_hlm_p1hfd_worker_lock_hold_v1.py`. Each test fails if the measured wait violates the bound.

### Scenario A — amend holds the lock first

Already implemented: `test_worker_defers_when_personal_holds_lock`.

Keep it. Expect `reconcile_deferred == setup_lock_busy` and a worker lock-wait under 50 ms. This is the ordering Option A describes, and it is already the periodic behavior. A new test must not be written to “prove” Option A reduces Scenario B.

### Scenario B — worker holds the lock first (the production bug)

1. Start `reconcile_owned_session` with no `wake_hint` on a session that enters a mocked phase sequence: read (sleep 0.3 s), safe boundary, read (sleep 0.3 s), authorized write (sleep 0.3 s), confirm.
2. After the first sleep has started, run the native amend path (or a direct `serialized_setup(blocking=True)` plus a mock Bybit amend).
3. **Today, without the yield:** amend wait ≥ 0.6 s (rest of the mocked hold). This locks in the failure we are not willing to call fixed.
4. **With the yield:** amend’s lock wait ends at the safe boundary, not at the end of the later write. Mock Bybit amend is invoked only after the worker has released. The later write still happens exactly once, after the worker re-acquires.
5. Record `amend_lock_wait_ms` and `worker_hold_ms`. Pass only if `amend_lock_wait_ms` is bounded by the in-flight phase plus a small scheduling margin, and the post-yield write still runs.

### Priority WS fill during an amendment

Hold the lock on the amend path. Call `reconcile_owned_session` with `wake_hint={"exec_id": "..."}`. Expect `blocking` behavior: the fill does **not** return `setup_lock_busy`. It runs after the amend releases, and hedge-dispatch accounting still sees the post-amend session.

### Manual exit override during dynamic BE

Worker is inside a mocked BE sync, before authorization. Amend path sets a manual exit override and releases. After the yield the worker re-authorizes. Expect **no** automatic trading-stop for the overridden leg. Expect the override still stored on the session.

### Multiple consecutive amendments

Two amend threads arrive during one periodic tick. Exactly one yield. The first amend runs at the boundary. The second waits until the tick finishes. The tick’s required write count is unchanged. A following periodic call is not deferred forever.

### Stale snapshot rejection

Before the yield, the mock REST snapshot contains trigger `0.04790`. The amend confirms `0.04810` and bumps the session revision. After re-acquire the worker must not submit a trading-stop or conditional amend built from `0.04790`. Assert the post-yield request body uses the reloaded price or is skipped because the live order already matches.

### No starvation of reconciliation

Latch stays set (a slow amend, then another). The periodic tick yields once, then completes `worker_tick_done` and persists. A second periodic call after the latch clears runs a full reconcile rather than returning `setup_lock_busy`.

### Separate telemetry tests (do not mix with the yield tests)

See section 8. Run them in a different test module so a timing assertion cannot pass a lock-behavior change.

---

## 8. Timing instrumentation defect (separate correction)

### Defect

`HttpRequestTiming.mark`, `EntryAmendTiming.mark`, and the cancel-timing equivalent store **seconds** since `t0` (`time.monotonic() - t0`). `to_dict` multiplies every mark by 1000 to present milliseconds.

`serialized_setup` also writes the wait **already in milliseconds** straight into that dictionary:

```39:49:dashboard/research_charts/hlm_live_worker_queue_v1.py
    if amend_timing is not None and acquired:
        amend_timing.marks["setup_lock_wait_ms"] = round(wait_ms, 2)
        amend_timing.mark("lock_acquired")
    cancel_timing = current_cancel_timing()
    if cancel_timing is not None and acquired:
        cancel_timing.marks["setup_lock_wait_ms"] = round(wait_ms, 2)
        cancel_timing.mark("lock_acquired")
    http_timing = current_http_timing()
    if http_timing is not None and acquired:
        http_timing.marks["serialized_setup_lock_wait_ms"] = round(wait_ms, 2)
        http_timing.mark("serialized_setup_lock_acquired")
```

A true wait of 2820.88 ms is stored as `2820.88` and then multiplied by 1000, which is the **2,820,880 ms** class of value. `to_dict` also sorts marks as if they were timestamps, so a millisecond duration is ordered as a multi-thousand-second timestamp and inflates the following span.

`hlm_live_service_v1.py` stores `frontend_dispatch_client_ms` from `performance.now()` (milliseconds since page load) in the same `marks` dict. That value is a different clock and is also rescaled.

Worker `autonomous_fill_timing` is a different recorder. It stores milliseconds in `marks_ms` directly. `setup_lock_hold_ms: 11402.95` from that recorder is the figure used in section 2. Do not “correct” it by dividing by 1000.

### Minimal instrumentation-only correction

One change, in a later commit that does not touch `blocking`, yield, or reconcile order:

1. Stop writing durations and foreign clocks into `*.marks`.
2. Set `setup_lock_wait_ms` (and `frontend_dispatch_client_ms`) on side fields that `to_dict` copies through **without** multiplying.
3. Keep `mark("lock_acquired")` / `mark("serialized_setup_lock_acquired")` as the monotonic second timestamps so spans stay in one clock.
4. Unit test: a 2500 ms wait is reported as 2500, not 2,500,000, and a large `frontend_dispatch_client_ms` does not change `span_lock_acquired_ms`.

No functional lock change in that commit.

---

## 9. Guarantees the design is required to keep

- Single writer per setup (`serialized_setup` remains the only mutation lock).
- Coordinator authorization before each exchange write; re-checked after a yield.
- Current-generation fill accounting, including priority WS fills that must still block rather than defer.
- Central REST position authority. A snapshot from before a yield is not authority after the yield.
- Order identity and idempotency. No second create because a yield retried a confirmed write.
- Initial TP ownership lifecycle, dynamic BE ownership, manual override persistence.
- Clean start and full-trade cleanup stay on the non-yielding priority and closure paths.
- No stale REST price overwrites a newly amended price.
- No lock release during an unresolved exchange write.
- Required hedge and exit work is postponed by at most one bounded amend yield, then run in the same tick.

---

## 10. What this review explicitly does not do

No edits under `dashboard/research_charts/` or `fixed_cycle_hedge_bot/`. No polling change. No pool change. No production restart. No REAL flag change. The frozen tag remains on `0bc51292`.
