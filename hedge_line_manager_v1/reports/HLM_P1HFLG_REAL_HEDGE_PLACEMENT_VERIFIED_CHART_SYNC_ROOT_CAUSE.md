# HLM P1HFL-G — REAL hedge placement verified / chart sync root cause

**Status:** `HLM_P1HFLG_REAL_HEDGE_PLACEMENT_VERIFIED_CHART_SYNC_ROOT_CAUSE`  
**Audit mode:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`  
**Production PID (operator):** `2562057` (post P1HFL-F deploy)  
**Incident window:** 2026-12-04 **15:25:44Z – 15:30:27Z** (= 18:25–18:30 UTC+3)  
**Symbol / setup:** `DOGEUSDT` · `hlm-dogeusdt-baee881d-live`  
**Scope:** Read-only — no orders, restarts, code, or session mutations.

---

## Executive summary

| Track | Verdict |
|--------|---------|
| **A — Autonomous hedge placement (exchange)** | **VERIFIED** — audit + persisted lifecycle match operator screenshot (400 long, 200 conditional short @ trigger ≤ **0.05424**, order id suffix **`4f352b44`**). |
| **B — Dashboard / chart / HLM panel** | **DESYNC** — UI continued to present **MANUAL_LAB / prepare_only / pending-entry-style** state while backend had promoted REAL session and placed hedge. Root causes are **split SSOT** (manual-sim bundle, preview `prepared_orders`, drawings `DRAFT`) plus **missing `order_map` binding for hedge line** after ambiguous post-submit confirmation. |
| **C — P1HFL-E first-click assign** | **Not re-verified in browser** this pass; code path present, operator still reports failures. |

**Do not conflate A and B:** backend successfully dispatched the first REAL conditional hedge; chart control lag is a separate synchronization and binding problem.

---

## 1. Hedge placement — evidence archive

### 1.1 Operator observation (Bybit UI, 18:27 UTC+3)

- Long **400** DOGE  
- Conditional hedge **200** DOGE, Sell / Open Short, Market, trigger ≤ **0.05424** (LastPrice), Untriggered  
- Order id (short): **`…4f352b44`** · order time **~18:26:30** UTC+3  

### 1.2 Canonical IDs (persisted)

| Field | Value |
|--------|--------|
| **Hedge order id** | `966494bb-1574-400e-82e8-06694f352b44` |
| **Hedge orderLinkId** | `h:bb600d70:929d07d9` |
| **Entry order id** (gen g18) | `60e0d99b-b2f9-42ee-84ec-48826c964da8` |
| **Entry orderLinkId** | `h:bb600d70:87dae684:g18` |
| **Live line ref (hedge)** | `ll-654743eb16ca` |
| **Sim / chart drawing id** | `d-ea470a97d58e` |
| **Entry generation** | `entry_order_link_generation` **18** (terminal archive at flat reconcile) |
| **Hedge prep idempotency** | `hlm-setup:hlm-dogeusdt-baee881d:prep:ll-654743eb16ca:r89:g1` |
| **Lifecycle state (post-incident)** | `hedge_state`: **`HEDGE_PENDING_TRIGGER`** |

Sources:

- `dashboard/research_charts/user_data/hlm_live_real_exec_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json`
- `dashboard/research_charts/user_data/hlm_live_real_audit_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_audit.jsonl`
- Pre-flat backup: `…/backups/pre_flat_position_reconcile_…20261204T153026Z`

### 1.3 Submit payload (audit `line_submit` 15:26:39Z)

```json
{
  "hedge_action": "hedge_open_50",
  "order_link_id": "h:bb600d70:929d07d9",
  "order_params": {
    "category": "linear",
    "symbol": "DOGEUSDT",
    "side": "Sell",
    "orderType": "Market",
    "qty": "200",
    "positionIdx": 2,
    "orderLinkId": "h:bb600d70:929d07d9",
    "triggerPrice": "0.05424",
    "triggerDirection": 2,
    "triggerBy": "LastPrice",
    "closeOnTrigger": false,
    "timeInForce": "IOC"
  },
  "actual_exchange_writes": 1
}
```

### 1.4 Exchange confirmation (audit vs lifecycle)

| Source | `order_id` in audit | `exchange_confirm` |
|--------|---------------------|---------------------|
| `line_submit` event | **`null`** | `ok: false`, `status: "Ambiguous"`, `reason: "timeout_no_terminal_proof"` |
| `hedge_lifecycle_p1hfg` | **`966494bb-…352b44`** | State **`HEDGE_PENDING_TRIGGER`** (not `HEDGE_UNKNOWN`) |

**Interpretation:** Create likely succeeded on Bybit (operator proof + `actual_exchange_writes: 1` + lifecycle `hedge_order_id`), but **open-book terminal proof timed out** before audit row was written. Session submit path records `order_id` from central result for lifecycle; `line_submit` audit uses **confirm-only** `order_id`, hence the null in JSONL.

**retCode / central_ops:** Not present on the `line_submit` audit row. Re-query via `fetch_order_history_readonly` in this environment failed (`BybitOrderManager` missing `_get`) — exchange history not archived here; operator screenshot remains primary external confirmation.

### 1.5 Timing chain (audit)

| Step | UTC timestamp | Notes |
|------|----------------|-------|
| `real_start_begin` | **15:25:44** | Gen **g18** REAL start |
| `main_long_open` | **15:25:48** | Limit **0.05454**, order `60e0d99b…`, `EXCHANGE_ACCEPTED` |
| `entry_limit_amend_ok` | **15:26:04** | Price **0.05473** |
| WS fill reconcile start | **15:26:23** | `priority_ws_fill`, exec `51b587d1-…` |
| **`session_promotion`** | **15:26:25** | `promoted: true` on WS fill timing row |
| Hedge worker tick / dispatch | **15:26:23 → 15:26:39** | `setup_lock_hold_ms` **~15352**; `hedge_would_run: true` |
| **`line_submit` (hedge)** | **15:26:39** | Aligns with Bybit order time **~15:26:30** (operator) |
| Spurious `entry_position_flat_reconciled` | **15:30:26** | `position_flat_externally`, exchange read **flat / 0 orders** (see §3.4) |

**Fill → promotion:** ~**2 s** after reconcile start (15:26:23 → 15:26:25).  
**Promotion → hedge audit:** ~**14 s** (dominated by setup lock + P1HFG tick on priority WS path).

---

## 2. Chart / panel desync — root causes

### 2.1 What the operator saw (~18:27 UTC+3, during live position)

Symptoms (operator): `MANUAL_LAB_PREPARED`, hedge “waits for long fill”, `PENDING_ENTRY_SESSION_ACTIVE`, **LONG LIMIT 400 @ 0.05473**, hedge **prepare_only @ 0.05424**, red chart line **~0.05461**, hedge line not draggable, horizontal assign still unreliable.

### 2.2 Backend state at screenshot time (inferred from backup **15:30:14Z**, before false flat)

From `pre_flat_position_reconcile_…153026Z`:

| Field | Value | UI impact |
|--------|--------|-----------|
| `real_session_active` | **`true`** | REAL session was promoted; panel should not show “waiting for fill” on **REAL pending-entry flag** alone |
| `pending_entry_session_active` | **`false`** | `pending_entry_session_active()` is false when `entry_submit_status` is **`ORDER_CONFIRMED`** |
| `order_map` | **`live-entry` only** — **no `ll-654743eb16ca`** | Hedge conditional **not** bound for drag / cancel-replace |
| `entry_submit_status` | **`ORDER_CONFIRMED`** | Entry no longer “pending” by definition |
| `hedge_lifecycle_p1hfg.hedge_order_id` | **set** | Backend knows hedge exists |

**Conclusion:** Several operator strings match **manual-sim / preview SSOT**, not the promoted REAL coordination flags.

### 2.3 RC-1 — Manual SIM bundle frozen in `PREPARED_SIM`

`dashboard/research_charts/user_data/hlm_sim_prod_v1/sim_lab/DOGEUSDT_hlm-dogeusdt-baee881d-manual-sim.json` (updated **15:25:29Z**):

- `simulation_mode`: `MANUAL_LAB`
- `pending_entry.status`: **`PREPARED_SIM`**, `limit_price`: **0.05454** (never cleared on REAL start/fill)

`hlm_manual_sim_status_v1.empty_pre_fill_status` sets **`mode: MANUAL_LAB_PREPARED`**.  
`hlm_exit_service_v1.append_hlm_exit_overlays` routes **`MANUAL_LAB_PREPARED` / `MANUAL_LAB`** to `build_manual_lab_chart_overlays` whenever sim dev mode is on — **orthogonal to REAL promotion**.

Panel text “hedge waits for long fill” / prepared semantics can therefore persist while Bybit already has long + hedge.

### 2.4 RC-2 — Preview `prepared_orders` never flipped off `prepare_only`

`DOGEUSDT_hlm-dogeusdt-baee881d-live_preview.json`:

- `prepared_orders[].prepare_only`: **`true`** for `hedge_open_50` @ **0.05424**
- `readiness.long_size` / `exchange_snapshot_ref.long_qty`: **400** (exchange-aligned)
- `status`: **`PREVIEW`**, `live_armed`: **false**

`hlm_hedge_manager_v1.js` **`renderLiveOrderPlan`** appends the literal suffix **`· prepare_only`** for every row (hardcoded), regardless of exchange submit outcome.

### 2.5 RC-3 — Chart hedge line still `DRAFT`, not exchange-bound

`drawings.json` for `d-ea470a97d58e`:

- `price`: **0.05424056272909479** (displays as **0.05424**)
- `metadata.execution_status`: **`DRAFT`**, `armed`: **false**, `owner`: **`HLM_SIM`**

After REAL submit, **`order_map[ll-654743eb16ca]` was not written** because `line_submit` had **`order_id: null`** (confirm timeout). Without map entry:

- Drag hits **`livePreviewDrag`** path (`overlay_id` not `hlm-exit:`) → preview drag + **`prepare_hedge_line_cancel_replace`** with **`existing_order: null`** (`hlm_live_preview_drag_v1.py`)
- No REAL cancel/replace execution bound to **`966494bb-…`**

Active exchange hedge and chart line are **not** unified in persisted setup data.

### 2.6 RC-4 — Entry limit line on chart after fill

`build_real_limit_entry_overlay` (`hlm_live_entry_overlay_v1.py`) suppresses `long_limit_real` when **`ORDER_CONFIRMED`** and **no open entry row**. At screenshot time, if the iframe still held **stale overlays** or **`entry_submit_status` / open-order poll** lagged, operator could still see **LONG LIMIT @ 0.05473**.

Backup shows **`order_map.live-entry`** still mapped to the **filled** limit order id — mapping not cleared on promotion-only path (cleared later at false flat).

### 2.7 RC-5 — Chart price **0.05461** vs Bybit **0.05424**

**No `0.05461`** in live preview, exec session, or `d-ea470a97d58e` drawing for this setup. Canonical hedge trigger in SSOT: **0.05424**.

Possible explanations (not fully pinned without live DOM):

- Misread axis / different line (entry **0.05473**, manual-lab prepared **0.05454**)
- Stale overlay cache in browser before `refreshOverlaysVisible`
- Unrelated drawing on another symbol pane

**Not** a persisted preview/exchange trigger mismatch for the hedge line ref.

### 2.8 Frontend coordination path (code, not browser-run)

| Layer | Behavior |
|--------|-----------|
| REAL state API | `hlm_hedge_manager_v1.applyRealSessionClientFlags` sets `__HLM_*` from `entry_coordination` |
| Parent → iframe | `research_charts.js` `syncHlmEntryCoordinationToPanes` |
| At promotion | Backend sets `real_session_active: true`, `pending_entry_session_active: false` (`hlm_live_pending_entry_v1.py`) |
| Panel mode | Often still **`MANUAL_LAB_PREPARED`** from sim bundle (RC-1) |

If operator saw **`PENDING_ENTRY_SESSION_ACTIVE`**, likely **stale poll**, **manual-lab copy**, or **pre-promotion** tab — backup at 15:30:14 shows backend **`pending_entry_session_active: false`**.

---

## 3. Hedge line not draggable — hit-test / drag path

1. **Chart line** = user hline `d-ea470a97d58e`, metadata **`DRAFT`** → treated as preview/sim line, not `hlm-exit:` REAL overlay.  
2. **`research_charts.js`**: `livePreviewDrag` when `__HLM_LIVE_PREVIEW_ACTIVE` → `/api/research/hlm/live/preview/drag` — updates preview + **CR plan only** (`exchange_writes: 0`) unless REAL session executes CR with resolved order.  
3. **`prepare_hedge_line_cancel_replace`**: needs **`existing_order`** with `orderId` / `orderLinkId`; without **`order_map[ll-654743eb16ca]`**, cannot target **`966494bb-…`**.  
4. **`chart.js`**: `long_limit_prepared` drag blocked when `__HLM_PENDING_ENTRY_SESSION` or `__HLM_REAL_SESSION_ACTIVE` — not the hedge line kind (`hedge_open_50` hline uses generic user-drawing drag rules).  
5. **Wrong phase (pending entry)** does not fully explain hedge drag failure; **missing hedge `order_map` + DRAFT drawing** is the primary blocker for REAL hedge amend.

---

## 4. P1HFL-E — horizontal line assignment (browser path)

Code (deployed P1HFL-E / P1HFL-F cache buster):

- `awaitHlmAssignReady`: polls **`d-opt-*`** → persisted `drawing_id`, fallback `/api/research/drawings/event` hit.  
- Incident hedge drawing is **`d-ea470a97d58e`** (stable id, not optimistic).

Operator reports **first assignment after draw still unreliable** — **not reproduced in Cursor browser** this audit. Unit tests pass; functional failure remains **operator-reported**. Likely classes: race before persistence, stale context-menu target, parent/iframe overlay reconcile — requires interactive trace (out of scope for read-only audit).

---

## 4. Post-incident session (audit time note)

At report write time after **15:30:26Z** flat reconcile:

- `real_session_active`: **false**, `order_map`: **{}**, `entry_submit_status`: **`ENTRY_POSITION_FLAT_RECONCILED`**
- `hedge_lifecycle_p1hfg` **still** shows **`HEDGE_PENDING_TRIGGER`** + **`hedge_order_id`** (orphan lifecycle vs cleared session)
- Read-only open orders: **0** (position may have been closed manually or reconcile was correct later)

Operator must treat exchange book as truth for open risk.

---

## 5. Artifacts

| Artifact | Path |
|----------|------|
| REAL exec session | `dashboard/research_charts/user_data/hlm_live_real_exec_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json` |
| LIVE preview | `dashboard/research_charts/user_data/hlm_live_preview_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_preview.json` |
| Audit JSONL | `dashboard/research_charts/user_data/hlm_live_real_audit_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_audit.jsonl` |
| Pre-flat backup | `…/hlm_live_real_exec_v1/backups/pre_flat_position_reconcile_DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json.20261204T153026Z` |
| Manual sim SSOT | `dashboard/research_charts/user_data/hlm_sim_prod_v1/sim_lab/DOGEUSDT_hlm-dogeusdt-baee881d-manual-sim.json` |
| Chart drawing | `dashboard/research_charts/user_data/drawings.json` (`d-ea470a97d58e`) |
| Worker status | `dashboard/research_charts/user_data/hlm_worker/status.json` |

---

## 6. Target status

**`HLM_P1HFLG_REAL_HEDGE_PLACEMENT_VERIFIED_CHART_SYNC_ROOT_CAUSE`**

- **Verified:** First autonomous REAL hedge conditional placement for gen **g18** (order **`966494bb-1574-400e-82e8-06694f352b44`**, trigger **0.05424**, WS promotion + P1HFG dispatch).  
- **Root-caused (chart):** Dual SSOT (manual-sim `PREPARED_SIM` + preview `prepare_only` + `DRAFT` drawing) and **hedge not in `order_map`** after ambiguous confirm — UI/chart not authoritative for exchange state.  
- **No code / restart / exchange writes** performed in this phase.

---

## 7. Suggested fix directions (documentation only — not implemented)

1. On hedge submit ACK (even ambiguous), persist **`order_map[live_line_ref]`** from central `order_id` and bump drawing to **ACTIVE / exchange_order_id**.  
2. Clear or downgrade manual-sim **`PREPARED_SIM`** on REAL `real_start` / fill promotion.  
3. Flip preview `prepared_orders` / panel plan when lifecycle enters **`HEDGE_PENDING_TRIGGER`**.  
4. Drive hedge chart drag from **REAL bound overlay** (`hlm-exit` + order id), not raw `DRAFT` hline when session active.  
5. Optional: extend `line_submit` audit to include **`ret_code`** and top-level **`order_id`**.

Operator-only for next REAL START / any exchange mutation.