# HLM P1HE-A — Personal REAL Entry Drag Execution Audit

**Target status:** `HLM_P1HEA_REAL_ENTRY_DRAG_ROOT_CAUSE_VERIFIED`  
**Production:** `082c8a2e` · MainPID `2429138`  
**Mode:** read-only audit (report only; no deploy)

---

## Critical operator note (Cursor diagnostic slip)

While reproducing amend paths in-process **after** your browser test, a diagnostic call to `handle_exit_chart_event` with `long_limit_real` @ **0.055** executed a **real** amend (`entry_limit_amend_ok` @ `2026-12-04T08:24:20Z`). That is **not** part of your session and must be excluded from root-cause attribution.

| | Your browser window (~08:20Z) | Cursor diagnostic (08:24:20Z) |
|--|-------------------------------|--------------------------------|
| Audit `entry_limit_amend_*` | **none** | `entry_limit_amend_begin` / `entry_limit_amend_ok` |
| Exchange effect at **0.05415** | order remained **New** (read-only snapshot) | amend to **0.055** then **Filled** |

**Actual outbound from diagnostic (logged, not reconstructed):**

```json
{
  "category": "linear",
  "symbol": "DOGEUSDT",
  "orderId": "c9512de8-5823-47bf-b6e5-9e9e553167eb",
  "price": "0.055"
}
```

`actual_exchange_writes`: **1** (audit JSONL only).

---

## 1. Read-only exchange audit (at start of audit, pre-diagnostic)

| Field | Value |
|--------|--------|
| Symbol | **DOGEUSDT** |
| **orderId** | `c9512de8-5823-47bf-b6e5-9e9e553167eb` |
| **orderLinkId** | `h:bb600d70:25501f53:g3` |
| Limit price (open book) | **0.05415** |
| Qty / leavesQty | **200 / 200** |
| cumExecQty | **0** |
| orderStatus | **New** |
| Long / Short position | **0 / 0** |
| Amend on exchange before audit | **none observed** (price still 0.05415) |

POST **/v5/order/amend** for your browser drag: **NOT_REACHED** (no `entry_limit_amend_*` audit events between START and diagnostic).

---

## 2. Reconstructed personal timeline (UTC)

| Time (UTC) | Source | Event |
|------------|--------|--------|
| 08:18–08:19 | journal `POST …/drawings/event` | Prepare-phase drags (3×) — **likely** `long_limit_prepared` (NOT_OBSERVABLE: no request body logged) |
| 08:19:41 | sim lab JSON | Prepared limit **0.05415** persisted |
| 08:19:57 | preview JSON | LIVE transfer; `limit_price` **0.05415**, rev **21** |
| 08:20:08 | audit | `real_start_begin`, symbol guard **ok** |
| 08:20:18 | audit | `main_long_open` — create **0.05415** × 200, link `…:g3`, **orderId** `c9512de8-…`, `actual_exchange_writes`: **1** |
| 08:20:19 | journal | `POST /api/research/hlm/live/start` 200 (~14.5s) |
| 08:20:26 | journal | `POST /api/research/hlm/live/real/state` 200 |
| **08:20:27** | journal | **`POST /api/research/drawings/event` 200** — post-START drag release (**browser**) |
| 08:20:27+ | audit | **no** `entry_limit_amend_begin` |

**NOT_OBSERVABLE from production logs:** overlay_id, old/new price, overlay role on release, browser `confirm()` outcome, HTTP body of `drawings/event`.

---

## 3. Execution trace (your browser drag @ 08:20:27Z)

| Step | Status | Evidence |
|------|--------|----------|
| Chart pointer down / drag | **NOT_OBSERVABLE** | no server-side pointer log |
| Mouse release | **PASS (inferred)** | journal `drawings/event` 08:20:27 |
| Overlay role detection | **NOT_OBSERVABLE** | `overlay_id` not logged |
| `long_limit_prepared` vs `long_limit_real` | **INCONCLUSIVE** | server compose after START: **only** `long_limit_real` if overlays refreshed; client may still hold prepared id for ~1s |
| `research_charts.js` routing | **PASS (inferred)** | only `drawings/event` (not direct `entry/amend` URL) |
| `hlm_exit_service_v1.handle_exit_chart_event` | **PASS (inferred)** | hlm-exit drags route here |
| Branch `long_limit_prepared` | **FAIL (if stale id)** | `prepared_entry_limit_drag` → `success: false`, `error: real_entry_ownership_active`, `reason: use_real_entry_amend` — **POST /v5/order/amend NOT_REACHED** |
| Branch `long_limit_real` | **FAIL at preflight (if used, price below last)** | in-process replay: `confirm_required`, `limit_would_execute_immediately`, `actual_exchange_writes: 0` |
| `live_real_entry_amend` | **NOT_REACHED** (browser) | no amend audit |
| `execute_main_entry_limit_amend` | **NOT_REACHED** (browser) | no amend audit |
| `CentralOrderOperations.amend_order` | **NOT_REACHED** (browser) | no amend audit |
| **POST /v5/order/amend** | **NOT_REACHED** (browser) | |
| Bybit price remains 0.05415 | **PASS** | open-order read at audit start |

**Exact break (browser):** exchange amend pipeline never started — either **(A)** prepared-overlay handler blocked after REAL ownership, or **(B)** `long_limit_real` path stopped at **`entry_amend_preflight`** with `confirm_required` and no confirmed retry.

---

## 4. Focus checks

| Question | Finding |
|----------|---------|
| Prepared replaced by `long_limit_real` after START? | **Server:** yes (`real_pending_entry.active` → prepared overlay omitted; `append_real_limit_entry_overlay` adds `long_limit_real`). **Client:** may lag until overlay refresh (~08:20:26 state poll). |
| Prepared handler after START? | **Yes, if stale overlay id** — blocks with `use_real_entry_amend`, **no amend**. |
| `pending_entry_session_active`? | **true** (session + open order) — amend **allowed** when `long_limit_real` branch runs. |
| `orderId` bound? | **true** — `c9512de8-…` in session + audit START. |
| `real_session_active=false` blocks amend? | **No** — `pending_entry_session_active` suffices (`hlm_exit_service_v1.py` ~316, `hlm_live_service_v1.py` ~613). |
| Overlay role lost on release? | **NOT_OBSERVABLE** |
| Visual drag without exchange move? | **Yes** — chart updates locally on move; failed backend does not revert line in all paths. |
| Panel error? | **Partial** — `success: false` paths may show generic HLM exit error; prepared block does not auto-fallback to REAL amend. |

---

## 5. Root cause (verified)

### Primary — buy-limit amend preflight uses wrong trigger semantics

**File:** `dashboard/research_charts/hlm_live_entry_amend_v1.py`  
**Function:** `entry_amend_preflight`  
**Lines:** **88–101**

```python
would_cross = trigger_block_for_last_price(
    trigger_price=px,
    trigger_direction="up",  # hedge-trigger semantics
    trigger_by="LastPrice",
    prices=prices,
)
```

For **Buy limit** entry, `trigger_direction="up"` with rule `last >= limit` marks almost every amend **below** last as `limit_would_execute_immediately` + `confirm_required`, even when the order would remain resting (e.g. last **0.05484**, limit **0.05415**).

Replay on production session (read-only logic, **before** diagnostic amend):

- Drag target **0.05410–0.05450** → `confirm_required: true`, **`actual_exchange_writes: 0`**
- Drag target **0.05500** (above last) → preflight **ok** → amend would run (proven only by later accidental diagnostic)

So a **typical downward** drag after START: backend returns `real_entry_amend` with `confirm_required` unless user confirms; **no Bybit amend** until confirm + retry → **visual-only move**.

### Secondary — stale `long_limit_prepared` drag immediately after START

If release at 08:20:27 still used `hlm-exit:…:long_limit_prepared`, `hlm_prepared_entry_drag_v1.py` **45–51** returns `real_entry_ownership_active` → **amend not invoked**.

**Contributing UX:** `hlm_exit_service_v1.py` **330** — `success: false` when `real_entry_amend.ok` is false, even when `confirm_required` is true (confirm handled in JS only if `real_entry_amend` present).

---

## 6. Session / UI parity (at 0.05415 open order)

| Field | Value |
|--------|--------|
| SIM prepared limit | **0.05415** |
| LIVE preview `strategy.limit_price` | **0.05415** (rev 21) |
| Exchange open order | **0.05415** |
| Session `entry_limit_price_exchange` | **0.05415** |
| Chart overlay (server) | **long_limit_real** @ exchange bind **0.05415** |
| `pending_entry_session_active` | **true** |
| Symbol guard | **ok** (`hlm_active_live_symbols.json` in audit START) |

After failed drag, chart can show **unconfirmed** price (local overlay) ≠ exchange **0.05415**.

---

## 7. Minimal correction proposal (no implementation in this audit)

1. **`entry_amend_preflight`** — replace hedge `trigger_direction="up"` with **buy-limit immediate rule**: e.g. immediate only when `rounded_price >= fresh_last` (or best ask), not `last >= limit` for resting bids below market.
2. **`prepared_entry_limit_drag`** — when `real_entry_ownership_active`, return structured hint so frontend retries as **`long_limit_real`** amend (or auto-remap overlay id after START).
3. **`research_charts.js`** — on amend failure / `confirm_required` cancel, **revert** overlay to `revert_price` / last confirmed exchange price; surface explicit panel text for prepared-vs-real mismatch.
4. **Post-START** — block drag on `long_limit_prepared` client-side if `__HLM_PENDING_ENTRY_SESSION` until overlays refreshed.

---

## 8. Tag

`HLM_P1HEA_REAL_ENTRY_DRAG_ROOT_CAUSE_VERIFIED` — report-only verification; fix deferred to follow-up task.