# HLM — First complete REAL hedge execution cycle audit

**Target status:** `HLM_FIRST_COMPLETE_REAL_HEDGE_EXECUTION_CYCLE_AUDIT_COMPLETE`  
**Baseline tag:** `stable-hlm-trading-panel-realtime-browser-verified-20261205`  
**Setup:** `hlm-dogeusdt-baee881d-live` · **Symbol:** DOGEUSDT  
**Cycle window (UTC):** **2026-12-05 09:54:37 – 09:59:30**  
**MainPID:** **2756339** (dashboard.service since 2026-12-05 10:22:49 CET · **no restart** during audit)  
**Mode:** read-only · `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` · **0 exchange writes by Cursor**

**Artifacts**

| File | Role |
|------|------|
| `hedge_line_manager_v1/reports/live_audit_runtime_cols_v1/monitor_post_real_execution_verification_20261205T1003Z.txt` | Live monitor tee + cycle journal notes (`.log` on server, gitignored) |
| `hedge_line_manager_v1/reports/live_audit_runtime_cols_v1/cycle_raw_20261205T095437Z_audit_L281-L330.redacted.txt` | Slim audit lines **281–330** (full `.jsonl` on server) |
| `dashboard/research_charts/user_data/hlm_live_real_audit_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_audit.jsonl` | Full audit log (330 lines) |
| `dashboard/research_charts/user_data/hlm_entry_drag_audit_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_entry_drag_audit.jsonl` | Drag release rows |
| `.../backups/pre_flat_position_reconcile_*_real_exec.json.20261205T095929Z` | Session + lifecycle snapshot at flat reconcile |

---

## Executive summary

| Area | Verdict |
|------|---------|
| Long limit fill → auto hedge conditional create | **PASS** |
| Fill → hedge create latency (~7.0 s vs prior 10.2 s / 17.5 s) | **PASS** (improved) |
| Native hedge stop amends (5×, same order id) | **PASS** |
| Hedge line “not draggable ~2–3 min” | **NOT_OBSERVABLE** (server: first amend **~37 s** after hedge ACK; no failed hedge drags logged) |
| Auto partial TP after hedge fill | **PASS** (50% qty) |
| Orange partial-TP line drag vs Bybit | **BLOCKED** (by design; chart moved, exchange TP unchanged) |
| Bybit REST history (standalone readonly script) | **NOT_OBSERVABLE** (OM `_get` unavailable in audit shell; proofs use audit `exchange_confirm`) |

---

## Identifiers (this cycle)

| Role | Value |
|------|--------|
| Long entry | `5825fd10-0635-4db7-a7f6-4397e89cfc83` · link `h:bb600d70:2052b8d7:g23` |
| Long fill exec id (WS) | `4e40ccec-36dc-52f1-ade1-6b3f01b6a18a` |
| Hedge conditional | `9d60444f-140e-4b2b-9b64-74e09b0ba6a1` · link `h:bb600d70:929d07d9` |
| Hedge SIM / REAL drawing | `d-6b9d95c75afa` · `ll-654743eb16ca` |
| Partial TP plan line | `d-779b91ecd15c` · `ll-b79b47bac827` · `hedge_close_25` |
| REAL hedge overlay | `hlm-exit:hlm-dogeusdt-baee881d:hedge_open_real` |

---

## Chronological timeline (UTC)

| Time | Event | Writes | Status |
|------|--------|--------|--------|
| 09:22:59 | `hlm_real_drawing_ownership_released` (post UI-freeze SIM release) | 0 | baseline |
| 09:54:37 | `real_start_begin` | — | REAL START |
| 09:54:38 | `main_long_open` limit **0.04545** qty **400** | 1 | **PASS** |
| 09:54:38.523 | Bybit long `createdTime` | — | exchange |
| 09:55:07 – 09:56:16 | Four `live_real_entry_amend_drag` → **0.04548 … 0.04556** | 4×1 | **PASS** |
| 09:56:18.902 | Bybit long **fill** (`exec_time` / WS) | — | **PASS** |
| 09:56:19 | WS fill queued → worker `priority_ws_fill` | — | **PASS** |
| 09:56:25.850 | Hedge conditional **created** on Bybit (`createdTime`) | — | **PASS** |
| 09:56:26 | `line_submit` hedge_open_50 trigger **0.04501** qty **200** Untriggered | 1 | **PASS** |
| 09:56:26 | `hedge_binding` bound + `drawing_sync` metadata **0.04501** owner path REAL | — | **PASS** |
| 09:56:46 | `POST /api/research/drawings/event` **200** | ? | **NOT_OBSERVABLE** (no `entry_drag_release`) |
| 09:57:03 | **1st** `live_real_hedge_stop_amend` → **0.04534** (HTTP **6.84 s**) | 1 | **PASS** |
| 09:57:11 | Amend → **0.04497** | 1 | **PASS** |
| 09:57:21 | Amend → **0.04542** | 1 | **PASS** |
| 09:57:36 | Amend → **0.04547** | 1 | **PASS** |
| 09:57:49 | Amend → **0.0455** (final hedge trigger on exchange) | 1 | **PASS** |
| 09:58:32 | Worker tick `actual_exchange_writes=1` (partial TP dispatch) | 1 | **PASS** |
| 09:58:04 / 09:58:44 | `POST /api/research/drawings/event` (no `preview/drag`; no entry_drag row) | 0† | **BLOCKED** †chart/workspace |
| 09:59:29 | Flat reconcile · `hedge_lifecycle` archived **HEDGE_FILLED** | 0 | cycle end |

†No `actual_exchange_writes` in audit for these HTTP calls; journal shows **no** `POST /api/research/hlm/live/preview/drag` in the TP window.

---

## 2. Long fill → hedge create

| Field | Value | Evidence |
|-------|--------|----------|
| Entry type | **Limit** | `main_long_open` · preview `strategy.entry_type` |
| Long order id | `5825fd10-0635-4db7-a7f6-4397e89cfc83` | audit L282 |
| Fill time (exchange ms) | **1796464578902** → **09:56:18.902 UTC** | `autonomous_fill_timing` L303 `meta.exec_time` |
| Filled long qty | **400** (full limit leaves → fill) | order_params qty 400; session promotion |
| Last limit before fill | **0.04556** | last `entry_limit_amend_ok` L299 |
| Hedge setup trigger (prepared) | **0.04501** | `line_submit` `order_params.triggerPrice` L301 |
| Hedge create payload | Market sell stop, qty **200**, `triggerDirection` **2**, `triggerBy` LastPrice | L301 |
| Hedge order id | `9d60444f-140e-4b2b-9b64-74e09b0ba6a1` | L301 `exchange_confirm` |
| Bybit `triggerPrice` at create | **0.04501** | L301 row + `hedge_binding.trigger_price` |
| Exchange status at create | **Untriggered** | L301 |
| Hedge qty | **200** (= 50% of 400) | L301 |
| **Fill → hedge create** | **6948 ms** | `1796464585850 − 1796464578902` |

**Comparison (exchange ms delta, same setup family)**

| Cycle | Fill → hedge create |
|--------|---------------------|
| 2026-12-05 ~07:24 (limit, prior audit) | **~10.233 s** |
| 2026-12-05 market-entry incident | **~17.515 s** |
| **This cycle (limit, gen 23)** | **~6.948 s** |

**Worker phases (L303):** `queue_wait_ms` **170** · `setup_lock_hold_ms` **7099** · `worker_tick_done` span **4789 ms** after position confirm · `priority_ws_fill` + `promoted: true`.

---

## 3. Hedge line not draggable ~2–3 minutes

### Measured server-side “first successful hedge amend”

| Anchor | UTC | Δ from hedge Bybit ACK (09:56:25.850) |
|--------|-----|----------------------------------------|
| Hedge ACK / `line_submit` | 09:56:25.850 / 09:56:26 | 0 |
| Mystery `drawings/event` | 09:56:46 | **+20 s** |
| First audited `live_real_hedge_stop_amend` | 09:57:03 | **+37 s** |

### What completed before first amend

| Check | Result |
|-------|--------|
| Exchange ACK Untriggered | **PASS** L301 |
| Order map binding | **PASS** `hedge_binding.bound: true` |
| Drawing owner REAL + exchange metadata | **PASS** L301 `drawing_sync`; `drawings.json` `owner: HLM_REAL`, `hlm_exchange_order_id` |
| Draggable frontend audit (`overlay_draggable`) | **NOT_OBSERVABLE** (no hedge-specific frontend rows; only REAL **entry** start phases logged 09:54) |
| Failed hedge `entry_drag_release` before 09:57:03 | **NOT_OBSERVABLE** (zero rows) |
| `09:56:46` `drawings/event` | **NOT_OBSERVABLE** intent (200 OK, no drag audit; not correlated in JSONL) |

### Contention (supports slow first amend, not 2–3 min idle)

- Background `autonomous_fill_timing` ticks **09:56:30, 09:56:45, 09:57:02** each hold `serialized_setup` ~**4–6 s** (`setup_lock_hold_ms` up to **5811**).
- First amend HTTP wall clock **6834 ms**; journal **“Langsamer Request … 6.84s”** at 09:57:03.
- First amend timing row shows bogus `setup_lock_wait_ms` **5565710** → **monotonic clock artifact**; trust **journal wall** and hedge-create→amend **37 s** gap.

### Verdict vs user observation (“~2–3 min”)

- **Server cannot prove** a **120–180 s** draggable lockout: first **successful** native amend is **~37 s** after hedge exists on Bybit.
- Plausible partial explanation: user wait included **attempts not logged** (pre-release / wrong overlay / client binding `__HLM_REAL_HEDGE_*` not yet synced) — **NOT_OBSERVABLE**.
- **No evidence** of UNKNOWN hedge state, missing order map at create, or ownership stuck on `HLM_SIM` for **`d-6b9d95c75afa`** at bind time (**PASS** at 09:56:26).

---

## 4. REAL hedge amends (native trigger)

All via handler **`live_real_hedge_stop_amend`** → **`execute_hedge_native_trigger_amend`** (`adapter: native_trigger_amend`, **no** cancel/create duplicate).

| UTC | Old trigger | New (chart/box) | Confirmed exchange | HTTP wall (audit) | Writes |
|-----|-------------|-----------------|---------------------|-------------------|--------|
| 09:57:03 | 0.04501 | 0.04534 | 0.04534 | ~6834 ms | 1 |
| 09:57:11 | 0.04534 | 0.04497 | 0.04497 | ~1245 ms | 1 |
| 09:57:21 | 0.04497 | 0.04542 | 0.04542 | ~1262 ms | 1 |
| 09:57:36 | 0.04542 | 0.04547 | 0.04547 | ~1260 ms | 1 |
| 09:57:49 | 0.04547 | 0.04550 | 0.04550 | ~1241 ms | 1 |

| Check | Result |
|-------|--------|
| Order id stable | **PASS** — `9d60444f-140e-4b2b-9b64-74e09b0ba6a1` in `order_map` through backup |
| Qty stable | **PASS** — **200** throughout |
| Extra hedge `line_submit` / duplicate orders | **PASS** — only **one** create (L301); amends only |
| Cancel/replace fallback | **PASS** — native path `no_cr_fallback` policy on disk |
| Amend / cancel / create counts | **5 amends · 0 cancels · 0 creates** after initial hedge |

---

## 5. Hedge fill → automatic partial TP

| Field | Value | Evidence |
|-------|--------|----------|
| Hedge fill | Short **200** (full conditional) | pre-flat `hedge_lifecycle_p1hfg`: `HEDGE_FILLED`, `hedge_cum_filled_qty` **200** |
| Hedge fill instant (Bybit exec) | **NOT_OBSERVABLE** in JSONL | no dedicated fill row; between 09:57:49 and 09:58:32 |
| Planned TP price | **0.04419** | preview `action_lines` `ll-b79b47bac827` |
| TP payload shape | `POST /v5/position/trading-stop` Partial · `takeProfit` · `tpSize` | `hlm_hedge_execution_v1._first_partial_tp_prep` |
| TP qty | **100** | lifecycle `tp_submitted_qty` |
| % of hedge fill | **50%** | 100 / 200 · matches `first_hedge_partial_tp_qty` rule |
| Dispatch tick | **09:58:32** `autonomous_fill_timing` `actual_exchange_writes=1` | L323 |
| `tp_ack` / `tp_state` | **true** / **TP_ACTIVE** | backup lifecycle |
| Fill → TP create ms | **NOT_OBSERVABLE** | hedge fill time not in audit |

---

## 6. Orange partial-TP line drag (post fill)

**Policy:** `real_partial_tp_amend_blocked_no_safe_path` remains **BLOCKED** (P1HFL-E); **not enabled** in this audit.

| Check | Result |
|-------|--------|
| Handler for audited hedge drags | `live_real_hedge_stop_amend` only (red line) |
| TP drag HTTP | **09:58:04** and **09:58:44** `POST /api/research/drawings/event` **only** — **no** `preview/drag`, **no** `entry_drag_release` |
| Exchange write attempted | **NOT_OBSERVABLE** / effectively **0** (no audit writes; journal clean) |
| Chart price after drag | `drawings.json` `d-779b91ecd15c` **0.04538**, owner **HLM_SIM** |
| Preview / exchange TP | `trigger_price_exchange` still **0.04419** on `ll-b79b47bac827` |
| Box vs Bybit after drag | User report **matches** — chart/box can show dragged SIM line; **exchange partial TP unchanged** (**BLOCKED** amend) |

---

## 7. Scope / freeze

- **No** code, UI, worker, or restart changes performed.
- Partial TP **amend** remains **BLOCKED**; Close Rest / Re-Hedge / Combined BE remain out of scope.
- UI freeze baseline **unchanged**.

---

## Status

**`HLM_FIRST_COMPLETE_REAL_HEDGE_EXECUTION_CYCLE_AUDIT_COMPLETE`**