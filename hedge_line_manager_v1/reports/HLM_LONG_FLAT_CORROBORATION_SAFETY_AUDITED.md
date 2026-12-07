# HLM_LONG_FLAT_CORROBORATION_SAFETY_AUDITED

**Scope:** Read-only safety audit · **Candidate:** `9f1345ac` · **Prior audits:** `HLM_CANCEL_FLAT_RECONCILIATION_DEPENDENCY_AUDITED` (`338ecc02`)  
**Production ref:** `8b932585` · **Incident refs:** g26 / g29 (`HLM_REAL_HEDGE_CANCEL_RECURRENCE_ROOT_CAUSE_VERIFIED`)  
**Verdict:** Zirkuläre Cancel↔Flat-Abhängigkeit ist gelöst; **Corroboration über Orderbuchmuster ist für g26/g29 nicht sicher**. Deployment **weiterhin nicht freigegeben**.

---

## Executive summary

| Reviewer-Befund | Ergebnis |
|-----------------|----------|
| **1** Buchmuster „Entry weg + Hedge offen“ ≠ Long-Exit | **Bestätigt** — identisch zu Zustand **unmittelbar nach Entry-Fill** (Limit gefüllt, Entry nicht mehr im Open-Book, Hedge-Conditional aktiv). |
| **2** test_a vs test_b unterscheiden sich künstlich im Orderbuch | **Bestätigt** — g29-Realität hatte Hedge **auf dem Buch**; test_a (`open_orders=[]`) blockiert über `no_owned_hedge_on_book`, test_b autorisiert Cancel. |
| **3** `ws_long_fresh` ungenutzt | **Bestätigt** — erfasst in `resolve_*`, nicht an `exchange_corroborates_*` übergeben; WS-Zero-Korridor ohne Freshness/Herkunft. |

**Kernfrage:** Autorisiert `9f1345ac` Cancel im **realistischen g29-Zustand** (Hedge auf Buch, stale REST/BE long=0, `ORDER_CONFIRMED`)?  
**Antwort: Ja** — Pfad `corroborated_positions_flat_entry_closed_hedge_on_book` → `allow_hedge_open_cancel: true`.

---

## 1. g26/g29 mit offener Hedge-Order rekonstruiert

### Zeitachse g29 (Exchange-bewiesen, UTC)

| Phase | Zustand |
|-------|---------|
| 07:58:21–22 | Entry **WS-Fill** promoted, Session `ORDER_CONFIRMED` |
| 07:58:27 | Hedge-Conditional **erstellt** (`1d91cf74…`, Untriggered) |
| 07:58:27 | Worker/BE: **`no_open_positions`** trotz Fill (gleicher Tick) |
| ~07:58:33 | Periodic Tick, REST/BE **long=0**, Hedge noch **offen** → **Cancel** (~6 s) |
| 07:59:15 | Flat-Reconcile nach leerem Buch |

### Disk / Buch zu Cancel-Zeit (logisch)

- `entry_submit_status`: `ORDER_CONFIRMED` (Fill-Proof aktiv)
- `order_map`: Hedge-Ref gemappt, Entry-Limit **nicht** mehr als Open Order auf Exchange
- Open Orders: **Hedge-Conditional** (Untriggered), kein Entry-Open
- Positions-REST (Worker): **long=0** (stale/falsch — Exchange später **500@0.05** bewiesen)
- Accounting (BE): **long=0**

Das ist **dieselbe Signatur** wie „frisch gefüllt + Hedge angelegt“, nicht wie „Long-Exit belegt“.

---

## 2. Code-Pfad `9f1345ac` für diesen Zustand

### `exchange_corroborates_long_flat_for_hedge_cancel`

Reihenfolge (vereinfacht):

1. `entry_terminal_outcome == position_flat_externally` → allow (g29 vor Cancel: **nein**)
2. REST bundle ok, `rest_long==0`, `accounting_long==0` → weiter
3. `ws_long` gesetzt → WS-Zero (in Standard-Periodic-Tick: **ws_long is None**, siehe §4)
4. Open-Book-Zweig:
   - `entry_order_open_on_exchange_book` → **false** (Entry gefüllt, nicht open)
   - `owned_opening_hedge_open_on_book` → **true** (Hedge auf Buch)
   - → **`corroborated_positions_flat_entry_closed_hedge_on_book`** → **allow**

### `resolve_long_position_for_hedge_tick` bei `pending_hedge`

- Bei `corroborated=True` → **`CONFIRMED_LONG_FLAT`**, **`allow_hedge_open_cancel: true`**
- **`fill_proof` / g26-STALE-Block greift nicht**, wenn Corroboration bereits true ist (Block nur im `else`-Zweig).

### Fazit Frage 2

| Szenario | `open_orders` | Ergebnis `9f1345ac` |
|----------|---------------|---------------------|
| test_a / künstlich leer | `[]` | Block (`no_owned_hedge_on_book` → STALE) |
| **g29-realistisch** | Hedge-Row Untriggered | **Cancel autorisiert** |
| Post-Fill ohne Exit, REST=0 | Hedge auf Buch | **Cancel autorisiert** (g26/g29-Klasse) |

---

## 3. Autoritative Exchange-Evidence für **tatsächlichen** Long-Exit

Bestehende Bausteine (REAL-Baseline, **nicht** im Cancel-Gate verdrahtet):

| Quelle | Modul / Mechanismus | Exit vs Fill | Gen-Trennung | Im Cancel-Gate `9f1345ac` |
|--------|---------------------|--------------|--------------|---------------------------|
| **Private Execution WS** | `hlm_fast_execution_v1`, `hlm_worker_ws_v1` (`execution.fast.linear`, `execution.linear`) | Fill-Promotion Entry (`hlm-ws-fill:…`, `hlm_autonomous_worker_v1`) gut ausgebaut; **Long-Close-Execution** nicht als Cancel-Freigabe | `orderLinkId` / `execId` | **Nein** |
| **Private Position WS** | Subscribe `position.linear` (`hlm_worker_ws_v1`) | Könnte positionIdx **1** size=0 **nach** Fill signalisieren | Symbol + idx | **Nein** (kein Cache im Cancel-Pfad) |
| **REST `reconcile_positions`** | `hlm_reconcile_positions_normalize_v1` (positionIdx 1) | Ein Read; g29/g26 **stale 0** | Session-Generation indirekt | **Ja** (primär, aber allein unzureichend laut Anforderung) |
| **Open Orders REST** | `fetch_worker_open_orders` / `plan_open_hedge_cancels` | Zeigt Hedge, **nicht** Long-Exit | Ownership via `order_belongs_to_setup` | **Ja** (als **falsche** „zweite Quelle“) |
| **Entry Order History** | `fetch_entry_history_row` (`hlm_live_entry_terminal_reconcile_v1`, Flat `_verify_entry_generation_filled`) | Entry **Filled**, kein Position-Exit | Generation in Link (`:gN`) | **Nein** im Cancel-Gate |
| **Long-Close Execution History** | Order Manager `fetch_order_history` (allgemein vorhanden) | Schließ-Trades (reduceOnly Sell idx 1) **möglich**, **kein** dedizierter Cancel-Hook | Link-Generation | **Nein** |
| **BE / Accounting long** | Worker `accounting.long_qty` | g29: **0** trotz Long | — | Indirekt (`accounting_long`) |
| **Terminal / Flat Lifecycle** | `ENTRY_POSITION_FLAT_RECONCILED`, `position_flat_externally` | **Session-Release**, erst **nach** leerem Buch | Ja | Flat **nach** Cancel in g29 |

**Lücke:** Es gibt **keine** im Cancel-Gate genutzte, **exit-spezifische** Evidence-Schicht — nur „REST zero + Buchform“.

**Event-Zeit vs Fill (g29):** Cancel ~**6 s** nach Fill/Hedge-Create; kein belastbarer Long-Close-WS/History-Schritt in der Audit-Spur vor Cancel.

---

## 4. Worker-Probe: Herkunft, Aktualität, Unabhängigkeit

### Produktionspfad (`hlm_live_real_worker_bridge_v1.py`)

```text
fresh_positions_fn nur wenn _long_hint > 0
  → confirmed_long_qty (priority WS fill)
  → worker_position_long_qty (> 0 only)
```

- **`worker_position_long_qty`:** aus `hlm_autonomous_worker_v1` → `worker_long_hint = long_qty if long_qty > 0`  
  - `long_qty` = `promoted_long_qty` (WS-Fill-Promotion) **oder** **dieselbe** `executor.reconcile_positions` Long-Rows-Schleife
- **Bridge übergibt nie explizit Long=0** als Probe → Pfad `corroborated_rest_and_worker_probe_zero` ist im **REAL-Periodic-False-Flat** praktisch **tot**; relevant ist das **Orderbuchmuster**.

### `ws_long_fresh`

- In `resolve_*`: `ws_fresh = bool(pos.get("fresh", True))` — Default **True**
- Wird in Assessment/Audit gespeichert, **nicht** in `exchange_corroborates_*` geprüft
- **Worker-Probe ist keine unabhängige Exchange-Quelle** für Zero: sie ist **abgeleitet** aus WS-Fill-Promotion oder **demselben REST** wie der Cancel-Pfad

| Behauptung | Audit |
|-----------|--------|
| Unabhängige zweite Quelle (Zero) | **Nein** (gleicher REST / Fill-Promotion) |
| Freshness-Gate | **Nein** (`ws_long_fresh` ungenutzt) |
| Positive Probe blockiert False-Flat | **Ja** (`ws_long > 0` → conflict / ACTIVE) |

---

## 5. Testlücken (Befund 2 vertieft)

| Test | Orderbuch | Entspricht g29? | Aussage |
|------|-----------|-----------------|---------|
| `test_a_g29_regression_blocks_cancel_with_audit` | `[]` | **Nein** | Block durch fehlenden Hedge auf Snapshot, **nicht** durch sichere Erkennung stale zero **mit** Hedge |
| `test_b_true_long_exit_cancel_then_flat_reconcile` | `hedge_open` | Ja (Exit angenommen) | Beweist gewollten Pfad B, **deckt** g29-Fehlfall nicht ab |

**Fehlende Regression:** Fill → Hedge on book → REST/BE=0 → **`ORDER_CONFIRMED`** → **expect block** (0 writes).

---

## 6. Minimaler Recovery-Vorschlag (Konzept only)

Ziel: **A** und **B** trennen **ohne** `ENTRY_POSITION_FLAT_RECONCILED` vor Cancel (keine neue Zirkularität), **ohne** Timer-only, Wiederverwendung REAL-Baseline.

### A — Long aktiv / stale zero / Hedge offen → **kein Cancel**

Wenn `recent_confirmed_long_fill_evidence` && `mapped_opening_hedge_pending`:

1. **Orderbuchmuster allein** darf **nicht** corroborieren (entfernen oder nur als **notwendige**, nicht **hinreichende** Bedingung).
2. **Block** solange **`long_exit_belastbar`** fehlt:
   - REST `rest_norm.ok` und `rest_long==0` **bleibt notwendig**, aber **nicht hinreichend**.
3. **`long_exit_belastbar`** nur bei **mindestens einer** exit-spezifischen Evidence (bestehende Infrastruktur):
   - **(E1)** Private **position.linear** WS: positionIdx **1** size=0, **seq/execTime** **nach** session `entry_fill_evidence` (WS-Fill execTime / promoted exec_id) — Topic bereits subscribed.
   - **(E2)** Private **execution** WS / ingest: **Sell** (reduceOnly) auf idx **1**, `cumExecQty` schließt Entry-Generation-Long (reuse `classify_raw_execution` + Link-Generation Match).
   - **(E3)** Read-only **Order History** Scan: Closing-Execution zur Setup-Generation **nach** Entry-Fill (reuse `fetch_order_history` / OM, fail-closed).
   - **(E4)** Session `entry_terminal_outcome == position_flat_externally` (nur wenn vor Cancel durch **separaten** Terminal-Reconcile gesetzt — **nicht** Flat-Reconcile).

   **Explizit nicht:** „Entry nicht open + Hedge open“ allein; **nicht** WS-Zero ohne `fresh` + source + independence; **nicht** Accounting+REST dual-zero nach Fill ohne (E1–E4).

4. Positive **WS/REST long > 0** oder conflicting reads → weiterhin fail-closed (unverändert).

### B — Long-Exit belastbar + Hedge offen → **Cancel → Flat**

1. `allow_hedge_open_cancel` nur wenn REST long=0 ok + **`long_exit_belastbar`** + Hedge on book (ownership).
2. `execute_open_hedge_cancel_batch` + Mandatory Audit + `position_assess` Pflicht (**beibehalten**).
3. Nach terminal Hedge-Cancel + leerem Buch: **unverändert** `reconcile_flat_position_lifecycle_session` / `open_orders_remain` → `ENTRY_POSITION_FLAT_RECONCILED`.

### Tests (Pflicht vor Deploy)

- **A′:** g29-Fixture: Fill + Hedge on book + REST/BE=0 + `ORDER_CONFIRMED` → **0 writes**, Audit block.
- **B′:** E1/E2/E3 Mock + Hedge on book → **1 cancel**, dann Flat ohne Fixture-`FLAT_RECONCILED`-Preset.
- **WS fresh:** Case mit `fresh=False` / fehlender Source → kein Cancel.

### Diff-Ort (minimal)

- Nur `hlm_hedge_cancel_position_confirm_v1.py` (+ kleiner Evidence-Helper, reuse `fetch_entry_history_row`, WS telemetry falls vorhanden)
- Integrationstests ersetzen/ergänzen test_a/book-Distortion
- **Kein** extra REST auf Long>0-Fast-Path

---

## 7. Checkpoint

| Item | Value |
|------|--------|
| Status | `HLM_LONG_FLAT_CORROBORATION_SAFETY_AUDITED` |
| Circular dependency | **Resolved** (`9f1345ac`) |
| g26/g29 with hedge on book | **Cancel still authorized** on candidate |
| Deployment | **Not approved** |
| Commits reviewed | `9f1345ac` (functional), `338ecc02` (dependency audit) |

**Referenzen:** `1c16683a` · `2d61be56` · `c561deab` · `6cc5bd75` · `8b932585` · `9f1345ac`