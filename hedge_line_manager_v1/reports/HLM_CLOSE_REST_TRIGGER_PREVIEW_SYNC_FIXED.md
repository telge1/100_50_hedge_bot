# HLM_CLOSE_REST_TRIGGER_PREVIEW_SYNC_FIXED

**Status:** `HLM_CLOSE_REST_TRIGGER_PREVIEW_SYNC_FIXED`  
**Date:** 2026-12-05

## Problem

Trading-Box „Close Rest Trigger“ zeigte nur `—`, obwohl Hedge Open und Close Rest % gesetzt waren. Ursachen:

1. `renderLivePreviewState` ohne `close_rest_offset` aus Prepare/Validate-Pfaden.
2. `close_rest_offset_status_for_preview` las Hedge Open nur aus `preview.action_lines` — bei LIGHT-GET / Sync-Stale oft leer, während die rote Chart-Linie und `hlmHedgeOpenPx` gültig waren.

## Fix (keine zweite Rechenlogik)

| Layer | Change |
|-------|--------|
| `hlm_live_close_rest_offset_v1.py` | Chart-Fallback via `collect_sim_hlines`; gemeinsame `close_rest_offset_status()` |
| `hlm_live_service_v1.py` | Session an Status; `POST /api/research/hlm/live/close_rest/trigger_preview` |
| `hlm_hedge_manager_v1.js` | `close_rest_offset` in allen Preview-Render-Pfaden; debounced Trigger-Refresh bei Drag, %-Input, Trading-Box |

REAL-Pfad unverändert: bestätigter Entry, Close-Rest-Order/Linie nach Partial TP, manueller Amend-Vorrang.

## Acceptance (DOGE 0.04262 open)

| Close Rest % | Trigger |
|--------------|---------|
| 0.3 | 0.04249 |
| 0.2 | 0.04253 |
| 0 | 0.04262 |
| +0.2 | 0.04271 |
| +0.3 | 0.04275 |

Tests: `test_close_rest_trigger_preview_acceptance_matrix`, `test_close_rest_status_chart_fallback_when_preview_lines_empty`.

**Regression:** 218 passed, 8 deselected (`hlm_run_regression_bundle.sh`).

## START / Browser-Abnahme — offene Beobachtungen (nicht in diesem Fix)

| Beobachtung | Einordnung |
|-------------|------------|
| Re-Hedge-Linie rot statt violett | UI-Farbe `re_hedge_50` in Panel/Chart — separates UI-Ticket |
| Re-Hedge fehlt in Trading-Box | Anzeige/Binding `re_hedge_50` — kein Close-Rest-Trigger-Blocker |
| `PREVIEW_SIM_SYNC_STALE` | Bestehende P1C-Sync-Logik; kein Reset — Sync/Chart-Rebind |
| Long-Limit Chart vs. Box | `sync_preview_strategy_limit_from_prepared_bundle` — bekanntes Limit-Sync-Thema |
| `RE_HEDGE_BELOW_MIN_NOTIONAL` | Sicherheitsvalidierung — **nicht** umgehen |

**Deploy:** Kein Restart durch diesen Fix erforderlich für Tests; Production nach Freigabe: statische Assets + Python-Reload wie üblich.