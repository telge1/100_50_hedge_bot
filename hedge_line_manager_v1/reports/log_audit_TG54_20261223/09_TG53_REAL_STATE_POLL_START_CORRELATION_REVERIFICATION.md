# HLM_V2_TG53_REAL_STATE_POLL_START_CORRELATION_REVERIFICATION — DEV_VERIFIED

**Marker:** `HLM_V2_TG53_REAL_STATE_POLL_LIFECYCLE_DEV_VERIFIED`
**Mode:** CONTROLLED / READ_ONLY / INDEPENDENT_VERIFICATION
**Baseline:** `6620ce0a` · **Kandidat:** `hlm-v2-tg53-real-state-poll-lifecycle-wt-20261223` (uncommitted)
**Vorgänger:** `07_…_FINAL_QA.md` (1 blockierender Race-Befund) · `08_…_CORRELATION_FIX_QA_PENDING.md`
Keine Implementierung, kein Commit/Deploy/Restart, keine Exchange-Writes, SHORT unangetastet.

## 2. Offener QA-Blocker: geschlossen (am tatsächlichen START-Handler verifiziert)

- **Korrelationsgebundenes Clearing:** `clearRealStartRequestInFlight(sym, correlationId)` löscht nur bei Symbol- **und** Korrelations-Match; serverbestätigende Pfade (Poll-Confirm in `applyRealStateBody`, Safe-Reset) nutzen das separate `clearRealStartRequestInFlightForSymbol`.
- **Poll bestätigt REAL → verspätete START-Ablehnung:** Poll-Confirm löscht den In-flight-Slot; die späte Response scheitert an `realStartResponseCorrelationMatches` → `start_response_stale` + Early-Return **vor** jeder Flag-/Poll-Änderung. REAL-Flag und Polling bleiben aktiv. ✓
- **Alte Korrelation A vs. neuere B:** Überlappender Dispatch wird unterdrückt (`start_suppressed`, kein zweiter START); symbolfremde/ältere Responses matchen nicht und geben den Slot von B weder frei noch zurück. ✓
- **Verspätete Erfolgs-Response:** Bei noch armiertem Slot zusätzlich durch `shouldApplyIncomingRealState(..., {source:"start_response"})` (TG/Revision) gegen neueren State geschützt; nach Poll-Confirm greift der Korrelations-Early-Return. Busy-Clear (`live_start`) erfolgt in beiden Fällen wie bisher vor der Verzweigung (lokaler Zustand wird freigegeben). ✓
- **Nach Reset/Symbolwechsel:** Reset löscht symbolbezogen; alte Response → kein Match → wirkungslos (kein Flag-Reset, kein Poll-Stop). ✓
- **Eindeutige Ablehnung ohne bestätigte Session:** Match + `sessionAlreadyLive=false` → Slot-Clear (korrelationsgebunden), Koordinations-Flag aus, `ensureRealPoll` beendet Timer korrekt. ✓
- **Ablehnung bei bereits bestätigter Session** (`sessionAlreadyLive`): Cleanup wird übersprungen (`start_rejected_ignored_confirmed_session`), Flags/Polling unberührt; Slot wurde korrelationsgebunden bereits freigegeben. ✓
- **Kein automatischer Retry:** Catch-Pfad unverändert (Busy-Clear + Rethrow); Stale-Pfade dispatchen nichts. ✓
- Alle Polling-Lifecycle-Kriterien aus `07_…` §3 (Idempotenz, Kadenz-Erhalt, lesender Abgleich ab Klick, keine gefakten REAL-Flags, `worker_tick:false`) unverändert wirksam.

Hinweis (akzeptiert, nicht blockierend): Nach Poll-Confirm liefert der verspätete START-Response-Pfad die Erfolgs-Feinschritte (`refreshRealState(full)`/`refreshLivePreview(finalize)`) nicht mehr aus — der bestätigte Poll-State ist bereits angewendet, Polling läuft weiter; Preview-Sync ist ein unabhängiger Bestandspfad.

## 3. Fokussierte Regression (unabhängig reproduziert)

- `node dashboard/tests/test_hlm_tg53_real_state_poll_lifecycle_v1.js` → **PASS** (inkl. verspätete Ablehnung nach Poll-REAL, Korrelations-Mismatch, Overlap-Suppression)
- `node …/test_hlm_chart_p4_confirmed_state_refresh_v1.js` → OK
- `node …/test_hlm_chart_p3_drag_end_overlay_retry_v1.js` → OK
- `node …/test_hlm_direct_state_push_canonical_overlay_id_v1.js` → OK
- `pytest test_hlm_p5a_ensure_real_poll_cadence_v1.py` → 6 passed, 1 failed: `test_refresh_coalescing_unchanged` — **unveränderter Baseline-Fehler @ `6620ce0a`** (bereits in `07_…` §5 klassifiziert: Literal fehlt in Baseline-JS), nicht diffverursacht.

## 4. Scope: PASS

Runtime-Diff ausschließlich `dashboard/static/js/research/hlm_hedge_manager_v1.js` (+133/−5 vs. `6620ce0a`, inkl. Poll-Lifecycle-Tranchen). Keine Änderungen an Trading/Accounting, Order-Amend, SSE, Overlay-Buildern, Worker-Engine oder Startup-Authority; **Plan B nicht Bestandteil**.

## 5. Koordination (für den autorisierten Writer, §8.2)

Status unverändert gemäß Doc-QA in `07_…` §2 (`COORDINATION_DRAFT_QA_PASS_WITH_WRITER_CONDITIONS`): Der autorisierte Writer darf die TG53-Poll-Lifecycle-Trilogie (Plan A + Pending-START + Korrelation) nun als **DEV_VERIFIED** (dieser Marker) in `HLM_PARALLEL_DEVELOPMENT_STATUS.md` eintragen; **keine** SHORT-P1B-Step-2+-Freigabe und **keine** Production-Deploy-Behauptung ableiten. Kandidat ist uncommitted, nicht deployed.

STOP.
