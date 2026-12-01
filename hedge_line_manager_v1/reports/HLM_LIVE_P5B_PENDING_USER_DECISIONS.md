# HLM LIVE-P5B — Ausstehende Benutzerentscheidungen (kompakt)

**Stand:** 2026-12-01 — nach P5A Mock-Lifecycle (uncommitted)  
**Basis:** [`HLM_LIVE_P4_OPEN_USER_DECISIONS.md`](HLM_LIVE_P4_OPEN_USER_DECISIONS.md) + P5A-Befunde

---

## 1. F0F — Repeat-Close (50 % → 25 %, Repeat-Pair)

| Bereits entschieden | P3/P4: Re-Hedge = Ziel 50 %; F0F als Safety-Blocker in Preview; Close/Re-Hedge nur wenn qty+matrix `ok`. |
| Noch offen | Konkurrierende offene Close- und Re-Hedge-Orders gleichzeitig — Priorität und Retry. |
| Beispiel (100 DOGE) | Short 50 %, Close-25-Order **offen**, User verschiebt Re-Hedge-Linie. |
| Varianten | A) Close zuerst ausführen B) Neueste manuelle Linie gewinnt C) Beide blockieren. |
| Konsequenz | Falsche Variante → Doppel-Close oder Short &lt; 25 %. |
| Test | Mock mit zwei aktiven Conditionals + Fill-Reihenfolge-Matrix. |

---

## 2. KI-003 — Close Rest

| Bereits entschieden | `hedge_close_rest` / KI-003 in Prepare **BLOCKED**. |
| Noch offen | Freigegebene Rest-Schließungsregel für LIVE. |
| Beispiel | Short 25 % nach zwei Close-25 — wie Rest schließen? |
| Test | API/matrix bleibt BLOCKED bis Freigabe. |

---

## 3. Re-Hedge nach vollständiger Short-Schließung

| Bereits entschieden | Qty-Regel: max normal hedge 50 % von Q₀. |
| Noch offen | Re-Hedge aus Short **0** (Golden/Simulator vs LIVE-Safety). |
| Beispiel | Short 0 → neue Down-Linie: 50 % neu oder nur nach explicit Re-Arm? |
| Test | Golden-Zustand dokumentieren als **BLOCKED** für LIVE-Place. |

---

## 4. MASTER_PLAN §50 — Partial TP/SL on Exchange

| Bereits entschieden | `hedge_close_25` über trading-stop Shape; `EXCHANGE_VERIFICATION_PENDING`. |
| Noch offen | Verifizierte Bybit-Parameter für Partial-Close. |
| Test | Sandbox (nicht P5B Mock). |

---

## 5. START / STOP / PAUSE

| Bereits entschieden | `live/start` + REAL gesperrt; Mock nur `/mock/*` + Flags. |
| Noch offen | STOP bei offenen Positionen — Schutzorders behalten vs. canceln; Pause vs. Worker-Detach. |
| Beispiel | Short 50 %, Hedge-Conditional offen, User STOP. |
| Test | P5B Lifecycle-Matrix (nach Entscheid). |

---

## 6. Emergency Hedge / Exit

| Bereits entschieden | Prepare blockiert für nicht freigegebene G-Aktionen. |
| Noch offen | User-freigegebene Emergency-Pfade. |

---

## 7. Cancel-and-Replace Recovery (DL-008 Entscheidungsbaum)

| Bereits entschieden | DL-008 in Code = **C&R Recovery** (`plan_dl008_cancel_replace_recovery`), nicht Tick-Offset. |
| Noch offen | Nach `replace_rejected`: Restore-Limit, Max ungeschützte Zeit, UI/Retry. |
| Beispiel | Long-TP Cancel OK, Replace rejected → keine TP bis User/Manual. |
| P5A | Mock setzt `replace_rejected`; Zustand sichtbar, **kein** Auto-Restore. |

---

## 8. Funding vs. Netto-BE

| Bereits entschieden | `funding_net` im Ledger/BE. |
| Noch offen | WS-Funding in LIVE Worker; Reporting „true net BE“. |
| Test | Golden-Zeile mit `funding_delta`. |

---

## 9. Konflikte MLB/MSB / accountweite Cancels

| Bereits entschieden | HLM `orderLinkId` Ownership; kein MLB amend für Hedge-Linien. |
| Noch offen | Global cancel-all / MSB same symbol. |

---

## 10. Manuell vs. automatischer Exit nach Fill (Priorität)

| Bereits entschieden | P5A: manueller Exit-Drag im Mock-Book; Overrides gelöscht beim **nächsten Fill** → DL-007 Sync. |
| Noch offen | Wenn Fill während manuellem Exit-Drag/C&R — exakte Priorität (Spec Szenario B). |
| Test | P5A teilweise; vollständige Queue-Matrix offen. |

---

**Keine stillen Defaults.** Offene Punkte blockieren echte LIVE-Arming.