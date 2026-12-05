# HLM — Complete REAL cycle with partial TP amend audit

**Status:** `HLM_COMPLETE_REAL_CYCLE_PARTIAL_TP_AMEND_AUDIT_COMPLETE`  
**Date:** 2026-12-05  
**Production:** MainPID **2813828** · deploy **1929e31f** · **`HLM_PARTIAL_TP_NATIVE_AMEND=1`**  
**Operator observation:** ~**12:38–12:40 UTC** (Bybit screenshots)  
**Telemetry cycle:** **12:34:56Z – 12:40:30Z** (generation **g25**)

Checkpoint: `recovery_checkpoints/HLM_COMPLETE_REAL_CYCLE_PARTIAL_TP_AMEND_AUDIT_20261205T1245Z/`

**Method:** read-only — audit JSONL, entry-drag JSONL, pre-flat session backup, worker `status.json`, live monitor, journal. No code/state/exchange writes during this audit.

---

## Executive summary

| Area | Verdict |
|------|---------|
| A Long entry + amend + fill | **PASS** |
| B Hedge open create + binding + fill→create latency | **PASS** (latency **5823 ms** vs baseline **6948 ms**) |
| C Hedge native trigger amends (open line) | **PASS** (2 amends, 1 order id, qty 200) |
| D Partial TP create + native amend path | **PASS** create / **NOT_OBSERVABLE** create latency & native amend execution |
| E Long full TP @ 0.04406 | **NOT_OBSERVABLE** in HLM telemetry — **no bot write evidence** |
| F Ownership after flat | **PASS** (flat reconciled) / **PENDING** close-line audit release row |

Post-audit exchange (read-only): **flat**, **0** open orders.

---

## Chronological timeline (UTC)

| Time (Z) | Event | Evidence |
|----------|--------|----------|
| 12:30:23 | Prior stale open drawing → `HLM_SIM` (deploy verify) | audit `hlm_real_drawing_ownership_released` |
| 12:33:57 | Prepared limit drag → **0.04314** | entry_drag |
| 12:34:35 | Prepared limit drag → **0.04342** | entry_drag |
| 12:34:43 | Prepared partial-TP line target **0.04266** (0 exchange writes; `close_25_requires_full_50_hedge`) | preview `last_drag_cr_plan` |
| 12:34:56 | REAL start | `real_start_begin` |
| 12:34:57 | **Long limit create** `35b2d752-…` @ **0.04342**, qty **400**, confirmed New | `main_long_open` |
| 12:35:20–21 | **Limit amend** → **0.04348** (`/v5/order/amend` price) | `entry_limit_amend_ok`, entry_drag |
| 12:35:21 | WS long fill `execTime` **1796474121096**; queue + promote | `autonomous_fill_timing` L361 |
| 12:35:22 | Session promotion (REST confirm) | `autonomous_fill_timing` `wall_utc.session_promotion` |
| 12:35:27 | **Hedge open create** `42b067ab-…` trigger **0.04308**, qty **200**, Untriggered | `line_submit` |
| 12:35:27 | **REAL binding** drawing `d-6b9d95c75afa`, `chart_kind: hedge_open_real` | `line_submit.hedge_binding` |
| 12:35:55 | **Hedge native amend** **0.04308 → 0.04339** (1 write) | entry_drag + `execution_timing` |
| 12:38:02–12:39:48 | Background worker ticks (no new hedge create) | `autonomous_fill_timing` |
| 12:38:38 | Preview/chart sync orange line **0.04266** on `d-779b91ecd15c` | preview snapshot |
| 12:39:14 | **Hedge native amend** **0.04339 → 0.0437** (1 write) | entry_drag + `execution_timing` |
| 12:39:35 | Worker tick (`actual_exchange_writes: 1`) — no typed audit child event | `autonomous_fill_timing` L383 |
| *(≤12:40:18)* | Session: **`HEDGE_FILLED`**, **`TP_ACTIVE`**, TP id **`4265d503-…`** @ **0.04266** qty **100** | `pre_flat_session_snapshot.json` |
| 12:40:30 | **Flat** external; drawing release open **`d-6b9d95c75afa` → `HLM_SIM` @ 0.04308** | audit L388–389 |
| 12:40:31 | Worker reconcile complete | `status.json` `last_reconcile_at` |

Operator screenshots (~**12:38–12:40**) align with mid-cycle state: long **400 @ 0.04348**, short hedge **200**, partial TP **100 @ 0.04266**, both TPs **Untriggered**.

---

## A. Long entry — **PASS**

| Item | Value |
|------|--------|
| Create | Limit **400** @ **0.04342** · `order_id` **35b2d752-2216-4506-b46f-50b98fa19c0b** · link `h:bb600d70:a1b25f71:g25` |
| Exchange confirm | **New** via open orders · `create_confirmed: true` |
| Amend | Single amend → **0.04348** · same `order_id` · `actual_exchange_writes: 1` |
| Fill | WS `exec_time` **1796474121096** · `promoted: true` · `priority_ws_fill` |
| Confirmed limit on session @ flat backup | `entry_limit_price_exchange: 0.04348` |

**Amend timing (entry_drag):** ack ~**1109 ms**, price confirm ~**1442 ms** (REST reads **2**, writes **1**).

---

## B. Hedge open — **PASS**

| Item | Value |
|------|--------|
| Setup trigger at create | **0.04308** (preview/setup; post-fill dispatch) |
| Create payload | Sell **Market** conditional, `positionIdx: 2`, `triggerPrice: 0.04308`, `qty: 200`, `triggerBy: LastPrice`, `closeOnTrigger: false` |
| Bybit @ create | **Untriggered** · `createdTime` **1796474126919** · `order_id` **42b067ab-ca7b-4879-a25a-b64089f23c44** |
| Fill → hedge create (exchange ms) | **1796474126919 − 1796474121096 = 5823 ms** |
| Baseline comparison | Prior REAL baseline **6948 ms** → **~1125 ms faster (PASS)** |
| Internal worker path | `priority_hedge_dispatch_only` · `setup_lock_hold_ms` **~6110** (includes create inside lock) |
| REAL binding time | **12:35:27Z** · `hedge_binding.bound: true` · drawing sync **0.04308** |
| Draggable / amend path | **12:35:55Z** first `live_real_hedge_stop_amend` success → binding + native amend operational |

---

## C. Hedge amend & fill — **PASS** / **NOT_OBSERVABLE** (fill instant)

### Native amends (hedge open)

| # | UTC | Old trigger | New trigger | Writes | Order id |
|---|-----|-------------|-------------|--------|----------|
| 1 | 12:35:55 | 0.04308 | **0.04339** | 1 | **42b067ab-…** (session `order_map`) |
| 2 | 12:39:14 | 0.04339 | **0.0437** | 1 | same |

Entry-drag `order_id` is **null** on hedge overlays (frontend audit gap); session **`order_map`** retains stable **42b067ab-…**.

### Hedge fill

| Item | Verdict |
|------|---------|
| `hedge_lifecycle_p1hfg.hedge_state` | **HEDGE_FILLED** · `hedge_cum_filled_qty: 200` |
| Exact fill timestamp in audit JSONL | **NOT_OBSERVABLE** |
| Screenshot / position | Short **200 DOGE** — **consistent (PASS)** |

`hedge_close_25_fill_confirmed: false` — partial TP not executed.

---

## D. Partial TP create & native amend — mixed

### Create — **PASS** (session + operator corroboration)

| Item | Value |
|------|--------|
| TP `order_id` | **4265d503-d266-4897-8fd8-ea06907a5b8e** |
| Qty | **100** (`partial_tp_qty`, `tp_submitted_qty`) |
| Trigger | **0.04266** (`order_map`, preview, drawing `d-779b91ecd15c`) |
| `order_map` | `ll-b79b47bac827` · `chart_kind: **hedge_close_25_real**` |
| Lifecycle | `tp_state: **TP_ACTIVE**` · `first_tp_done: true` · `tp_ack: true` |
| Orange REAL overlay | Implied by `hedge_close_25_real` + orange drawing style @ **0.04266** |

### Gaps — **NOT_OBSERVABLE**

| Item | Note |
|------|------|
| `line_submit` for `hedge_close_25` in audit JSONL | **Never logged** for this symbol (repo-wide grep) |
| Hedge fill → TP create latency | No paired timestamps in audit |
| Partial TP **native amend** (`/v5/order/amend` trigger-only) | **No** `partial_tp_*`, `hedge_close_25_real`, or `real_partial_tp_amend` events 12:30–12:41Z |
| Prepared drag @ 12:34:43 | **`exchange_writes: 0`** · blocked until full hedge (`close_25_requires_full_50_hedge`) |

**Cycle conclusion for amend flag:** With **`HLM_PARTIAL_TP_NATIVE_AMEND=1`**, this cycle **did not exercise** post-create partial-TP native amend (screenshots: TP still **Untriggered** at **0.04266**). **Cannot PASS/FAIL** amend parity from telemetry — mark **NOT_OBSERVABLE / pending next drag**.

### Exchange writes (HLM-attributed, active cycle)

| Step | Writes |
|------|--------|
| Long create | 1 |
| Long amend | 1 |
| Hedge create | 1 |
| Hedge open amends | 2 |
| Worker tick 12:39:35 | 1 (untyped — likely TP submit path) |
| **Flat reconcile** | **0** |

No audit evidence of **extra** TP orders from amend (no second TP id in `order_map`).

---

## E. Long full TP @ 0.04406 — **NOT_OBSERVABLE** (HLM)

| Check | Result |
|-------|--------|
| `0.04406` in HLM `order_map` / audit / preview | **Absent** |
| HLM `line_submit` / bot create for long TP | **None** in cycle window |
| Unintended bot action | **No HLM write evidence** → consistent with **manual / external** Bybit TP per screenshot |

---

## F. Ownership lifecycle — **PASS** with note

| Item | Result |
|------|--------|
| Flat | **12:40:30Z** `entry_position_flat_reconciled` · `position_flat_externally` · **0/0** book |
| Session persist | Flat backup taken **before** reconcile · `real_session_active` cleared · `order_map` cleared on disk |
| Drawing release (audit) | **`d-6b9d95c75afa` → `HLM_SIM` @ 0.04308** · operator `hlm_flat_position_reconcile` |
| Close drawing `d-779b91ecd15c` | **No** `hlm_real_drawing_ownership_released` row for this id — **PENDING** proof of automatic close-line release |
| Current drawings (post-flat) | Both hedge hlines **`HLM_SIM`**, **DRAFT**, prices **0.04308** / **0.04266**, exchange meta stripped |
| Prepared reuse | Session **ENTRY_POSITION_FLAT_RECONCILED** · preview revision **179** |

---

## Infrastructure (observation window)

| Check | Result |
|-------|--------|
| Worker | **online** · autonomous **running** |
| Private WS | **connected + authenticated** · last event **12:40:23Z** |
| `last_execution_fault` | **null** |
| Journal (12:33–12:41Z) | HTTP access only — **no** `/v5/order/amend` detail lines |

---

## Verdict matrix

| Requirement | Status |
|-------------|--------|
| Complete REAL cycle reconstructed from telemetry | **PASS** (with NOT_OBSERVABLE gaps noted) |
| Partial TP **create** @ 100 / 0.04266 | **PASS** |
| Partial TP **native amend** in this cycle | **NOT_OBSERVABLE** (flag on; path not triggered) |
| Ownership after flat | **PASS** (+ close-line release audit gap **PENDING**) |
| No audit-time exchange writes | **PASS** |

---

## Operator follow-up (optional, not required for this audit)

1. Hard refresh after flat — both hedge lines **HLM_SIM**.  
2. Next REAL cycle: one **orange** partial-TP drag after `hedge_close_25_real` bind to capture **`/v5/order/amend`** audit row under `HLM_PARTIAL_TP_NATIVE_AMEND=1`.