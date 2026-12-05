# HLM_SIMPLE_TRADING_PANEL_AUTOMATIC_LIVE_SYNC_PASS

**Basis:** `bcbffd34` (preview drag import, market hedge wake, open-line sync) preserved.

## Verifikation bcbffd34

- Unit: `test_hlm_p1hfe_priority_fill_v1.py` (market priority wake), `test_hlm_p1hflh_v1.py` (flat preview cleanup).
- Browser: `cols_v1_simple_browser_e2e.mjs` (REAL hedge amend), `hlm_simple_trading_panel_browser_e2e.mjs` (auto prepare+sync).

## Simple Trading Panel

- Kompakte Box: Positionen, Entry, Hedge Open/TP (große Preise), Ergebnis, Bedienung.
- Technik unter **Details & Diagnose** (eingeklappt).
- **Kein** manuelles LIVE-Setup übernehmen/prüfen — `scheduleCanonicalLiveSync` = `prepare` + `preview/sync`.
- Sync-Status: Synchronisiert | Aktualisierung läuft | Fehler (+ Detail).
- `REAL_ACTIVE` nur bei `real_session_active`; Flat bereinigt Preview-Exchange-Felder (bcbffd34).

**Cache buster:** `hlm-simple-trading-panel-automatic-live-sync-v1`

## Test (ausgeführt 2026-12-05)

| Gate | Ergebnis |
|------|----------|
| `test_hlm_p1hfe` market wake hint | PASS |
| `test_hlm_p1hflh_v1` (7 tests) | PASS |
| `cols_v1_simple_browser_e2e.mjs` (REAL hedge amend) | PASS |
| `hlm_simple_trading_panel_browser_e2e.mjs` | PASS (`HLM_SIMPLE_TRADING_PANEL_AUTOMATIC_LIVE_SYNC_PASS`) |

Screenshot: `hedge_line_manager_v1/reports/HLM_SIMPLE_TRADING_PANEL_UI.png` (Harness-Pane; Trading-Box im Dashboard nach Deploy + Hard-Refresh).

**Kein Production-Restart.**