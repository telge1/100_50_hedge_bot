# HLM — hedge open / re-hedge price isolation — candidate ready

**Status:** `HLM_HEDGE_OPEN_REHEDGE_PRICE_ISOLATION_FIXED_CANDIDATE_READY`  
**Date (UTC):** 2026-12-07  
**Production (unchanged):** MainPID **3185124** · code **49ac89f6**  

## Phase 1 — Root cause (READ-ONLY)

### Operator symptom

Re-Hedge (violett) ziehen aktualisiert die **Hedge Open**-Box; Hedge Open ziehen aktualisiert korrekt dieselbe Box. Chart-Werte und Quantities passen zum Setup; Box-Open-Preis weicht vom Chart ab (z. B. Open Chart **0.04967**, Box **0.04969** bei Re-Hedge **0.04895**).

### Klassifikation: **A — falsche UI-Anzeige (optimistischer Live-Drag)**

**Nicht B:** Persistierter LIVE-Preview-State und Action Lines sind pro Aktion getrennt.

Read-only Disk-Snapshot (`dashboard/research_charts/user_data/hlm_live_preview_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_preview.json`, rev **18**):

| hedge_action | trigger (exchange) |
|--------------|-------------------|
| hedge_open_50 | 0.04967 |
| hedge_close_25 | 0.04938 |
| re_hedge_50 | 0.04895 |

Entspricht dem Operator-Screenshot (Chart). Kein Hinweis, dass Re-Hedge den Open-Trigger in Strategy/Order Plan überschreibt.

### Mechanismus

1. **`research_trp/chart.js`** — `hlmTradingDragRoleFromPayload`: `re_hedge_50` wurde als **`hedge_open_50`** zurückgegeben und in `drag_start` / `drag_move` als `metadata.hlm_trading_drag_role` emittiert.

2. **`hlm_hedge_manager_v1.js`** — `resolveTradingDragRoleFromEvent`: dieselbe Aliasierung (`re_hedge_50` → `hedge_open_50`).

3. **`liveDragBoxElementId`** kannte nur Open- und TP-Box (`hlmHedgeOpenPx`, `hlmHedgeTpPx`), nicht **`hlmReHedgePx`**.

4. `applyLiveDragDisplay` / `updateLiveDragPriceDisplay` schrieben dadurch Re-Hedge-Drag-Preise in **`#hlmHedgeOpenPx`**. `renderTradingBoxFromPreview` skippt Open während ` _hlmDragLive.role === "hedge_open_50"` — bei falscher Rolle während Re-Hedge-Drag bleibt die Open-Box auf dem Drag-Preis hängen.

5. **Baseline `1c16683a`:** identische Aliasierung in `hlm_hedge_manager_v1.js` (kein Regression durch **49ac89f6**; Close-25-Recovery-Helper betreffen nur `hedge_close_25` / stale revision).

6. **`__HLM_LIVE_PREVIEW_HEDGE_CONFIRMED_TRIGGER`** wird nach erfolgreichem Drag nur aus der **`hedge_open_50`**-Zeile im Preview-Response gesetzt (`research_charts.js`) — nicht aus Re-Hedge.

## Phase 2 — Minimaler Fix (lokal, nicht deployed)

| Datei | Änderung |
|-------|----------|
| `hlm_hedge_manager_v1.js` | `re_hedge_50` → Rolle + `hlmReHedgePx`; `skipReHedge` in `renderTradingBoxFromPreview`; Dataset-Clear für Re-Hedge-Box |
| `research_trp/chart.js` | `hlmTradingDragRoleFromPayload`: `re_hedge_50` → `re_hedge_50` |
| `research_charts.js` | **unverändert** (Close-25-Drag-Recovery + Pipeline erhalten) |

Bestehende Drag-Pipeline (`dispatchHlmLivePreviewDrag`, stale recovery) unangetastet. Keine Order Engine / Hedge-Strategie / Pools.

## Phase 3 — Regression

| Suite | Ergebnis |
|-------|----------|
| HLM bundle | **249 passed**, 13 deselected (`+test_hlm_trading_drag_role_price_isolation_v1.py`) |
| Operator workflow browser E2E | **PASS** — nach jedem Pointer-Drag Preview ↔ Trading-Box für open / tp / re-hedge |
| Close-25 recovery browser E2E | **PASS** |

Neuer Static-Test: `test_hlm_trading_drag_role_price_isolation_v1.py`.

## Grenzen eingehalten

- Kein Production-Deploy, kein Restart, keine Drawing-Mutationen, keine Exchange-Writes.

## Nächster Schritt (Operator / separater Deploy-Freigabe)

Cache-Buster für `hlm_hedge_manager_v1.js` und ggf. TRP `chart.js` bumpen, deployen, Hard-Refresh, persönliche Re-Hedge- vs. Open-Box-Abnahme auf :3000.