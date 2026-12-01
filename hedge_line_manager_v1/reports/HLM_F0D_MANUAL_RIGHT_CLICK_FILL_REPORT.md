# HLM-F0D — Manual Right-Click Fill Workflow Report

**Status:** Implemented; **browser walkthrough not executed** in this run (manual steps below).  
**Repository:** `spread_hlm_rebuild_dev`  
**Dev dashboard:** `:3001` restarted (uvicorn PID **1107807** after F0D deploy).

## 1. Reused original stack (no second engine)

| Layer | Function / route |
|--------|------------------|
| Chart context | `chart.js` → `hlm-sim-fill` → `bridge.on_hlm_sim_fill` |
| Host bridge | `research_charts.js` `on_hlm_sim_fill` |
| UI | `HlmSimLab.simulateLineFill` (`hlm_hedge_manager_v1.js`) |
| API | `POST /api/research/hlm/sim/line/fill` |
| Service | `hlm_manual_sim_service_v1.sim_line_fill` |
| Ledger | `hlm_manual_sim_lab_v1.ingest_manual_sim_fill` → `replay_ledger` |
| Status / overlays | `hlm_status` + `build_manual_lab_chart_overlays` (F0C SSOT) |
| Entry from LONG LIMIT overlay | same endpoint → `sim_entry_fill` → `simulate_entry_fill` |

## 2. Right-click call chain

```
Rechtsklick auf Linie/Overlay (TRP chart.js)
  → „Als gefüllt markieren (SIM)“ (data-act=hlm-sim-fill)
  → bridge.on_hlm_sim_fill(JSON)
  → HlmSimLab.simulateLineFill(drawingId | null, opts)
  → POST /api/research/hlm/sim/line/fill
  → ingest_manual_sim_fill (kanonische Mengen/Preise)
  → snapshot { hlm, sim_lab, drawings… }
  → __researchApplyWorkspace(snapshot) + renderPanel + __researchRefreshOverlays
```

## 3. Supported targets

| Target | Menu „Als gefüllt markieren (SIM)“ |
|--------|-------------------------------------|
| LONG LIMIT overlay (`long_limit_prepared`) | Yes → entry fill |
| User hedge hlines (assigned actions) | Yes |
| LONG TP overlay | Yes → `combined_tp` sim |
| Display-only: Combined BE, Projected BE, Actual AVG, Short SL | **No** (blocked server-side) |
| `hedge_close_rest` | **No** (KI-003) |
| Plain hlines (no action) | Assign menu only (unchanged) |

Repeat-pair actions (`hedge_close_25`, `re_hedge_50`): `hlm_repeat_pair` set on assign; status **REARMED** after fill.

## 4. Integration test — user sequence (API chain)

Fixture: 1000 DOGE long @ **0.05775**, fills at line prices (not hard-coded user chart).

| Step | Action | Short qty after |
|------|--------|-----------------|
| Prepare + entry fill | Long limit | 0 |
| Hedge open 50% @ 0.05736 | | **500** |
| Close 25% down @ 0.05641 | | **250** |
| Re-hedge @ 0.05611 | | **500** |
| Close 25% up @ 0.05670 | | **250** |

Long qty stays **1000** throughout. Overlays: no scenario bleed; after hedge → Combined BE + AVG lines; after entry → no `long_limit_prepared`.

Tests: `test_hlm_f0d_manual_right_click_fill_v1.py` (3 cases).

## 5. Regression

`test_hlm*.py` — **5 separate runs × 165 passed** (162 + F0D + adjusted delete-context assertion).

## 6. Changed files

| File | Change |
|------|--------|
| `static/research_trp/chart.js` | Sim-fill target hit-test, context menu, `hlm-sim-fill` handler |
| `static/research_trp/pane.html` | Cache buster `hlm-f0d-sim-fill-v1` |
| `static/js/research/research_charts.js` | `on_hlm_sim_fill` payload bridge |
| `static/js/research/hlm_hedge_manager_v1.js` | Extended `simulateLineFill`; workspace apply after fill |
| `templates/research_charts.html` | JS cache busters |
| `hlm_manual_sim_service_v1.py` | Unified `sim_line_fill` (drawing, overlay, pending entry) |
| `hlm_hedge_schema_v1.py` | `hlm_repeat_pair` on repeat actions |
| `hlm_hedge_service_v1.py` | List hedge lines after SIM_FILLED (no DRAFT-only validate) |
| `tests/test_hlm_f0d_manual_right_click_fill_v1.py` | New |
| `tests/test_hlm_delete_context_v1.py` | Context menu regression |

## 7. Manual browser test (recommended)

Hard reload `:3001` (cache `hlm-f0d-sim-fill-v1`).

1. Prepare Long (panel) — LONG LIMIT visible.  
2. **Rechtsklick** LONG LIMIT → **Als gefüllt markieren (SIM)**.  
3. **Rechtsklick** Initial Hedge 50% line → **Als gefüllt markieren (SIM)**.  
4. Repeat for Close 25% ↓, Re-Hedge, Close 25% ↑ (your saved prices).  
5. After each click: panel sizes/BE/history update without full page reload; chart overlays refresh.

**Browser verification status:** **PENDING** (not claimed here).

## 8. Scope honored

No live orders, no prod `:3000`, no commit/push, F0C isolation preserved.

**STOP.**