# DLR-P5C — Historical ClickHouse & Full-Orderbook Data Audit

**Status:** `DLR_P5C_HISTORICAL_FULL_OB_AVAILABLE_WITH_LIMITATIONS`  
**Modus:** READ-ONLY (ClickHouse SELECT, lokales `du`, kein Download, keine DB-Writes)

---

## Executive Summary

In ClickHouse gibt es **keine** durchgehende **Full-Orderbook-Delta-Historie** für das P4-Fenster (2026-10-27 … 2026-11-25). Für **ältere** Zeiträume liegen jedoch **1s-Mid-Preise** und **OB1000-Snapshots** vor:

| Quelle | Art | Mid/BBO gespeichert? | Full-OB-Rekonstruktion nötig? |
|--------|-----|----------------------|-------------------------------|
| `orderbook_features_1s_v2` | OB200-1s-Aggregat | **Ja** (`mid_price`, BBO) | **Nein** für M1-Features |
| `research_ob1000_snapshots_1s` | ~1 Hz Snapshots + Level-Arrays | **Ja** (`mid`, `best_bid`, `best_ask`) | **Nein** für Mid; Level-Forschung optional |
| `research_orderbook_1s` | abgeleitete 1s-Serie | **Ja** | Nur Pilot (Minuten) |
| P4 lokale Replay-Artefakte | Sekunden-`mid[]` aus Archives | **Ja** (kanonisch P4) | Ja (bereits erfolgt in P4) |

**DOGEUSDT:** 92 Kalendertage **OB200-Features** bis **2026-09-25** (davon Sep 20–25 jeweils **86400** gültige Sekunden/Tag). **0 Zeilen** im P4-Vergleichsfenster in CH.  
**M1 rückwirkend aus CH:** technisch **ja** auf Tagen mit lückenloser 1s-`mid_price`-Abdeckung; **nicht** für die P4-Validierungstage ohne Archive-Replay.

---

## 1. Dateninventar (gemessen)

### ClickHouse (relevant)

| Symbol (Auswahl) | Tabelle | Tiefe | Erster TS (UTC) | Letzter TS (UTC) | Tage m. Daten | Volle 86400s-Tage | Speicher (Tabelle gesamt) |
|------------------|---------|-------|-----------------|------------------|---------------|-------------------|---------------------------|
| DOGEUSDT | `orderbook_features_1s_v2` | 200 | 2026-06-26 | 2026-09-25 | 92 | 6 (20.–25.09. geprüft) | ~59,6 GiB (alle Symbole) |
| DOGEUSDT | `research_ob1000_snapshots_1s` | ~1000 | 2026-09-06 | 2026-09-26 | 19 | **1** (2026-09-18) | ~16,1 GiB (57 Symbole) |
| DOGEUSDT | `research_orderbook_1s` | abgeleitet | 2026-08-29 11:45 | 12:29 | 1 | 0 | ~0,4 MiB |
| BTCUSDT | `research_ob1000_snapshots_1s` | ~1000 | 2026-09-06 | 2026-09-19 | 14 | 0 in Stichprobe | (in 16,1 GiB) |
| BTCUSDT | `research_orderbook_1s` | abgeleitet | 2026-08-31 18:30 | 19:29 | 1 | 1 Stunde | — |
| (51+ Symbole) | `research_ob1000_snapshots_1s` | ~1000 | überwiegend 2026-09-22 … 26 | — | 5–20 | selten voll | — |

**Keine** CH-Tabelle mit Name `full_ob_*` oder Orderbook-Deltas (align mit früheren Audits: `orderbook_deltas` abgeschaltet).

### Lokal (Shadow, nur Größe)

| Pfad | `du` |
|------|------|
| `ob1000_v1` | 14G |
| `full_ob_v1` | 6,0G |
| `full_ob_edge_flight_recorder` | 1,6G |
| `ob200_v3` | 3,8G |

Detaillierte Symbol-/Tageskatalogisierung der Shadow-Dateien: **nicht** in P5C (Scope CH + Pilot).

### P4-Sekunden-Mid (bereits vorhanden)

`ob_forschungsarbeiten/results/dlr_p4/` — Features/Labels aus **Bybit-Archiv-Replay** (`pass_day.stream`), **nicht** aus ClickHouse. Das ist die **kanonische** historische M1-Basis für Okt/Nov 2026.

---

## 2. Historische M1-Berechnung

| Anforderung | Befund |
|-------------|--------|
| 301 / 901 Mid-Samples | `_range_vol` benötigt `mid[t-W:t+1]` — auf **vollem UTC-Tag** mit 86400 `mid_price` **erfüllbar** |
| `START_OF_SECOND` | P4: `pass_day.remember` an Sekundengrenze. CH: `bucket_start` = 1s-Aggregat aus OB200-Live-Pipeline — **Parität zu P4 nicht für Okt/Nov belegt** |
| Tick vs Float | P4: Tick-Skala im Replay; CH: `Decimal`→float — Pilot auf 2026-09-25: `_range_vol` **liefert finite Werte** |
| P4-Fenster in CH | **0 Rows** → M1-Scores für P4-Validierung **nur** aus Replay/Archiv, nicht aus CH |
| Full-OB-Rekonstruktion | **Nicht nötig**, wenn `mid_price` aus `orderbook_features_1s_v2` oder `research_ob1000_snapshots_1s.mid` |

**Mini-Pilot (kein Volllauf):** DOGE 2026-09-25, 86400 gültige `mid_price`-Sekunden; Smoke `t=4500`: RV5m ≈ 1,15×10⁻⁴, Range5m ≈ 0,43 %.

---

## 3. Chart-Indikator (Konzept, keine Implementierung)

| Baustein | Vorhanden | Nutzung für Market Activity |
|----------|-----------|----------------------------|
| Stochastic / OPI | `GET/POST /api/research/indicators`, `oscChart` in `chart.js`, OPI-Chunk-Cache in `research_charts.js` | **Vorbild:** Backend berechnet Serie, Frontend **pollt** sichtbaren Bereich, **timeScale** synchronisiert |
| Historische Serie | OPI: CH-Trades in Chunks | Neues Endpoint: **vorberechnete Scores** oder **Mid-Chunks** aus CH/Server, nicht im Browser |
| Live | OPI 5s/Chunk-Pattern | Live-Score aus Collector (P5B), Overlay **15–60s** Poll |
| Multi 2×2 | Pane-lokale State + gemeinsame Zeitachse | Ein API-Cache pro Symbol, alle Panes teilen Daten |
| Warmup | — | UI-Status `WARMUP x/15:00`; historische CH-Daten **vor** Live können Warmup **verkürzen**, wenn Zeitraum überlappt |
| Kein Replay pro Chart-Open | OPI-Chunk-Cache, `OPI_CHUNK_SECONDS` | Analog: **einmalige** Server-Sequenz / materialisierte Score-Parquet oder CH-Query mit hartem Limit |

**Nicht** bei jedem Chart-Open volles OB-Replay: CH-`mid` oder materialisierte Score-Zeitreihe nutzen.

---

## 4. Git-Recovery

| Feld | Wert |
|------|------|
| Repo | `pools+ob+delta_bot` |
| Branch | `pools-ob-delta-bot` (= `origin`) |
| Ahead | **0** |
| HEAD | `6cf36153` |
| Working tree | **stark dirty** (Dashboard, PD1, Tools, …) |
| Tags | `recovery-after-pd1-1h-20261110`, diverse `backup/live-pre-*` |

**Empfehlung:** Vor Implementierung **Feature-Branch** + `recovery-market-activity-YYYYMMDD` Tag/Commit nur für Indikator-Pfade; **nicht** auf dirty `pools-ob-delta-bot` direkt bauen.

---

## 5. Abschlussfragen A–L

| ID | Antwort |
|----|---------|
| **A** | CH: OB200-1s-Features (~186M Zeilen), OB1000-1s-Snapshots (~21M), Pilot-1s-Tabellen; **kein** Full-OB-Delta-Store. Lokal: große Shadow-Archive. P4-Mid: Replay-Parquets. |
| **B** | OB1000-CH: 57 USDT-Symbole, Schwerpunkt Sep 2026; Features-1s: viele Coins bis **2026-09-25** (DOGE 92 Tage). |
| **C** | DOGE **1** voller 86400s-Tag in OB1000-CH; **6** volle Tage in `features_1s` (20.–25.09.). P4-Fenster: **0** CH-Tage. |
| **D** | **Ja**, auf Tagen mit lückenloser 1s-Mid-Historie + `_range_vol` + frozen M1; **nein** für Okt/Nov-2026 ohne Archive. |
| **E** | **Mid/BBO bereits gespeichert** in CH-Aggregaten; **keine** Full-OB-Rekonstruktion für die sechs M1-Merkmale nötig. |
| **F** | **Ja**, über Backend-Indikator-API + `oscChart`-Pane (wie OPI/Stoch), Daten aus CH vor **2026-09-26**. |
| **G** | **Ja**, wenn historische Scores serverseitig bis „jetzt“ vorgehalten/live fortgeschrieben werden (Nahtstelle definieren). |
| **H** | **Ja** für Chart-Viewport **innerhalb** CH-Abdeckung; **nein** für P4-Okt/Nov ohne separate Mid-Quelle. |
| **I** | Backend: neues Modul Score-Service; API in `research_charts/api.py`; Frontend `research_charts.js` + `chart.js`; optional CH materialization. **Nicht:** `ob1000-levels`-Poll als Feature-Quelle. |
| **J** | Siehe §4; dirty tree, Recovery-Tags vorhanden, 0 unpushed. |
| **K** | P4-Zeitfenster fehlt in CH; START_OF_SECOND vs 1s-Aggregat; OB200≠Full-OB; OB1000-Snapshots oft **Teiltage**; DOGE-M1 nur DOGE-validiert; Git-Arbeitsbaum unrein. |
| **L** | **Bereit für Implementierungs*planung*** mit Branch + klarem Daten-SoT pro Zeitraum; **nicht** bereit, P4-Validierung nur aus CH zu wiederholen. |

---

## 6. Sicherheitsbestätigung

```
READ_ONLY_ARCHITECTURE_AUDIT
NO_DATABASE_WRITES
NO_NEW_DOWNLOADS
NO_NEW_COLLECTORS / NO_WEBSOCKETS
NO_DASHBOARD / PRODUCTION CHANGES
NO_SERVICE_RESTARTS
NO_GIT_COMMIT / NO_GIT_PUSH
```

---

## Artefakte

- `results/dlr_p5c_historical_audit/ch_inventory.json`
- `results/dlr_p5c_historical_audit/symbol_coverage.json`
- `results/dlr_p5c_historical_audit/m1_parity_pilot.json`
- `results/dlr_p5c_historical_audit/git_recovery.json`