# HLM_CLOSE_REST_OFFSET_INPUT_CANDIDATE_READY

**Status:** `HLM_CLOSE_REST_OFFSET_INPUT_CANDIDATE_READY`  
**Scope:** Trading-Box-Feld „Close Rest %“ → Initial-Trigger für automatischen Close Rest (nach Partial-TP-Fill).

## Betroffene Dateien

| Bereich | Datei |
|---------|--------|
| Parse / Rechenlogik | `dashboard/research_charts/hlm_live_close_rest_offset_v1.py` |
| Initial-Trigger | `dashboard/research_charts/hlm_live_close_rest_trigger_v1.py` |
| Auto-Create | `dashboard/research_charts/hlm_live_close_rest_execution_v1.py` |
| P1HFG Tick | `dashboard/research_charts/hlm_hedge_execution_v1.py` |
| Preview-Persistenz | `dashboard/research_charts/hlm_live_preview_sync_v1.py` |
| LIVE API | `dashboard/research_charts/hlm_live_service_v1.py` |
| Lifecycle (manual trigger price) | `dashboard/research_charts/hlm_hedge_lifecycle_v1.py` |
| UI | `dashboard/templates/research_charts.html`, `dashboard/static/js/research/hlm_hedge_manager_v1.js` |
| Tests | `dashboard/research_charts/tests/test_hlm_close_rest_offset_v1.py` |

## Rechenlogik

Bezugspreis: **bestätigter Hedge-Open-Preis** (`confirmed_hedge_entry_price` beim Create; Preview-Vorschau: `hedge_open_50` Zeile).

| Eingabe | Bedeutung | Formel |
|---------|-----------|--------|
| `0.3` / `0,3` | 0,3 % **unter** Hedge Open | `hedge × (1 − v/100)` |
| `0` | exakt Hedge Open | `hedge` |
| `+0.2` | 0,2 % **über** Hedge Open | `hedge × (1 + v/100)` |
| *(leer)* | Default **0.3** % unter (bisheriges Verhalten) | wie `0.3` |

- Parsing: Komma → Punkt; führendes `+` erhalten in `strategy.close_rest_offset_pct`.
- Tick-Rundung: `round_trade_price` + `format_trade_price` (wie andere HLM-Preise).
- **Manuell:** `close_rest_manual_trigger` → nur `close_rest_submitted_trigger`; Offset wird **nicht** erneut angewendet.

Persistenz: `preview.strategy.close_rest_offset_pct` via `apply_prepare_strategy_to_preview` / `buildLivePreparePayload` → `live/preview/prepare` + `sync`.

API: `close_rest_offset` Block auf `prepare`, `get`, `sync` (trigger_preview, Fehler).

## UI

- Unter **Limit-Preis:** Input `hlmCloseRestOffsetPct` („Close Rest %“), Textfeld (Plus erlaubt).
- Read-only: `hlmCloseRestTriggerPreview`.
- Fehlerzeile: `hlmCloseRestOffsetError`.
- Debounced `scheduleCanonicalLiveSync` bei Änderung.

## Tests

`test_hlm_close_rest_offset_v1.py` (16 cases inkl. bestehende Close-Rest-Suite unverändert grün):

- Parsing ohne Plus, mit Plus, Komma, ungültig
- Berechnung unter / über / Null
- Tick-Rundung
- Preview-Persistenz + `close_rest_offset_status_for_preview`
- Create mit `+0.2` aus Preview
- Kein Überschreiben bei manuellem Amend

```bash
cd dashboard && PYTHONPATH=research_charts:.. ../.venv/bin/python -m pytest \
  research_charts/tests/test_hlm_close_rest_offset_v1.py \
  research_charts/tests/test_hlm_automatic_close_rest_v1.py -q
```

## Edge Cases

- **Kein Hedge-Open in Preview:** Trigger-Preview `— (Hedge Open fehlt)`; Create nutzt Exchange `short_avg` / lifecycle `confirmed_hedge_entry_price`.
- **Ungültiger Offset in UI:** `close_rest_offset.error` in Sync-Response; Feld bleibt gespeichert bis korrigiert; Create fällt auf Default-Parse zurück, wenn Offset unparsebar.
- **Manueller Amend:** Flag `close_rest_manual_trigger=True`; Preis nur aus `close_rest_submitted_trigger` (Lifecycle-Merge ergänzt um dieses Feld).
- **Production:** Keine Flag- oder Deploy-Änderung in diesem Candidate — nur UI + Preview + Initial-Trigger-Quelle.