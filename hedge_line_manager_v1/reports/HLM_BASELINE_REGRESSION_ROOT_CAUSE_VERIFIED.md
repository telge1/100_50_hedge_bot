# HLM — Baseline regression audit (Prepare / Transfer / Rebind)

**Status:** `HLM_BASELINE_REGRESSION_ROOT_CAUSE_VERIFIED`  
**Date:** 2026-12-06 (UTC)  
**Binding baseline:** tag `stable-hlm-real-execution-lifecycle-20261205` · commit `1c16683a`  
**Current production code:** `824b79c9` (deploy MainPID **3123776**)  
**Scope:** read-only audit — **no code changes, deploy, restart, or exchange writes**

---

## Executive summary

The Dec 6 operator workflow (**RESET → PREPARE LONG (no hedge lines) → assign new lines → expect full hedge**) leaves production LIVE preview in an **incoherent but “SYNCED”** state:

| Surface | Evidence (audit time) |
|---------|----------------------|
| Chart `drawings.json` | **3** hedge hlines (`hedge_open_50`, `hedge_close_25`, `re_hedge_50`) for `hlm-dogeusdt-baee881d` |
| Disk preview `…/DOGEUSDT_hlm-dogeusdt-baee881d-live_preview.json` | `preparation_mode`: **`entry_only`** · `action_lines`: **0** · `revision`: **11** · `sync_state.status`: **`SYNCED`** |

This matches journal evidence from the operator window (~17:17–17:19 server local): `sim/entry/prepare` → `live/preview/prepare` → three `hedge/assign` + `chart_assign` syncs (revision 7→9→11) while preview never retains hedge `action_lines`.

**Primary structural regression (Dec 6):** commit **`d8ab3c6f`** introduced the **`live_prepare` patch short-circuit** (`existing && !force_refresh`) plus UI **`force_refresh: false`**, so structural setup changes no longer **always** run `prepare_live_preview()` (SIM→LIVE transfer). That path was **unconditional at baseline `1c16683a`**.

**Primary wipe mechanism (latent before baseline, exposed by new workflow):** `rebind_preview_action_lines_from_chart()` **clears** `action_lines` when `is_entry_only_preview()` is true. It runs at the start of **`finalize_preview_from_session` (SYNC and FULL)**. `merge_drawing_assign_into_preview()` adds a line, then calls **FINALIZE_SYNC** → rebind **strips** the line(s) before async **FULL** validate runs. `assess_preview_sync()` then reports **SYNCED** for entry-only with empty `action_lines` even when the chart has hedge hlines.

**Symptom fix `824b79c9`** (SIM `entry/prepare` for empty PREPARE LONG) **does not restore** the baseline transfer; it compounds the split by posting **`live/preview/prepare` with `force_refresh: false`** only.

**Verdict:** Regression is **not** a single UI bug; it is a **path-composition** failure between **entry-only prepare**, **patch prepare (`d8ab3c6f`)**, **assign merge**, and **entry-only rebind**. Recovery must **restore full transfer + mode transition** for structural events while **keeping** the qty/price patch path where proven.

---

## 1. Baseline vs current — canonical `live_prepare`

### Baseline `1c16683a`

```text
live_prepare → prepare_live_preview(session, body)   # always first
            → apply_prepare_strategy_to_preview
            → rebind_preview_action_lines_from_chart
            → finalize + save when idempotent | strategy | lines changed
```

`buildLivePreparePayload` had **no** `force_refresh: false`.

### Current `824b79c9`

```text
live_prepare → if existing && !force_full:
                 patch strategy + rebind only; return _live_prepare_out   # NO transfer
             → else prepare_live_preview(...)
```

`buildLivePreparePayload` always sets **`force_refresh: false`** (`hlm_hedge_manager_v1.js`).

**Introducing commit:** `d8ab3c6f` — *“Restore canonical entry qty sync…”* (documented intent: qty patch without full SIM transfer).  
**Not in baseline range:** `1c16683a..824b79c9` has **27** commits; the patch gate is the **first semantic break** from baseline prepare semantics.

---

## 2. Entry-only rebind guard (baseline already present)

`rebind_preview_action_lines_from_chart` at **`1c16683a` and HEAD**:

- If `is_entry_only_preview(preview)`:
  - If `action_lines` non-empty → **clear to `[]`**, bump revision, rebuild `order_plan` entry-only.
  - If already empty → **return false** (does **not** import chart hlines).

`is_entry_only_preview` is driven by `strategy.preparation_mode` (P1H-C, pre-baseline).

**Implication at baseline:** same guard existed; baseline operators typically ran **full transfer** while chart already had lines (or re-prepare after lines), so `preparation_mode` became **`full_hedge`** before rebind mattered. Dec 6 compact flow **prepares entry first without lines**, locking **`entry_only`** on disk.

---

## 3. Assign path vs rebind — production-proven failure chain

### Code path (`hlm_live_real_chart_sync_v1.py`)

1. `merge_drawing_assign_into_preview` → `add_preview_line_from_chart` (adds to `action_lines`).
2. `finalize_preview_from_session(..., FINALIZE_SYNC)` → **rebind** (default `rebind_chart_lines=True`) → **entry-only clears lines**.
3. `save_preview`, then `schedule_full_validate` → **FINALIZE_FULL** → **rebind again** (still entry-only → still empty).

### Journal (operator, MainPID 3123776, read-only)

| Time (local) | Request / span |
|--------------|----------------|
| 17:17:52 | `POST …/sim/entry/prepare` 200 |
| 17:17:56 | `POST …/live/preview/prepare` 200 · `hlm.finalize` full · `preview_revision` 4 |
| 17:18:41–42 | `POST …/live/preview/drag` **400** (hedge drag while still entry-only / no lines) |
| 17:18:45–14 | Three `hedge/assign` 200 + `chart_assign` · `hlm.preview_synced` · revisions **7, 9, 11** |

### Disk after session

- Preview: **`entry_only`**, **`action_lines: []`**, **`SYNCED`**.
- Chart: **3** assigned hedge lines for canonical setup.

**Conclusion:** Assign **did run**; preview **does not retain** hedge lines because **finalize+rebind entry-only guard erases merge results** and **`preparation_mode` is never promoted** on assign.

---

## 4. Frontend prepare / sync (Dec 6 commits)

| Commit | Change | Baseline impact |
|--------|--------|-----------------|
| **`d8ab3c6f`** | `force_refresh: false` + `live_prepare` patch branch | Breaks unconditional transfer |
| **`9741ee45` / `27380847`** | Close Rest offset + trigger preview | Orthogonal; keep |
| **`0900af21` / `13f10de1`** | Prepared drag lifecycle + canonical setup isolation on `collect_sim_hlines` | Isolation **correct**; rebind must use active setup |
| **`115cf664` / `94670a34`** | Safe RESET + compact `#hlmTradePrepareLong` | Enables **empty-chart prepare** operator order |
| **`94670a34`** | `runOperatorLivePrepareLong` → `runCanonicalLiveSync` (prepare+sync) | Required hedge lines for sync validation |
| **`824b79c9`** | `runOperatorLivePrepareLong` → SIM prepare + `live/preview/prepare` (patch) **without** sync | Fixes empty overlay; **leaves entry_only + patch path** |

`runCanonicalLiveSync` (still used on field debounce) posts **prepare + sync** with **`force_refresh: false`** → still patch-first when preview exists.

---

## 5. Operator flow — yesterday (baseline) vs today

| Step | Baseline `1c16683a` (typical) | Today `824b79c9` (compact panel) |
|------|-------------------------------|----------------------------------|
| RESET | Manual / rare | **SAFE RESET** (`115cf664`) |
| PREPARE entry | Manual SIM lab + LIVE takeover; **`live_prepare` → full transfer** | **PREPARE LONG** → SIM + **patch** `live_prepare` |
| Chart lines | Often drawn **before** LIVE preview | **After** entry prepare (by design) |
| Assign | Merge line + finalize | Same merge |
| Mode | Transfer sets `preparation_mode` from chart count | Stays **`entry_only`** until patch sees lines on **prepare** (not assign) |
| Rebind | `full_hedge` → import hlines | **`entry_only` → clear lines** on finalize |
| Full hedge / START | Validation after lines + transfer | **Blocked / hollow preview** (0 `action_lines`, UI may still show chart) |
| Reload | Transfer-backed preview | **entry_only + empty lines** persist |

**Isolated regression tests** cover **qty patch** (`test_hlm_prepare_entry_qty_sync_v1.py`) and **empty PREPARE LONG overlay** (`test_hlm_prepare_long_from_empty_setup_v1.py`); **none** assert the full operator chain **RESET → prepare w/o lines → assign 3 → `action_lines` ≥ 3 → drag → reload** against baseline semantics.

---

## 6. Regression commit attribution

| Rank | Commit | Role |
|------|--------|------|
| **1 (structural)** | **`d8ab3c6f`** | Patch-only `live_prepare` + `force_refresh: false` — diverges from baseline transfer-first |
| **2 (workflow)** | **`94670a34` / `115cf664`** | Operator order prepares entry **without** hedge lines (valid UX, needs mode/transfer rules) |
| **3 (symptom)** | **`824b79c9`** | SIM-first PREPARE LONG without `force_refresh: true` on structural transition |
| Latent | P1H-C `60459e73` | `is_entry_only` rebind clear — **unsafe** combined with assign+finalize (present at baseline) |
| Related | `0900af21` | Prepared-drag async FULL validate — separate duplicate-line class (`HLM_DUPLICATE_PREVIEW_ACTION_LINES_REGRESSION_AUDITED.md`) |

**Not root cause:** Hedge cancel confirm (`c561deab`), Close Rest, Dynamic Re-Hedge, native amend gates (unchanged intent).

---

## 7. Minimal recovery proposal (no implementation in this audit)

Goal: **baseline semantics for structural changes**; **keep `d8ab3c6f` patch** for pure qty/limit/offset edits when already `full_hedge` and synced.

### A. `live_prepare` (server)

1. **Always** call `prepare_live_preview()` when any of:
   - no existing preview;
   - `force_refresh is True`;
   - `preparation_mode == entry_only` **and** `chart_hedge_line_count > 0` (transition to full hedge);
   - after **safe reset** tombstone / first prepare post-reset (explicit body flag or missing preview).
2. **Patch branch** only when existing preview, `force_refresh: false`, and **not** in the transition cases above.

### B. `rebind_preview_action_lines_from_chart`

1. On assign/finalize: if chart has active-setup hedge hlines, **promote** `preparation_mode` to `full_hedge` **before** rebind, **or** skip the “clear action_lines” branch when chart count > 0.
2. Do **not** clear merge-added lines in `FINALIZE_SYNC` for entry-only when chart lines exist.

### C. Frontend

1. `buildLivePreparePayload`: set **`force_refresh: true`** for operator **PREPARE LONG** after RESET / when no hedge lines yet; keep **`false`** for debounced qty/limit-only sync.
2. `runOperatorLivePrepareLong`: after SIM prepare, LIVE prepare with **structural** flag (or force refresh) — optional **`preview/sync`** only when validation should run (do not replace transfer).
3. **Assign hook:** after successful assign, trigger **one structural prepare** or server-side mode promotion (minimal: fix server assign/finalize).

### D. Verification (before deploy)

1. New isolated E2E: **RESET → PREPARE (no lines) → assign open/tp/re → assert `action_lines` count + `preparation_mode=full_hedge` → drag → reload**.
2. Re-run **`test_hlm_prepare_entry_qty_sync_v1`** (400→500 patch still passes).
3. Re-run regression bundle **244 / 12**.

---

## 8. Binding rule going forward

**`1c16683a` / `stable-hlm-real-execution-lifecycle-20261205`** is the reference for any change touching **prepare, transfer, rebind, assign sync, or entry-field LIVE sync**. New optimizations (patch path, SIM-first UI) require an **explicit structural vs scalar** split and an operator-chain test, not API-only tests.

---

## References

- `HLM_ENTRY_QTY_SYNC_REGRESSION_ROOT_CAUSE.md` (`d8ab3c6f` rationale)
- `HLM_PREPARE_LONG_FROM_EMPTY_SETUP_FIXED.md` (`824b79c9` symptom scope)
- `HLM_DUPLICATE_PREVIEW_ACTION_LINES_REGRESSION_AUDITED.md` (related async validate / drag)
- Production preview path: `dashboard/research_charts/user_data/hlm_live_preview_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_preview.json`
- Checkpoint deploy: `824b79c9` / MainPID **3123776** — journal window 2026-12-06 ~17:17–17:19