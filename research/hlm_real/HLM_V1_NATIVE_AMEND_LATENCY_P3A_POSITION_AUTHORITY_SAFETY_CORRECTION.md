# HLM V1 — Native Amend Latency P3A: Post-Yield Position Authority Safety Correction

Status: `HLM_V1_NATIVE_AMEND_LATENCY_P3A_POSITION_AUTHORITY_SAFETY_FIX_VERIFIED`

P3 recommendation remains **C**. No browser integration, no deployment, and no production restart were performed.

## Confirmed root cause

`process_real_worker_tick` built `fresh_positions_fn` from the confirmed snapshot that existed before the `before_p1hfg` yield. After the handoff the worker reloaded the session and replaced accounting, but the closure still returned the pre-yield quantity. `resolve_long_position_for_hedge_tick` prefers that probe and returns `CONFIRMED_LONG_ACTIVE` without another position read when the probed long is positive.

Uncorrected reproduction, same fixture as the fix, against commit `20a660f8`:

- Post-yield snapshot long: `0`
- Hedge decision: `CONFIRMED_LONG_ACTIVE`
- Quantity passed to `net_initial_hedge_open_qty`: `100`
- Exchange write: one `ll-hedge-open` submit (`actual_exchange_writes` 1)

The accounting reload was not a new exchange confirmation. The captured probe was.

## Exact source changes

Checkpoint locations, the one-yield cap, lock ownership, and strategy math were not changed.

`adopt_post_yield_position_read` in `hlm_central_post_fill_reconcile_v1.py` discards the pre-yield confirmed snapshot and position authority, then adopts the REST bundle already stored on the yield as `position_refresh`.

- A readable bundle goes through the existing `update_position_authority_from_reconcile` and `_publish_confirmed`. Quantities come from that normalized read. The ledger supplies averages, PnL, fees, and revision only.
- An unreadable bundle, a timeout, a rejection, or a normalize failure (`ok` false) writes a `stale` snapshot with `opening_writes_blocked`. It does not publish quantity 0 and does not keep the old positive snapshot.
- `reconcile_after_worker_fills` is not used. That path blocks a quantity that differs from the ledger instead of adopting the new read.

`_yield_tick` in `hlm_live_real_worker_bridge_v1.py` calls that adopt only after a yield actually continues. On success it rebuilds `fresh_positions_fn` only from `fresh_positions_from_confirmed_snapshot` of the new snapshot, replaces accounting from that snapshot, and recomputes `should_run_p1hfg_worker_tick` for the `before_p1hfg` continuation. On failure it clears the probe, persists the stale snapshot, and returns `continuation: safe_reconcile_recovery` before `process_p1hfg_tick`. A yield that does not happen returns immediately and leaves the existing probe in place. No second position REST call was added. The adopt consumes the read `note_periodic_yield_boundary` already performed.

## Position authority before and after the yield

| Step | Before this correction | After this correction |
| --- | --- | --- |
| Before `before_p1hfg` | Probe closes over the current confirmed snapshot or the worker hint | Unchanged on the no-yield path |
| Yield continues | Session and orders reload. Probe stays on the old snapshot | Same reload, then the pre-yield snapshot is dropped and the `position_refresh` bundle is published |
| Hedge decision | Probe quantity, including a stale positive long | Probe rebuilt from the published post-yield snapshot only |
| Read not confirmed | Tick could continue with the old probe | Probe cleared, snapshot marked stale, tick stops before the hedge |
| No yield | Existing probe and one position-confirmation read | Same path. Adopt is not called |

A confirmed empty position list is flat. A missing, malformed, duplicate, timed-out, or rejected read is unknown. Unknown is not stored as confirmed flat and is not used to authorize a hedge.

Long and short legs are both taken from the normalized read. There is no separate short-primary hedge opener in the HLM modules. Hedge open size remains `net_initial_hedge_open_qty`: 50% of the confirmed long, minus short and pending, stepped down. A short-primary session whose post-yield long is 0 does not open a hedge from the pre-yield long of 100, and the published short quantity is the post-yield short.

## Before-fix and after-fix evidence

Before, on the uncorrected tree, the flat handoff (pre-yield long 100, post-yield confirmed long 0) produced:

`{'reason': None, 'planned': ['100'], 'submit_refs': ['ll-hedge-open'], 'state': 'CONFIRMED_LONG_ACTIVE', 'writes': 1, 'snapshot_long': '0'}`

After the correction the same test passes. The hedge reason is the existing flat path (`no_confirmed_long` or `hedge_cancel_blocked_zero_long_with_confirmed_entry`). `net_initial_hedge_open_qty` is not called with 100, and `ll-hedge-open` is not submitted. The published snapshot long is 0.

The P3 audit commit `20a660f8` still contains the original assertion that the probe stayed at 100. The active suite now asserts the corrected probe: post-yield long 0 is not `CONFIRMED_LONG_ACTIVE`.

## Validation matrix

All of these drive the real `process_p1hfg_tick` path except where noted. The transport is the test double.

| Case | Result |
| --- | --- |
| A/B. 100 → 0 | No `CONFIRMED_LONG_ACTIVE` for 100. No hedge submit. Snapshot long 0 |
| C. 100 → 60, 20, and 1 | Planner receives 60, 20, and 1. Step is 1, so 60 opens 30, 20 opens 10, and 1 is below the step and does not submit |
| D. 100 → 150 | Planner receives 150 and one hedge submit is made |
| E. 100 → 100 | Planner receives 100 and one hedge submit is made |
| F. Timeout, rejection, malformed body, missing positions, duplicate position index | `safe_reconcile_recovery`. No hedge submit. Saved snapshot status is not `confirmed` and does not keep long 100 |
| G. Blocking setup-lock acquisition during the handoff, position closed by the post-yield read | The waiter acquired the lock. No hedge submit |
| H. Short primary, long 100/short 80 → long 0/short 40 | No hedge submit. Published short is 40 |
| I. Session cancelled during the handoff | Continuation `trade_lifecycle_terminal`. No hedge submit |
| J. Existing hedge order, and a partially filled hedge plus a reduce-only order, 100 → 60 | No new `ll-hedge-open`. Snapshot long 60. A filled hedge state during the handoff is not reopened |
| K. No yield | Same hedge authorization, one hedge submit. The yield path performs exactly one more position read than the no-yield path, which is the refetch the yield already made |

`process_automatic_rehedge_v1` did not submit in the partial-fill fixture, so a rehedge add-order size was not observed. The observed property is that the old quantity did not open a second hedge and the snapshot followed 60.

## Captured-state audit

| Captured object | After a successful yield |
| --- | --- |
| `fresh_positions_fn` / hint closure | Replaced. The hint is not a fallback |
| Accounting | Rebuilt from the new confirmed snapshot |
| Session document | Reloaded, then the snapshot and authority are replaced |
| Open orders | Refetched by the existing yield path |
| `should_run_p1hfg_worker_tick` | Recomputed from the new long when `before_p1hfg` yielded |
| Dynamic BE authorization | Still computed after `before_dynamic_be`, from the session and accounting current at that point |
| Manual overrides | Live on the reloaded session document |

`HlmLiveRealSession.open` still caches `_order_map` from the document it opened, which can be before the yield. `submit_line_order` reloads the session and merges that cache with disk. Hedge size comes from the rebuilt probe, not from that cache. No duplicate or wrong-sized hedge was observed from the cache, so the session open path was not refactored.

A successful in-tick yield still does not copy `cooperative_yield` onto the worker result. That is an observability gap. The stop and abort paths do return the yield meta. It was not changed here.

## Exchange write authorization

The flat defect wrote one hedge before the fix and writes none after it. Shrink, increase, and unchanged cases submit one `ll-hedge-open` only when the existing step rule accepts the post-yield long. Unconfirmed reads, a cancelled session, a closed long, a filled hedge, and an already-mapped hedge submit no new hedge open. The P3 replay still records the four protective names in order: `conditional_create`, `partial_short_tp`, `full_long_tp`, `full_short_sl`.

## Latency comparison

These are mock sleeps. They are not Bybit time and they are not the production free-lock wall of 1334–1347 ms.

P2 workload, repeated on this tree. The pending-session scenario does not enter the real worker tick, so the new adopt does not run (`post_yield_rest_reads` 0).

| Workload | P2 report | This run |
| --- | --- | --- |
| 1.5 s + 2.5 s with yield, median lock wait | 1505.34 ms | 1505.35 ms |
| Same without yield | 4006.53 ms | 4005.98 ms |
| Reduction | 2501.19 ms | 2500.63 ms |
| 4 s + 7 s with yield | 4005.33 ms | 4005.27 ms |
| Same without yield | 11006.20 ms | 11006.27 ms |
| Reduction | 7000.87 ms | 7001.00 ms |

Yield gap in both runs is about 40.2 ms, which is the test's amend hold.

P3 production-workload reconstruction, scale 0.02 of the recorded 2026-12-10 phase times, plus the 20 ms mock amend body. One sample.

| Arrival | P3 report | This run |
| --- | --- | --- |
| No amend, first protective mark | 67.12 ms into a 125.86 ms worker | 68.15 ms into a 127.81 ms worker |
| Amend already waiting, added delay | 23.07 ms | 22.14 ms |
| Amend during the open-order fetch, added delay | 30.73 ms | 29.96 ms |
| Amend during the open-order fetch, lock wait / total HTTP | 35.41 / 55.97 ms | 35.65 / 56.21 ms |
| Position reads, no amend vs open-order arrival | 2 vs 3 | 2 vs 3 |
| Order reads, no amend vs open-order arrival | 1 vs 2 | 1 vs 2 |

The extra position read on the yield path is the refetch P2 already performed. Adopting `position_refresh` does not add another. The post-yield publish is local work on that payload and sits inside the worker time above. No yield checkpoint was added.

## Full regression

Command: the previous 13-file P3 bundle plus `test_hlm_native_amend_latency_p3a_position_authority_v1.py`.

Result: **128 passed, 0 failed, 0 skipped**, 71.83 s.

Previous P3 baseline was 110 passed, 0 failed, 0 skipped. The new module contributes 18 tests. No unrelated assertion was removed. The P3 source-order check now requires `adopt_post_yield_position_read` and `position_refresh` inside `_yield_tick`. The old check, which forbade those names, remains in commit `20a660f8`.

## Remaining safety concerns

- The session order-map cache described above is unchanged.
- In-tick yield metadata is still absent from the successful worker result.
- A live rehedge add, and a resize of an already working partial-TP order, were not submitted by `process_automatic_rehedge_v1` in this fixture.
- The priority-fill test acquires the setup lock during the handoff and then uses the post-yield REST quantity. It does not ingest a production WebSocket fill through the engine.
- Mock times are not production latency.

## Modified files

- `dashboard/research_charts/hlm_central_post_fill_reconcile_v1.py`
- `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py`
- `dashboard/research_charts/tests/test_hlm_native_amend_latency_p3_audit_v1.py`
- `dashboard/research_charts/tests/test_hlm_native_amend_latency_p3a_position_authority_v1.py`
- This report

## Git, baseline, and production

| Item | Value |
| --- | --- |
| P3 audit commit | `20a660f810aa9e8cfc62d33ba270539d694b6863` |
| P3A implementation commit | `32b68e489ec23206acba39c83b88957262b5327a` |
| Pre-P3A recovery tag | `recovery-pre-hlm-native-amend-latency-p3a-20261211T0910Z` |
| Recovery tag peel | `20a660f810aa9e8cfc62d33ba270539d694b6863` |
| Remote tag object | `082e22bda0819a0142c46f7ead0da14c90612637` |
| Frozen baseline tag | `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` |
| Frozen peel | `0bc512921e5fec1934159dabde467fc3e5766864` (not moved) |
| Branch | `hlm-real-chart-sync-long-exit-cleanup` |
| Remote | `git@github.com:telge1/100_50_hedge_bot.git` |
| Implementation on origin | `32b68e489ec23206acba39c83b88957262b5327a` |
| Production MainPID | `275824`, `ActiveState=active`, listener on `:3000` |
| Real exchange writes | None. Validation used isolated mock transports. `HLM_LIVE_REAL_WRITES` was not armed |

The documentation commit that adds this report follows the implementation commit. Production was not restarted.
