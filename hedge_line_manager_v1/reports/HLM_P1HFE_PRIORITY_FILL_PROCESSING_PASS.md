# HLM P1HF-E — Priority fill processing

**Status:** `HLM_P1HFE_PRIORITY_FILL_PROCESSING_PASS`  
**Entry freeze (preserved):** `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204` @ `757911fd`  
**WS-first live verification:** `HLM_P1HFD_WS_FIRST_LIVE_FILL_VERIFICATION_REPORT.md` · tag `stable-hlm-autonomous-ws-first-live-fill-verified-20261204`  
**Production:** **not restarted** — code-ready on branch only  
**Observe-only / audit:** unchanged · no Cursor exchange writes

---

## 1. Problem (g15 live RCA)

| Bottleneck | g15 evidence |
|------------|----------------|
| `resolve_order_terminal(timeout=4.0)` on periodic pending reconcile | Prior ticks **~5.3–5.9 s** `setup_lock_hold_ms` (**13:20:07–13:21:08Z**) |
| WS wake `blocking=False` | Could defer behind in-flight periodic (`reconcile_deferred:setup_lock_busy` observed) |
| Duplicate `reconcile_positions` | g15: `rest_calls_inside_setup_lock: 3` |
| Full lifecycle in WS promotion path | g15: flat reconcile + worker_tick inside same lock (**4573 ms** hold) |

Wall **exchange → audit end** ≈ **4.6 s** equals reconcile hold; not an independent WS metric (see verification report §3).

---

## 2. Minimal fix (fill path only)

| Change | File |
|--------|------|
| **Priority queue** — `appendleft` for hints with `exec_id` | `hlm_autonomous_worker_v1.py` |
| **Skip periodic** for session when wake queued | `_reconcile_loop` + `_wake_pending_for` |
| **WS priority lock** — `serialized_setup(blocking=True)` for exec-id wakes | same |
| **Fast pending reconcile** — position-first; skip open-order fetch + slow terminal when `long_qty > 0` | `hlm_live_pending_entry_v1.py` |
| **Background terminal poll** shortened (**1.0 s** vs **4.0 s**) | same |
| **Reuse** `long_qty_probe`; skip 2nd position REST on priority promotion | `hlm_autonomous_worker_v1.py` |
| **Defer heavy** worker_tick on priority post-promotion hot path | same |
| **Timeline** — `wall_utc`, queue wait, `audit_ts_marks_end_of_reconcile` | `hlm_autonomous_fill_timing_v1.py` + worker |

**Unchanged:** symbol guard, setup serialization, duplicate exec-id dedup, order map, generation isolation, partial-fill accounting, UNKNOWN recovery, entry-only guards, crash recovery, personal START/AMEND/CANCEL defaults (`blocking=True`).

---

## 3. Fake-exchange timing (isolated)

| Path | Before (typical) | After (P1HF-E test) |
|------|------------------|------------------------|
| Priority WS + position confirmed | up to **4.0 s** terminal poll | **&lt; 80 ms** (no terminal poll) |
| Background periodic, flat book | **4.0 s** terminal timeout | **≥ 150 ms** with **1.0 s** cap (0.2 s injected poll) |

Suite: `test_hlm_p1hfe_priority_fill_v1.py` (**7** cases).

---

## 4. Regression

| Suite | Result |
|-------|--------|
| P1HF-E priority fill | **7/7 pass** |
| P1HF-D cancel / WS / lock | **pass** |
| P1HF-B autonomous worker | **pass** |
| P1HE-GF cancel lifecycle | **pass** |
| P1HE-GL create / e2e | **pass** (+ monkeypatch teardown fix — no cross-suite OM leak) |
| P1HE-G amend fast path | **pass** |
| P1HE-GE coordination + P1HE-GB overlay | **pass** |
| **Combined** | **52/52 pass** |

Network guard active (`conftest.py`).

---

## 5. Deploy notes

- Target fill handling **~1–2 s after WS receive** when a single position REST confirms fill (not guaranteed live SLA).
- Deploy + restart remain **operator-approved**; live latency validation post-deploy via `autonomous_fill_timing.wall_utc` + `meta.queue_wait_ms`.
- **Do not** enable autonomous exchange writes.

---

## 6. Checkpoint

`hedge_line_manager_v1/reports/recovery_checkpoints/HLM_P1HFE_PRIORITY_FILL_PROCESSING_PASS_20261204/`