# HLM V1 — Native amend latency P1: telemetry and baseline

**Status:** `HLM_V1_NATIVE_AMEND_LATENCY_P1_TELEMETRY_AND_BASELINE_VERIFIED`  
**Scope:** instrumentation units and mock lock-contention baselines. No cooperative yield. No change to setup-lock acquire/release behavior, reconciliation, priority WS blocking, Bybit calls, pool code, chart frontend, or production configuration.  
**Frozen tag:** `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` still peels to `0bc512921e5fec1934159dabde467fc3e5766864`.  
**Design docs read before the change:** `HLM_V1_NATIVE_ORDER_AMEND_LATENCY_ROOT_CAUSE_20261210.md`, `HLM_V1_NATIVE_AMEND_LATENCY_SAFE_CORRECTION_DESIGN_20261211.md` (commit `67849325`).  
**Pre-change recovery tag:** `recovery-pre-hlm-native-amend-latency-p1-telemetry-20261211T0749Z` → `2b2b76ee5756f693a5e099b8057602a9cfdde29f` (remote peel verified).  
**Production:** `dashboard.service` MainPID `275824`, active. Not restarted.  
**Real exchange writes during this phase:** none. Tests use in-process counters, a stubbed `reconcile_positions`, and `time.sleep`. No Bybit client call.

Telemetry, tests, and this report were committed as `a2650c1e0394e06266533bc7ba1d7cfb04ee7e26`. The line that records that hash is the following commit on the same branch.

---

## 1. Root cause of the unit error

`EntryAmendTiming.mark`, `EntryCancelTiming.mark`, and `HttpRequestTiming.mark` store **seconds** since `time.monotonic()` at scope start. `to_dict` multiplies every `marks` value by 1000 to present milliseconds, and it sorts those values as timestamps when it builds spans.

`serialized_setup` computed the lock wait in **milliseconds** and wrote that number into `marks`:

- `marks["setup_lock_wait_ms"]` on amend and cancel timing
- `marks["serialized_setup_lock_wait_ms"]` on HTTP timing

A true wait of 2500 ms was then reported as 2,500,000 ms. The same number was ordered as a multi-thousand-second timestamp, so later spans were inflated. `frontend_dispatch_client_ms` (`performance.now()`, milliseconds since page navigation) was written into the same `marks` dict and received the same treatment. It is a client clock, not a server duration.

`AutonomousFillTiming` already stores milliseconds in `marks_ms`. `meta.setup_lock_hold_ms` is a difference of those values. It was not multiplied again, and this change does not touch that recorder.

## 2. Exact source change

Lock acquire and release are unchanged. `blocking` is unchanged. Periodic ticks still use `blocking=False`. Priority WS fills still use `blocking=True`.

The millisecond duration is now stored on a side field and copied into `to_dict` without scaling:

| Recorder | Side field | Still a second-based mark |
|----------|------------|---------------------------|
| Amend | `setup_lock_wait_ms` | `mark("lock_acquired")` |
| Cancel | `setup_lock_wait_ms` | `mark("lock_acquired")` |
| HTTP | `serialized_setup_lock_wait_ms` | `mark("serialized_setup_lock_acquired")` |
| Amend | `frontend_dispatch_client_ms` | not a mark |

The old keys are no longer written into `marks`, so they no longer appear in `marks_ms` or `spans_ms`. That is a location change, not a silent redefinition of a seconds-based mark. Second-based marks still scale by 1000. `execution_timing` audit copies `to_dict()` and drops nulls; the new fields appear only when set.

`hlm_live_service_v1.py` still accepts `client_dispatch_mono_ms` on the five native-amend handlers (entry, hedge stop, partial TP, re-hedge, close rest). It now calls `note_client_dispatch_mono_ms` instead of writing the client clock into `marks`. The chart code is unchanged.

### Clock domains

| Field | Clock | Unit in `to_dict` |
|-------|--------|-------------------|
| `marks` / `marks_ms` / `spans_ms` | server `time.monotonic` since scope start | seconds stored, milliseconds published |
| `setup_lock_wait_ms`, `serialized_setup_lock_wait_ms` | server monotonic duration | milliseconds, not scaled again |
| `frontend_dispatch_client_ms` | client `performance.now` | raw milliseconds since page navigation |
| `meta.setup_lock_hold_ms` | worker `AutonomousFillTiming.marks_ms` difference | milliseconds, unchanged |

### Consumers audited

- Writers: `hlm_live_worker_queue_v1.serialized_setup` and the five handlers in `hlm_live_service_v1.py`. Updated.
- Reader: `hlm_execution_timing_audit_v1.collect_active_timing` publishes the whole `to_dict()`. No other Python reader of these mark keys.
- `setup_lock_hold_ms` writer in `hlm_autonomous_worker_v1.py` unchanged.
- Residual, not changed in P1: `hlm_exit_service_v1._timed_workspace_snapshot` still assigns an already-millisecond `workspace_snapshot_ms` into HTTP `marks`. Same class of mistake, different field. Left in place so this commit does not alter that published value.

## 3. Before / after telemetry

Before, a 2500 ms wait stored in `marks` and passed through `to_dict`:

```json
{
  "marks_ms": {"setup_lock_wait_ms": 2500000.0, "lock_acquired": 2500.0},
  "spans_ms": {"span_setup_lock_wait_ms_ms": 2500000.0}
}
```

After, measured by `test_simulated_2500_ms_lock_wait_is_reported_as_2500` (scripted monotonic, no sleep):

```json
{
  "setup_lock_wait_ms": 2500.0,
  "marks_ms": {"lock_acquired": 2500.0}
}
```

`setup_lock_wait_ms` is absent from `marks_ms`. The same side field is 0.0, 0.25, 2500.0, and 9876543.21 for those inputs on amend, cancel, and HTTP timing. A 1.25 s `mark("pre_amend")` still publishes 1250.0 ms. A client clock of 8200123.456 stays 8200123.456 and does not change `span_lock_acquired_ms`. A worker hold of 11402.95 ms stays 11402.95.

## 4. Scenario A–D timing

Mock only. Ordering uses events on a test lock. Scenario B holds are real `time.sleep` of 4.0 s and 11.0 s, started only after the amend thread is blocked. Exchange transport is a local 40 ms sleep. That 40 ms is not the production free-lock HTTP wall of 1334–1347 ms.

| Scenario | Result |
|----------|--------|
| A. Personal amend holds the lock; periodic `reconcile_owned_session` (no wake hint) | Deferred `setup_lock_busy`. Worker `actual_exchange_writes` 0. Mock amend counter 1. `setup_lock_wait_ms` 0.0. |
| B. Worker holds the lock for ~4 s | `request_to_lock_ms` 4001.37, `setup_lock_wait_ms` 4001.34, worker `setup_lock_hold_ms` 4001.76, transport 40.08, post-lock 40.08, total HTTP 4041.45. Amend counter 1. Worker writes 0. |
| B. Worker holds the lock for ~11 s | `request_to_lock_ms` 11000.79, `setup_lock_wait_ms` 11000.77, worker `setup_lock_hold_ms` 11000.99, transport 40.06, post-lock 40.07, total HTTP 11040.87. Amend counter 1. Worker writes 0. |
| C. Priority WS (`exec_id` set) while another holder has the lock | Does not defer. Processes once after the holder releases. `priority_ws_fill` true. Writes 0. |
| D. Uncontended amend | `request_to_lock_ms` 0.01, `setup_lock_wait_ms` 0.0, transport 40.06, post-lock 40.06, total HTTP 40.08. One mock write. This total is the mock transport, not the production 1334–1347 ms floor. |

Tests: `test_hlm_native_amend_latency_telemetry_v1.py` (5 passed) and `test_hlm_native_amend_latency_baseline_v1.py` (5 passed, 15.24 s).

## 5. Functional regression

Same interpreter, `dashboard/` as root:

| File group | Result |
|------------|--------|
| Clean-start full backend lifecycle, three-trade clean start, worker generation reset, dynamic BE lifecycle, P1HFD lock hold, P1HFD cancel/WS lock, P1HFE priority fill | Passed inside the combined run |
| `test_hlm_tg8_real_be_execution_path_v1.py::test_tg8_full_be_path_two_trading_stops` | **Failed**, pre-existing on `2b2b76ee` with these telemetry files reverted. `dynamic_be_exit_worker_writes_authorized` returns `hedge_execution_gate_off`. The test sets `HLM_HEDGE_EXECUTION_WRITES=1`. The gate reads `HLM_HEDGE_EXECUTION_ENABLED`. |
| `test_hlm_real_order_identity_and_initial_tp_fix_v1.py::test_panel_no_waiting_long_fill_when_confirmed_long_rejected_hedge` | **Failed**, same pre-existing check. Expected `hedge_rejected`, got `hedge_execution_disabled`. |

Combined run: **55 passed, 2 failed, 0 skipped** in 13.81 s. The two failures reproduce with the telemetry diff removed. They are not caused by the side-field change. They were not “fixed” here, because that would change hedge-gate or panel behavior.

No assertion in the passing set showed a change in exchange write count, prices, quantities, order ordering, position authority, manual overrides, dynamic BE authorization, hedge/re-hedge transitions, or lock acquire/release.

## 6. Remaining latency bottlenecks

Telemetry now reports the wait. It does not shorten it.

- Scenario B still waits for the whole worker hold. Measured mock waits were 4001 ms and 11001 ms for 4 s and 11 s holds. Option A remains a no-op for that ordering.
- The production 11.4 s hold is still mostly repeated REST reads inside the lock (design review). This phase did not move or skip those reads.
- Cooperative yield is not implemented.
- Uncontended production hedge amend HTTP of 1334–1347 ms is a real Bybit round trip. Scenario D’s 40 ms is only the mock sleep.
- `workspace_snapshot_ms` can still distort HTTP spans when that code path runs.

## 7. Modified files

- `dashboard/research_charts/hlm_entry_amend_timing_v1.py`
- `dashboard/research_charts/hlm_entry_cancel_timing_v1.py`
- `dashboard/research_charts/hlm_http_request_timing_v1.py`
- `dashboard/research_charts/hlm_live_worker_queue_v1.py`
- `dashboard/research_charts/hlm_live_service_v1.py`
- `dashboard/research_charts/tests/test_hlm_native_amend_latency_telemetry_v1.py`
- `dashboard/research_charts/tests/test_hlm_native_amend_latency_baseline_v1.py`
- `research/hlm_real/HLM_V1_NATIVE_AMEND_LATENCY_P1_BASELINE_REPORT.md`

## 8. Recovery, frozen tag, production, writes

| Check | Result |
|-------|--------|
| Recovery tag | `recovery-pre-hlm-native-amend-latency-p1-telemetry-20261211T0749Z` → `2b2b76ee5756f693a5e099b8057602a9cfdde29f` |
| P1 commit | `a2650c1e0394e06266533bc7ba1d7cfb04ee7e26` |
| Frozen functional tag | unchanged, peel `0bc512921e5fec1934159dabde467fc3e5766864` |
| Production MainPID | `275824`, still active, not restarted |
| Real exchange writes | 0 |

## 9. Not in this phase

Cooperative yield, lock-scope changes, polling changes, pool changes, deployment, and live order tests. Stop here.
