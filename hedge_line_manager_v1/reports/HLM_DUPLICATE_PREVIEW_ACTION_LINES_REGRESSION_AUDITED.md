# HLM — Duplicate preview action lines regression — read-only audit

**Status:** `HLM_DUPLICATE_PREVIEW_ACTION_LINES_REGRESSION_AUDITED`  
**Date:** 2026-12-06 (UTC)  
**Operator window:** ~11:49–11:59 UTC (`12:49–12:58` server local journal)  
**Production:** MainPID `3072276` · deploy `c25c9d20` · fix under test `0900af21`  
**Scope:** read-only — no code/state/exchange/restart changes

---

## Executive summary

Browser failure is **not** explained by Initial Long TP writing `0.04452` into a hedge-open field on the server. Disk shows:

1. **Chart/preview split:** `drawings.json` has **3** DOGE hedge hlines (`hlm-doge-test`); LIVE preview `action_lines` has **4** rows including **ghost** `d-6b9d95c75afa` (canonical hedge open, **absent from chart**).
2. **Duplicate `hedge_open_50` / shared `live_line_ref`:** two preview rows share `ll-654743eb16ca` with different `sim_drawing_id` and prices (`0.04613` vs `0.04658`).
3. **Commit `0900af21` amplifies** a pre-existing **multi-hline chart** state (deploy backup: **7** DOGE hedge hlines — duplicate pairs per action for `hlm-dogeusdt-baee881d` vs `hlm-doge-test`) by **skipping rebind on drag** (`rebind_chart_lines=False`) while still running **`schedule_full_validate` → FULL finalize with rebind**, plus **`rebuild_order_preparation` on the mutated multi-row list**.
4. **SIM panel empty** is consistent: `list_hedge_lines` filters by registry setup `hlm-dogeusdt-baee881d`; visible chart lines are `hlm-doge-test` only. **`collect_sim_hlines` (preview rebind) does not filter** → preview binds to test lines while SIM UI shows none.
5. **Qty 400 vs 500:** disk sim lab `pending_entry.qty` = **400** at `11:58:28Z`; preview strategy **500** — overlay follows SIM bundle, not preview-only prepare patch.

**Verdict:** Regression is **caused by the `0900af21` prepared-drag integration path interacting with duplicate/orphan chart hlines and async FULL validate**, not by a single wrong line in `apply_initial_long_tp_drag_to_preview`. **Targeted revert** of `rebind_chart_lines=False` + post-drag `assess_preview_sync` without matching rebind—or restoration of synchronous rebind on drag—should be evaluated **before** further fixes.

---

## 1. Disk evidence (audit time)

### LIVE preview (`revision` 226)

| live_line_ref | sim_drawing_id | hedge_action | price |
|---------------|----------------|--------------|-------|
| ll-b79b47bac827 | d-214b875875b8 | hedge_close_25 | 0.04641 |
| ll-654743eb16ca | **d-6b9d95c75afa** | hedge_open_50 | 0.04613 |
| ll-654743eb16ca | d-b98842af708d | hedge_open_50 | 0.04658 |
| ll-91f75eacff0a | d-98f61b0686a0 | re_hedge_50 | 0.04617 |

- `strategy.initial_long_tp_price` = **0.04452** (unchanged on strategy field; **not** a hedge_open action_line price).
- `exchange_blockers`: `INVALID_HEDGE_TRIGGER_LADDER`
- `sync_state.status`: `SYNCED` (see §5 — misleading vs operator `PREVIEW_SIM_SYNC_STALE` during session).
- Ghost ID `d-6b9d95c75afa` **not** in current `drawings.json`.

### Chart (`drawings.json`)

| drawing_id | hedge_setup_id | action | price |
|------------|----------------|--------|-------|
| d-214b875875b8 | hlm-doge-test | hedge_close_25 | 0.04641 |
| d-b98842af708d | hlm-doge-test | hedge_open_50 | 0.04658 |
| d-98f61b0686a0 | hlm-doge-test | re_hedge_50 | 0.04617 |

No `initial_long_tp` hline on chart at audit (panel field comes from preview strategy only).

### Deploy backup comparison (`HLM_PREPARED_LIFECYCLE_SYNC_DEPLOY_20261206T1145Z`)

| | Preview lines | DOGE hedge hlines |
|--|---------------|-------------------|
| **At deploy** | **3** (canonical `baee881d` IDs) | **7** (duplicate per action: test + canonical) |
| **After acceptance** | **4** (ghost + duplicate open) | **3** (canonical removed; test lines remain) |

Canonical IDs at deploy: `d-779b91ecd15c`, `d-6b9d95c75afa`, `d-a08f046955cd`, `d-386e2576b5b1` (initial TP) — **gone from current chart**.

---

## 2. Operator symptoms mapped to evidence

| Symptom | Mechanism |
|---------|-----------|
| **6 → 5 action_lines** | FULL rebind from chart emitted one row per chart hline while drag path kept **stale rows** when `rebind_chart_lines=False`; count tracks duplicate chart hlines ± ghost rows. |
| **Hedge open chart 0.04658 vs box 0.04452** | Chart uses `d-b98842af708d`. Trading box `hlmHedgeOpenPx` uses `action_lines.find(hedge_open_50)` → **first** row (`0.04613` ghost) unless drag lock skips; **0.04452** matches `strategy.initial_long_tp_price` (operator may have read TP/strategy field; server does not store 0.04452 on any hedge_open action_line). |
| **Close rest 0.04599** | Consistent with **0.04613** hedge open × 0.3% offset, not 0.04658 → `(0.04658 → ~0.04644)`. Confirms stale open trigger used for close-rest preview. |
| **Long overlay 400** | SIM `pending_entry.qty` = 400 on disk; preview `planned_long_qty` = 500. |
| **SIM Aktionslinien empty** | `list_hedge_lines` hides `hlm-doge-test` lines when active setup is `hlm-dogeusdt-baee881d`. |
| **Initial TP missing in SIM lines** | Excluded from `action_lines` by design; no `initial_long_tp` hline on chart. |
| **stale preview revision** | Journal: burst of `preview/drag` 200/400, interleaved `preview/prepare`, `finalize=light`, `hlm.preview_synced` with `preview_drag` / `immediate` / `prepared_entry_drag` (revisions 217→226). |
| **F0F_REPEAT_PAIR_REQUIRED** | `compute_preview_blockers`: multiple `hedge_close_25` without `hlm_repeat_pair` on extras (duplicate partial rows). |
| **INVALID_HEDGE_TRIGGER_LADDER** | Multiple conflicting open/partial/re-hedge prices in the same preview doc. |

---

## 3. `0900af21` diff — regression-relevant mechanics

### 3.1 Prepared drag hot path (`hlm_live_preview_drag_v1.py`)

**Before:** `FINALIZE_SYNC` with default `rebind_chart_lines=True` → chart replaced `action_lines` on every drag.

**After:**

- In-place update of one `action_lines` row (or `strategy.initial_long_tp_price` for Initial TP).
- `finalize_preview_from_session(..., FINALIZE_SYNC, rebind_chart_lines=False)` — **no chart reconciliation on drag**.
- `apply_sync_state(assess_preview_sync(...))` on **unreconciled** list.
- `schedule_full_validate` → **async** `FINALIZE_FULL` with **default `rebind_chart_lines=True`**.

**Effect:** Drag persists a **partially edited** `action_lines` array, then async FULL runs `rebuild_order_preparation` **before** second rebind (`hlm_live_finalize_v1.py` lines 90–98). With **multiple chart hlines per action**, `build_action_lines_from_chart` emits **multiple rows** sharing the same `live_line_ref` via `_live_line_ref_for_action` (keyed only by `hedge_action`).

### 3.2 Initial Long TP path

- Does **not** append to `action_lines`.
- **Does** call `sync_chart_hedge_hline_price(session, drawing_id=initial_long_tp, ...)` — updates correct drawing only.
- **No server path** sets hedge_open price to `initial_long_tp_price`.

### 3.3 API / client rollback (`api.py`, `research_charts.js`)

- `drag_revert_price_hint` can resolve by `live_line_ref` → **first** matching row when duplicates share a ref.
- `rollbackHedgePreviewDragChart` also patches `realHedgeExitOverlayId` in addition to `sim_drawing_id` — can move **unrelated** overlay geometry on reject.
- On reject: `refreshOverlaysVisible` + optional `scheduleCanonicalLiveSync` → **additional FULL validate** cycles (revision contention).

### 3.4 `sync_sim_lab_pending_entry_from_strategy`

- Only patches existing `pending_entry`; does not create it.
- Explains **500 preview / 400 SIM** when SIM prepare was not aligned before live prepare patch.

---

## 4. Request timeline (PID 3072276, excerpt)

`recovery_checkpoints/HLM_DUPLICATE_PREVIEW_ACTION_LINES_AUDIT_20261206T1205Z/files/journal_excerpt_1249_1300.txt`

Pattern at ~12:50–12:58 server time:

1. `POST preview/drag` 200 → `finalize_mode: sync`, revision ++
2. `hlm.preview_synced` `reason: preview_drag` → **FULL** finalize (rebind + readiness)
3. `POST preview/prepare` 200
4. `hlm.preview_synced` `reason: immediate`
5. `POST preview/drag` 400 (stale revision)
6. `prepared_entry_drag` FULL sync
7. Multiple overlapping `preview_drag` / `prepare` / `immediate` through **revision 226**

**Requests that change action line count:** primarily **`rebind_preview_action_lines_from_chart`** inside **FULL** finalize (not the SYNC drag finalize when `rebind_chart_lines=False`). Count increases when `collect_sim_hlines` sees **more** hedge hlines than preview rows, or duplicates share refs and drag mutates only one row.

---

## 5. Why `assess_preview_sync` / UI disagree

`assess_preview_sync` skips per-row price compare when `sim_drawing_id` absent (`continue` at missing chart id) but should set `sim_drawing_id_absent_on_chart`. Persisted `sync_state` at rev 226 shows **SYNCED** with empty reasons — indicates assessment ran when **in-memory workspace** still contained ghost hlines, or STALE was cleared by a later FULL pass that did not remove ghost rows from preview.

Operator saw **PREVIEW_SIM_SYNC_STALE** during session — consistent with transient `sync_blockers_from_preview` when reasons were non-empty (`action_line_count_mismatch`, `sim_drawing_id_replaced_or_added`).

---

## 6. Test gap (`test_hlm_prepared_drawing_preview_lifecycle_sync_v1.py`)

| Production failure mode | Test setup |
|-------------------------|------------|
| 7 duplicate chart hlines (2× per action, mixed setup ids) | **4 clean** hlines, single `baee881d` registry |
| Browser `overlay_id` / `live_line_ref` vs `sim_drawing_id` mismatch | Direct `live_drag` / `preview_drag_update_price` with explicit `sim_drawing_id` |
| Concurrent `schedule_full_validate` + `prepare` + `finalize=light` polling | Single-threaded sequential API calls |
| `hlm-doge-test` vs `baee881d` SIM list filter | Not modeled |
| Ghost row after canonical hline removed | Not modeled |
| `rollbackHedgePreviewDragChart` + `scheduleCanonicalLiveSync` | Not exercised |

Tests prove **happy-path** initial TP + flat-cycle drags; they **do not** reproduce **multi-hline chart pollution + async FULL validate + rebind disabled on drag**.

---

## 7. Revert / fix direction (audit only — not implemented)

Per user constraint: **no code changes in this audit**.

| Option | Rationale |
|--------|-----------|
| **A. Revert `rebind_chart_lines=False` on prepared drag** | Restores synchronous chart→preview reconciliation on drag (pre-0900af21). Still creates multi-rows if chart has duplicates, but avoids ghost + async split. |
| **B. Revert async-only pattern** | Keep drag rebind OR block `schedule_full_validate` until drag transaction completes. |
| **C. Chart hygiene** (operator, later) | Remove duplicate `hlm-doge-test` hlines; restore single canonical `baee881d` set — **not** done in this audit. |

**Do not** “fix” with blind dedupe by `hedge_action` only (would break legitimate F0F repeat pairs).

---

## 8. Artifacts

| Path | Content |
|------|---------|
| `recovery_checkpoints/HLM_DUPLICATE_PREVIEW_ACTION_LINES_AUDIT_20261206T1205Z/files/preview_snapshot_rev226.json` | LIVE preview at audit |
| `.../drawings_snapshot.json` | Chart state |
| `.../sim_lab_bundle.json` | SIM qty 400 |
| `.../journal_excerpt_1249_1300.txt` | Request chronology |
| Deploy backup preview | 3 lines @ rev 216 — `HLM_PREPARED_LIFECYCLE_SYNC_DEPLOY_20261206T1145Z` |

---

## 9. Related reports

- Fix: `HLM_PREPARED_DRAWING_PREVIEW_LIFECYCLE_SYNC_FIXED.md` (`0900af21`)
- Deploy: `HLM_PREPARED_DRAWING_PREVIEW_LIFECYCLE_SYNC_DEPLOYED_READY.md` (`c25c9d20`)
- Prior audit: `HLM_PREVIEW_LINE_NOT_FOUND_AFTER_REAL_CYCLE_AUDITED.md` (`bf07b8e1`)