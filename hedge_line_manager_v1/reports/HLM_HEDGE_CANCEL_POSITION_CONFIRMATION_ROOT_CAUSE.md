# HLM — False long-flat hedge cancel (g26) — root cause

**Status:** evidenced root cause for production incident + minimal fix  
**Prior audit:** `HLM_REAL_HEDGE_ORDER_DISAPPEARED_AFTER_DRAG_AUDITED`  
**Baseline:** REAL cycle g25 · tag `stable-hlm-real-execution-lifecycle-20261205`

---

## Proven incident chain (g26, UTC)

| Time | Event |
|------|--------|
| 10:36:09 | Long fill promoted · `ORDER_CONFIRMED` |
| 10:36:16 | Hedge conditional create `fe0c0cca-…` @ 0.04613 (worker write 1) |
| 10:36:27 | P1HF-H `cancel_on_long_flat` · hedge `Deactivated` |
| 10:36:44+ | Hedge-open drag · native amend **not** sent (order gone) |

Cancel module: `execute_open_hedge_cancel_batch` (`hlm_hedge_open_cancel_v1.py`) via `process_p1hfg_tick` when `long_qty <= 0` (`reason: no_confirmed_long`).

---

## Proven — why `long_qty <= 0` at 10:36:27

### 1. Position source on the hedge-create tick (10:36:16)

- Autonomous worker: `priority_ws` fill path sets `promoted_long_qty` and passes `confirmed_long_qty` into `process_real_worker_tick` (`hlm_autonomous_worker_v1.py` ~405–416).
- Worker bridge builds `fresh_positions_fn` from that hint (`source: promoted_long_qty_probe`) (`hlm_live_real_worker_bridge_v1.py` ~214–224).
- `process_p1hfg_tick` therefore saw **long > 0** and submitted hedge create.

### 2. Position source on the next periodic tick (~10:36:27)

- **Not** `priority_ws` → `confirmed_long_qty=None` (same file ~405).
- `process_p1hfg_tick` defaults to **`accounting.long_qty`** from `HlmWorkerEngine` / combined BE.
- Audit at 10:36:16: `worker_ingest` / combined_be **`reason: no_open_positions`** (WS accounting not yet reflecting the fill on the engine snapshot used for dependent ticks).
- No `fresh_positions_fn` on this tick → `long_qty` stayed **0** unless REST reconcile corrected it.
- REST position read on the reconcile path also returned **0** in the same window (flat snapshot at 10:37:41; no telemetry row logging nonzero long on 10:36:27).

### 3. Missing guard (pre-fix)

- With `long_qty == 0` but disk session still **`ORDER_CONFIRMED`** and mapped hedge **`HEDGE_PENDING_TRIGGER`**, code took **`no_confirmed_long`** branch and ran **cancel batch** without requiring **confirmed long flat** (terminal flat reconcile / `ENTRY_POSITION_FLAT_RECONCILED`).

**Conclusion (evidenced):** False flat was driven by **stale/zero worker accounting plus REST lag on a background tick**, not by hedge-open chart drag, preview sync, or partial-TP REAL amend. g25 avoided this because native hedge amends ran while **long remained visible** to the worker path and cancel-on-flat did not fire between create and amend.

---

## Not the root cause (evidenced negative)

- Hedge-open native amend drag (0 exchange writes; amend `110001` after deactivate).
- Preview-sync commit `5bdf0512` (no cancel audit events).
- Partial-TP REAL drag (no `hedge_close_25_real` entry-drag rows on 2026-12-06).
- Re-Hedge / Close-Rest execution in window.

---

## Lock-wait telemetry (665250 / 396340)

- Field **`setup_lock_wait_ms`** is recorded in **milliseconds** (`hlm_live_worker_queue_v1.py`, `time.monotonic()` delta).
- Values **665250** and **396340** in entry-drag timing **do not** match wall-clock HTTP duration (~1–4 s on same events). They are **dominated by `frontend_dispatch_client_ms`** (browser `performance.now()` passed into server timing) mixed into span math — **not** evidence of an 11-minute server lock hold.
- Separate issue: long **serialized setup lock** contention can still delay hedge drags; not changed in this fix (no performance scope).

---

## START trigger ladder (operator partial above hedge)

- Preview at REAL start (sanitized backup) had **valid** downward ladder: hedge **0.04613** > partial **0.04592** > re-hedge **0.04538**.
- **`INVALID_HEDGE_TRIGGER_LADDER`** blocker did not exist pre-fix; chart-only reorder without preview finalize would not block START.
- **Fix:** `hlm_hedge_trigger_ladder_v1.long_hedge_trigger_ladder_blockers` wired into `compute_preview_blockers` (variant **A** / pre-fill only). No auto line move.

---

## Minimal fix (this change set)

1. **`hlm_hedge_cancel_position_confirm_v1`:** classify long (`CONFIRMED_LONG_ACTIVE` / `CONFIRMED_LONG_FLAT` / `POSITION_STALE` / `POSITION_UNKNOWN` / `POSITION_READ_FAILED`); block hedge-open cancel unless **`allow_hedge_open_cancel`** (confirmed flat).
2. **`process_p1hfg_tick`:** use resolver; skip `execute_open_hedge_cancel_batch` when blocked.
3. **`process_real_worker_tick`:** pass **`worker_position_long_qty`** from autonomous REST probe on periodic ticks.
4. Native amend: surface **`order_not_exists_or_terminal`** on Bybit `110001` (no CR fallback).
5. Tests: `test_hlm_hedge_cancel_position_confirmation_v1.py` · regression **228 passed**.

---

## Residual unknowns

- Exact REST JSON long size at **10:36:27.000Z** (not logged per field in audit JSONL).
- Whether operator still held exchange long for seconds after cancel (exchange is flat at audit time).