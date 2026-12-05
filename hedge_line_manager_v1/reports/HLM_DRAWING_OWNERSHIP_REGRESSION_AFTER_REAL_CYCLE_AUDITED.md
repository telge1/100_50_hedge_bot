# HLM_DRAWING_OWNERSHIP_REGRESSION_AFTER_REAL_CYCLE_AUDITED

**Status:** `HLM_DRAWING_OWNERSHIP_REGRESSION_AFTER_REAL_CYCLE_AUDITED`  
**Audit mode:** `HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` — no code changes, no exchange writes, no drawing edits, no restart.  
**Runtime:** `dashboard.service` MainPID **2802036**, `HLM_PARTIAL_TP_NATIVE_AMEND=1` (operator screenshot ~**12:04 UTC**, 2026-12-05).  
**Reference fix:** commit **5d9492da** (`HLM_REAL_DRAWING_OWNERSHIP_LIFECYCLE_FIXED`).

---

## Executive summary

The production failure is a **regression of the same failure class** as 5d9492da: after a full REAL cycle, hedge SIM drawing **`d-6b9d95c75afa`** (`hedge_open_50`) remains **`HLM_REAL`** with live exchange bindings, so prepared-mode **`POST /api/research/hlm/live/preview/drag`** rejects with **`invalid drawing ownership for SIM source`**. Chart-only drag geometry during MouseMove does not persist on release (HTTP 400 + `chart_rollback`).

**Proven root cause (flat reconcile release miss):** `assess_stale_real_hedge_drawing_release` calls `real_session_active(symbol, live_setup_id)`, which **`load_real_session` from disk** — not the in-memory `session` dict that `_apply_flat_session_release` has already set to `real_session_active=false`. Flat reconcile invokes drawing release **before** persisting the session file, so release sees **stale `real_session_active=true`** and blocks with reason **`real_session_active`**.

**Proven root cause (automatic recovery miss):** After flat, the UI **`real/state` light poll** (`ui_poll`, `worker_tick: false`) does **not** run `maybe_repair_stale_real_hedge_drawings`. Repair is only wired on **`_live_real_state_full`** when `worker_tick !== false`. With `__HLM_REAL_SESSION_ACTIVE === false`, `ensureRealPoll` **stops** the 20s worker-tick full-state loop, so no repair ran despite minute-level `real/state` 200s from **10:48–12:09** (journal).

Partial-TP native amend (`HLM_PARTIAL_TP_NATIVE_AMEND`) uses the same `_sync_drawing_exchange_binding` → `owner: HLM_REAL` path as hedge open; release logic does **not** treat partial TP specially — it only releases preview-linked drawings still marked **`HLM_REAL`**. That is sufficient for hedge open; hedge close drawing stayed **`HLM_SIM`** on disk at audit time.

---

## 1. Drawing metadata (both hedge lines)

| Field | `d-6b9d95c75afa` hedge_open_50 | `d-779b91ecd15c` hedge_close_25 |
|--------|--------------------------------|-----------------------------------|
| **owner** | **`HLM_REAL`** | `HLM_SIM` |
| **price** | `0.04501` | `0.04327` |
| **execution_status** | `ACTIVE` | `DRAFT` |
| **hlm_exchange_order_id** | `9d60444f-140e-4b2b-9b64-74e09b0ba6a1` | *(absent)* |
| **hlm_exchange_order_link_id** | `h:bb600d70:929d07d9` | *(absent)* |
| **hlm_exchange_trigger_price** | `0.04501` | *(absent)* |

Source: `dashboard/research_charts/user_data/drawings.json`.

Preview (`revision` **169**, `transfer_at` **2026-12-05T12:03:50Z**, `live_armed: false`) matches box prices: hedge open **0.04501**, hedge close **0.04327**, long limit **0.04447**. Operator chart **0.04412 / 0.04361** vs box = **local drag ghosts** after failed release, not server preview.

---

## 2. REAL cycle binding (hedge open)

| Time (UTC) | Event |
|------------|--------|
| 09:22:59 | `hlm_real_drawing_ownership_released` · operator `hlm_live_real_state` · **released** `d-6b9d95c75afa` → `HLM_SIM` @ 0.04557 |
| 09:54:37 | `real_start_begin` |
| 09:56:26 | `line_submit` · `drawing_id` `d-6b9d95c75afa` · `order_id` `9d60444f-...` · trigger **0.04501** → chart adapter `_sync_drawing_exchange_binding` sets **`owner: HLM_REAL`** |
| 09:57:03–09:57:49 | `entry_drag_audit` · `hedge_open_real` amends (REAL path, not `preview/drag`) |

Partial TP: no `hedge_close_25_real` rows in `entry_drag_audit` for 2026-12-05; `hedge_close_25` drawing never gained exchange keys on disk.

---

## 3. Last flat reconcile (autonomous worker)

**Session after flat:** `real_session_active: false`, `order_map: {}`, `entry_submit_status: ENTRY_POSITION_FLAT_RECONCILED`, `updated_at: 2026-12-05T10:48:10Z`.

| Time (UTC) | `hlm_real_drawing_ownership_released` | `entry_position_flat_reconciled` |
|------------|----------------------------------------|----------------------------------|
| 09:59:29 | `released: []`, **blocked** `d-6b9d95c75afa`, reason **`real_session_active`** | yes (`hlm_autonomous_worker`) |
| **10:48:10** | same **blocked** / **`real_session_active`** | yes (`hlm_autonomous_worker`) |

**No** `hlm_real_drawing_ownership_released` events after **10:48:10** (audit jsonl).

**Code ordering (5d9492da integration):**

1. `_apply_flat_session_release` sets `session["real_session_active"] = False` in memory.  
2. `release_stale_real_hedge_drawings_for_preview` → `assess_stale_real_hedge_drawing_release` → **`real_session_active(sym, sid)` reads disk** (`hlm_live_real_session_v1.py` ~1291).  
3. Session persisted **after** release (`hlm_live_flat_position_reconcile_v1.py` ~443–461).

**Read-only reproduction:**

```text
assess post-flat NOW: safe_to_release  (disk real_session_active=false)
assess flat-reconcile window: blocked real_session_active  (simulated disk still true)
```

Terminal proof for bound hedge order (read-only history):

```json
"terminal_confirmed": true,
"status": "Filled",
"order_id": "9d60444f-140e-4b2b-9b64-74e09b0ba6a1"
```

Release is **eligible today**; it was **blocked only inside the flat-reconcile window** due to disk/session ordering.

---

## 4. Operator test ~12:04 UTC — HTTP / drag evidence

| Line | Chart (operator) | Box / preview / drawing | Sync |
|------|------------------|-------------------------|------|
| Hedge open | 0.04412 | 0.04501 | **no** |
| Hedge TP | 0.04361 | 0.04327 | **no** |
| Long limit | 0.04447 | 0.04447 | **yes** |

**Long limit drags (12:03Z):** `entry_drag_audit` · `long_limit_prepared` · successes ending **0.04447** (`actual_exchange_writes: 0`).

**Hedge preview drags:** no `preview_drag` audit file; journal on test window shows ongoing **`real/state`** 200s; prior monitor captured **`preview/drag` 400** (e.g. 11:47 local, PID 2775728). Failure class matches `api.py` handler: `HlmHedgeValidationError` → **400** + `chart_rollback` + message from `assert_sim_source_drawing` (`hlm_live_drawing_ref_v1.py` line 27).

**Validation path:** `preview_drag_update_price` → `assert_sim_source_drawing` requires `owner == HLM_SIM`. **`d-6b9d95c75afa` with `HLM_REAL`** → exact operator string **`invalid drawing ownership for SIM source`**.

**Why two toasts:** both hedge drags use the same prepared `preview/drag` gate when `hasRealHedgeOrderBound()` is false (flat). **Proven** for hedge open (`HLM_REAL`). Hedge close is **`HLM_SIM` on disk now** and should pass server-side; operator **TP desync** still indicates **no successful preview persist** for that drag (same session — likely repeated ownership failure on open + local-only move on TP, or TP drag attempted while open metadata still poisoned client routing). SIM transfer **12:03:50Z** refreshed preview from lab but **did not** clear hedge open **`HLM_REAL`** on `drawings.json`.

---

## 5. Partial TP REAL binding vs ownership release

- **Bind:** `hlm_live_real_chart_order_adapter_v1._sync_drawing_exchange_binding` sets `owner: HLM_REAL` + exchange meta on **`line["sim_drawing_id"]`** (hedge open path verified in audit).
- **Release:** `release_stale_real_hedge_drawings_for_preview` iterates preview `action_lines`, skips non-`HLM_REAL` owners; **no separate partial-TP flag** — same 5d9492da lifecycle.
- **This cycle:** only hedge open drawing retained **`HLM_REAL`** after flat; partial TP did not leave `HLM_REAL` on `d-779b91ecd15c`.

---

## 6. Why automatic recovery did not run (5d9492da repair hook)

| Mechanism | Expected | Observed |
|-----------|----------|----------|
| Flat reconcile drawing release | Release on flat | **Blocked** `real_session_active` (disk race) at 09:59 & **10:48** |
| `maybe_repair_stale_real_hedge_drawings` on `real/state` | Repair when flat + stale `HLM_REAL` | **Never audited** after 10:48 |
| UI `real/state` after flat | Repair opportunity | **Light poll only:** `ui_poll: true`, **`worker_tick: false`** → `_live_real_state_light` — **repair hook not in light path** (`hlm_live_service_v1.py` ~778–809 only in `_live_real_state_full`) |
| `ensureRealPoll` worker tick | Full state + worker | **Exits when** `__HLM_REAL_SESSION_ACTIVE` false (`hlm_hedge_manager_v1.js` ~1731) |

Journal: `POST /api/research/hlm/live/real/state` **200** every minute **11:50–12:09** local — consistent with light poll **without** repair.

---

## 7. Root cause statement (concrete)

1. **Primary:** Latent bug in 5d9492da release eligibility — **`real_session_active()` disk read during flat reconcile before persist** — prevents `hlm_flat_position_reconcile` from releasing `HLM_REAL` on `d-6b9d95c75afa` at end of REAL cycle (**audit-proven** at 09:59:29 and 10:48:10).
2. **Secondary:** Repair hook **`maybe_repair_stale_real_hedge_drawings`** is unreachable on the **dominant post-flat UI poll** (light `real/state`, no worker tick) and worker poll timers **stop** when REAL session inactive — so stale metadata **persists for hours** until another full `hlm_live_real_state` path runs release (last success **09:22:59**, before this cycle).
3. **Symptom:** Prepared hedge drags hit **`preview/drag`** → **`invalid drawing ownership for SIM source`**; chart/box divergence on both hedge lines; long limit unaffected (separate prepared entry overlay path).

---

## 8. Out of scope (per operator)

- No fix implementation, no ownership architecture redesign, no manual repair, no restart.

---

## Key artifacts

| Artifact | Path |
|----------|------|
| Drawings | `dashboard/research_charts/user_data/drawings.json` |
| Preview | `dashboard/research_charts/user_data/hlm_live_preview_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_preview.json` |
| Real exec | `dashboard/research_charts/user_data/hlm_live_real_exec_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json` |
| Audit | `dashboard/research_charts/user_data/hlm_live_real_audit_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_audit.jsonl` |
| Entry drags | `dashboard/research_charts/user_data/hlm_entry_drag_audit_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_entry_drag_audit.jsonl` |
| Release / assess | `dashboard/research_charts/hlm_live_drawing_ownership_release_v1.py` |
| Flat reconcile | `dashboard/research_charts/hlm_live_flat_position_reconcile_v1.py` |
| Prior fix report | `hedge_line_manager_v1/reports/HLM_REAL_DRAWING_OWNERSHIP_LIFECYCLE_FIXED.md` |