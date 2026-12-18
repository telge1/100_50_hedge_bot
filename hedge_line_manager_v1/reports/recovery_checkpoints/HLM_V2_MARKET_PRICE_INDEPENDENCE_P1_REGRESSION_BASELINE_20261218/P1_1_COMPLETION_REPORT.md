# P1.1 — Regression Baseline Verification Completion

**Date:** 2026-12-18  
**P1 commit:** `6970780814abbbfc4f255e0905fe474101b1857c`  
**P1.1 outcome:** **`BLOCKED`** — not `HLM_V2_MARKET_PRICE_INDEPENDENCE_P1_1_FULL_REGRESSION_BASELINE_VERIFIED`  
**Productive code vs audit `6fc93e47`:** unchanged in Git (`git diff 6fc93e47..69707808` = tests + checkpoint only). Local accidental corruption in `hlm_live_rehedge_coordination_v1.py` was **restored** via `git restore` (not committed).

## Protocol

Global **V1.0.2**, HLM **V5**, **CONTROLLED**, read-only on productive sources.

---

## 1. Worker realtime stall — root cause

| Item | Finding |
|------|---------|
| **Hanging test** | `test_double_worker_lock` (`test_hlm_worker_realtime_v1.py`, ~L150) |
| **Other tests in file** | **9/9 pass** in &lt;2s each when run in isolation |
| **Full-file run** | Hangs on 8th test (definition order), not on WS/accounting paths |
| **Mechanism** | **Self-deadlock:** `worker_singleton_lock()` holds `fcntl.LOCK_EX` on `hlm_worker.lock` (fd kept open), then calls `save_worker_status()` which opens the **same** file and acquires `fcntl.LOCK_EX` **without** `LOCK_NB` → blocks forever (`hlm_worker_runtime_v1.py` L19–26, `hlm_worker_status_v1.py` L104–107) |
| **At `6fc93e47`** | Same code (verified `git show 6fc93e47:hlm_worker_runtime_v1.py`) |
| **Batch &gt;300s** | Caused by this hang; piping pytest to `head` can worsen SIGPIPE stalls (secondary) |
| **Production exposure** | `worker_singleton_lock` is **only imported from** `test_hlm_worker_realtime_v1.py` in this worktree — autonomous worker path does not reference it; deadlock is still a **productive defect** in the helper if ever used on startup |
| **Action** | **STOP** per protocol — no fix in P1.1; requires separate operator-approved correction |

**Evidence commands:** `timeout 8 pytest …::test_double_worker_lock` → exit 124; repro script with `with worker_singleton_lock()` → timeout.

---

## 2. Full `tests/hlm_v2/` regression

After `git restore` on corrupted coordination file:

| Metric | Value |
|--------|------|
| **Collected** | 784 tests |
| **Passed** | **777** |
| **Failed** | **7** |
| **Skipped** | **5** |
| **Runtime** | **91.06s** |
| **Exit code** | **1** |

### Failures

| Test | Class | Notes |
|------|-------|-------|
| `test_dashboard_browser_integration.py` (2) | Browser E2E | No live dashboard/browser in run env |
| `test_dashboard_browser_start_verification.py` (3) | Browser E2E | Same |
| `test_trading_box_and_drag_sync_browser_v2.py` (1) | Browser E2E | Same |
| `test_long_primary_complete_trading_chain_integration_v1` | Integration | `AssertionError: no create side=Buy posts=[]` |

### Collection note

With **unrestored** dirty `hlm_live_rehedge_coordination_v1.py` (duplicate paste L338–343), **4 modules** fail collection (`SyntaxError`). That corruption was **local only**, not in `69707808`.

### Legacy P1 gate (unchanged)

**35 passed** — P1 baseline + P1A + P1B + post_fill_reconcile.

---

## 3. Chart lifecycle (items 15–16 / matrix)

| Requirement | Evidence | Market price |
|-------------|----------|--------------|
| Filled order lines removed (unbound) | `test_unbound_remove_local_only` | **No** ticker in sync module |
| Bound remove → cancel → terminal → remove | `test_bound_remove_requires_cancel_and_retains_line_until_terminal` | REST cancel mock only |
| Partial/open lines retained until terminal | Same bound-remove test (`len(action_lines)==1` until finalize) | — |
| LONG/SHORT position lines | Chart sync uses `ChartSessionScope` / `order_map`; position-line persistence covered in `test_chart_line_automatic_lifecycle_sync.py` (20 tests **passed** with execution sync) | **No** `fetch_live_price` in `src/hlm/chart/` harness paths reviewed |
| Strategy missing market price blocks chart sync | **Not shown** — chart sync tests do not assert ticker independence; **PASS** for modular chart harness without market feed |

**Tests run:** `test_chart_line_execution_synchronization.py` + `test_chart_line_automatic_lifecycle_sync.py` → **20 passed**.

---

## 4. Cancel/Replace precision (P1 extension)

Source: `hlm_live_cr_safety_v1.run_hedge_line_cancel_replace_safe` + `test_cancel_ok_replace_failed_no_active_hedge`.

| Step | Behavior |
|------|----------|
| Successful terminal **cancel** | Exchange order cancelled; `terminal_resolution.cancelled` |
| **Replace submit fails** (`submit_line_fn` → `ok: False`) or **stale Last** before replace | Returns `ok: False`, `reason=cancel_ok_replace_blocked`, `no_active_hedge_order=True` |
| **Order state** | No new hedge order; line marked **no active hedge** — protective conditional **not** automatically replaced |
| **Protection gap** | Yes — after cancel, until operator re-submits or recovery path runs, **exchange may have no hedge stop** (by design: no blind replace) |
| **Market-price-independent safety** | Terminal cancel wait, `cr_in_flight`, duplicate-drag block, **order/terminal REST** — still required without ticker |
| **Market-price-dependent** | `fetch_live_price_for_real_cr` + `validate_trigger_for_write` before cancel and again before replace (2s freshness) |

Rejected **replace** (exchange error) follows same submit-failure path when `submit_out.ok` is false after cancel succeeded.

---

## 5. Updated matrix rows (P1.1)

| # | Item | P1.1 status |
|---|------|-------------|
| 1–2 | Worker WS fills | **PASS** (9 tests); lock test **BLOCKED** (deadlock) |
| 15–16 | Chart line lifecycle | **PASS** (20 chart harness tests); browser E2E **NV**/env |
| Full `tests/hlm_v2/` | **777/784 pass**; 7 fail — **not** full green |

---

## 6. P2 pointer (not authorized)

1. Fix `worker_singleton_lock` / `save_worker_status` lock nesting (or non-blocking status save under held lock).  
2. Re-run `test_double_worker_lock` + full `tests/hlm_v2/`.  
3. Investigate `test_long_primary_complete_trading_chain_integration_v1` separately.  
4. Browser tests: operator environment or explicit waiver.

---

**STOP** — await operator approval before productive fix or P2.