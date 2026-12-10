# HLM — Drawing vs Submit Price Integrity Report

**Checkpoint tag (on success):** `HLM_DRAWING_SUBMIT_PRICE_INTEGRITY_VERIFIED`  
**Baseline:** `HLM_REAL_START_INDEPENDENCE_VERIFIED` (`f51ecc410e3209fa890bd2c8f7b6a95bd7b86602`)  
**Acceptance artifact:** `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_DRAWING_SUBMIT_PRICE_INTEGRITY/price_integrity_acceptance.json`  
**Environment:** isolated fake exchange (`HLM_FORBID_LIVE_EXCHANGE_WRITES=1`) — no live Bybit writes

---

## 1. Original discrepancy (forensic evidence)

| Field | Value |
|-------|--------|
| Drawing ID | `d-d980477f653a` |
| Action | `hedge_close_25` (partial TP) |
| Role | LIVE preview / SIM hline → REAL partial TP |
| Chart price (bind) | **0.04938** (`preserve_chart_geometry_for_dual_price` @ 16:26:39 UTC) |
| Submitted / exchange trigger | **0.04920** (preview `trigger_price_exchange` @ 16:22:18 UTC) |
| Δ | ~0.365% |
| Session / order | REAL session post-hedge-fill; partial TP `e848d431-7c74-407c-afe7-b76d076ce81e` |

**Sources:** `HLM_POST_DEPLOY_REAL_INCIDENT_20261209/*`, register F15, trace `incident_snapshots_20261209T1632Z/trace_incident_window_parsed.json`.

**Semantic finding:** Both values referred to the same partial-TP intent, but **submit authority** used a **stale preview line** while the workspace drawing held newer geometry — not legitimate tick normalization.

---

## 2. Root cause (proven)

| # | Cause |
|---|--------|
| **A** | `process_p1hfg_tick` partial-TP path read `close_line.trigger_price_exchange` from frozen preview. |
| **B** | `build_action_lines_from_chart` / finalize @ 16:22:18 captured `0.04920352…` → `0.0492` before drawing showed **0.04938**. |
| **C** | `_sync_drawing_exchange_binding` **preserved** dual chart geometry (`preserve_chart_geometry_for_dual_price`) without refreshing submit authority. |

**First divergent transition:** partial-TP submit in `hlm_hedge_execution_v1.py` (preview `trigger_price_exchange` vs live `workspace.drawings` price).

---

## 3. Minimal correction

1. **`resolve_authoritative_action_line_trigger`** + **`apply_authoritative_trigger_to_action_line`** (`hlm_live_preview_sync_v1.py`) — tick-rounded **live chart drawing** is submit authority when `sim_drawing_id` resolves; trace `authoritative_price_from_chart` when preview stale.
2. **`_authoritative_trigger_for_line`** used for **hedge open**, **partial TP**, and **automatic re-hedge** submits (`hlm_hedge_execution_v1.py`, `hlm_live_rehedge_execution_v1.py`).
3. **Worker bridge** passes `get_workspace()` as `chart_session` into `process_p1hfg_tick`.

P5 dual-price **display** bind behavior unchanged for default incident replay; integrity E2E uses `HLM_E2E_PRICE_INTEGRITY_SUBMIT_ECHO=1` so fake exchange confirms submitted TP (no forced `0.04883` substitution during acceptance).

---

## 4. Price trace (after fix)

| Stage | Authority |
|-------|-----------|
| Chart drawing `d.price` | Operator / pointer |
| `resolve_authoritative_action_line_trigger` | `live_chart_drawing` (rounded) |
| Preview line (mutated) | Aligned before submit |
| `takeProfit` outbound POST | Same rounded price |
| Fake exchange ACK | Echo submitted (`HLM_E2E_PRICE_INTEGRITY_SUBMIT_ECHO`) |
| `order_map.confirmed_trigger_price` | Matches submitted |
| Overlay | Converges after amend |

---

## 5. Verification

| Gate | Evidence |
|------|----------|
| Unit | `test_hlm_drawing_submit_price_integrity_v1.py` — incident **0.04938** vs preview **0.0492**; partial TP prep `takeProfit` **0.04938** |
| Browser (×2) | `hlm_drawing_submit_price_integrity_browser_e2e.mjs` — TP @ **0.04938**, outgoing `trading_stop_posts`, worker submit, native amend, overlay convergence |
| Regression | **427 passed**, 13 deselected (`canonical_regression_bundle.txt`) |

---

## 6. Files changed

- `dashboard/research_charts/hlm_live_preview_sync_v1.py`
- `dashboard/research_charts/hlm_hedge_execution_v1.py`
- `dashboard/research_charts/hlm_live_rehedge_execution_v1.py`
- `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py`
- `dashboard/research_charts/tests/test_hlm_drawing_submit_price_integrity_v1.py`
- `dashboard/research_charts/scripts/hlm_p5_fake_exchange_v1.py` (integrity echo mode)
- `dashboard/research_charts/scripts/hlm_p5_production_chart_failure_harness_v1.py` (inspect payloads)
- `hedge_line_manager_v1/tools/hlm_drawing_submit_price_integrity_browser_e2e.mjs`
- `hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh`

---

## 7. Limitations

- Original production trace did not prove **0.04938** entered via a logged operator `drag_release`; root cause for **submit vs stale preview** is proven; visual **0.04938** origin remains classified as workspace vs client split in incident docs.
- Live Bybit not exercised; fake-exchange only.

---

## 8. Commit

**Commit:** `aacc5eba4747e029ab85013f8ec70728bef407e3`  
**Tag:** `HLM_DRAWING_SUBMIT_PRICE_INTEGRITY_VERIFIED`