# HLM P1H-D — REAL Pending Entry Chart Drag

**Production baseline (pre-P1H-D deploy):** `60459e73` (`HLM_P1HC_INDEPENDENT_REAL_ENTRY_PREPARATION_PASS`)  
**Dashboard PID (operator):** `2422043`  
**Target status:** `HLM_P1HD_REAL_PENDING_ENTRY_CHART_DRAG_PASS`  
**Exchange writes by Cursor:** none (read-only audit + code/tests only)

## 1. Read-only production audit (DOGEUSDT · `hlm-dogeusdt-baee881d-live`)

Source: `dashboard/research_charts/user_data/hlm_live_real_exec_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json` (disk snapshot during fix work).

| Field | Value |
|--------|--------|
| `orderId` (persisted) | **""** (empty — binding gap) |
| `orderLinkId` | `h:bb600d70:41ac8c3e:g2` (generation 2, matches P1H-C START) |
| `price` (session `entry_limit_price_exchange`) | `0.05416` (stale vs operator rev-17 order if price differed) |
| `qty` (preview / operator) | **200 DOGE** (browser test) |
| `leavesQty` | not in session until open-order bind |
| `orderStatus` | not in session until open-order bind |
| `entry_submit_status` | `EXCHANGE_ACCEPTED` |
| `pending_entry_session_active` | **true** |
| `real_session_active` | **false** |
| `order_map.live-entry` | `{ order_id: "", order_link_id: "h:bb600d70:41ac8c3e:g2" }` |
| Symbol guard | Writer path via `ensure_symbol_guard_env_defaults()` on REAL START; pending ownership does not release guard until terminal reconcile (unchanged P1G-C semantics) |

**Reconcile check:** Pending session + link id **persisted** after START. **`order_id` not reconciled** on disk at audit time → amend preflight and overlay metadata could not bind to exchange row.

**Bybit readonly (Cursor shell, same host):** `fetch_open_orders('DOGEUSDT')` → `ok: true`, **0 rows**. `resolve_entry_open_order(...)` → **null**. This environment did not see the operator’s open limit (key/account/subaccount mismatch vs browser session is possible). **Operator order was not modified or cancelled.**

**Prior terminal entry (archived):** `order_id` `71a51520-dff7-4cc4-8615-69e5b7d10de7`, link `h:bb600d70:6b6742d2`, cancelled — not the active g2 link.

## 2. Chart overlay execution trace

| Step | Pre-fix (60459e73) | Post-fix (this commit) |
|------|--------------------|-------------------------|
| Bybit open order → HLM readonly | FAIL/unclear (empty in agent readonly; user had order) | PASS when readonly returns row; bind via `sync_pending_entry_order_binding` |
| Session pending + `order_map` | PASS (link); **FAIL** (`order_id` empty) | PASS + bind fills `order_id`/price/qty |
| `hlm_live_entry_overlay_v1.build_real_limit_entry_overlay` | FAIL likely (no bind, stale `0.05416`, no refresh) | PASS (`pending_entry` metadata, strategy fallback price, sync on append) |
| Overlay API / `append_real_limit_entry_overlay` | NOT_REACHED or stale | PASS (readonly fetch + sync before build) |
| `chart.js` `long_limit_real` hit/drag | PASS (code) | PASS |
| Requires `real_session_active` for drag | PASS (amend allows pending) | PASS |
| Entry-only | PASS (P1H-C) | PASS |
| `live_real_entry_amend` → amend | **FAIL** without `order_id` | PASS after bind |
| Panel: pending UI / pos source | FAIL (`SIMULATION`, snapshot inactive) | PASS via `apply_real_pending_entry_to_status` + JS |
| Overlay refresh after START | FAIL | PASS (`refreshRealState` + `__researchRefreshOverlays`) |
| `ensureRealPoll` during pending | FAIL (real_session only) | PASS (`__HLM_PENDING_ENTRY_SESSION`) |
| Duplicate START | partial | PASS (`PENDING_ENTRY_SESSION_ACTIVE` blocker) |

## 3. Root cause (integration)

1. **Exchange accept without durable `orderId`** on session when confirm payload omitted id (link-only map).
2. **No read-only reconcile** on overlay compose / `hlm_status` / `live/real/state` while `pending_entry_session_active` && `real_session_active=false`.
3. **Frontend poll + overlay refresh** gated on full REAL session → pending entry invisible/non-draggable in practice.
4. **Panel** continued to show manual-lab SIM snapshot despite pending REAL entry.

## 4. Fix summary

| Area | Change |
|------|--------|
| `hlm_live_pending_entry_v1.py` | `sync_pending_entry_order_binding`, `pending_entry_display_payload`, `apply_real_pending_entry_to_status`, `reconcile_pending_entry_session` |
| `hlm_live_entry_overlay_v1.py` | Sync before overlay; limit fallback from preview when pending |
| `hlm_live_service_v1.py` | `live_real_state` bind/display/reconcile; amend ownership = pending **or** real; START validation blocker |
| `hlm_live_real_session_v1.py` | Persist limit price on pending; post-START sync |
| `hlm_hedge_service_v1.py` | Merge pending display into `hlm_status` |
| `hlm_hedge_manager_v1.js` | `renderPendingRealEntry`, poll on pending, overlay refresh after START, panel pos/snapshot |

**Desired behavior:** Confirmed open HLM-managed limit entry is draggable on **pending ownership** alone; drag is local until pointer-up → single `live_real_entry_amend` → `CentralOrderOperations.amend_order` (price only).

## 5. Tests (pytest)

| Suite | Result |
|-------|--------|
| `test_hlm_p1hd_pending_entry_chart_drag_v1.py` | **4 passed** |
| `test_hlm_p1h_entry_amend_v1.py` | **passed** (included in 13-run) |
| `test_hlm_p1hc_entry_only_preparation_v1.py` | **passed** |
| `test_hlm_p1hb_real_entry_preparation_sync_v1.py` | **8 passed** |

**Not run in CI here:** live browser drag with intercepted exchange transport (operator post-deploy).

## 6. Deploy

- **Dashboard not restarted** in this step (operator constraint).
- After approval: `systemctl --user restart dashboard.service`, re-open DOGE chart, confirm green `LONG LIMIT` line, drag → **one** amend, panel `REAL PENDING ENTRY` / `EXCHANGE_PENDING_ENTRY`.

## 7. Browser verification checklist (operator)

- [ ] Entry-only, no SIM fill — pending line visible
- [ ] Full hedge — pending line still visible if entry open
- [ ] `real_session_active=false`, pending true — drag works
- [ ] Reload + timeframe change — line restored via bind
- [ ] Drag: no network until release; release → single amend; same `orderId`; qty unchanged
- [ ] START blocked while pending (`PENDING_ENTRY_SESSION_ACTIVE`)
- [ ] Fill during drag / unknown / terminal cancel paths unchanged (P1H-A regression)

## 8. Recovery artifact

- **Git tag:** `HLM_P1HD_REAL_PENDING_ENTRY_CHART_DRAG_PASS` (on fix commit)
- **Pre-deploy code:** `60459e73`
- **Operator REAL order:** do not amend/cancel until browser verify intentional