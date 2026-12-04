# HLM P1H-C — Independent REAL Entry Preparation

## Root cause (browser)

**„Preview gültig: NEIN“** bei verschwundenem `PREVIEW_SIM_SYNC_STALE`: `validate_preview_doc` verlangte **`no_action_lines`** für `structural_valid`. Ohne Hedge-Hlines auf dem Chart schlug die Gesamtvalidierung fehl, obwohl Entry-Sync und Exchange OK waren. **LIVE Planned Qty** blieb beim alten Preview-Wert, wenn `LIVE übernehmen` wegen fehlender Chart-Hlines fehlschlug (`no hedge action hlines`).

## Fix

- **`preparation_mode`**: `auto` → **entry_only** ohne Chart-Hedge-Lines; **full_hedge** mit Lines.
- Getrennte Validierung: **`entry_valid`**, **`hedge_valid`**, **`ready_for_start`** für Entry-only ohne Hedge.
- **`assess_preview_sync`**: Entry-only mit leeren `action_lines` → **SYNCED** (keine Ghost-Lines).
- **`live_prepare`**: Entry-only-Transfer ohne Hedge; Strategy Qty/Type/Limit aus Panel.
- **UI**: Entry/Hedge/Modus/Validierungsgründe; Entry-only-Warnung; START nur mit **`user_confirmed_entry_only_no_hedge`**.
- **`activate_deferred_orders`**: blockiert ohne gültige Hedge-Konfiguration (keine stillen Hedge-Orders).

## Browser flow (acceptance)

1. Qty/Preis → Prepare Long (kein SIM Fill)
2. LIVE-Setup übernehmen → `preparation_mode=entry_only`, Qty übernommen, Revision ↑
3. LIVE-Setup prüfen → Entry gültig **JA**, Exchange ohne Blocker, START aktiv (REAL-Arming vorausgesetzt)
4. START → explizite Entry-only-Bestätigung (keine Order in Tests)

Mit Hedge-Lines auf Chart: **full_hedge** wie P1C/P1H-B.

## Tests

- `test_hlm_p1hc_entry_only_preparation_v1.py` (200/400, mit/ohne Lines, START-Confirm, UI-Gate)
- P1H-B, P1C, P1H, P1H-A regression **green**

## Deploy

**Kein Production-Restart** in diesem Schritt.

Recovery-Tag: **`HLM_P1HC_INDEPENDENT_REAL_ENTRY_PREPARATION_PASS`**