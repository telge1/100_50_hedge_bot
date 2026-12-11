# HLM V1 — Native Amend Latency P4: Browser Integration and Residual Safety

**Status:** `HLM_V1_NATIVE_AMEND_LATENCY_P4_NOT_READY`

Backend safety, telemetry, and regression targets for this phase are met. Canonical dashboard browser acceptance (full P6D lifecycle through partial TP and rehedge native amends, yield on/off comparison, and latency report) is **not** complete because the isolated harness still reaches live Bybit `GET /v5/execution/list` (401) during `waitForTpRhWorker`, so scenarios C–H and yield comparison did not finish.

No production restart, deployment, or real exchange writes were performed.

## 1. Session order-map cache safety

**Finding:** The in-memory `_order_map` captured at `HlmLiveRealSession.open()` can diverge from disk after a personal amend or exchange-side identity change during a yield gap. Native amend paths reload `load_real_session` under `personal_amend_lock` and update disk first. Periodic worker paths that reuse an open session object without reload could theoretically authorize against stale `mapped.order_id` until persistence.

**Mitigation (minimal, already in bridge):** After a successful cooperative yield at `before_p1hfg`, `process_real_worker_tick` sets `sess._order_map = dict(sess_doc.get("order_map") or {})` when `yield_state["rebuilt"]` is true, aligning memory with the reloaded session document before `process_p1hfg_tick`.

**Tests:** `test_hlm_native_amend_latency_p4_order_map_cache_v1.py` (disk authority, gap replace, worker drive with open orders).

**Conclusion:** No additional order-map schema change required for P4. Residual risk remains if a code path opens a session once and never hits a yield rebuild; native amends and post-yield worker continuation are covered.

## 2. Safety correction and regression evidence

| Area | Change | Regression |
|------|--------|------------|
| Post-yield order map | `hlm_live_real_worker_bridge_v1.py` sync `_order_map` after yield rebuild | P4 order-map tests + full P3A drive |
| Yield telemetry | `tick_out["cooperative_yield"]` on successful in-tick yield; `reconcile_owned_session` copies `cooperative_yield` whenever present on tick | `test_hlm_native_amend_latency_p4_yield_telemetry_v1.py` |
| Yield toggle | `HLM_COOPERATIVE_YIELD_ENABLED=0` disables yield (`cooperative_yield_enabled`) | telemetry test `test_cooperative_yield_toggle_env_off_still_completes_tick` |

## 3. Rehedge-add execution trace

`test_hlm_native_amend_latency_p4_rehedge_yield_v1.py::test_rehedge_add_single_write_payload` exercises `process_automatic_rehedge_v1` after partial-TP ack staging (long 400, short 200, tp ack 100):

- One submit, `actual_exchange_writes` 1
- `side` Sell, `positionIdx` 2, `qty` 100, `triggerPrice` 0.04300
- `test_initial_hedge_authorized_after_yield_with_reduced_short` drives P3A worker yield with post-yield short 25 vs pre 50 (netting guard)

Full 12-step browser-plus-worker trace with yield at `before_p1hfg` is blocked on browser harness (§7).

## 4. Yield telemetry

**Confirmed:** Successful yields set `yield_state["cooperative_yield"]` but previously did not appear on `process_real_worker_tick` return or top-level `reconcile_owned_session` unless `yield_recovery` was set.

**Fix:** Project `cooperative_yield` onto `tick_out` and copy from tick to reconcile `out` when present (no extra REST or locks).

**Fields exercised:** `boundary` (`before_p1hfg`), `yield_gap_ms`, `post_yield_position.confirmed`, `post_yield_rest_reads`.

## 5. Browser test results (applicable line types)

Harness: worktree `HLM_P5_CODE_ROOT`, ports **3341** / **3342** (not 3000–3002), `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`, `HLM_LIVE_MOCK_EXECUTION=1`, credentials stripped from subprocess env.

| Scenario | Result |
|----------|--------|
| A Initial setup / UI start | Partial — init and hedge overlay screenshots captured |
| B Native hedge-line drag amend | Partial — `03_red_hedge_amends.png` under evidence dir |
| C–H Rehedge, partial TP, manual exit, lock contention, continuous interaction, P&L | **Not run** — failed at `tp_rh_worker_timeout` |
| Yield on vs off | **Not compared** — run 0 failed before second port run |

Evidence: `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_P4_NATIVE_AMEND_LATENCY_BROWSER/yield_1/run_0/` (PNGs + `p6d_browser_report.json`).

## 6. Chart / fake-exchange synchronization

Red hedge phase showed overlay and amend activity in mock inspect log during partial run; full TP/rehedge convergence gates were not reached.

## 7. Browser and backend latency

Not measured end-to-end for P4 (browser acceptance incomplete). P1/P2 baseline telemetry tests remain in regression bundle (mock lock waits only; not production Bybit latency).

## 8. Exchange write count and ordering

Backend mock tests: single rehedge write asserted; P3A/P2 suites enforce ordering and one-yield-per-tick rules. Browser run: hedge amend phase issued mock amends before timeout.

## 9. Regression-test results

From `dashboard/` worktree, `.venv` Python:

| Bundle | Count | Result |
|--------|-------|--------|
| P2 12-file latency + P3 audit + P3A + P4 backend | **135** | **passed** (128 historical + 7 new P4) |
| Production-compatible LONG / P&amp;L overlap (13 files, not double-counted with latency-only modules) | **80** | **passed** |
| P4 browser | 1 | **failed** (`tp_rh_worker_timeout` / Bybit 401 on execution list) |

Command (latency + P4 backend):

```bash
cd dashboard && python -m pytest \
  research_charts/tests/test_hlm_native_amend_latency_baseline_v1.py \
  research_charts/tests/test_hlm_native_amend_latency_telemetry_v1.py \
  research_charts/tests/test_hlm_native_amend_latency_p2_yield_v1.py \
  research_charts/tests/test_hlm_native_amend_latency_p3_audit_v1.py \
  research_charts/tests/test_hlm_native_amend_latency_p3a_position_authority_v1.py \
  research_charts/tests/test_hlm_native_amend_latency_p4_yield_telemetry_v1.py \
  research_charts/tests/test_hlm_native_amend_latency_p4_order_map_cache_v1.py \
  research_charts/tests/test_hlm_native_amend_latency_p4_rehedge_yield_v1.py
```

## 10. Mock runtime isolation

- Worktree-only edits; `HLM_TEST_ISOLATION_ROOT` in pytest
- Browser: dedicated temp runtime via P5 harness, `HLM_P4_BROWSER_E2E=1` (hides `#opiE2eDiagBar` only)
- `POOLS_OB_DELTA_BOT_ROOT` pointed at `/home/telgenbuescher/projects/pools+ob+delta_bot`
- Production ports untouched

**Gap:** Subprocess still logged `Bybit GET /v5/execution/list failed 401` — isolation incomplete for fill-history recovery; must stub or force mock executor for execution list in P4 browser path.

## 11. Screenshots / evidence

- `HLM_P4_NATIVE_AMEND_LATENCY_BROWSER/yield_1/run_0/01_dashboard_init.png`
- `02_hedge_overlay.png`
- `03_red_hedge_amends.png`
- `error.png`

## 12. Modified files

**Python**

- `dashboard/research_charts/hlm_setup_cooperative_yield_v1.py` — `HLM_COOPERATIVE_YIELD_ENABLED` off switch
- `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py` — post-yield `_order_map` sync; `tick_out.cooperative_yield`
- `dashboard/research_charts/hlm_autonomous_worker_v1.py` — telemetry projection to reconcile `out`
- `dashboard/research_charts/scripts/hlm_p5_production_chart_failure_harness_v1.py` — P4 E2E OPI bar hide
- `dashboard/research_charts/tests/test_hlm_native_amend_latency_p4_*.py` (new)

**Browser tooling (worktree only)**

- `hedge_line_manager_v1/tools/hlm_separation_p6b_original_dashboard_browser_e2e.mjs` — force clicks, live preview prepare API

## 13. Recovery checkpoint and commit

| Item | Value |
|------|--------|
| Pre-P4 recovery tag | `recovery-pre-hlm-native-amend-latency-p4-20261211T0959Z` → `10c46061` (on `origin`) |
| Branch | `hlm-p6/latency-development-10c46061` |
| Worktree | `/home/telgenbuescher/git_worktrees/hlm-p6-latency-development-10c46061` |
| Candidate commit | (pending push after P4 commit) |

## 14. Remote development branch

Push intended for `origin` `hlm-p6/latency-development-10c46061` only (no merge to production branch).

## 15. Production integrity (read-only)

| Check | Result |
|-------|--------|
| `dashboard/` tree vs `7f501e54364f9f38e1ce2af9b58cb7b4cf7e1bdd` | **1556** paths compared, **0** mismatches (production project checkout) |
| `dashboard.service` MainPID | **401294** (expected) |
| `/api/health` | **200** |
| `hlm_setup_cooperative_yield_v1.py` on production dashboard tree | **absent** |
| Frozen tag `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` | unchanged (`0bc51292`) |
| Ports 3000–3002 | not modified by P4 |
| Real exchange writes from P4 | **0** |

## 16. Remaining limitations and blockers

1. **Browser NOT_READY:** Mock harness must not call live Bybit execution list during TP/rehedge worker polling; until fixed, cannot claim `HLM_V1_NATIVE_AMEND_LATENCY_P4_BROWSER_AND_SAFETY_VERIFIED`.
2. Full cooperative-yield-on/off browser latency comparison not captured.
3. Lock-contention browser scenario (F) not executed.
4. Priority WebSocket fill during yield gap in browser not executed (backend P3A covers REST handoff).
5. Rehedge-add through full worker tick with yield at `before_p1hfg` validated in unit tests, not browser E2E.

**Next authorized step:** Stub execution-list / fill recovery for P5 harness under `HLM_P4_BROWSER_E2E`, re-run `test_hlm_native_amend_latency_p4_browser_v1.py`, then re-evaluate acceptance tag.