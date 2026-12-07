# HLM_POSITION_AUTHORITY_P2A_CANDIDATE_READY

**Zielstatus:** `HLM_POSITION_AUTHORITY_P2A_CANDIDATE_READY`  
**Branch:** `feature/hlm-state-machine-p2`  
**Basis:** P1C `e7cad1a1` · Production `8b932585` · Trace `fbbd9bfc`  
**Scope:** P2A only — Positionsdatenintegrität + Position Authority (kein Coordinator, kein Session-Schema, keine Cancel-Policy-Änderung)

---

## Root Cause

**Ist-Kette (nachgewiesen Trace + Tests):**

`HTTP 503` → `BybitOrderManager._get` → `None` → `fetch_positions` → `[]` → `HlmLiveRealExecutor.reconcile_positions` → `ok=True` → `normalize_reconcile_positions_bundle` → `long_qty=0`.

Fehlgeschlagener Transport wurde als leeres Orderbuch interpretiert (scheinbar Flat).

**Zusätzlicher Audit-Finding:** Worker-Position-Probe las nur dict-`positions.long`; kanonischer `reconcile_positions`-Pfad lieferte list-basierte CCXT-Zeilen → Long-Qty blieb 0.

---

## Datenfluss Nachher

```mermaid
flowchart LR
  REST[_get / position list] --> Read[fetch_positions_read_result / hlm_positions_read_v1]
  Read -->|ok + positions| Rec[reconcile_positions]
  Read -->|transport fail| RecF[reconcile ok=False positions=None]
  Rec --> Norm[normalize_reconcile_positions_bundle]
  RecF --> NormF[ok=False — kein Flat]
  Norm --> Auth[hlm_position_authority_v1.ingest_rest_reconcile]
  Auth --> Bundle[Evidence Bundle + long_state / short_state]
  Probe[hlm_reconcile_positions_probe_v1] --> Worker[autonomous worker long probe]
```

- **Fixed Cycle:** `fetch_positions()` → weiterhin `[]` bei Fehler (Rückwärtskompatibilität Runtime).
- **HLM:** `reconcile_positions` → **fail-closed** bei Transport-/Validierungsfehler.
- **Authority:** bei READ_FAILED **letzter bestätigter Snapshot** mit `freshness=stale` — keine stille Schließung einer bekannten Position.

---

## Geänderte / neue Dateien

| Datei | Änderung |
|-------|----------|
| `fixed_cycle_hedge_bot/order_manager.py` | `last_get_outcome`; `fetch_positions_read_result`; `_get` Fehlerklassifikation |
| `dashboard/research_charts/hlm_positions_read_v1.py` | **neu** — OM-Brücke, Test-Overrides |
| `dashboard/research_charts/hlm_position_authority_v1.py` | **neu** — Evidence Bundle + Zustände |
| `dashboard/research_charts/hlm_reconcile_positions_probe_v1.py` | **neu** — list/dict Probe |
| `dashboard/research_charts/hlm_live_real_execution_v1.py` | `reconcile_positions` strict read |
| `dashboard/research_charts/hlm_reconcile_positions_normalize_v1.py` | `positions is None` → fail-closed |
| `dashboard/research_charts/hlm_autonomous_worker_v1.py` | unified probe |
| `dashboard/research_charts/hlm_execution_trace_v1.py` | `position_authority_decision`; fetch_positions trace timing; `stale_overwrite_risk` |
| `dashboard/research_charts/hlm_live_real_store_v1.py` | pre-write revision/updated_at für Trace |
| `dashboard/research_charts/tests/test_hlm_position_authority_p2a_v1.py` | **neu** — Tests A–N |
| `dashboard/research_charts/tests/test_hlm_execution_trace_root_cause_v1.py` | Erwartung fail-closed |
| `hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh` | P2A-Modul im Bundle |

---

## API-Verträge (P2A)

### `fetch_positions_read_result` → `dict`

- `ok: bool`
- `transport_status`: `success` \| `http_error` \| `retcode_error` \| `timeout` \| `connection_error` \| `json_error` \| …
- `data_validity`: `valid` \| `invalid_shape` \| `invalid_fields` \| `unknown`
- `positions`: `list` \| `None` (`None` = unbekannt, nicht Flat)
- `reason`, `http_status`, `ret_code`, `message`

### `reconcile_positions` → `dict`

- `ok=False` + `positions=None` bei Read-Fehler
- `positions_read` eingebettet für Authority/Trace

### `ingest_rest_reconcile` → Evidence Bundle

Felder gemäß Spec: symbol, live_setup_id, trade_generation, long/short qty & avg, source, timestamps, freshness, transport_status, data_validity, evidence, conflicts, reason, **long_state**, **short_state**.

Zustände: `CONFIRMED_ACTIVE`, `CONFIRMED_FLAT`, `UNKNOWN`, `STALE`, `READ_FAILED`, `CONFLICTING`.

---

## Wiederverwendete Funktionen

- `normalize_reconcile_positions_bundle` (ein Normalizer)
- `HlmLiveRealExecutor.reconcile_positions` (gleiche API, striktere Semantik)
- `BybitOrderManager._get` / `fetch_positions` (Legacy-Vertrag erhalten)
- Trace-Infrastruktur `fbbd9bfc` (erweitert, nicht als Entscheidungsquelle)

---

## Regression

| Bundle | Ergebnis |
|--------|----------|
| `hlm_run_regression_bundle.sh` P2A | **275 passed**, 13 deselected |
| Baseline | 260+ erhalten (+15 P2A-Tests) |

---

## Trace-Korrekturen (minimal)

1. **`fetch_positions_return`:** `last_get_outcome` / Transport **nach** dem `fetch_positions`-Aufruf.
2. **`stale_overwrite_risk`:** Vergleich mit **`pre_write_updated_at`** / **`pre_write_revision`** vor Session-Mutation (`save_real_session`).

Neues Event: **`position_authority_decision`** (FULL Trace).

---

## Offene Strategieentscheidungen (unverändert, P2A)

- Partial Entry Hedge-Timing
- Partial-TP bei Initial-Hedge Partial Fill

Ist-Verhalten unverändert; nur dokumentiert in P1C.

---

## Offene Risiken / Nächste Phasen

| Risiko | Mitigation Phase |
|--------|------------------|
| Vendor `fetch_positions_direct` ohne Transport-Meta | Brücke nutzt `[]` nur bei explizitem Success-Pfad; HLM bevorzugt kanonisches OM |
| Authority noch nicht in Cancel/Coordinator eingebunden | P2B+ gemäß Migrationsplan |
| Accounting-Mismatch nur als `conflicts` | Coordinator-Policy folgt später |

---

## Commit SHA

*(nach Push gesetzt — siehe `git log -1` auf `feature/hlm-state-machine-p2`)*