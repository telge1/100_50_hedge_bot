# HLM P1HF-D — Deployed live audit ready

**Status:** `HLM_P1HFD_DEPLOYED_LIVE_AUDIT_READY`  
**Deploy commit:** `cf5374fb` (includes `da500a1f` cancel-outcome + WS telemetry + lock defer)  
**Impl tag:** `HLM_P1HFD_CANCEL_OUTCOME_AND_AUTONOMOUS_WORKER_REGRESSION_PASS`  
**Entry freeze:** `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204` @ `757911fd` — **preserved**  
**WS-first live fill:** **LIVE_PENDING** (not VERIFIED)

---

## 1. Pre-deploy regression

| Suite | Result |
|-------|--------|
| P1HF-D cancel / WS / lock | **pass** |
| P1HF-B autonomous worker | **pass** |
| P1HE-GF cancel lifecycle | **pass** |
| P1HE-GL entry create/confirm | **pass** |
| P1HE-G amend fast path | **pass** (quote mock harness: `quotes_mod` + `amend_mod`) |
| P1HE-GE coordination + P1HE-GB overlay | **pass** |
| **Total** | **44/44** |

Harness-only fixes: amend quote patch; P1HE-GF `monkeypatch.setattr` for readonly OM (no cross-test leak).

---

## 2. Worker lock evidence (isolated)

| Scenario | Observed |
|----------|----------|
| Worker slow `pending_reconcile` inside lock | Personal `serialized_setup(blocking=True)` **waits** ≥150 ms (test) |
| Personal holds lock | Worker `reconcile_deferred=setup_lock_busy` (non-blocking) |
| Ongoing worker lock during personal cancel/amend | **Can still block** until reconcile finishes — deferral is **one-way** only |
| Audit | `autonomous_fill_timing.meta.setup_lock_hold_ms`, `rest_calls_inside_setup_lock` |

No further architecture change in this deploy; hold duration observable in JSONL post-reconcile.

---

## 3. Preflight (read-only)

| Check | Value |
|-------|--------|
| Open orders DOGEUSDT | **0** |
| Position | **flat** (long/short size 0) |
| REAL sessions | inactive; `order_map` empty; gen **14** idle |
| Symbol guard | `{}` |
| Inflight cancel/amend | **false** |
| Drawings SHA256 | `e266d35b923108edbcd8f3fa4e9a2f7e9afb9a226774c4be4c84afae857873db` |
| MainPID (before) | **2511164** |

Backup: `recovery_checkpoints/HLM_P1HFD_DEPLOY_PREFLIGHT_20261204/`

---

## 4. Deploy

```bash
systemctl --user daemon-reload && systemctl --user restart dashboard.service
```

| Item | After |
|------|--------|
| MainPID | **2521671** |
| `/api/health` | **200** |
| Single `:3000` listener | PID **2521671** |
| Drawings SHA | **unchanged** |
| Ports 3001/3002/3003 | unchanged PIDs |
| Cache buster | `hlm-p1hfd-cancel-outcome-v1` |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` | **1** |
| `HLM_DEV_MODE` | **unset** |
| Autonomous worker | journal: `observe_only=True` |
| Private WS | `connected` + `execution.fast.linear: true` |
| `ws_execution_telemetry` | field present on `status.json` (counters fill on events) |
| Gen ≥10 link tags | `live-entry` resolves (g10, g13, g14 verified in CLI) |

---

## 5. Live audit monitor (P1HF-D)

| Item | Value |
|------|--------|
| Dir | `hedge_line_manager_v1/reports/live_audit_runtime_p1hfd/` |
| Log | see `current_monitor.log.path` |
| JSONL tail PID | see `tail.pid` |
| journal PID | see `journal.pid` |
| status.json poll PID | see `status_poll.pid` |
| Baseline `real_audit.jsonl` | **106** lines |
| Baseline `entry_drag_audit.jsonl` | **19** lines |

**Watch:** `cancel_outcome`, `show_cancel_success`, `overlay_purge_allowed`, `setup_lock_wait_ms`, `setup_lock_hold_ms`, WS telemetry counters, `ws_hint`, promotions, `actual_exchange_writes`.

Prior P1HF-C monitor PIDs **2512419/2512420** stopped before P1HF-D start.

---

## 6. Operator live verification (when trading)

Observe only — no diagnostic orders from automation.

| Case | Goal |
|------|------|
| A | REAL cancel open limit → `cancel_outcome=cancelled`, success toast |
| B | Long fill → WS telemetry + optional `ws_hint` promotion (**LIVE_VERIFIED** only with execId proof) |
| C | External flat → session release |
| D | Fill during cancel | only if natural — no forced race |

**Frozen latency targets:** START 3.73 s · AMEND 2.08–2.62 s · CANCEL 1.54 s.

---

## 7. Remaining risks

1. Worker **hold** during reconcile can still delay personal cancel/amend (documented; measure via `setup_lock_hold_ms` / `entry_cancel_timing.setup_lock_wait_ms`).
2. WS-first **LIVE_PENDING** until personal fill with attributed fast exec + promotion.
3. Cancel UX fix deployed — operator should confirm no false “storniert” on filled g13-class outcomes.

---

Tag: `HLM_P1HFD_DEPLOYED_LIVE_AUDIT_READY`