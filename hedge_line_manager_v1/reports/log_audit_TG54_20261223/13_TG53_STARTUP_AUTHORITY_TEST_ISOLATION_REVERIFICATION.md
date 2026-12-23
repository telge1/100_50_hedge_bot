# HLM_V2_TG53_STARTUP_AUTHORITY_TEST_ISOLATION_REVERIFICATION — DEV_VERIFIED

**Marker:** `HLM_V2_TG53_WORKER_STARTUP_AUTHORITY_LIFETIME_DEV_VERIFIED`
**Mode:** CONTROLLED / READ_ONLY / INDEPENDENT_VERIFICATION
**Baseline:** `d2ef4c96` · **Kandidat:** `hlm-v2-tg53-worker-startup-authority-lifetime-wt-20261223` (uncommitted)
**Vorgänger:** `11_…_INDEPENDENT_QA.md` (BLOCKED, nur Test-Isolation) · `12_…_TEST_ISOLATION_FIX_QA_PENDING.md`
Keine Implementierung, kein Commit/Deployment/Restart, keine Exchange-Writes, SHORT unangetastet.

## 2. Test-Isolation-Blocker: geschlossen

- **Fixture-Clear:** `resilience_env` leert `_STARTUP_AUTHORITY_GENERATIONS` vor dem Setup **und** im Teardown (nach `yield`). Diff der Datei: nur diese 3 Zeilen (+Import) — **keine abgeschwächten Assertions, keine übersprungenen Tests** (Testzahl unverändert 15).
- **Kein Clear zwischen zusammengehörenden Ticks:** Die Zwei-Tick-Lifetime-Tests bleiben unberührt und bestehen weiterhin (s.u.) — das Clear wirkt nur an der Fixture-Grenze, nicht innerhalb eines Testszenarios.
- **Resilience-Batterie vollständig:** **14 passed / 1 failed** — exakt der Baseline-Stand (`test_duplicate_and_out_of_order_websocket_events`, vorbestehend @ `d2ef4c96`, bereits in QA 11 klassifiziert). Die drei in QA 11 durch Pollution rot gewordenen Tests sind wieder grün.
- **Fokussierte 32er-Batterie:** Lifetime + Central-Post-Fill + Diagnostics-JSONL = **23 passed**; `test_worker_startup_authority_v1.py` = **9 passed**; Summe **32 passed**.

## 3. Runtime-/Lifecycle-Integrität: unverändert gültig

Runtime-Diff gegen `d2ef4c96` identisch zum QA-11-Stand (Bridge +51, Engine +1; die Korrektur berührt ausschließlich Test-Fixtures): frische Engine pro Tick, frischer Ledger-Reload, Authority-Seed nur bei exakter (Symbol, Setup, TG)-Gleichheit, Record nur nach bestätigtem Reconcile + durable Persist, TG-Wechsel/Neustart/Retirement-Cleanup und Revisions-/PA-Blockierungen wie in QA 11 §3 nachgewiesen weiterhin wirksam. Keine zusätzlichen Runtime-Änderungen.

## 4. Plan-A-Integrität (SHA256): PASS

- Datei-SHA256 im Kandidaten: `5e30435563884d05e82ab33a6487ebdb42f91c8639d337922a26d815d8d2da97`
- SHA256 des Blobs `d2ef4c96:dashboard/static/js/research/hlm_hedge_manager_v1.js`: identisch (`5e304355…`). (Git-Blob-ID `d5d5c44c…` ist ein anderer Hash-Typ und wurde getrennt verifiziert — inhaltsgleich.)

## 5. Finale Runtime-Dateien für das kombinierte Deployment (3)

| # | Datei | Herkunft |
|---|-------|----------|
| 1 | `dashboard/static/js/research/hlm_hedge_manager_v1.js` | Plan A, bereits in `d2ef4c96` enthalten (SHA256 oben) |
| 2 | `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py` | Plan B: Prozess-Owner `_STARTUP_AUTHORITY_GENERATIONS`, Seed/Record |
| 3 | `dashboard/research_charts/hlm_worker_engine_v1.py` | Plan B: `retire_setup_trade_state` nullt Authority-Feld (+1) |

STOP.
