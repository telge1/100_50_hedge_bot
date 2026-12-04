# Persönlicher REAL-Test — Lab U Short Partial TP Market (Port 3003)

**Cursor führt keine Orders aus.** Nur Vorbereitung für manuellen Browser-Test auf Order Lab.

## Voraussetzungen

- Lab läuft auf **Port 3003** (`bybit_order_execution_lab`).
- **Keine** aktive HLM REAL/Pending-Session auf dem Symbol (Lab `exchange_blocked` sonst).
- Bestehende **Short-Position** (z. B. nach persönlich verifiziertem Lab **C** Hedge Fill) mit `positionIdx: 2`.
- DOGEUSDT (oder Test-Symbol) mit bekanntem `qty_step` / Mindestmenge.

## Zielparameter (HLM P1HF-G Beispiel)

| Feld | Wert |
|------|------|
| `positionIdx` | **2** |
| `tpslMode` | **Partial** |
| `takeProfit` | Preis der **hedge_close_25**-Linie (manuell) |
| `tpSize` | **50 %** der tatsächlich gefüllten Hedge-Menge (explizit, nicht implizit Full) |
| `tpOrderType` | **Market** |
| `tpTriggerBy` | **LastPrice** |

Erwartetes OM-Verhalten (`set_short_take_profit` → `_set_partial_position_exit`):

- `reduceOnly: true`, `closeOnTrigger: true`, `side: Buy`
- **Kein** `tpLimitPrice` bei Market
- Schließt **nur** `tpSize`, nicht die volle Short-Position

## Schritte (Operator)

1. Lab öffnen → Aktion **U** → Modus **Market** (nicht Limit).
2. Symbol, `tp_price`, **`tp_size` explizit** eintragen (z. B. 100 bei 200 Short-Hedge-Fill).
3. **Preflight** prüfen: Short-Size ≥ `tp_size`, Notional ≥ Mindestwert.
4. **Execute** → Response-Audit speichern:
   - `request_body`, `ret_code`, `order_id` (falls zurück), `canonical_function`
   - `post_trade.positions` (Short-Size muss um `tp_size` reduziert sein nach Fill)
   - `post_trade.open_orders` (keine neue Opening-Short-Order)
5. **Order history / Position** in Bybit UI verifizieren:
   - Partial TP ausgelöst oder TP-Order sichtbar
   - Verbleibende Short = vorher − `tp_size` (Rundung beachten)
6. Matrix aktualisieren: Zeile **U-M** in `REAL_ORDER_VERIFICATION_MATRIX.md` → Placement + Fill/Position.

## Abbruchkriterien

- Short-Size 0 vor Test → **kein** U-M (Position fehlt).
- `tp_size` > Short-Size → nicht ausführen.
- Doppelter Klick / Retry bei UNKNOWN → **kein** blindes Retry; REST reconcilen.

## Referenzen

- `bybit_order_execution_lab/docs/P7C_PARTIAL_TP_MARKET_LIMIT_REPORT.md`
- `bybit_order_execution_lab/docs/REAL_ORDER_VERIFICATION_MATRIX.md` (U-M pending)
- Fake-Exchange: `test_lab_p7c_partial_tp.py`