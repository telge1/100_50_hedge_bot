# HLM V1 — Bybit API Spec (Index)

**Verbindliche Quelle:** `MASTER_PLAN.md` Abschnitt **„API-Vertrag“**.

Diese Datei dupliziert keine Endpunkte. Sie dient als Navigationshilfe für Phase C und E–H.

| Thema | Master-Plan | Geplante Phase |
|--------|-------------|----------------|
| Order Create (Market, Conditional) | API-Vertrag Bullet 1 | F, G |
| Position trading-stop (Full/Partial) | Bullet 2 | E1, E2, F |
| Order cancel / cancel-all | Bullets 3–4 | E3, S11, H |
| Order amend (nicht für C&R) | Bullet 5 | — (bewusst) |
| order/realtime, history | Bullets 6–7 | C4, H |
| execution/list | Bullet 8 | D1, D2, D4 |
| position/list | Bullet 9 | C1, D3 |
| closed-pnl, wallet, account info | Bullets 10–12 | C3, Accounting |
| instruments-info | Bullet 13 | C2 (bereits Teilimplementierung `hlm_instrument_precision_v1`) |
| fee-rate | Bullet 14 | C3 |
| Private WS (fast/full execution, position, order) | Bullets 15–18 | D1–D3 |

**Live-Test:** Bybit Live gemäß Master-Plan Rev. 1.1; kein Testnet-Pflichtgate.

**Audit (B1):** Konkrete Adapterpfade und offizielle Bybit-Dokumentationslinks in B1 ergänzen — nicht in A1 erfinden.