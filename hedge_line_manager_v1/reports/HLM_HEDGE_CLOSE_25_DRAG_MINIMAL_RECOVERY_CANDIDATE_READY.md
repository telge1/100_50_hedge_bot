# HLM — Hedge Close 25% drag minimal recovery (candidate)

**Target status:** `HLM_HEDGE_CLOSE_25_DRAG_MINIMAL_RECOVERY_CANDIDATE_READY`  
**Base audit:** `HLM_HEDGE_CLOSE_25_DRAG_ROLLBACK_ROOT_CAUSE_VERIFIED`  
**Production (unchanged):** PID **3157530** · **a6b67d2a** · deploy **2aa2df82** — **no restart/deploy in this step**

---

## Phase 1 — Ablehnungsursache (eindeutig)

**Quelle:** `journalctl --user -u dashboard.service` · MainPID **3157530** · 2026-12-06 ~19:29–19:34 local  

Excerpt: `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_HEDGE_CLOSE_25_DRAG_RECOVERY_20261206/journal_drag_3157530_excerpt.txt`

| Muster | Beispiel | Schluss |
|--------|----------|---------|
| **200 → 400 &lt;1s** | **19:31:36** 200, **19:31:37** 400 | Zweiter Request mit **veralteter `revision`** nach erfolgreichem ersten Drag |
| Doppel-POST gleiche Sekunde | **19:31:53** 200 + **19:31:53** 400 | Gleicher Mechanismus |
| Revision-Kontext | **19:31:35** `hlm.finalize` **`preview_revision`: 11** → **19:31:36** drag **200** | Erfolg hebt Revision; Folge-POST noch auf **11** → **`stale preview revision`** |

**Verifikation Server (isolierter Test):**  
`test_hlm_hedge_close_25_preview_drag_stale_revision_v1.py` — erster `hedge_close_25` drag OK, zweiter mit alter `revision` → `HlmHedgeValidationError("stale preview revision")`.

**`trigger_already_crossed`:** Für den Operator-Fenster-Preisstand (**close ~0.04773**, last ~**0.04910**) **nicht** die Ursache gültiger Down-Drags innerhalb der Ladder. Frühere **19:29** 400er **vor** Assign (kein Full-Hedge-Setup) — kein Beleg für Close-25-only Trigger-Block im Abnahme-Setup.

**Fazit Phase 1:** Primär **`stale preview revision`** durch **Doppel-/Nachzugs-POST** nach **200**; nicht spekulativ, journal + pytest belegt.

---

## Phase 2 — Minimaler Client-Fix

**Dateien:**

| Datei | Änderung |
|-------|----------|
| `dashboard/static/js/research/research_charts.js` | Confirm-Preis, Rollback-`drawing_id`, stale-Recovery, Inflight-Coalesce |
| `dashboard/templates/research_charts.html` | Cache buster `hlm-hedge-close-25-drag-recovery-20261206` |

### 1–3. preDragConfirm + Rollback

- Neu: `hlmLivePreviewPreDragConfirmPrice(hedgeAction, dragMeta)` — liest **`action_lines`** (kanonische Preview-Zeile); **Close 25%** nutzt **nicht** `__HLM_LIVE_PREVIEW_HEDGE_CONFIRMED_TRIGGER` (Open).
- **Open** behält Fallback auf globales Open-Confirm.
- **`ok: false` / catch:** `rollbackHedgePreviewDragChart(sym, revertPx, sim_drawing_id)` mit `dragMeta.drawing_id`.

### 4. Doppel-POST (nachgewiesen)

- `dispatchHlmLivePreviewDrag` — **ein inflight POST pro** `symbol|sim_drawing_id`; parallele Releases teilen dasselbe Promise.
- **`stale preview revision`:** kein blindes Rollback — `hlmLivePreviewDragRecoverStaleRevision` (Revision aus `preview_revision`, `refreshOverlaysVisible`, ggf. Trading-Box via `confirmLiveDragPriceDisplay`).

**Keine** Änderung an Order Engine, Close Rest, Re-Hedge, REAL Partial TP, Sync-Prepare-Serverlogik.

---

## Phase 3 — Verifikation

| Check | Ergebnis |
|-------|----------|
| HLM regression bundle | **247 passed** (vorher 246 + 1 neuer Test), `regression_bundle.txt` im Checkpoint |
| Neuer Test | `test_hlm_hedge_close_25_preview_drag_stale_revision_v1.py` |
| Bestehende Lifecycle-Drags | `test_hlm_prepared_drawing_preview_lifecycle_sync_v1.py` (close_25 drag) weiter grün im Bundle |
| Operator-Browser (Full Hedge) | **Manuell nach Deploy/Reload** mit neuem Cache-Buster — Production PID läuft noch **altes** `research_charts.js?v=hlm-baseline-prepare-transfer-v1` |

**Operator-Abnahme (nach Reload, kein Server-Restart nötig für statische JS):**

1. Full Hedge vorbereitet, orange Close 25% mehrfach **unter** Open / **über** Re-Hedge verschieben.
2. Chart = `drawings.json` = Preview `action_lines` = Trading-Box **hlmHedgeTpPx**.
3. Kein Zurückspringen bei gültigem Drag; bei absichtlich ungültigem (z. B. Trigger über Last) Rollback auf **eigenen** TP-Preis.
4. Open / Re-Hedge / Limit unverändert testen; Reload + kurz warten (periodische Polls).

---

## Diff-Übersicht

```text
dashboard/static/js/research/research_charts.js    | +124 / -10 (helpers + livePreviewDrag path)
dashboard/templates/research_charts.html           | cache buster
test_hlm_hedge_close_25_preview_drag_stale_revision_v1.py | neu
hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh  | +1 Modul
```

**Checkpoint:** `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_HEDGE_CLOSE_25_DRAG_RECOVERY_20261206/`

---

**Status:** `HLM_HEDGE_CLOSE_25_DRAG_MINIMAL_RECOVERY_CANDIDATE_READY` — bereit für Deploy nach Operator-Browser-OK (ohne RESET/Exchange-Writes).