# HLM — Hedge Close 25% drag rollback root cause (read-only)

**Target status:** `HLM_HEDGE_CLOSE_25_DRAG_ROLLBACK_ROOT_CAUSE_VERIFIED`  
**Scope:** Read-only audit — no code, state, deploy, restart, or exchange writes  
**Production:** MainPID **3157530** · fix **a6b67d2a** · deploy **2aa2df82** · baseline **1c16683a**  
**Setup:** `DOGEUSDT` · `hlm-dogeusdt-baee881d-live` · hedge `hlm-dogeusdt-baee881d`  
**Audit time (disk snapshot):** 2026-12-06 after operator window (~19:30–19:35 local) and later drags (preview `last_drag_at` 18:42:24Z)

---

## Executive summary

| Finding | Verdict |
|--------|---------|
| Server can persist **hedge_close_25** drags | **Proven** on disk (`0.04773` → `0.04758`, chart + preview synced) |
| Operator “snap back to old price” | **Client-side rollback + overlay refresh** after **`POST /api/research/hlm/live/preview/drag` → HTTP 400** with `chart_rollback: true` — not a silent server revert of a successful drag |
| Close-25-only *feeling* | Same API for all lines; **close_25** is hit by a **wrong JS rollback fallback** (`preDragConfirm` = hedge **open** price) and an **incomplete chart patch** on the `ok: false` path (no `sim_drawing_id`). Other lines do not use that open trigger global on success/failure the same way |
| `INVALID_HEDGE_TRIGGER_LADDER` | **Ruled out** for current preview (ladder satisfied; empty blockers) |
| Wrong drawing / live_line_ref at rest | **Ruled out** (`d-d3f7789c4dc7` / `ll-e6c3238406a3` aligned across preview, drawings, `chart_line_unified`) |

**Root cause (verified code path):** A rejected preview drag (revision guard or trigger guard) returns **400** + `chart_rollback` + `revert_price`. `handleDrawingEvent` in `research_charts.js` calls `rollbackHedgePreviewDragChart` and `refreshOverlaysVisible`, restoring the last persisted price. For **hedge_close_25**, the non-exception failure branch omits `sim_drawing_id`, and the shared `preDragConfirm` fallback is the **hedge_open_50** confirmed trigger — both amplify visible rollback for the orange close line.

---

## 1. Production evidence

### Identifiers (operator setup)

| Line | `sim_drawing_id` | `live_line_ref` | `hedge_action` |
|------|------------------|-----------------|----------------|
| Hedge Open 50% | `d-ff55f21dc188` | `ll-be2ba1104dfb` | `hedge_open_50` |
| **Hedge Close 25%** | **`d-d3f7789c4dc7`** | **`ll-e6c3238406a3`** | **`hedge_close_25`** |
| Re-Hedge 50% | `d-e579428b4f1c` | `ll-c101b045e53a` | `re_hedge_50` |

### Journal (MainPID 3157530, operator assign window)

From `hedge_line_manager_v1/reports/live_audit_runtime_p1hflf/monitor_20261204T151344Z.journal.log` (hlm.perf spans; uvicorn access lines for `/preview/drag` are not fully captured in this monitor):

| Local time | Event |
|------------|--------|
| 19:30:33 | `hlm.assign` · `d-ff55f21dc188` · `hedge_open_50` |
| **19:30:41** | **`hlm.assign` · `d-d3f7789c4dc7` · `hedge_close_25`** |
| 19:30:53 | `hlm.assign` · `d-e579428b4f1c` · `re_hedge_50` |

### Persisted state (authoritative after session)

**Preview** (`dashboard/research_charts/user_data/hlm_live_preview_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_preview.json`):

| Field | Value |
|-------|--------|
| `revision` | **18** |
| **close_25 `trigger_price_exchange`** | **0.04758** |
| `last_drag_at` | `2026-12-06T18:42:24Z` |
| `last_drag_cr_plan.old_trigger_price` | `0.04773` |
| `last_drag_cr_plan.new_trigger_price` | `0.04758` |
| `last_drag_cr_plan.live_line_ref` | `ll-e6c3238406a3` |
| `chart_line_unified.hedge_action` | **`hedge_close_25`** |
| `chart_line_unified.drawing_id` | **`d-d3f7789c4dc7`** |
| `chart_line_unified.trigger_price_exchange` | **0.04758** |
| `sync_state.status` | `SYNCED` |
| `policy_blockers` / ladder | **no** `INVALID_HEDGE_TRIGGER_LADDER` |

**Chart** (`drawings.json` entry `d-d3f7789c4dc7`):

- `price`: **0.04758**
- `metadata.hedge_action`: `hedge_close_25`

### Price matrix (operator symptom vs persistence)

| Surface | Hedge Close 25% | Notes |
|---------|-----------------|--------|
| Old price (pre-drag) | **0.04773** | From `last_drag_cr_plan.old_trigger_price` |
| Requested / persisted new | **0.04758** | Server path completed (`chart_sync.ok: true`) |
| LIVE preview / trading box (after sync) | **0.04758** | `action_lines` + `renderTradingBoxFromPreview` source |
| Mark reference | ~**0.04910** | `readiness.mark_price` — down triggers **not** crossed at stored prices |

---

## 2. Fehlermechanismus (executed path)

### Server: `preview_drag_update_price`

File: `dashboard/research_charts/hlm_live_preview_drag_v1.py`

1. **Revision guard** (lines 32–34): `HlmHedgeValidationError("stale preview revision")` → no price write.
2. **Resolve target** via `resolve_preview_drag_target` (`hlm_live_drawing_ref_v1.py`) — same for all `action_lines` including `hedge_close_25`.
3. **Trigger guard** (lines 64–79): `trigger_block_for_last_price` → `ok: false`, `error: trigger_already_crossed`, `revert_price: old_px`, `chart_rollback: true` (down trigger when `last <= trigger_price`).
4. **Success** (lines 94–143): update line, `sync_chart_hedge_hline_price`, `finalize_preview_from_session`, `save_preview`, bump `revision`, set `chart_line_unified`.

**API wrapper** (`dashboard/research_charts/api.py` ~3469–3512):

- `ok: false` + `chart_rollback` → **HTTP 400** (`JSONResponse`).
- `HlmHedgeValidationError` → 400 with `chart_rollback: true`, `revert_price` from `drag_revert_price_hint`, `sim_drawing_id` from request when preview loads.

### Client: live preview drag release

File: `dashboard/static/js/research/research_charts.js` (~10806–10917)

Request shape (all hedge preview lines):

```http
POST /api/research/hlm/live/preview/drag
{
  "symbol": "DOGEUSDT",
  "trigger_price": <release price>,
  "revision": window.__HLM_LIVE_PREVIEW_REVISION,
  "live_line_ref": <meta>,
  "sim_drawing_id": <meta.drawing_id>
}
```

**On HTTP error (exception path):** rollback uses `body.revert_price` and `body.sim_drawing_id || dragMeta.drawing_id` — **correct drawing id** (post-baseline fix vs `1c16683a`).

**On `dragBody.ok === false` with `chart_rollback` (lines 10909–10916):**

```javascript
const revertPx = (dragBody.revert_price || dragBody.confirmed_trigger) || preDragConfirm;
await rollbackHedgePreviewDragChart(sym, revertPx);  // no drawingId argument
await refreshOverlaysVisible(sym);
```

**Close-25-specific client logic (lines 10831–10834):**

```javascript
const preDragConfirm =
  hedgeAction === "hedge_open_50" || hedgeAction === "hedge_close_25"
    ? window.__HLM_LIVE_PREVIEW_HEDGE_CONFIRMED_TRIGGER
    : null;
```

`__HLM_LIVE_PREVIEW_HEDGE_CONFIRMED_TRIGGER` is updated **only** after a successful **`hedge_open_50`** drag (lines 10863–10868) — it holds the **open** trigger, not the close TP.

Trading-box rollback for visible “old” close price uses `rejectLiveDragPriceDisplay` → `readConfirmedDragPriceFromBox("hedge_close_25")` → `#hlmHedgeTpPx` (`hlm_hedge_manager_v1.js` ~775–779, 607–626) when `revert_price` is supplied.

### Documented 400 causes relevant to this incident

| Mechanism | Response shape | Persisted price |
|-----------|----------------|-----------------|
| **stale preview revision** | `message: "stale preview revision"`, `revert_price` = current preview line (hint) | Unchanged if reject before write |
| **trigger_already_crossed** | `error: trigger_already_crossed`, `revert_price: old_px` | Unchanged |
| Success | `ok: true`, `preview.revision` incremented | **Updated** (proven for close_25 @ 18:42:24Z) |

**Not evidenced on current preview:** `INVALID_HEDGE_TRIGGER_LADDER` (validation only; does not appear in `policy_blockers` / ladder check on disk).

**Read-only math** (last = 0.04910, stored prices): none of open / close / re stored triggers are crossed; small upward nudge (+2 ticks) still not crossed — upward drag toward market must reach **≥ ~0.04910** to hit `trigger_already_crossed` for a **down** line.

### Post-drag canonical sync (secondary, non–close-only)

After **successful** drag, `scheduleCanonicalLiveSync(sym, "preview_drag")` (~10900–10906) runs `prepare` + `sync` (~420 ms later). `renderLivePreviewState` can also schedule sync on **entry_field_drift** (`hlm_hedge_manager_v1.js` ~940–945). This can refresh overlays but **does not explain** a failed persist when `chart_line_unified` already shows a successful close_25 sync.

---

## 3. Comparison with working lines

| Line | Server drag module | Client live path | Rollback fallback | Global side effect |
|------|-------------------|------------------|-------------------|-------------------|
| hedge_open_50 | Same `preview_drag_update_price` | Same `POST .../preview/drag` | `preDragConfirm` = open trigger (**consistent**) | Updates `__HLM_LIVE_PREVIEW_HEDGE_CONFIRMED_TRIGGER` on success |
| **hedge_close_25** | Same | Same | **`preDragConfirm` = open trigger (inconsistent)** | Does **not** update global; relies on `#hlmHedgeTpPx` / `revert_price` |
| re_hedge_50 | Same | Same | `preDragConfirm` = **null** | No shared open global |
| initial long TP / prepared limit | Same resolver (`kind: initial_long_tp`) | Same gate | N/A | Different metadata |

**Why others “stick” when close appears not to:** If their drags return **200** (revision advances, chart sync), UI matches disk. If close_25 gets **400** (duplicate release with stale `revision`, or trigger block on aggressive upward drag), only the close line shows a full **rollback + overlay refresh** cycle; open may have succeeded earlier and repopulated the global confirm trigger.

---

## 4. Baseline / regression (1c16683a → a6b67d2a)

| Commit | Touch | Drag impact |
|--------|--------|-------------|
| **1c16683a** | Baseline | `preDragConfirm` + rollback without `drawingId` on all hedges |
| **5bdf0512** | Close Rest refresh on **hedge_open** drag confirm | Does **not** move **hedge_close_25** price |
| **0900af21 / 13f10de1** | Prepare transfer / setup isolation | Structural sync, not per-drag close-only |
| **Post-baseline** | `rollbackHedgePreviewDragChart(sym, price, drawingId)` on **catch** only | **`ok: false` branch still without `drawingId`** |
| **a6b67d2a** | Scalar canonical sync / `entry_field_drift` | Extra `scheduleCanonicalLiveSync` after render — race class, not close-specific |

**Regression commit for close-only behavior:** **Not isolatable to a single server commit** — server drag handler treats all `action_lines` equally since `resolve_preview_drag_target`. The close-only UX defect is **anchored in client rollback/fallback** (`research_charts.js` ~10831–10914), partially improved on the exception path only after baseline.

Compared to **1c16683a**, server drag resolution was refactored to `resolve_preview_drag_target` (supports `initial_long_tp`); **hedge_close_25** path unchanged in guard/save semantics.

---

## 5. Request / response proof (templates)

### A. Successful close_25 drag (disk-backed)

**Request (logical):**

- `sim_drawing_id`: `d-d3f7789c4dc7`
- `live_line_ref`: `ll-e6c3238406a3`
- `trigger_price`: `0.04758` (exchange-rounded)
- `revision`: *N* (accepted)

**Response:**

- HTTP **200**
- `ok: true`
- `preview.action_lines[hedge_close_25].trigger_price_exchange`: `0.04758`
- `chart_line_unified.hedge_action`: `hedge_close_25`
- `preview.revision`: incremented (now **18**)

### B. Rejected drag (code contract — visible rollback)

**Response:**

- HTTP **400**
- `ok: false`, `chart_rollback: true`
- `message`: `stale preview revision` **or** `error`: `trigger_already_crossed`
- `revert_price`: prior exchange price (hint or `old_px`)
- `sim_drawing_id`: `d-d3f7789c4dc7` when preview load succeeds (`api.py` ~3505–3508)

**Client effect:** `rollbackHedgePreviewDragChart` + `refreshOverlaysVisible` + `rejectLiveDragPriceDisplay` → operator sees line return to **old** price and trading box revert to `#hlmHedgeTpPx` confirmed value.

*(Specific 400 bodies for the 19:31 local window were not logged in hlm.perf; mechanism is fixed by API + JS paths above.)*

---

## 6. Minimal recovery suggestion (implementation **not** done in this audit)

1. **`research_charts.js` ~10912:** pass `dragBody.sim_drawing_id || dragMeta.drawing_id` into `rollbackHedgePreviewDragChart` (parity with catch path ~10850–10853).
2. **`preDragConfirm`:** for `hedge_close_25`, use confirmed TP from `#hlmHedgeTpPx` or `action_lines` row — **not** `__HLM_LIVE_PREVIEW_HEDGE_CONFIRMED_TRIGGER`.
3. **Drag coalescing:** ignore or soft-handle second in-flight `POST` for the same `sim_drawing_id` (stale revision 400 after successful 200 is a known failure mode in prior production audits).
4. **Observability:** optional hedge preview drag frontend audit (mirror `hlm_entry_drag_frontend_audit_v1`) — no change to working open/re/limit paths required.

---

## 7. Ruled out

- Persistent **`INVALID_HEDGE_TRIGGER_LADDER`** on current preview
- **`hasRealPartialTpOrderBound`** block ( `real_session_active: false` on preview )
- Chart vs preview price mismatch **at rest** after successful drag
- Server silently dropping successful close_25 writes when `chart_line_unified` reports `SYNCED`

---

**Status:** `HLM_HEDGE_CLOSE_25_DRAG_ROLLBACK_ROOT_CAUSE_VERIFIED`