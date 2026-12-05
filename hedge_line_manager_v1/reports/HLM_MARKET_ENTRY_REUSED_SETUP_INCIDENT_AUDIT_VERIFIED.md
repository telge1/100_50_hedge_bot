# HLM — Market entry / reused setup incident audit

**Target status:** `HLM_MARKET_ENTRY_REUSED_SETUP_INCIDENT_AUDIT_VERIFIED`  
**Scope:** Single REAL cycle after deploy `38ddf64d` / MainPID `2726355`  
**UTC cycle:** `2026-12-05T07:49:44Z` – `07:50:57Z` (`hlm-dogeusdt-baee881d-live`)  
**Read-only:** `HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` — **0 exchange writes**

**Sources:** `DOGEUSDT_hlm-dogeusdt-baee881d-live_real_audit.jsonl`, `*_real_exec.json` (+ pre-flat backup), `*_preview.json`, `drawings.json`, `*_entry_drag_audit.jsonl`, `*_entry_drag_frontend_audit.jsonl`, `hlm_worker/status.json`, `dashboard.service` journal.

---

## Cycle timeline (UTC)

| Time | Event |
|------|--------|
| 07:49:19 | Prepared **long** drag → `0.04591` (`long_limit_prepared`) |
| 07:49:20 | `POST …/preview/drag` → **500** (`ImportError: resolve_live_setup_id`) — *browser local ≈ 08:49* |
| 07:49:39 | LIVE preview prepare (rev **123**, `entry_type: Market`) |
| 07:49:44 | `real_start_begin` |
| 07:49:45.485 | **Long Market fill** (`c09cdb9f…`, IOC, avg ≈ `0.04856`) |
| 07:49:48 | `live/start` HTTP complete (~3.8s wall) |
| 07:49:56 | Autonomous worker acquires setup lock |
| 07:50:03 | **Hedge conditional create** (`b1ca3f50…`, **trigger `0.04557`**) |
| 07:50:57 | Flat external reconcile → entry + hedge archived/cancelled |

**Fill → hedge create:** **17.515 s** (vs **10.233 s** on prior limit cycle same day).

---

## 1. Reused setup

| Field | Value |
|--------|--------|
| Setup | `hlm-dogeusdt-baee881d` / `hlm-dogeusdt-baee881d-live` |
| Hedge drawing | `d-6b9d95c75afa` (unchanged since morning limit cycle) |
| Action line | `ll-654743eb16ca` (`hedge_open_50`) |
| Preview revision | **123** (carried over; not reset at flat **07:25:12**) |
| Entry generation | **g22** (market), hedge map `generation: 22` |
| Hedge trigger (preview + create) | **`0.04557`** (same as **07:24:10** limit-cycle hedge) |
| Stale session fields | `entry_limit_price_exchange: 0.04661` (prior limit UI, not market) |

**After flat reconcile (07:25):** `real_session_active=false`, `order_map={}` — no dangling REAL bindings.  
**This cycle:** Market start re-bound cleanly; `hedge_binding.drawing_sync.ok=true` (unlike morning audit).

**Coordination / fix `38ddf64d` on reused setup:** Server-side bind + drawing metadata **did run** for create.  
**Gap:** No evidence parent/iframe `__HLM_REAL_HEDGE_*` ever drove a **`hedge_open_real`** drag release (see §4).  
**Pre-start UI:** Failed `preview/drag` (500) before REAL start — hedge line **not** updated from any user drag.

---

## 2. Market vs limit entry (hedge dispatch)

| Stage | Limit (07:23 cycle) | Market (07:49 cycle) |
|--------|---------------------|----------------------|
| Entry | Limit create → fill ~57s later | Market **filled in start** (`ORDER_CONFIRMED`) |
| Parallel amend lock | **~3.5 s** amend @ fill | **None** |
| `live/start` setup lock | — | **~1.49 s** |
| Worker wake after fill | — | **~11 s** (fill 07:49:45 → lock 07:49:56) |
| Worker `setup_lock_hold_ms` | (similar family) | **7423 ms** this tick |
| Hedge create | Worker `line_submit` | Same path — worker `line_submit` |
| Fill → hedge | **10.23 s** | **17.52 s** |

**Why still slow without limit amend:** Hedge is **not** created in `live/start`; it waits for **next autonomous worker tick** after fill, then **~7.4 s** inside `serialized_setup` (`flat_reconcile_done` ~1.16s + `position_confirmation` ~0.46s + hedge REST/confirm). Worker singleton restarted **07:46:40Z**, contributing to first-tick latency.

**Same confirmed hedge setup price?** Yes — worker used **persisted preview** `trigger_price_exchange: 0.04557`, not the **0.04591** long-prepared price from 07:49:19.

---

## 3. Wrong trigger price (chain)

| Layer | Price | Notes |
|--------|-------|--------|
| User long prepared drag | **0.04591** | `entry_drag_audit` 07:49:19 |
| Manual SIM `pending_entry` | **0.04591** | Updated 07:49:17 |
| Hedge preview / `action_lines` | **0.04557** | **Not updated** in this session |
| `drawings.json` hline | **0.04557** | `hlm_exchange_trigger_price` after bind |
| Create payload / Bybit | **0.04557** | `line_submit` + `exchange_confirm` |
| Long market fill avg | **~0.04856** | Irrelevant to hedge trigger |

**Root cause (price):** Reused hedge line kept **stale trigger `0.04557`** from earlier cycle. User adjusted **entry** prepared price to **~0.04591** and attempted **hedge `preview/drag`** (07:49:20) which **failed with HTTP 500** before REAL start — no server-side hedge price refresh. Perceived “chart vs Bybit” mismatch: UI showed **entry/optimistic** levels near **0.0459×** while exchange hedge matched **canonical preview `0.04557`** end-to-end.

**Regression note (deploy `38ddf64d`):** `api.py` validation/400 handler imports `resolve_live_setup_id` from `hlm_live_store_v1`; symbol lives in `hlm_live_service_v1` → **500 on any preview-drag error path**.

---

## 4. Hedge line not draggable

| Check | Evidence |
|--------|----------|
| REAL overlay / server bind | **Yes** — `chart_kind: hedge_open_real`, order `b1ca3f50…` in backup @ 07:50:46 |
| `entry_drag_audit` `hedge_open_real` | **None** on 2026-12-05 (limit long drags only) |
| `drawings/event` post-hedge | **None** in journal |
| Native amend / `live_real_hedge_stop_amend` | **None** |
| Pre-start `preview/drag` | **500** (ImportError) |
| Reference long limit | Multiple `overlay_role: long_limit_real` + `live_real_entry_amend` |

**Root cause (drag):** No release ever reached the **Long-Limit-equivalent** path (`hlm-exit:…:hedge_open_real` → `handle_exit_chart_event` → native amend). Interaction before start hit **`preview/drag`** (broken error handler); during/after hedge there is **no server drag at all** — likely drag on **SIM/preview hline** or local-only move without `hedge_open_real` hit-test. After **07:50:57** flat reconcile, hedge order **cancelled** (`hedge_open_cancel_last`) and `order_map` cleared — REAL drag would be blocked even if retried.

**`38ddf64d` binding fix** does not help if client never dispatches exit-overlay drag (contrast: long limit always appears in `entry_drag_audit`).

---

## 5. Root causes (symptoms)

| Symptom | Root cause |
|---------|------------|
| **Delayed hedge** | Worker-scheduled hedge create (**~11 s** tick gap after market fill) + **~7.4 s** work inside setup lock; **not** limit-amend contention. Slower than morning limit cycle (**17.5 s vs 10.2 s**). |
| **Wrong trigger** | **Stale reused** hedge preview/drawing **`0.04557`**; user **entry** at **~0.04591**; failed **preview/drag 500** prevented hedge reposition before start. Server/Bybit **consistent** at **0.04557**. |
| **Not draggable** | **Zero** `hedge_open_real` drag dispatches; **preview/drag** broken on errors; probable **SIM/preview line** vs **exit overlay** routing; session **flat** after **54 s**. |

---

## Boundaries

No code changes, no state reset, no restart performed in this audit.