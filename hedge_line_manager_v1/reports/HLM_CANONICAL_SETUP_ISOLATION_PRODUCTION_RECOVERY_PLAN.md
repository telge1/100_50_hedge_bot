# HLM — Canonical setup isolation production recovery plan (read-only)

**Status:** **Phase 3 — await operator recovery approval.** Code deployed `13f10de1`; MainPID **3082485**. **No drawing/preview/SIM recovery performed.**  
**Constraints:** No exchange writes; no REAL START; no blind restore of historic order/session bindings.  
**Audit basis:** `931cc728` (`HLM_DUPLICATE_PREVIEW_ACTION_LINES_REGRESSION_AUDITED`).  
**Post-deploy read-only capture:** `recovery_checkpoints/HLM_CANONICAL_SETUP_ISOLATION_DEPLOY_20261206T1215Z/files/post_deploy_readonly/recovery_inventory.json`

## Problem summary

| Layer | Productive setup `hlm-dogeusdt-baee881d` | Pollution `hlm-doge-test` |
|-------|------------------------------------------|---------------------------|
| Registry | DOGEUSDT → `baee881d` | Legacy test setup (still on chart) |
| SIM panel (`list_hedge_lines`) | Shows canonical lines only | Hidden (correct filter) |
| Preview/rebind (pre-fix) | Could bind test drawing IDs | Mixed into preview rows |
| Post-session preview rev **226** | Ghost `d-6b9d95c75afa`, duplicate `ll-654743eb16ca` | Test IDs in `action_lines` |

## Checkpoint sources (compare only)

| Checkpoint | Path (repo) | Role |
|------------|-------------|------|
| Deploy backup rev **216** | `recovery_checkpoints/HLM_PREPARED_LIFECYCLE_SYNC_DEPLOY_20261206T1145Z/files/state_backup/` | Last known good preview + drawings before operator session |
| Audit rev **226** | `recovery_checkpoints/HLM_DUPLICATE_PREVIEW_ACTION_LINES_AUDIT_20261206T1205Z/files/` | Broken preview + live drawings snapshot |
| SIM lab audit | `.../sim_lab_bundle.json` | `pending_entry.qty` **400** vs preview **500** |

## Restorability — canonical productive drawing IDs

All four canonical IDs exist in **deploy backup** `HLM_PREPARED_LIFECYCLE_SYNC_DEPLOY_20261206T1145Z/files/state_backup/drawings.json` (SHA in that checkpoint). **None** are present on live `drawings.json` after operator session (post-deploy inventory). Restoring chart geometry from backup is **technically possible** but requires **explicit operator sign-off per row** (price choice below). **Do not** restore REAL exchange order bindings or session docs from backup.

| Drawing ID | Action | In deploy backup | On chart now (post-deploy) | Restorable from backup? |
|------------|--------|------------------|----------------------------|-------------------------|
| `d-386e2576b5b1` | `initial_long_tp` | Yes @ 0.04452 | **No** | Yes — chart hline + `strategy.initial_long_tp_price` already 0.04452 |
| `d-6b9d95c75afa` | `hedge_open_50` | Yes @ **0.04613** | **No** (preview ghost @ 0.04613) | Yes — **conflicts** with test line @ **0.04658** |
| `d-779b91ecd15c` | `hedge_close_25` | Yes @ **0.04639** | **No** | Yes — **conflicts** with test @ **0.04641** |
| `d-a08f046955cd` | `re_hedge_50` | Yes @ **0.04613** | **No** | Yes — **conflicts** with test @ **0.04617** |

Test-setup lines (`hlm-doge-test`) remain on chart: `d-b98842af708d`, `d-214b875875b8`, `d-98f61b0686a0`. **Isolate / hide** in recovery; **do not delete** without operator approval.

**Qty gate:** LIVE preview `planned_long_qty` **500** vs SIM `pending_entry.qty` **400** (limit 0.04671) — resolve in recovery step; code path can sync after approval.

## Operator recovery table (post-deploy 2026-12-06, rev **226**)

| Drawing ID | Setup ID | Action | On chart? | Current price | Last confirmed (deploy rev 216) | **Conflict?** | Suggested recovery action (no auto) | Preview binding | Ownership |
|------------|----------|--------|-----------|---------------|----------------------------------|---------------|--------------------------------------|-----------------|-----------|
| `d-386e2576b5b1` | `hlm-dogeusdt-baee881d` | `initial_long_tp` | **No** | — | 0.04452 | No | Restore hline from deploy backup **or** leave strategy-only if operator prefers | No row in `action_lines` | — (missing) |
| `d-6b9d95c75afa` | `hlm-dogeusdt-baee881d` | `hedge_open_50` | **No** | — (ghost in preview @ 0.04613) | 0.04613 | **Yes** — test `d-b98842af708d` @ 0.04658 on chart | Restore canonical hline **or** adopt operator drag price; clear duplicate preview row; unique `live_line_ref` | Yes — `ll-654743eb16ca` (duplicate ref) | `HLM_LIVE_PREVIEW` |
| `d-779b91ecd15c` | `hlm-dogeusdt-baee881d` | `hedge_close_25` | **No** | — | 0.04639 | **Yes** — test `d-214b875875b8` @ 0.04641 bound in preview | Restore canonical **or** rebind preview to chosen ID/price | No (preview uses test ID) | — |
| `d-a08f046955cd` | `hlm-dogeusdt-baee881d` | `re_hedge_50` | **No** | — | 0.04613 | **Yes** — test `d-98f61b0686a0` @ 0.04617 | Same as close | No (preview uses test ID) | — |
| `d-b98842af708d` | `hlm-doge-test` | `hedge_open_50` | Yes | **0.04658** | — | **Yes** vs canonical 0.04613 | **Isolate** — remove from preview bindings for `baee881d`; keep drawing until operator decides | Yes — shares `ll-654743eb16ca` | `HLM_SIM` |
| `d-214b875875b8` | `hlm-doge-test` | `hedge_close_25` | Yes | **0.04641** | — | **Yes** vs 0.04639 | Isolate from productive preview | Yes | `HLM_SIM` |
| `d-98f61b0686a0` | `hlm-doge-test` | `re_hedge_50` | Yes | **0.04617** | — | **Yes** vs 0.04613 | Isolate from productive preview | Yes | `HLM_SIM` |

Deployed code (`13f10de1`) prevents **new** cross-setup preview/rebind pollution; it does **not** rewrite existing polluted preview rows until operator recovery runs.

## Vorher / Nachher (audit reference)

| Item | Deploy backup (rev 216) — **Vorher** | Audit snapshot (rev 226) — **Nachher** | Recovery note |
|------|--------------------------------------|----------------------------------------|---------------|
| Preview `action_lines` count | **3** | **4** | Remove duplicate row only after confirming target IDs |
| `hedge_open_50` `sim_drawing_id` | `d-6b9d95c75afa` (canonical) | `d-6b9d95c75afa` **and** `d-b98842af708d` (test) | Keep canonical; drop test binding from preview |
| `hedge_open_50` `live_line_ref` | `ll-654743eb16ca` (single) | **Duplicate** `ll-654743eb16ca` on two rows | Split refs: one ref per `sim_drawing_id` |
| `hedge_close_25` | `d-779b91ecd15c` @ 0.04639 | `d-214b875875b8` @ 0.04641 (test only on chart) | Restore canonical drawing on chart **or** re-point preview to operator-confirmed price |
| `re_hedge_50` | `d-a08f046955cd` @ 0.04613 | `d-98f61b0686a0` @ 0.04617 (test) | Same as close |
| Ghost binding | — | `d-6b9d95c75afa` in preview, **missing** from `drawings.json` | Do not auto-delete; reconcile: restore drawing **or** clear preview row |
| Chart visible (audit) | 4 canonical + initial TP (deploy drawings) | **3** `hlm-doge-test` hlines only | Canonical drawing IDs absent from live `drawings.json` |
| `strategy.planned_long_qty` | 500 | 500 | Preview qty |
| SIM `pending_entry.qty` | — (audit) | **400** | Align to 500 **only** after operator confirms intended qty |
| `initial_long_tp_price` | 0.04452 | 0.04452 | Unchanged; not the hedge_open regression |
| Operator drags (journal) | — | hedge_open 0.04613→0.04658; ladder invalid attempts | Use journal + rev 216 prices for disputed fields |

### Canonical drawing IDs (deploy backup)

| Action | Drawing ID | Exchange price (deploy) |
|--------|------------|-------------------------|
| `hedge_close_25` | `d-779b91ecd15c` | 0.04639 |
| `hedge_open_50` | `d-6b9d95c75afa` | 0.04613 |
| `re_hedge_50` | `d-a08f046955cd` | 0.04613 |
| `initial_long_tp` | `d-386e2576b5b1` | 0.04452 |

### Test-setup drawing IDs (do not treat as canonical)

| Action | Drawing ID | Price (audit chart) |
|--------|------------|---------------------|
| `hedge_close_25` | `d-214b875875b8` | 0.04641 |
| `hedge_open_50` | `d-b98842af708d` | 0.04658 |
| `re_hedge_50` | `d-98f61b0686a0` | 0.04617 |

### Preview-only ghost

| `sim_drawing_id` | In preview rev 226 | On chart (audit) |
|------------------|-------------------|------------------|
| `d-6b9d95c75afa` | Yes (`hedge_open_50`) | **No** |

## Recommended recovery sequence (manual gates)

1. **Freeze** — no deploy/restart until operator signs this table.
2. **Backup** — copy current `drawings.json`, live preview JSON, SIM bundle (already in audit checkpoint).
3. **Chart** — operator chooses per row: restore canonical hlines from deploy backup **or** adopt test-line geometry as new canonical (explicit written choice).
4. **Preview** — single `action_lines` row per `sim_drawing_id`; refs unique; `hedge_setup_id` = `hlm-dogeusdt-baee881d` only.
5. **SIM lab** — set `pending_entry.qty` to confirmed qty (400 vs 500 gate).
6. **Validate** — SIM panel, preview fingerprint, trading box, chart overlay — must match one setup.
7. **No auto-merge** of conflicting prices between rev 216 and operator drag log.

## Code fix delivered separately (candidate)

- `collect_sim_hlines` filtered like `list_hedge_lines`.
- Prepared drag: synchronous rebind restored; `schedule_full_validate` removed from prepared drag path.
- Drag resolve: `sim_drawing_id` wins over shared `live_line_ref`; setup mismatch rejected.

**No production files modified by this recovery plan document.**