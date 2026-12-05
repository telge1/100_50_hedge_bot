# HLM — drei Fixes + Browser-Evidenz DOGEUSDT (`baee881d-live`)

**Read-only:** keine Exchange-Writes, kein Reset, kein Prod-Restart.

## Persistierte Preise vs. UI (Ihre Messwerte)

| Linie | Chart (sichtbar) | Chart (gerundet) | LIVE Preview / Aktionsliste | `drawings.json` | `action_lines` | `order_plan` |
|--------|------------------|------------------|-----------------------------|-----------------|----------------|--------------|
| **Hedge Open 50%** | 0.0453633… | **0.04536** | **0.04557** | **0.04557** (`hlm_ex`) | **0.04557** | **0.04557** |
| **Hedge Close 25%** | 0.0443713 | 0.04437 | **0.04437** | 0.0443713… | **0.04437** | **0.04437** |

**Session (`real_exec`):** `real_session_active=false`, `entry_submit_status=ENTRY_POSITION_FLAT_RECONCILED`, `order_map=[]`.

**Preview-Stale:** Hedge-Open-Zeile trägt noch `exchange_status: ACTIVE`, `exchange_order_id` (letzter Cycle) — Long in `exchange_snapshot_ref` war noch **400** (Prepare-Snapshot), obwohl Exchange flat.

## Warum Open nicht synchron, TP schon?

1. **TP-Drag:** `POST …/preview/drag` lief durch → `sync_chart_hedge_hline_price` + `save_preview` → Chart, Drawing und Bot stimmen überein.
2. **Open-Drag:** Frontend blockierte `preview/drag` für `hedge_open_50`, wenn im Pane noch eine **gecachete `hedge_open_real`-Overlay** lag, aber **kein** `order_id` in `order_map` (nach Flat). Die rote SIM-Linie wurde im iframe **lokal** verschoben (~0.04536), ohne Server-Persistenz — Preview blieb bei **0.04557** (Reuse vom Morgen-Cycle).
3. Zusätzlich: fehlgeschlagene Drags auf anderen Pfaden (`HlmHedgeValidationError`) → **HTTP 500** wegen falschem Import `resolve_live_setup_id` aus `hlm_live_store_v1` (Fix: `hlm_live_service_v1`).

## Widersprüchlicher Panel-Status

| Anzeige | Persistenz | Erklärung |
|---------|------------|-----------|
| „REAL_ACTIVE“ / REAL-Mode | `real_session_active=false` | Veralteter `hlmPanelMode` aus letztem `renderFromSnap` vor Flat; `hlm_status` setzt REAL nur bei aktiver Session. |
| Long/Short **0** | Exchange flat | Korrekt (Live-Read). |
| „Hedge wartet auf Long Fill“ | `hedge_configured` + `long_qty=0` | Korrekt für **Prepared**-Reuse (`full_hedge`, rev 123). |
| START REAL TRADING | Flat + Preview locked | Korrekt — neuer Cycle möglich. |

**Fix (ohne Architektur):** Nach Flat `exchange_snapshot_ref`/action_lines bereinigen; `applyRealSessionClientFlags` triggert Overlay-Refresh wenn REAL aus; Hedge-Open-Drag nur bei **gebundener** REAL-Order blockieren.

## Code-Fixes (dieser Commit)

1. `api.py` — korrekter Import für Preview-Drag-Validation-400.
2. `dispatch_priority_hedge_after_confirmed_long` + Market-`ORDER_CONFIRMED` in `execute_start`.
3. `paneHasRealHedgeOpenOverlay` → nur `hasRealHedgeOrderBound()`.
4. Flat-Reconcile räumt Preview-Exchange-Felder auf.

**Cache buster:** `hlm-three-concrete-bug-fixes-market-hedge-drag-v1`