# TG56 — Independent QA: DEV_VERIFIED

**Verdict:** `TG56_INDEPENDENT_DEV_VERIFIED`
**Mode:** CONTROLLED / DEV_ONLY / INDEPENDENT_VERIFICATION / READ_ONLY
**Baseline:** `0017c7c9` · **Kandidat:** `hlm-v2-tg56-minimal-correction-wt-20261223` (uncommitted)
Keine funktionalen Änderungen durch QA, keine Guards/Fallbacks, kein Commit/Push/Deploy/Restart, keine Exchange-Writes.

## 1. Diff

Exakt 2 Runtime-Dateien vs. `0017c7c9` (+60/−9): `hlm_live_real_worker_bridge_v1.py` (Field-Ownership-Patch an der Post-P1HFG-Persistenz), `hlm_live_real_exit_leg_v1.py` (zwei Rebuild-Korrekturen). Frontend unverändert (kein JS im Diff), SHORT unverändert, Production-Root durch den Kandidaten unberührt.

## 2. TG57-Defekte: Baseline reproduziert, Kandidat korrigiert

Eigener Probe-Lauf auf Baseline-Code (isolierte Session-Store-Umgebung, öffentliche Pfade):

- **Defekt 1 (stale Whole-Doc-Persist):** Operator setzt Long-TP-Override 0.04973 (`bind_manual_override_meta`, confirmed=0.04973) → Baseline-Worker persistiert seine stale `sess_doc` ganz → **Override verloren (`None`), confirmed fällt auf BE 0.04961 zurück**.
- **Defekt 2 (Zero-Write-Rebuild):** Overrides beider Legs 0.04973, Sync ohne Writes (long_tp `unchanged` mit Plan-BE, short_sl `not modified` retCode 34040) → Baseline-`merge_worker_exit_legs` setzt **beide confirmed auf BE 0.04961** zurück.

Kandidat (`test_hlm_tg56_minimal_correction_v1.py`, 4/4 PASS, unabhängig reproduziert): Override + confirmed bleiben erhalten (Patch enthält nur `hedge_lifecycle_p1hfg`); Zero-Write-Rebuild hält beide Legs bei 0.04973; superseded Override (≠ requested) wird **nicht** als confirmed promoviert (bleibt BE); TG55-Operator-Bind auf stale REST weiterhin korrekt.

## 3. Mutations-Audit `process_p1hfg_tick` (§3/§4)

Alle direkten `session_doc`-Schreibzugriffe der Funktion und ihrer Callee-Module (`hlm_hedge_execution_v1`, `hlm_hedge_lifecycle_v1`, Partial-TP-Bind, Lifecycle-Integration) ergeben 8 Top-Level-Keys — **alle** in `_P1HFG_WORKER_OWNED_SESSION_KEYS` enthalten: `position_authority`, `hedge_lifecycle_p1hfg` (via `persist_lifecycle`), `hedge_close_25_fill_confirmed`, `hedge_close_25_fill_confirmed_generation`, `order_map`, `execution_accounting_pending`, `execution_accounting_recovery_recommended`, `exchange_lifecycle_confirmations`. Die übrigen 7 Listeneinträge (`hlm_main_state`, `hlm_order_substates`, `hlm_state_snapshot_meta`, `pending_intent`, `confirmed_position_snapshot`, `opening_writes_blocked`, `partial_tp_fill_history`) sind defensive, von Submit-/Bind-Callees genutzte Worker-Felder. **Keine** operator-eigenen Felder in der Liste (`manual_exit_overrides`, `manual_exit_override_meta`, `exit_legs`). Keine `del`/`pop`-Löschungen auf Session-Ebene in den Callees → `_worker_owned_session_patch` (`after[key]`) kann heute keinen Key verletzen (Residual-Hinweis: künftige Lösch-Pfade müssten den Builder anpassen).

## 4. Snapshot-Erkennung (§5/§6)

`_snapshot_worker_owned_session_fields` nutzt `copy.deepcopy` → auch In-Place-Nested-Mutationen (Lifecycle-Dict, Order-Map-Einträge) werden erkannt; Patch enthält genau die geänderten Worker-Keys. Persistenz via `persist_real_session_patch` (feldselektiv, revisionsgeprüft) → gleichzeitige Operator-Amendments auf Disk bleiben erhalten; bei Stale-Revision wie bisher Fault-Markierung statt stillem Überschreiben. Kein Warteschlangen-/Sync-Layer neu.

## 5. Exit-Leg-Rebuilds (§7), Sequenz (§8/§9)

- `build_exit_leg_record` (prev-Wiederverwendung ohne Fresh-Exchange): Override==requested → Override-Preis als confirmed (er war bei Persist exchange-bestätigt); Override≠requested (superseded) → prev-BE bleibt, keine falsche Promotion.
- `apply_sync_leg_result` (unchanged): Override==prev-confirmed → bestehende Row unverändert (kein Ersetzen durch Plan-`want`); sonst bisheriges Verhalten.
- TG57-Vollsequenz (konsekutive LT/SL-Amends, stale Worker-Persist dazwischen): Kandidat verhindert sowohl Override-Verlust als auch BE-Rückfall und erzeugt über die Syncs keine unbeabsichtigten Exchange-Writes (Zero-Write-Fall bleibt Zero-Write). Stale Planung kann obsolete Targets nicht wiederherstellen: Patch trägt keine Operator-Felder, Rebuild promotet nur bei exakter Override-Gleichheit.

## 6. Fill-Resets, BE, Generation, Closure (§10) / Rollen-Regressionen (§11)

Nicht im Diff und unverändert wirksam: `real_manual_override_reset_on_fill`, BE-Neuberechnung nach Fill (TG55-Sequenz), Generationswechsel über Prozess-Owner (Plan B, Baseline-Erbe), Retirement/Closure-Pfade. Suites für ILTP/Partial/Re-Hedge/Close-Rest s. §8.

## 7. Residual-Risiken an den Whole-Doc-Sites (nicht verändert, wie vorgegeben)

Kandidaten-Zeilen (Checkpoint-Bezug 474/861/1810 in Baseline-Zählung):
- **Early-Tick-Persist (Baseline ~474, Kandidat :511):** `persist_real_session_patch(..., sess_doc)` ganzes Dokument nach Flat-/Accounting-Finalize. Theoretisches Fenster: Operator-Amend zwischen Tick-Load und dieser Persistenz könnte überschrieben werden (feldselektive Persistenz schützt via Revisionsprüfung nur bei Stale-Revision). In TG57 nicht als Ursache reproduziert; Restrisiko dokumentiert, keine Änderung vorgenommen.
- **PA-Recovery (~861, Kandidat :863):** Persistiert bereits ein feldselektives `recovery_patch` (kein Whole-Doc) — Risiko minimal.
- **Closure-Persist (Baseline ~1810, Kandidat :1850):** Ganzes Dokument nach Full-Trade-Closure; Session zu diesem Zeitpunkt terminal — Operator-Amend-Race praktisch irrelevant, Restrisiko nur theoretisch.
Zusatz: Eine korrupte Disk-Session kann Worker-BE-Planung weiter mit falschen Eingaben füttern (Fix 1 verhindert den primären Wipe, keine neue Validierung eingeführt — bewusste Scope-Grenze).

## 8. Regressionsergebnisse (unabhängig ausgeführt)

| Suite | Ergebnis |
|---|---|
| `test_hlm_tg56_minimal_correction_v1.py` | **4/4 PASS** |
| Dynamic-BE-Lifecycle + TG34 + TG44 (Amend-Race, Pending-Intent) + P1HFG | **52 passed** |
| TG55 Confirmed-Long-TP + P6F Exit-Sync + TG30 (s. u.) + TG44 Retirement/Milestone + Dynamic-ReHedge (s. u.) | 40 passed, **2 failed** — beide **Baseline-identisch vorbestehend** (Gegenprobe auf `0017c7c9`: `test_tg30_initial_long_tp_full_chain_carries_bound_order_id`, `test_rehedge_fill_cancels_close_rest_plan`) |
| TG28 (B2 + C-Integration) + Initial-TP-Price-Authority | 25 passed, **1 failed**, 1 skipped — Failure `test_exit_service_drag_success_follows_real_exit` (`0.0503` vs. erwartet `0.05031`) **Baseline-identisch vorbestehend** (Gegenprobe); Skip = Integrationstest mit `pytest.skip("production session snapshot not present on host")` (erfordert Prod-Session-Snapshot auf dem Host, in isolierter Umgebung per Design übersprungen) |
| `test_worker_startup_authority_v1.py` (Worker-Bridge/P1HFG-Umfeld) | **9 passed** |

TG28-Fehlerursache (klassifiziert): Erwartung eines ungerundeten Preises (`0.05031`) gegenüber tatsächlicher Tick-Rundung (`0.0503`) im Exit-Service-Drag-Test — auf Baseline und Kandidat identisch, nicht diffverursacht.

## 9. Unveränderte Bereiche (§15)

Production (kein Deploy/Restart durch diesen Kandidaten), Frontend (kein JS im Diff), SHORT (keine Pfade berührt) unverändert.

STOP.
