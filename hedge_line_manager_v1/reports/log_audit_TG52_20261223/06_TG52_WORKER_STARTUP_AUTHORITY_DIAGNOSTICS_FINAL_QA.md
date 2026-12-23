# HLM_V2_WORKER_STARTUP_AUTHORITY_DIAGNOSTICS — Final QA: DEV_VERIFIED

**Marker:** `HLM_V2_WORKER_STARTUP_AUTHORITY_DIAGNOSTICS_DEV_VERIFIED`
**Mode:** CONTROLLED / READ_ONLY / INDEPENDENT_VERIFICATION
**Baseline:** `23353e0e261bc898e3e58c7ed526f4b3d453960f`
**Kandidat:** `/home/telgenbuescher/projects/hlm-v2-worker-startup-authority-diagnostics-wt-20261223` (uncommitted)
**Vorgänger:** `04_…_QA_BLOCKED.md` (Befund B: Tick-Diagnostics ohne JSONL-Senke) → Korrektur in `05_…_QA_PENDING.md`
Keine Implementierung, kein Commit, kein Deploy, kein Restart. SHORT unangetastet.

## A — JSONL-Befund behoben: JA

- `emit_worker_tick_outcome_trace()` (Bridge:191) emittiert `worker_tick_outcome` via bestehendes `trace_emit` (try/except-pass wie Nachbar-Emits); Aufruf (:1925) direkt vor `return tick_out` — jeder Voll-Tick.
- `emit_ws_ingest_only_complete_trace()` (Bridge:225) ersetzt den Inline-Emit (:919, vor `return ingest_out`) mit identischen Alt-Feldern (`worker_tick_id`, `results_count`, `applied_execution_ids`, `lifecycle_followup`) + beiden Diagnostics-Dicts. Kein doppeltes Outcome-Event auf dem Ingest-Pfad.
- `worker_tick_outcome` in `_STANDARD_EVENT_TYPES` (`hlm_execution_trace_v1.py:84`) → Emission ab STANDARD.

## B — Persistente Log-Ausgabe: NACHGEWIESEN

Neuer Test `test_hlm_worker_startup_authority_diagnostics_jsonl_v1.py` schreibt über die echte Trace-Pipeline (Queue→Writer) in eine isolierte JSONL-Datei und liest sie von Disk zurück; unabhängig reproduziert (s. F):
- `worker_tick_outcome` (STANDARD) mit `session_persist_diagnostics` + `startup_authority_diagnostics`.
- Persist-Erfolg / Stale-Konflikt / Persist-Fehler als unterscheidbare JSONL-Payloads (`persist_successful`/`stale_revision_conflict`/`error_class`: `HlmSessionRevisionStaleError` vs. `RealSessionPersistError`), parametrisiert.
- `ws_ingest_only_complete` (DEBUG) mit beiden Dicts; kein `worker_tick_outcome` auf demselben synthetischen Tick.
- Authority vor/nach (`authority_before_tick`/`authority_after_tick`, `startup_authority_marked`, `skip_mark_reason`) und `economics_blocked` im Payload.
- Call-Site-Verdrahtung per Code-Inspektion verifiziert (Helpers werden mit `tick_trade_generation` und den finalisierten Dicts an beiden Returns aufgerufen; Diagnostics-Finalisierung liegt vor beiden Emits).

## C — Korrelation: PASS

Trace-Zeilenfelder `symbol`, `live_setup_id`, `trade_generation` (int-konvertiert im Helper) + Payload `worker_tick_id` und `startup_authority_diagnostics.trade_generation`; Test assertet alle Felder in der gelesenen JSONL-Zeile (TG 52).

## D — Production-Trace-Modus (nur lesend festgestellt): FULL

- Prod-Prozess :3000 (PID 2192570): `HLM_EXECUTION_TRACE_MODE=FULL` in `/proc/<pid>/environ`.
- Neueste Prod-Trace-Zeilen: `trace_mode: FULL` (23.12.2026 10:47Z).
- In FULL emittiert `_should_emit` alle Events → `worker_tick_outcome`, `ws_ingest_only_complete` und `post_fill_rest_reconcile_started` werden beim nächsten Live-Test vollständig protokolliert. Keine Config-Änderung vorgenommen.
- Residual-Hinweis (nicht blockierend): Bei einer künftigen Absenkung auf STANDARD würde der Ingest-Pfad über `ws_ingest_only_complete` (DEBUG-Event) keine Persist-/Startup-Diagnostics mehr schreiben; `worker_tick_outcome` (STANDARD) deckt nur Voll-Ticks ab.

## E — Finaler Diff vs. 23353e0e: rein diagnostisch

4 geänderte Dateien (+279/−22) + 1 neue Testdatei. Korrektur-Hunks: 2 Emit-Helfer, 2 Call-Sites, 1 Allowlist-Zeile. Übriger Diff = Tranche 1 aus `04_…` (A/C/D dort PASS). Keine funktionalen Änderungen an Guards (`block_snapshot_current`-OR unverändert, benannt), Snapshot-Skip, REST-Aufrufen, Persistenz (inkl. `except: pass`/Re-Raise-Semantik), Trading, Accounting, Locks, Queue oder State Machine. Startup-Markierung (`_maybe_mark…`) nur mit Feld-Zuweisungen an bestehenden Early-Returns.

## F — Tests: 18 passed (unabhängig reproduziert)

```bash
cd <worktree>/dashboard
PYTHONPATH="<worktree>/src:$PYTHONPATH" python3 -m pytest \
  research_charts/tests/test_hlm_worker_startup_authority_diagnostics_jsonl_v1.py \
  research_charts/tests/test_hlm_central_post_fill_reconcile_v1.py \
  research_charts/tests/test_hlm_v2_ws_rest_worker_bridge_v1.py -q
# 18 passed in 1.30s
```
Keine Browser-Harnesses, keine Vollklone.

## Exakte Runtime-Dateien für späteres Byte-Deployment (3)

| Datei | Änderung |
|---|---|
| `src/hlm/reconciliation/post_fill_reconcile.py` | `reconcile_trace_diagnostics`-Parameter + Payload-Merge, Skip-Trace |
| `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py` | Block-Term-/Snapshot-Diagnostics, Persist-/Startup-Dict-Aufzeichnung, Emit-Helfer + Call-Sites (`worker_tick_outcome`, `ws_ingest_only_complete`) |
| `dashboard/research_charts/hlm_execution_trace_v1.py` | `worker_tick_outcome` in `_STANDARD_EVENT_TYPES` (+1 Zeile) |

Nicht-Runtime (Tests/Doku): `dashboard/research_charts/tests/test_hlm_central_post_fill_reconcile_v1.py` (modifiziert), `dashboard/research_charts/tests/test_hlm_worker_startup_authority_diagnostics_jsonl_v1.py` (neu), `hedge_line_manager_v1/reports/log_audit_TG52_20261223/` (Doku, untracked).

STOP.
