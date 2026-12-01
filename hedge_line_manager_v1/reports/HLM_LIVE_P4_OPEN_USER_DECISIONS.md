# HLM LIVE-P4 — Offene Benutzerentscheidungen (für LIVE-P5)

**Stand:** 2026-12-01  
**Worktree:** `/home/telgenbuescher/projects/spread_hlm_live_dev` (uncommitted P4)  
**Hinweis:** Bereits verbindlich entschiedene Regeln sind nicht zur Neuverhandlung aufgeführt — nur Lücken, die echte LIVE-Aktivierung blockieren.

---

## F0F — Repeat-Pair Safety (`hedge_close_25` / `re_hedge_50`)

| | |
|---|---|
| **Entschieden** | P3 matrix markiert F0F als Safety-Blocker; qty-Logik für Re-Hedge = Ziel 50 % (nicht +50 %). |
| **Code** | `hlm_live_qty_state_v1`, `hlm_live_order_state_matrix_v1`, Preview `safety_blockers`. |
| **Fehlt** | Verbindliche LIVE-Regel, wann Repeat-Pair trotz F0F erlaubt ist; automatische Folgeorder-Synchronisation nach beiden Legs. |
| **Offen** | Ja — strategische Freigabe Repeat-Pair unter Konkurrenz offener Orders. |
| **Beispiel** | Short 50 %, Close-25-Order offen, User zieht Re-Hedge-Linie — welche Order gewinnt? |
| **LIVE** | Ohne Entscheidung: Close/Re-Hedge nur manuell im Mock; keine Auto-Platzierung beider Pairs. |
| **Test** | Konkurrierende offene Close + Re-Hedge im Mock-Book mit Fill-Reihenfolge-Matrix. |

---

## F0G — Short SL Tick Offset (DL-008)

| | |
|---|---|
| **Entschieden** | DL-008 Tick-Regel für Combined-BE-Short-SL; Simulator-Freeze-P1 dokumentiert Abweichung. |
| **Code** | `hlm_exit_trading_stop_v1`, `hlm_live_exit_prepare_v1` setzt `safety_blockers: ["F0G"]`. |
| **Fehlt** | LIVE-spezifische Anwendung vs. eingefrorener Simulator; Mock-Exit-Sync mit korrigiertem Offset. |
| **Offen** | Ja — ob LIVE DL-008 strikt oder angepasst. |
| **Beispiel** | BE = 0.10000, Tick 0.00001 — Short-SL exakt auf BE oder 1 Tick darüber? |
| **LIVE** | Dynamic Short SL Prepare vorhanden, aber nicht als Mock-Order platziert/synced. |
| **Test** | Golden BE Fill #N → erwarteter Short-SL-Preis nach DL-008 vs. UI-Linie. |

---

## KI-003 — Close Rest

| | |
|---|---|
| **Entschieden** | `hedge_close_rest` in P3 **BLOCKED**. |
| **Code** | `prepare_line_order` / matrix → KI-003. |
| **Fehlt** | Freigegebene Originalregel für „Close Rest“ im LIVE-Worker. |
| **Offen** | Ja |
| **Beispiel** | Short 25 % nach Close — Rest-Schließung nur über welche Linie/Aktion? |
| **LIVE** | Aktion bleibt gesperrt. |
| **Test** | P5: versuchte Platzierung muss 403/block bleiben. |

---

## MASTER_PLAN §50 — Partial/Full TP-SL

| | |
|---|---|
| **Entschieden** | `hedge_close_25` über trading-stop Shape; Status `EXCHANGE_VERIFICATION_PENDING`. |
| **Code** | `hlm_live_conditional_prepare_v1`, Bybit-Audit-Notizen. |
| **Fehlt** | Exchange-verifizierte Parameter für Partial-Close auf Bybit linear. |
| **Offen** | Ja — bis Audit abgeschlossen. |
| **Beispiel** | Close 25 % Short: `tpSize`/`slSize` + `triggerDirection` Kombination. |
| **LIVE** | Mock verwendet vereinfachte Buy/Idx2 Reduce-Logik im `MockExchangeBook`. |
| **Test** | Sandbox-Order auf Bybit (P6+, nicht P4). |

---

## START / STOP / Pause

| | |
|---|---|
| **Entschieden** | P2: `live_start` serverseitig gesperrt; P4: Mock nur über `HLM_LIVE_MOCK_EXECUTION=1` + `/live/mock/*`. |
| **Code** | `hlm_live_gate_v1`, `assert_worker_orders_disabled()`, `live_start` → `blocked`. |
| **Fehlt** | Semantik STOP (offene Orders/Positionen), Pause vs. Worker-Detach, Recovery nach Reload. |
| **Offen** | Ja |
| **Beispiel** | User STOP während Short 50 % + offene Hedge-Conditional — cancel all vs. Schutz behalten? |
| **LIVE** | Kein arming ohne neue Flag-Freigabe. |
| **Test** | Worker Lifecycle STOP-Matrix (P5). |

---

## Emergency Hedge / Emergency Exit

| | |
|---|---|
| **Entschieden** | Prepare blockiert in P3 für nicht freigegebene G-Phase-Aktionen. |
| **Code** | `hlm_live_conditional_prepare_v1` |
| **Fehlt** | User-freigegebene Emergency-Pfade im Worker. |
| **Offen** | Ja |
| **Beispiel** | Long −10 % ohne Hedge-Fill — Emergency Short erlaubt? |
| **LIVE** | Nicht implementiert. |
| **Test** | API 403 + matrix BLOCKED. |

---

## Fehlgeschlagenes Cancel-and-Replace

| | |
|---|---|
| **Entschieden** | P3 prepare plan (await cancel, terminal status, revalidate). |
| **Code** | `hlm_live_hedge_line_drag_sync_v1`, P4 `execute_hedge_line_cr` (Mock cancel/create). |
| **Fehlt** | Retry-Limits, Restore stornierter Order, UI-Hinweis. |
| **Offen** | Ja |
| **Beispiel** | Cancel OK, Replace rejected — alte Trigger im Setup, keine Order auf Exchange. |
| **LIVE** | Mock gibt `error` zurück; kein Auto-Restore. |
| **Test** | Inject `replace_rejected` im Mock-Book. |

---

## Unknown Exchange Status

| | |
|---|---|
| **Entschieden** | Keine blinde Replacement Order (User-Spez P4 G). |
| **Code** | CR blockiert bei `order_already_filled` / cancel fail. |
| **Fehlt** | Timeout, polling, degrade mode. |
| **Offen** | Ja |
| **Beispiel** | Order in `Canceling` > 30 s. |
| **LIVE** | Worker soll idle bleiben, nicht doppelt platzieren. |
| **Test** | Mock state machine stuck `Canceling`. |

---

## Worker Restart und Recovery

| | |
|---|---|
| **Entschieden** | P4 Mock persistiert `hlm_live_execution_store_v1` Session. |
| **Code** | `LiveMockSession._persist`, `load`, `HlmWorkerEngine` fill store. |
| **Fehlt** | Reconcile mit echtem Exchange vor Resume; Idempotency über Restart. |
| **Offen** | Teilweise (Mock-Rehydrate ohne Voll-Reconcile). |
| **Beispiel** | Backend restart mit aktivem Setup — automatisch weiter oder explizit Resume? |
| **LIVE** | Kein Auto-START nach Reload (User-Spez). |
| **Test** | P4 `test_session_persistence_reload` erweitern um Worker-Fills. |

---

## WebSocket Disconnect

| | |
|---|---|
| **Entschieden** | P4 nutzt synthetische fast/full in Tests, nicht produktive WS. |
| **Code** | `hlm_worker_ws_v1`, `hlm_execution_merge_v1` (kanonisch, unverändert). |
| **Fehlt** | Reconnect + gap backfill Policy. |
| **Offen** | Ja |
| **Test** | Recorded gap fixture. |

---

## Funding-Behandlung

| | |
|---|---|
| **Entschieden** | Accounting unterstützt `funding_net` im Ledger. |
| **Code** | `hlm_setup_ledger_v1`, `compute_combined_be` |
| **Fehlt** | WS Funding-Events in LIVE Worker Mock-Pipeline. |
| **Offen** | Ja |
| **Test** | Golden mit funding_delta Zeile. |

---

## MLB/MSB / accountweite Cancel-Regeln

| | |
|---|---|
| **Entschieden** | HLM nutzt eigene `orderLinkId`-Ownership; kein MLB amend für Hedge-Linien. |
| **Code** | `hlm_order_ownership_v1`, drag sync ohne MLB. |
| **Fehlt** | Konflikt wenn globale Cancel-All oder MSB-Orders gleiches Symbol. |
| **Offen** | Ja |
| **Test** | Cross-module integration audit (P5). |

---

**STOP:** Keine dieser Punkte lösen durch stillschweigende Defaults — explizite Freigabe vor LIVE-P5/P6.