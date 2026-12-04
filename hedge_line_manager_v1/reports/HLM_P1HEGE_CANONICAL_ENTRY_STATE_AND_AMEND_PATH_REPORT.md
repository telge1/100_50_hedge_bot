# HLM P1HE-GE — Canonical Entry State Sync & Nonblocking Amend Path

**Target status:** `HLM_P1HEGE_CANONICAL_ENTRY_STATE_AND_AMEND_PATH_PASS`  
**Recovery tag:** `HLM_P1HEGE_CANONICAL_ENTRY_STATE_AND_AMEND_PATH_PASS`  
**Scope:** P1HE-GD follow-up · fake-exchange E2E only · no production restart

---

## 1. Parent / iframe coordination

| Change | Location |
|--------|----------|
| `entry_coordination_revision` + `build_entry_coordination_state` | `hlm_live_entry_coordination_v1.py` |
| `entry_coordination` on `live/real/state` (light + full) | `hlm_live_service_v1.py` |
| `__researchApplyHlmEntryCoordination` propagates flags to all TRP iframes | `research_charts.js` |
| `applyRealSessionClientFlags` drives parent + panes | `hlm_hedge_manager_v1.js` |
| Initial sync on `attachBridge` | `research_charts.js` |
| Manual-lab **prepared** suppressed when `hlm_symbol_session_owned` | `hlm_exit_service_v1.py` |
| REAL overlay `draggable` requires `pending_entry_session_active` | `hlm_live_entry_overlay_v1.py` |

**Cache busters:** `research-hlm-p1hege-coord-v1`, `hlm-p1hege-coord-v1`, `chart.js?v=hlm-p1hege-coord-v1`

---

## 2. Atomic terminal session

On terminal cancel during `reconcile_pending_entry_session`:

- `classify_entry_terminal` outcome (cancel ≠ reject)
- `atomic_release_mapped_entry` archives `order_map`, sets `ENTRY_TERMINAL_CANCELLED`, bumps generation
- No `DEFINITIVELY_REJECTED` + stale `order_map` combo

**Tests:** `test_atomic_terminal_release_clears_order_map`

---

## 3. Amend hot path

| Before (g6 prod audit) | After (P1HE-GE fake E2E) |
|------------------------|---------------------------|
| Full `rebuild_order_preparation` post-confirm (~1493ms span) | `patch_preview_limit_price_after_amend` |
| `reconcile_pending_entry_session` 4s terminal poll on amend | `interactive_amend=True` → lifecycle reconcile or fail-fast |
| — | `preview_patch_*` timing marks |

Fake E2E amend marks (3 browser drags): total instrumented path **~0.54–0.94ms** per amend (fake OM); **`preview_patch_end` − `preview_patch_begin` ≈ 0ms** vs prior ~1493ms rebuild.

---

## 4. HTTP wall instrumentation

| Component | Marks |
|-----------|--------|
| `hlm_http_request_timing_v1.py` | `http_request_receive` → `response_complete` |
| `api.py` `drawings/event` | `endpoint_entry`, `handle_event_return`, `response_serialization` |
| `serialized_setup` | `serialized_setup_lock_wait_ms` |
| `hlm_exit_service_v1.py` | `workspace_snapshot_ms` |
| Response payload | `http_request_timing`, `entry_amend_timing` on REAL drag |

Production 9.8s wall / 2.86s amend gap remains **environment-specific**; GE adds measurement hooks for next deploy verification.

---

## 5. Amend without open order

`pending_entry_pre_amend_reconcile(..., interactive_amend=True)`:

- No `needs_full_reconcile` 4s poll on hot path
- `no_open_entry_order_on_exchange` → `needs_lifecycle_reconcile` + UI `needs_state_refresh`

---

## 6. E2E (isolated, fake exchange)

**Script:** `hedge_line_manager_v1/tools/p1hege_full_browser_e2e.mjs`  
**pytest:** `test_hlm_p1hege_browser_e2e_v1.py`

- Prepare → REAL START → **3× `simulateHlmExitDragRelease` + `drawings/event`** (no direct API amends)
- Prepared blocked in iframe after flags sync
- Exchange stats: `place_limit=1`, `amend=3`, `cancel=0`

**Not claimed:** live HTTP wall-time improvement (fake transport only).

---

## 7. Verification commands

```bash
cd dashboard && PYTHONPATH=..:.. pytest research_charts/tests/test_hlm_p1hege_entry_coordination_v1.py -q
cd dashboard && PYTHONPATH=..:.. pytest research_charts/tests/test_hlm_p1hege_browser_e2e_v1.py -q
cd dashboard && PYTHONPATH=..:.. pytest research_charts/tests/test_hlm_p1hegb_browser_e2e_v1.py -q
```

---

## Status

**`HLM_P1HEGE_CANONICAL_ENTRY_STATE_AND_AMEND_PATH_PASS`**