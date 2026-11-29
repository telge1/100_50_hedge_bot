# DLR-P5B — Live Full-Orderbook & Market Activity Infrastructure Audit

**Status:** `DLR_P5B_LIVE_INFRASTRUCTURE_REUSE_FEASIBLE_WITH_LIMITATIONS`  
**Modus:** Read-only Code- und Prozessanalyse (keine Implementierung)

---

## Executive Summary

Die Live-Walls-/Full-Orderbook-Kette ist **real und produktiv**: Dashboard → FastAPI → Unix-Socket → `orderbook_v2_live` (ram-only) → Bybit Full OB (`orderbook.full.{symbol}`). **Best Bid / Best Ask / Mid** sind im Collector kanonisch implementiert (`FullBookState.mid()`).

Es gibt **keine** fertige **15-Minuten-Sekunden-Mid-Zeitreihe** pro On-Demand-Symbol. M1 benötigt **901** Sekundenwerte (`mid[t-900:t]` inkl. Endpunkt). Eine Market-Activity-Score-Anbindung ist daher **konzeptionell machbar ohne zweites WebSocket**, aber **nur mit einem neuen Backend-Sampler/Ringbuffer** innerhalb des bestehenden Collectors plus einer **neuen read-only API** — **nicht** durch Auswertung der bestehenden 2s-`ob1000-levels`-Polls im Frontend.

Frozen **DOGEUSDT**-M1-Koeffizienten sind mathematisch anwendbar, aber **nicht** für andere Coins validiert (P5A/P4).

---

## Part A — Live Orderbook Infrastructure

### 4. Call-Chain (code-traced)

| Schritt | Komponente | Pfad / Port |
|--------|------------|-------------|
| 1 | Research UI | `static/js/research/research_charts.js` |
| 2 | OB aktivieren | `state.obl.enabled` (+ Multi: erzwungen), `depth` 0 = FULL |
| 3 | Lease | `ensureOb1000Lease()` → `POST /api/research/ob1000/lease` |
| 4 | Full collector | `ensure_full_collector_for_depth(0)` → `ob_full_lifecycle.py` |
| 5 | Prozess | `python -m orderbook_analyse.orderbook_v2_live --mode ram-only` |
| 6 | IPC | Unix `/run/user/{uid}/orderbook_ob1000.sock` |
| 7 | Manager | `FullBookOnDemandManager` + `LeaseManager` |
| 8 | Bybit | REST `full_orderbook` + WS `orderbook.full.{SYMBOL}` |
| 9 | UI-Daten | `GET /api/research/ob1000-levels?symbol&lease_id&depth` alle **2s** (FULL) |
| 10 | Chart | `chart.setOrderbookLevels()` (Walls-Darstellung) |

**Single Chart:** ein `state.obl1000`-Lease pro Tab (`sessionStorage`).  
**Multi 2×2:** je Pane eigene `lease_id` (`research.ob1000.lease_id.{paneId}`), gemeinsamer Heartbeat-Timer.  
**Depth 200:** lokales OB200-Shadow-Replay — **kein** Live-Full-OB-Lease.

### 5. Collector-Lebensdauer

| Frage | Befund |
|--------|--------|
| Aktivierung | Nur wenn **Orderbook-Layers aktiv** (`obl.enabled`) **und** depth **0 oder 1000** **und** kein Historical Replay |
| Checkbox aus | `stopOb1000Lease()`, kein Heartbeat → TTL-Ablauf |
| OB unsichtbar aber an | Refresh läuft solange `enabled`; Polling pausiert bei `document.hidden` |
| Symbolwechsel | Altes Lease `stopOb1000Lease`, neues `acquire` |
| Tab schließen / Reload | `beforeunload` → `release` (sendBeacon); Reload: neue Session möglich, altes Lease läuft aus |
| Dashboard zu | Heartbeat endet → **~45s TTL** → Unsubscribe wenn refcount 0 |
| Gleiches Symbol, mehrere Panes | **Mehrere lease_id**, aber **ein WS** pro (symbol, depth) solange refcount > 0 |
| Subscription-Verwaltung | **Ja:** `LeaseManager` in `on_demand_lease.py` |

**Lease-TTL:** default **45s** (`OB_V3_ON_DEMAND_LEASE_TTL_SEC`). **Heartbeat:** Frontend **15s**, Config **15s**. Ablauf ohne Heartbeat → `expire_due` → WS-Abmeldung wenn letzter Lease.

**Kapazität:** `FullBookOnDemandManager` nutzt `OB_V3_FULL_BOOK_MAX_ACTIVE` (Code-Default **3** parallele `orderbook.full.*` Topics). Separat: `OB_V3_ON_DEMAND_MAX_ACTIVE=8` in `orderbook_analyse/.env` betrifft den OB1000-On-Demand-Pfad. Multi-Coin-FULL kann **`capacity_reached` (HTTP 429)** auslösen, wenn mehr Topics aktiv sind als das FULL-Cap.

### 6. Orderbook-Daten & Mid

- **Topic Full:** `orderbook.full.{symbol}` (`full_orderbook_topic()`)
- **Mid kanonisch:** `FullBookState.mid()` = `(max(bids)+min(asks))/2`
- **Snapshot API:** liefert aggregierte UI-Level + `timestamp_utc`, `sequence`, `freshness_*` — **kein** Mid-Verlauf
- **1s-Mid-Historie Live:** **nicht vorhanden** für On-Demand-Symbole
- **Ringbuffer:** Flight Recorder `BoundedRawRingBuffer` speichert **Roh-WS** (~10 min default), **nicht** 1s-Mid; im Dashboard-Spawn **deaktiviert**
- **Persistent:** ram-only Spawn schreibt **kein** CH; `orderbook_features_1s_v2` ist **anderer** Pfad (OB200-Aggregat, historisch ab ~Aug 2026 stale)

**Laufzeit (29.11.2026):** Prozess `orderbook_v2_live --mode ram-only` (PID 2228739), Socket vorhanden.

---

## Part B — Original M1

### 7–8. Exakte Feature- & Sampling-Semantik

Implementierung: `ob_forschungsarbeiten/src/dlr_p4/features.py` → `_range_vol(mid, t, width)`.

| Feature | Fenster | Pfadlänge | Formel |
|---------|---------|-----------|--------|
| `previous_price_range_*` | 300 / 900 s | **301 / 901** | `(max/min-1)*100` auf `mid[t-W:t+1]` |
| `realized_volatility_*` | 300 / 900 s | 301 / 901 | `std(diff(log(path)), ddof=1)` |
| `absolute_price_return_*` | 300 / 900 s | 2 Punkte | `abs(pct_change(mid[t], mid[t-W]))` |

**Historische Mid-Quelle:** `pass_day.stream()` — `mid[idx]` an UTC-Sekundengrenzen **vor** Verarbeitung der Events in Sekunde `idx` (konsistent mit `dlr_p2/replay.py` `START_OF_SECOND`).

**Fehlende Werte:** ein nicht-finiter Punkt im Pfad → alle drei Features `None` für dieses Fenster.

**Standardisierung Live:** frozen `mean`/`std` pro Spalte (DOGE-Kalibrierung), dann logistische Regression mit 6 Koeffizienten (siehe `canonical_m1_inventory.json`).

---

## Part C–G — Integration, Warmup, Multi-Coin, Performance, Storage

### Warmup (11–12)

Beim **neuen** Chart-Open: **0–15 min** Mid-Historie — **muss aufgebaut werden**. Kein Ersatz durch Kerzen (P5A: schlechtere RV). Statusmodell vorgeschlagen: `NOT_SUBSCRIBED | WARMUP (8:32/15:00) | READY | STALE | DATA_GAP | RECONNECTING` — heute **kein** Score ohne 901 gültige Sekunden.

### Multi-Coin (13)

Nur **tatsächlich geleaste** Symbole tragen WS-Last. Pro Symbol eigener Ring + eigener Score vorgesehen. **Mehrere Charts gleiches Symbol:** Daten **wiederverwendbar** auf Collector-Ebene (ein Buch), Frontend pollt trotzdem **pro Pane**.

**M1-Modell:** nur **DOGEUSDT** kalibriert/validiert — andere Coins **nicht** blind übertragen.

### Performance (14–15)

Theoretisch **~7 KiB** Mid-Ring/Symbol; Feature-CPU trivial. Gemessen wurde hier **kein** Live-Lasttest. **Empfohlene Score-Update-Frequenz:** 15-Minuten-Raster (wie P4) oder bewusst sekündlich mit **neuer** Validierung — **nicht** bei jedem WS-Delta alle 6 Features.

### Persistente Sekunden-Mid (16)

Keine passende Tabelle für Full-OB-Mid heute. Optionales Tagesvolumen ~**4 MiB/Symbol** (theoretisch). Ermöglicht künftige Forschung **ohne** Archive-Replays, wenn Semantik dokumentiert wird.

---

## Part H — Abschlussfragen A–X

| ID | Kurzantwort |
|----|-------------|
| **A** | Chart laden ≠ OB an. Mit OB (FULL): Lease → Collector → WS → 2s-Level-API → Walls. |
| **B** | `orderbook_v2_live` ram-only (ggf. via Dashboard gespawnt bei depth=0). |
| **C** | `FullBookState.bids/asks` Dicts; Mid via `.mid()`. |
| **D** | **Ja** — `full_book_state.py`. |
| **E** | **Historisch ja** (Replay-Arrays); **live On-Demand nein** (nur aktueller Snapshot). |
| **F** | **Ja**, WS + Buch wiederverwendbar. |
| **G** | **Ja**, kein zweites WS nötig. |
| **H** | **Bester Punkt:** 1s-Mid-Sampler **im Collector** + read-only **Market-Activity-API** im Dashboard-Backend. |
| **I** | Live reproduzierbar **wenn** Sekundensampling an `pass_day`-Semantik angeglichen wird (float vs Tick-Preis testen). |
| **J** | Live: `event_ts_ms`, `cts_ms`, `receive_time_ns`; Verfügbarkeit oft **lokal**, nicht Exchange-Sekunde. |
| **K** | **15 min sammeln** nach erstem Lease; kein fertiger Warmup-Store. |
| **L** | Reload: Lease-Neustart; Symbolwechsel: release+reacquire; Ring im Collector kann Symbol behalten wenn refcount>0. |
| **M** | Full-OB: `resync`, `gap_count`, `subscription_state` in Runtime; Mid-Lücken → `DATA_GAP`. |
| **N** | **Ja** auf Collector (ein Buch); Frontend deduplizieren bei Poll. |
| **O** | Theoretisch gering (siehe `resource_estimates.json`); **nicht** gemessen. |
| **P** | **Backend** (Collector + API), nicht Frontend-Polling. |
| **Q** | **Ja**, dieselben 6 Features aus `_range_vol` auf Mid-Array. |
| **R** | **Nur DOGE** frozen validiert; technisch einsetzbar, ökonomisch **riskant** für andere Coins. |
| **S** | Live vs Archive-Parität, Latenz-Audit, per-Coin-Rekalibrierung, nicht-überlappende vs Live-Score-Validierung. |
| **T** | Kompakter 1s-Mid-Append im Collector oder dedizierte CH-Tabelle (später); **keine DB in P5B**. |
| **U** | Neu: Sampler/Ring in `orderbook_analyse`, Socket/API in Dashboard; optional Chart-Overlay. Nicht: `ob1000-levels`-Poll als Feature-Quelle. |
| **V** | Frozen P4, P4-Artefakte, Lease-Protokoll, WS-Parser, Trading/PD1/OPI/CVD unverändert ohne Review. |
| **W** | **Keine zweite** Full-OB-Rekonstruktion; **nutzen** vorhandenes `FullBookState`. |
| **X** | **Collector-seitiger Mid-Ring + zentrale API** — ein WS, ein Buch, alle Charts, kausaler Warmup, kein 2s-Spam. |

---

## Architekturübersicht (Labels)

```
Browser Charts                    [EXISTING]
    ↓
/api/research/ob1000/*            [EXISTING — UI levels only]
    ↓
orderbook_v2_live + FullBook      [EXISTING — REUSABLE]
    ↓
1s Mid Ring + Warmup FSM          [NEW_COMPONENT_REQUIRED]
    ↓
dlr_p4.features._range_vol        [REUSABLE — research import]
    ↓
dlr_p4 frozen M1 (DOGE)           [EXISTING — symbol-specific]
    ↓
/api/.../market-activity          [NEW_COMPONENT_REQUIRED]
    ↓
Chart overlay                     [OPTIONAL — slow poll]
```

---

## Artefakte

- `results/dlr_p5b_live_audit/existing_component_inventory.json`
- `results/dlr_p5b_live_audit/collector_lifecycle.json`
- `results/dlr_p5b_live_audit/canonical_m1_inventory.json`
- `results/dlr_p5b_live_audit/possible_integration_points.json`
- `results/dlr_p5b_live_audit/resource_estimates.json`
- `results/dlr_p5b_live_audit/architecture_recommendation.md`

---

## Sicherheitsbestätigung

```
READ_ONLY_ARCHITECTURE_AUDIT
NO_PRODUCTION_CHANGES
NO_DASHBOARD_CHANGES
NO_NEW_WEBSOCKET_CONNECTIONS
NO_NEW_COLLECTORS
NO_EXISTING_COLLECTOR_CHANGES
NO_EXISTING_INDICATOR_CHANGES
NO_DATABASE_WRITES
NO_NEW_HISTORICAL_DOWNLOADS
NO_SERVICE_RESTARTS
NO_LIVE_ORDERS
NO_GIT_COMMIT
NO_GIT_PUSH
```