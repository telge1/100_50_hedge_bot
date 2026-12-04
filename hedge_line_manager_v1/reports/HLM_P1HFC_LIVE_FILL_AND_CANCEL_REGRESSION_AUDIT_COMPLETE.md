# HLM P1HF-C — Live fill & cancel regression audit (read-only)

**Status:** `HLM_P1HFC_LIVE_FILL_AND_CANCEL_REGRESSION_AUDIT_COMPLETE`  
**Production:** `a4d3b10f` · MainPID **`2511164`**  
**Policy:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`  
**Monitor:** `live_audit_runtime_p1hfc/monitor_20261204T124636Z.log`  
**Baseline:** `real_audit.jsonl` **66** lines (P1HF-C prep) → **106** lines at audit end  
**Entry freeze:** `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204` @ `757911fd`

## Verdict summary

| Area | Verdict | Notes |
|------|---------|--------|
| **REAL cancel (Rechtsklick, letzte Session)** | **FAIL** | Cancel-POST an Bybit **gesendet**, **abgelehnt** (`110001`); Order **bereits Filled**; Chart-Overlay trotzdem entfernt |
| **Observe-only blockiert Cancel** | **PASS (nicht Ursache)** | Persönlicher Pfad; `actual_exchange_writes: 0` nur weil Exchange Cancel scheiterte, nicht wegen Worker-Guard |
| **Autonome Fill-Verifikation (WS-first)** | **NOT VERIFIED** | `promoted: true` nur per **REST-Reconcile**; `meta.ws_hint` / execId in Audit **leer** |
| **REST-Fallback Fill-Promotion** | **PARTIAL PASS** | Gen **g13** Promotion nach Pending-Reconcile nachgewiesen |
| **Flat / manuelle Schließungen** | **PARTIAL** | Mehrfach `position_flat_externally`; Exchange jetzt **flat**, keine offenen Orders |
| **Entry Performance** | **REGRESSION** | START ~3.4–4.1 s HTTP; Cancel **~4.0 s** (2.5 s Lock-Wartezeit) vs GM **1.54 s** |
| **Voller Lifecycle-PASS** | **NEIN** | Cancel-Fehler ungeklärt aus Operator-Sicht + kein WS-first-Fill-Nachweis |

---

## A. Aktueller Exchange-Zustand (read-only, Audit-Zeitpunkt)

| Field | Wert |
|-------|------|
| Symbol | **DOGEUSDT** |
| Offene Orders (HLM-Read) | **0** |
| Long size | **0** |
| Short size | **0** |
| Symbol guard (`hlm_active_live_symbols.json`) | **`{}`** |

**Letzte relevante HLM-Order (Rechtsklick-Cancel-Fall):**

| Field | Wert |
|-------|------|
| orderId | `f19e8186-d115-42e6-bdb9-d309b3b9efd3` |
| orderLinkId | `h:bb600d70:96181a3d:g13` |
| Generation | **g13** |
| Limit (last amend) | **0.05581** |
| qty | **200** |
| cumExecQty | **200** |
| leavesQty | **0** |
| orderStatus (History) | **Filled** |
| avgPrice | **0.05581** |

**Interpretation:** Zum Audit-Zeitpunkt existiert **keine offene Limit-Order** mehr auf Bybit für dieses Setup. Die vom Benutzer beschriebene „nicht stornierte Order“ ist mit den Logs **nicht als offene New-Order** vereinbar; die Exchange-History zeigt **vollständigen Fill** vor/abschließend mit dem Cancel-Versuch.

---

## B. Cancel-Fehleranalyse (Priorität 1)

### Identifizierte Order (letzter REAL-Limit-Cancel)

Einziger `live/real/line/cancel` nach P1HF-C-Baseline auf MainPID **2511164**:

- **Journal:** `2026-12-04 13:56:24` — `Bybit POST /v5/order/cancel returned 110001 order not exists or too late to cancel`
- **HTTP:** `POST /api/research/hlm/live/real/line/cancel` → **200** (`13:56:25`)
- **Vorher:** `drawings/event` `13:56:21` (Chart-Interaktion)
- **Audit:** `line_delete_cancel` @ `2026-12-04T12:56:25Z` (UTC)

### Zeitachse (nachweisbar)

| Step | Evidence |
|------|----------|
| 1 Chart-Rechtsklick | `on_hlm_real_entry_cancel` → `cancelRealEntry` (`research_charts.js` / `hlm_hedge_manager_v1.js`) |
| 2 Overlay-Typ | **REAL** limit — `long_limit_real`, order `f19e8186-…` (drag audit `12:55:30` / `12:55:48`) |
| 3 Frontend | Confirm dialog → `POST …/live/real/line/cancel` mit `live_line_ref: live-entry` |
| 4 Backend | `live_real_line_cancel` → `HlmLiveRealSession.cancel_line_order` |
| 5 Ownership | `order_map` mit `f19e8186-…` / `h:…:g13` (vor Cancel) |
| 6 Exchange POST | **Ja** — Journal `POST /v5/order/cancel` |
| 7 retCode / retMsg | **110001** — order not exists or **too late to cancel** (Bybit logger) |
| 8 Terminal | **Filled** via `order_history`, `cum_exec_qty: 200`, `cancel_ack: false` |
| 9 Session | `ok: true`, `released: false`, `position_retained: true`, `entry_submit_status` → filled path |
| 10 Symbol guard | Kein Release (filled / flat reconcile später) |
| 11 Overlay purge | **Ja (Frontend)** — siehe Root Cause |
| 12 Lock contention | `entry_cancel_timing.lock_acquired` **+2502 ms** nach Request |

### Eindeutige Befunde

| Frage | Antwort |
|-------|---------|
| Cancel-Request an Bybit gesendet? | **Ja** |
| Akzeptiert? | **Nein** — **110001** |
| Order-Status beim Cancel? | **Filled** (200/200), nicht New/Partial open |
| Observe-only blockiert? | **Nein** |
| Nur Prepared-Linie gelöscht? | **Nein** — REAL-Cancel-Endpoint |
| Worker ändert order_map vor Cancel? | **Race wahrscheinlich** — `autonomous_fill_timing` **12:56:24Z** `promoted: true` + `flat_reconcile_done` **unmittelbar vor** Cancel-Ack; **kausal nicht isoliert** ohne Trace-IDs |
| Overlay ohne terminal cancel? | **Ja** — Overlay-Purge bei **Filled-terminal_confirmed** |
| Symbol guard vorzeitig? | **Nein** für diesen Cancel (`released: false`) |

### Root Cause (evidence-based, nicht spekulativ)

1. **Exchange:** Die Ziel-Order war **bereits voll gefilled**; Bybit lehnt Cancel mit **110001** ab. Das ist **kein** „nur UI“-Fall — der Cancel-Write wurde versucht und **abgelehnt**.

2. **Frontend-Regression (unverändert seit Freeze, durch Fill-Szenario sichtbar):** In `cancelRealEntry`, Overlay-Purge wenn `cancellation.terminal_confirmed` **oder** `terminal.terminal_confirmed` — **Filled zählt als terminal_confirmed**. Dadurch: Linie im Chart weg + Status „REAL Limit Order **storniert**“, obwohl **kein** erfolgreicher Exchange-Cancel und Order **filled** ist.

3. **Backend (Freeze-parity):** `apply_entry_cancel_terminal_outcome` behandelt `outcome == filled` mit `ok: true`, `position_retained: true`, disabled overlay ref — **absichtlich kein** `atomic_release_mapped_entry`. Audit-Event `entry_cancel_aborted_due_to_fill` ist im Code vorgesehen, wurde in dieser Session **nicht** in JSONL gefunden (nur `line_delete_cancel`).

4. **Performance / Race (neu mit P1HF-B):** `entry_cancel_timing` zeigt **~2.5 s** bis `lock_acquired` → `serialized_setup` Konkurrenz mit **autonomous worker** `reconcile_owned_session` (gleiche Sekunde: `promoted: true`). **757911fd → a4d3b10f:** keine Änderung an `hlm_live_entry_cancel_v1.py`; **neu:** `hlm_autonomous_worker_v1.py` + Bridge-`observe_only`.

### Operator-Wahrnehmung vs. Logs

- **Chart:** Linie entfernt → erklärt durch Frontend-Purge bei `terminal_confirmed` (Filled).
- **Bybit „Order nicht storniert“:** Konsistent mit **Fill** (keine offene Limit-Order); ggf. sichtbare **Position** oder Orders-Historie „Filled“, nicht „Open“.
- **Audit jetzt:** 0 offene Orders — Operator soll prüfen, ob die Beschreibung auf **eine andere** Order/Symbol bezogen war; für **g13** sind Logs eindeutig.

### Cancel-Verifikation

**FAIL** — kein erfolgreicher Limit-Cancel; UX behauptet Erfolg; Lifecycle-PASS **gesperrt**.

---

## C. Persönliche Orders seit Baseline (Gen g10–g13)

| Gen | orderId (short) | Link suffix | START (UTC) | Exchange outcome | Flat reconcile |
|-----|-----------------|-------------|-------------|------------------|----------------|
| g10 | cf0af81a… | g10 | 12:52:22 | **Filled** 200 | 12:52:49 external flat |
| g11 | 73df0bd7… | g11 | 12:53:22 | **Filled** 200 | 12:53:34 external flat |
| g12 | aa8b4c8c… | g12 | 12:54:13 | **Filled** 200 | 12:54:35 external flat |
| g13 | f19e8186… | g13 | 12:55:17 | Limit **Filled** 200 @ 0.05581 | 12:56:51 external flat |

g10–g12: START ohne `order_confirm`-Marks wie g13 → schneller Fill (vermutlich Market/agg hits); ~27 s bis flat reconcile (manuelles Schließen außerhalb HLM).

g13: Pending limit → 2× amend → fill → Cancel-Versuch → flat reconcile.

**Create ACK / writes:** je START `actual_exchange_writes: 1`; amends g13: 2× write @ 12:55:30, 12:55:48.

---

## D. Fill-Latenz (T0–T9)

### g13 (einziger Pending→Promotion-Fall)

| Phase | Timestamp / metric | Source |
|-------|-------------------|--------|
| T0 Exchange exec | `updatedTime` history ≈ Fill vor 12:56:25 | order history row |
| T1 WS receive | **Nicht in Audit** (`meta` leer) | — |
| T2 Event queue | **Nicht belegt** | — |
| T3 Worker wake | `12:56:24Z` autonomous_fill_timing | REST periodic/wake |
| T4 Ownership | Promotion in reconcile | `promoted: true` @ 12:56:24 |
| T5 Position confirm | `position_confirmation` +1700–3400 ms in reconcile marks | REST |
| T6 Pending promotion | `pending_reconcile_done` ~1758 ms; `promoted: true` | REST |
| T7 REAL session | Session flags nach promotion (vor Cancel) | session + audit |
| T8 Hedge readiness | `hedge_would_run: false` (entry-only) | autonomous JSONL |
| T9 Persistence | `state_persistence` mark | autonomous JSONL |

**Pfad:** **REST-Fallback / pending_reconcile** — **nicht** WS-first. Browser: heavy `live/real/state` polling während Session (Monitor log).

**Browserunabhängigkeit für diesen Fill:** **NOT VERIFIED** (Promotion korreliert mit Reconcile-Zyklus ~5 s `pending_reconcile_done`, nicht mit WS execId).

g10–g12: Fills ohne separate `autonomous_fill_timing` promotion; flat reconcile nur nach REST position probe.

---

## E. Manuelle Positionsschließungen

- Mehrfach `entry_position_flat_reconciled` + `terminal_entry_records.outcome: position_flat_externally` für g10–g13.
- Exchange final: long/short **0**, orders **[]**.
- Session: `order_map: {}`, `real_session_active: false`, `entry_order_link_generation: **14**`, `entry_terminal_outcome: position_flat_externally`.
- **Kein** offenes Exchange-Order als „released“ behandelt bei g13-Cancel (`released: false`).

---

## F. Observe-only safety

| Metric | Value |
|--------|------:|
| `autonomous_fill_timing.actual_exchange_writes` (alle seit baseline) | **0** |
| Autonome Creates/Amends/Cancels/Hedge | **0** |
| Persönliche writes (audit, lines 67–106) | **13** (START/amend; Cancel g13 **0** write) |

Keine doppelten autonomen Exchange-Writes.

---

## G. Performance vs P1HE-GM

| Operation | Freeze (GM) | Gemessen (P1HF-C Session) |
|-----------|------------:|---------------------------:|
| REAL START | 3.73 s | g10 **3.96 s**, g11 **3.38 s**, g12 **3.47 s**, g13 **4.11 s** wall |
| REAL Amend | 2.08–2.62 s | g13 amend #1 **~1 s**, #2 **~1 s** (begin→ok) |
| REAL Cancel | 1.54 s, `released: true` | g13 **4.04 s** wall, `released: **false**`, lock wait **2.5 s** |
| Overlay cleanup | PASS on true cancel | **FAIL** — purge on **filled** |
| Session release | PASS | g13 **no release** (filled); später flat external |

Zusatz-REST: autonomous reconcile **~1.2–1.7 s** position probes pro Tick; konkurriert mit `serialized_setup`.

---

## H. Minimaler Fix-Vorschlag (keine Implementierung)

1. **Frontend (`cancelRealEntry`):** Overlay-Purge und Erfolgstext nur wenn `terminal_outcome` ∈ `{cancelled_no_fill, cancelled_after_partial}` oder `released === true` — **explizit ausnehmen** `filled` / `cancel_intent_met_fill`.

2. **API response:** Klares Feld `user_intent: cancel_limit` + `effective_outcome: filled` + `exchange_cancel_sent: true/false` + `retCode` — Frontend darf `ok: true` (session) nicht mit „storniert“ gleichsetzen.

3. **Worker:** Periodic `reconcile_owned_session` Lock-Haltezeit reduzieren oder User-Cancel **Priority** auf `serialized_setup` (Cancel wartete **2.5 s**).

4. **Audit:** `entry_cancel_aborted_due_to_fill` zuverlässig schreiben wenn `operator=cancel_line_order` (fehlte in JSONL).

5. **Operator:** Offene **Position** nach Fill nicht mit offener **Limit-Order** verwechseln — separates „Position schließen“.

---

## I. Code-Delta Freeze vs Runtime (Cancel-relevant)

`git diff 757911fd..a4d3b10f` — **keine** Änderungen an:

- `hlm_live_entry_cancel_v1.py`
- `hlm_live_real_session_v1.cancel_line_order` (cancel core)
- `hlm_hedge_manager_v1.js` cancel path

**Neu/geändert:**

- `hlm_autonomous_worker_v1.py` (Reconcile + `serialized_setup`)
- `hlm_live_real_worker_bridge_v1.py` (`observe_only` gates für **autonome** Exits — nicht persönlicher Cancel)

---

## Recovery / next status

- **Dieser Bericht:** `HLM_P1HFC_LIVE_FILL_AND_CANCEL_REGRESSION_AUDIT_COMPLETE`
- **Nicht vergeben:** `HLM_P1HFC_LIVE_FILL_VERIFIED`, `HLM_P1HFC_CANCEL_VERIFIED`, voller Lifecycle-PASS
- **Monitor:** weiterlaufen (`tail` **2512419**, journal **2512420**)

Wenn der Operator eine **andere** noch offene Bybit-Order sieht als **g13**, bitte **orderId** / Screenshot-Zeit — aktueller Read-only-Snapshot zeigt **keine** offenen DOGEUSDT HLM-Orders.