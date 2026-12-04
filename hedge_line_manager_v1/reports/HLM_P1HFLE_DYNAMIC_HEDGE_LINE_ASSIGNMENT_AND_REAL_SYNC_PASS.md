# HLM P1HFL-E — dynamic hedge line assign + REAL sync

**Status:** `HLM_P1HFLE_DYNAMIC_HEDGE_LINE_ASSIGNMENT_AND_REAL_SYNC_PASS` (partial TP exchange amend **BLOCKED**)  
**Base:** P1HFL-B `b2e3c957`, P1HFL-D `a5dfcac2`

## 1. Root cause — double hedge line assign

Optimistic horizontal lines use client-only `drawing_id` values (`d-opt-*`) before `POST /api/research/drawings/event` completes. Context-menu assign sent that ephemeral id to `POST /api/research/hlm/hedge/assign` → backend `drawing not found`. Second attempt succeeded after reconcile to the persisted server id.

## 2. Assignment fix

- **`research_charts.js`:** `awaitHlmAssignReady` waits for tool sync, resolves real `drawing_id` from overlay metadata / hit event, rejects `d-opt-*`.
- **`hlm_hedge_manager_v1.js`:** `handleAssign` awaits readiness, sends `overlay_id`, refreshes overlays after confirm.
- **`hlm_hedge_assign_resolve_v1.py` + `api.py`:** server-side overlay fallback; explicit error for optimistic ids.

## 3. Dynamic prepared / pending REAL lines

Unchanged engine: `preview_drag_update_price` + `FINALIZE_SYNC` for non-`real_session_active` (pending entry) — revision, chart sync, prepared plan rebuild, **0 exchange writes**. Worker reads latest `trigger_price_exchange` from preview on long fill.

## 4. REAL hedge conditional amend

Existing path preserved: `live_drag` → `execute_hedge_line_cr` → `run_hedge_line_cancel_replace_safe` (documented cancel/replace lifecycle, single write burst on release).

## 5. REAL partial TP on hedge_close_25 drag

**BLOCKED:** Active `hedge_lifecycle_p1hfg` partial TP (`tp_ack` / `TP_*`) blocks exchange amend via `execute_hedge_line_cr` with `real_partial_tp_amend_blocked_no_safe_path`. Canonical exit CR only supports `long_tp` / `short_sl` Full trading-stop shapes — not Partial `short_partial_tp` with preserved `tpSize`. UI must not claim exchange success for that case.

## 6. Regression

**139 passed** (118 legacy bundle + P1HFL-B + P1HFL-D + **6** P1HFL-E), guards: `HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`.

```bash
cd dashboard && PYTHONPATH=research_charts:.. HLM_AUDIT_READ_ONLY=1 HLM_FORBID_LIVE_EXCHANGE_WRITES=1 python3 -m pytest \
  research_charts/tests/test_hlm_p1hfj_worker_open_orders_v1.py \
  … (118 bundle from P1HFK doc) … \
  research_charts/tests/test_hlm_p1hflb_preview_ui_sync_v1.py \
  research_charts/tests/test_hlm_p1hfld_real_hedge_dispatch_v1.py \
  research_charts/tests/test_hlm_p1hfle_dynamic_hedge_assign_sync_v1.py -q
```

## 7. Deploy note

No production restart or exchange writes performed in this phase. Deploy jointly with P1HFL-B/D when approved.