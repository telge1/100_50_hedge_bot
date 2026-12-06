# HLM — Entry Qty Sync Regression (Root Cause)

**Status:** `HLM_ENTRY_QTY_SYNC_RESTORED` — Root causes evidenced + minimal restore (see commit on branch)  
**Evidence:** Browser — Long 400→500, LIVE Preview blieb bei 400 / Hedge 200 / TP 100 / `RE_HEDGE_BELOW_MIN_NOTIONAL` / `PREVIEW_SIM_SYNC_STALE`

## RC-1 — Prepare-Pfad: Full SIM-Transfer bei jedem Canonical Sync

| Check | Finding |
|-------|---------|
| `buildLivePreparePayload` | Sendet Prepare **ohne** `force_refresh: false` → `prepare_live_preview` setzte bei bestehendem Preview `force=True` (Default) |
| Effect | Jeder debounced Sync (420 ms) löste **kompletten Transfer** aus statt Strategy-Patch |
| Risk | Langsamer Save; Race mit parallelem `GET …/preview?finalize=light` |

**Fix:** UI sendet `force_refresh: false`; `live_prepare` patcht bestehendes Preview via `apply_prepare_strategy_to_preview` + `rebind` + `finalize` ohne Full-Transfer.

## RC-2 — LIGHT-Refresh überschreibt Eingabe vor Prepare-POST

| Check | Finding |
|-------|---------|
| `refreshLivePreview(light)` | Nach Assign/Clear/Symbolwechsel; schreibt `strat.planned_long_qty` in `hlmTradeQty` wenn `!userEditing` |
| Operator flow | 500 eintippen → blur → `userEditing` weg → LIGHT-GET liefert noch **400** von Disk → Feld wieder **400** → Prepare-POST Payload **400** |
| UI vs Preview | `hlmLivePlannedQty` (Preview) und Trading-Box-Menge bleiben konsistent **falsch** bei 400 |

**Fix:** `entryFieldSyncPending()` blockiert Render-Overwrite während Canonical-Sync; `change`/blur flusht Sync sofort; `markEntrySyncPending` auf `input`.

## RC-3 — `live_prepare` Save-Gate (sekundär)

| Check | Finding |
|-------|---------|
| Old gate | `_finalize` + `save` nur bei `idempotent \|\| strategy_changed \|\| lines_changed` |
| After full transfer | Transfer speichert bereits; bei **nur** Patch-Pfad war früher idempotent-Return ohne Patch möglich (`force_refresh: false` + synced + gleiche Strategy) |

Behoben durch expliziten Patch-Zweig **vor** `prepare_live_preview`.

## Korrelierte offene Punkte

| Symptom | Link to RC |
|---------|------------|
| `PREVIEW_SIM_SYNC_STALE` | Unabhängig von Qty; bleibt bis Chart↔`action_lines` rebind (Prepare+Sync). Qty-Fix ändert Sync-Reasons nicht pauschal. |
| `RE_HEDGE_BELOW_MIN_NOTIONAL` bei 400 | Erwartet: Re-Hedge **100** × Trigger < Min-Notional. Bei **500** → 125 × 0.04407 = **5.50875 USDT** (Test `test_prepare_patches_planned_qty_and_hedge_fractions`). |
| Close Rest Trigger veraltet | Separater Fix `HLM_CLOSE_REST_TRIGGER_PREVIEW_SYNC_FIXED`; hängt an Hedge-Open-Preis, nicht an Q0. |
| Drawing-ID / action_line_count | P1C `assess_preview_sync`; kein Reset — `rebind_preview_action_lines_from_chart` in Prepare. |
| Re-Hedge Box / Farbe | Box fehlte im Template; `re_hedge_50` hatte gleiche Farbe wie Open (`#e53935`) — minimal ergänzt/korrigiert. |

## Verification

- `test_hlm_prepare_entry_qty_sync_v1.py` — 400→500, order_plan 250/125/125, kein `RE_HEDGE_BELOW_MIN_NOTIONAL` (mock readiness).
- Regression bundle grün halten.

**Kein Restart** in diesem Schritt ohne Freigabe.