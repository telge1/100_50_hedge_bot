# HLM — REAL hedge order disappeared after drag (audited)

**Status:** `HLM_REAL_HEDGE_ORDER_DISAPPEARED_AFTER_DRAG_AUDITED`  
**Date:** 2026-12-06  
**Production:** MainPID **3046598** · code **`5bdf0512`** · tag `stable-hlm-final-preview-sync-deployed-ready-20261206`  
**Setup:** `DOGEUSDT` / `hlm-dogeusdt-baee881d-live` · generation **g26** · Long **500** / Hedge **250** / Partial TP plan **125**

**Method:** read-only — `HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`. No code changes, no exchange writes, no state resets, no restart.

Checkpoint: `recovery_checkpoints/HLM_REAL_HEDGE_ORDER_DISAPPEARED_AFTER_DRAG_AUDIT_20261206T1045Z/`

---

## 1. Exchange & session state (audit capture)

| Item | Value |
|------|--------|
| Long position | **0** |
| Short position | **0** |
| Open conditional orders | **0** |
| Last price (public) | **0.04658** |
| Disk session | `real_session_active: false`, `entry_submit_status: ENTRY_POSITION_FLAT_RECONCILED`, `order_map: {}` |

Artifact: `files/exchange_readonly_snapshot.json`

**Hedge order `fe0c0cca-a1e2-4201-a3b4-5505819b5534` (pre-reconcile backup):** Bybit history in session shows **`Deactivated`**, `cancelType: **CancelByUser**`, `cumExecQty: 0`, trigger **0.04613**, qty **250**, `updatedTime` ~**11 s** after `createdTime` (same order as create audit).

---

## 2. Chronological timeline (UTC, generation g26)

| Time (Z) | Event | Evidence |
|----------|--------|----------|
| 10:33:53 | REAL START | `real_start_begin` |
| 10:33:54 | Long limit **500 @ 0.0463** · `b0b7b6c9-…` | `main_long_open` |
| 10:34:12–10:35:38 | Entry limit amends → **0.04656** | `entry_limit_amend_ok` ×3 |
| 10:35:52 | `POST /api/research/hlm/live/preview/drag` **400** | journal (before fill) |
| 10:36:09 | Session promotion (long fill) | `autonomous_fill_timing` `session_promotion` |
| 10:36:16 | **Hedge create** `fe0c0cca-…` trigger **0.04613** qty **250** · **Untriggered** | `line_submit` + binding `d-6b9d95c75afa` |
| **10:36:27** | Worker tick · **`actual_exchange_writes: 1`** | `autonomous_fill_timing` (no typed child in audit JSONL) |
| **~10:36:27** | Hedge conditional **terminal Deactivated** on exchange | `pre_flat_session_snapshot_g26.json` → `hedge_open_cancel_last` |
| 10:36:44 | Hedge-open drag → amend path · **`success: false`**, **0** writes | `entry_drag_release` + `execution_timing` `real_hedge_stop_amend_drag` |
| 10:36:44 | Bybit **`POST /v5/order/amend`** → **110001** order not exists | journal |
| 10:37:13 | Second hedge-open drag · fail · **0** writes | entry_drag + journal amend **110001** |
| 10:37:41 | Flat reconcile · drawing `d-6b9d95c75afa` → `HLM_SIM` | `entry_position_flat_reconciled` |

**Partial TP (operator step 4):** No `hedge_close_25_real` / `partial_tp` rows in `entry_drag_cycle_20261206.jsonl`. Preview `last_drag_at` **10:28:19Z** (pre-REAL). No REAL partial-TP order create in audit for this cycle.

**Preview-sync / prepare:** No cancel/replace events in audit JSONL on 2026-12-06 tied to sync.

---

## 3. Root cause (evidence-only)

### Proven — hedge removed by P1HF-H cancel batch, not by hedge-open native amend

1. **`POST /v5/order/cancel` was invoked by the bot** during the incident window (systemd journal): multiple lines `Bybit POST /v5/order/cancel` (first cluster **~11:36:43** server local ≈ **10:36:43Z** with **110001** on later attempts when order already gone).

2. **Canonical module:** `hlm_hedge_open_cancel_v1.execute_open_hedge_cancel_batch` → `HlmLiveRealExecutor.cancel_setup_order` → `central_ops.cancel_order` → **`/v5/order/cancel`** (`hlm_live_real_execution_v1.py`).

3. **Session proof:** Pre-flat backup documents `hedge_open_cancel_last.at: **"p1hfh"**` for order **`fe0c0cca-…`**, terminal **`Deactivated`** / **`CancelByUser`**, `cancel_state: **HEDGE_CANCEL_SUBMITTING**`.

4. **Dispatch condition (code):** `hlm_hedge_execution_v1.process_p1hfg_tick` calls `execute_open_hedge_cancel_batch` when **`long_qty <= 0`** (`reason: no_confirmed_long`). Worker scheduler allows this tick via **`cancel_on_long_flat`** when mapped opening hedges exist (`hlm_hedge_worker_snapshot_v1.py`).

5. **Temporal correlation:** Hedge create **10:36:16Z**; worker write tick **10:36:27Z**; exchange order `updatedTime` ≈ **+11 s** after create — matches cancel batch window, **before** operator hedge-open drags (**10:36:44Z**).

### Proven — hedge-open drag did **not** cancel the order

- Both drags: `preflight_result: ok`, **`success: false`**, **`actual_exchange_writes: 0`**, extreme `setup_lock_wait_ms` (**665250** / **396340**).
- No `native_trigger_amend` / `hedge_conditional_trigger_amend` audit rows on 2026-12-06.
- Journal: amend **110001** = order already absent; drag attempted **after** deactivation.

### Proven — no replacement hedge

- Single `line_submit` for `hedge_open_50` in cycle extract.
- No second hedge `order_id` in audit or `order_map` backup after cancel.

### Not proven in telemetry (do not treat as confirmed)

- **Exact REST `long_qty` reading** at **10:36:27Z** that triggered `long_qty <= 0` (not persisted in audit JSONL; inference from code path + cancel session artifact only).
- Whether operator still held a **non-zero long** on Bybit UI for seconds after erroneous cancel (exchange now flat at audit time).

### Ruled out on evidence

- Preview-sync fingerprint fix (`5bdf0512`) as direct cancel trigger — no sync-driven cancel audit events.
- Partial-TP REAL native amend / CR — no REAL partial-TP drag or submit in this cycle.
- Re-Hedge / Close-Rest lifecycle execution — no rehedge/close_rest exchange audit in window.
- Trigger already hit — `cumExecQty: 0`, status **Deactivated** (not **Triggered**/filled).

---

## 4. Baseline comparison (`stable-hlm-real-execution-lifecycle-20261205`)

| Aspect | Baseline 2025-12-05 cycle (g25) | This cycle (g26) |
|--------|--------------------------------|------------------|
| Hedge create → open drag | Native amend **success**, **1** write, same `order_id` | Cancel batch **~11 s** after create; drags **fail**, amend **110001** |
| `setup_lock_wait_ms` on hedge drag | **0** ms | **665250** / **396340** ms |
| `cancel_on_long_flat` in window | Not observed between create and amends | **Session `hedge_open_cancel_last` populated** |

Reference audit: `HLM_COMPLETE_REAL_CYCLE_PARTIAL_TP_AMEND_AUDIT.md` / checkpoint `HLM_COMPLETE_REAL_CYCLE_PARTIAL_TP_AMEND_AUDIT_20261205T1245Z`.

---

## 5. Operator risk note (factual)

At **10:36:16–10:37:41Z** bot telemetry shows a **filled long promotion** and **hedge conditional create**, then **documented cancel** of that hedge with **no replacement**. Post-**10:37:41Z** exchange and disk session are **flat**. Any live unhedged long after cancel is **outside** current exchange snapshot and was **not** automatically re-hedged by HLM.

---

## Artifacts

| File | Content |
|------|---------|
| `files/cycle_audit_extract_g26.jsonl` | Audit lines 391–424 |
| `files/entry_drag_cycle_20261206.jsonl` | Entry/hedge drags Dec 6 |
| `files/pre_flat_session_snapshot_g26.json` | Session incl. `hedge_open_cancel_last` |
| `files/journal_incident_window_local.txt` | cancel/amend 110001 |
| `files/exchange_readonly_snapshot.json` | Positions/orders at audit |
| `files/*.full_copy` | Full audit JSONL backups |