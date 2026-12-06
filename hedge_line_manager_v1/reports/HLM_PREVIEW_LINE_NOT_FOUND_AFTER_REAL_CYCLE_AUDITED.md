# HLM — Preview line not found after REAL cycle g26 — read-only audit

**Status:** `HLM_PREVIEW_LINE_NOT_FOUND_AFTER_REAL_CYCLE_AUDITED`  
**Date:** 2026-12-06 (UTC)  
**Operator window:** ~11:28–11:29 UTC (journal-aligned)  
**Production:** MainPID `3064596` · code `0c66dbaa` (fix `c561deab`)  
**Scope:** read-only — no code/state/exchange/restart changes

---

## Executive summary

After g26 flat reconcile, **LIVE preview action-line prices for `hedge_open_50` and `re_hedge_50` remained locked at the g26 exchange trigger `0.04613`**, while `hedge_close_25` moved to `0.04639`. With `partial_tp` **above** stale `hedge_open` on preview, **`INVALID_HEDGE_TRIGGER_LADDER` is correct** (not a false positive). UI **„preview line not found“** is **`resolve_preview_line`** failing for **`initial_long_tp`** (`d-386e2576b5b1`), which is **excluded from `action_lines` by design** (`5bdf0512`). **`rebind_preview_action_lines_from_chart` does not run on flat alone**; chart ↔ preview fingerprints for the three action lines still **match** (`sync_state.status: SYNCED`), so sync UI can show „Synchronisiert“ while **exchange blockers** block START.

**Operator-reported chart prices `0.04662` / `0.047201` are not present in persisted `drawings.json` at audit time** (see §2); overlay/long-limit qty **400** matches **SIM lab `pending_entry`**, not preview `planned_long_qty` **500**.

---

## 1. Drawing IDs and action kinds (persisted server state)

| drawing_id | hedge_action | owner | price (drawings.json) | in preview `action_lines` |
|------------|--------------|-------|-------------------------|---------------------------|
| `d-779b91ecd15c` | `hedge_close_25` | `HLM_SIM` | **0.04639** | yes → `ll-b79b47bac827` |
| `d-6b9d95c75afa` | `hedge_open_50` | `HLM_SIM` | **0.04613** | yes → `ll-654743eb16ca` |
| `d-a08f046955cd` | `re_hedge_50` | `HLM_SIM` | **0.04613** | yes → `ll-91f75eacff0a` |
| `d-386e2576b5b1` | `initial_long_tp` | `HLM_SIM` | **~0.04452** | **no** (strategy field only) |

Preview `strategy`: `planned_long_qty` **500**, `limit_price` **0.04674**, `initial_long_tp_price` **0.04452**, `close_rest_offset_pct` **0.3**.

---

## 2. Operator chart vs disk (evidence)

| Field | Operator report (chart) | Persisted audit |
|-------|---------------------------|-----------------|
| Hedge Open | 0.04662 | **0.04613** (`drawings.json`, preview) |
| Initial Long TP | 0.047201 | **~0.04452** (drawing + `strategy.initial_long_tp_price`) |
| Long overlay qty | 400 | SIM lab `pending_entry.qty` **400**; preview **500** |
| Partial TP | 0.04639 | **matches** |
| Re-Hedge | 0.04613 (preview) / 0.04613 chart disk | **matches preview** |

No `0.04662` or `0.047201` strings in `user_data/` at audit. Observed **client drag display / failed `preview/drag`** may show target prices not yet persisted; server truth above.

---

## 3. Why `preview line not found`?

**Code path:** `hlm_live_preview_drag_v1.preview_drag_update_price` → `hlm_live_drawing_ref_v1.resolve_preview_line` → raises `HlmHedgeValidationError("preview line not found")` when `sim_drawing_id` is absent from `preview.action_lines` index.

**Reproduced (read-only):**

- `d-386e2576b5b1` (`initial_long_tp`) → **FAIL** `preview line not found`
- `d-6b9d95c75afa`, `d-a08f046955cd`, `d-779b91ecd15c` → **OK**

**Journal:** `POST …/hlm/live/preview/drag` **400** at `2026-12-06T11:28:10Z` (among successful drags 11:28:01–11:28:22). UI: `rejectLiveDragPriceDisplay` → **„Nicht synchron“** + error text (`hlm_hedge_manager_v1.js`).

**Design:** `PREVIEW_ACTION_LINE_EXCLUDED_ACTIONS = {initial_long_tp}` (`hlm_live_preview_sync_v1.py`, `5bdf0512`). Initial TP lives on **`strategy.initial_long_tp_price`**, not in `action_lines`; unified `preview/drag` **cannot resolve** that drawing id.

---

## 4. Why Hedge Open and Re-Hedge share preview price `0.04613`?

| Time | Event |
|------|--------|
| g26 10:36:16 | Hedge create **triggerPrice 0.04613** (`line_submit` audit) |
| g26 10:37:41 | Flat reconcile + ownership release **hedge_open** drawing @ **0.04613** |
| 11:28:53 | Last successful `preview/drag` on **re_hedge** unified chart to **0.04613** (`last_drag_at`, `chart_line_unified.drawing_id: d-a08f046955cd`) |

`hedge_open_50` preview line **never updated** off g26 trigger on disk; **re_hedge** drag converged to the same exchange-rounded price. Chart hlines for both remain **0.04613** on server → rebind sees **no fingerprint change**.

---

## 5. Ownership release after g26

**Audit JSONL `2026-12-06T10:37:41Z`:**

- `entry_position_flat_reconciled` — g26 entry mapping removed, `ENTRY_POSITION_FLAT_RECONCILED` on disk session
- `hlm_real_drawing_ownership_released` — **`d-6b9d95c75afa`** only → `HLM_SIM` @ **0.04613**

**Not evidenced:** release of `d-a08f046955cd` at g26 flat (re_hedge stayed `HLM_SIM` at 0.04613). Flat path clears preview line **exchange_*** fields (`hlm_live_flat_position_reconcile_v1.py`) but **does not rebind trigger prices** from chart.

Session `hedge_open_cancel_last` still references g26 order `fe0c0cca-…` @ **0.04613**.

---

## 6. Rebind path (why stale preview persists)

`rebind_preview_action_lines_from_chart` (`hlm_live_preview_sync_v1.py`):

- Runs on **prepare / strategy patch / finalize sync**, not on flat reconcile alone
- Compares fingerprints of **three** action lines (excludes `initial_long_tp`)
- **At audit:** `assess_preview_sync` → **`SYNCED`**, empty reasons — chart and preview **both** have open/re @ **0.04613**, partial @ **0.04639**

So **`5bdf0512` rebind does not fix ladder** when chart hlines themselves still encode the g26-collapsed prices. Rebind is **not stale**; **prices are consistently wrong for START ladder**, not out of sync with each other.

---

## 7. Long overlay 400 vs preview 500

| Store | `qty` / `planned_long_qty` |
|-------|----------------------------|
| LIVE preview `strategy.planned_long_qty` | **500** |
| SIM lab `pending_entry` (`hlm_sim_prod_v1/…manual-sim.json`) | **400** @ limit **0.04674** (`updated_at` **2026-12-06T11:28:44Z**) |

Overlay/prepared display uses **`pending_entry_display`** from SIM lab (`hlm_live_service_v1` / `hlm_hedge_manager_v1.js` → `hlmSimQty` / prepare payloads). **Entry qty sync (`d8ab3c6f`) updates preview on prepare**; **SIM lab `pending_entry.qty` was not updated to 500** in this window — evidenced split.

---

## 8. Initial Long TP not „synchronized“

- **Preview:** `strategy.initial_long_tp_price = 0.04452` (from initial `prepare_live_preview` scan of chart hline, `hlm_live_transfer_v1.py`)
- **Not in** `action_lines` or `assess_preview_sync` fingerprint
- **Drag** via `preview/drag` with `d-386e2576b5b1` → **`preview line not found`**
- No evidenced server path in this audit that writes chart `initial_long_tp` moves into `strategy.initial_long_tp_price` after prepare without full transfer

Operator target **0.047201** not on disk; chart drawing remains **~0.04452**.

---

## 9. `INVALID_HEDGE_TRIGGER_LADDER` (correct blocker)

Preview action lines (down triggers):

- `hedge_open_50`: **0.04613**
- `hedge_close_25`: **0.04639** → violates `partial_tp_not_below_hedge_open` (`close_px >= open_px`)
- `re_hedge_50`: **0.04613** → violates `re_hedge_not_below_hedge_open` (`re_px >= open_px`)

`long_hedge_trigger_ladder_blockers` → **`INVALID_HEDGE_TRIGGER_LADDER`** on `exchange_blockers` / `safety_blockers`. **`validate_preview_doc`:** `valid: true`, `sync_state: SYNCED`, **`entry_ready: false`**.

---

## 10. Close Rest trigger `0.04599` vs operator `0.04648`

`close_rest_offset_status_for_preview` uses **preview** hedge open **0.04613**:

`0.04613 × 0.997 → 0.04599161` → tick **0.04599** (matches trading box).

Operator expected **0.04662 × 0.997 → 0.04648** — requires hedge open **0.04662** on preview/chart; **not evidenced** on server at audit.

---

## 11. Negatives (not root cause)

- **`INVALID_HEDGE_TRIGGER_LADDER` logic** — working as specified on **preview** prices
- **`c561deab` position cancel** — unrelated to preview line index
- **Missing `sim_drawing_id` on the three action lines** — IDs present and match chart
- **Full `PREVIEW_SIM_SYNC_STALE`** — not flagged; fingerprints match

---

## Artifacts

Checkpoint: `recovery_checkpoints/HLM_PREVIEW_LINE_NOT_FOUND_AUDIT_20261206T1132Z/`

- `files/preview_sync_assessment.json`
- `files/pre_flat_position_reconcile_…20261206T103741Z` (g26 flat backup)
- `mainpid.txt`, `git_head.txt`

Prior references: drawing ownership `1929e31f`, entry qty `d8ab3c6f`, preview sync `5bdf0512`, cancel confirm `c561deab`.