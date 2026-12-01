# HLM-INTEGRATION-P5E — Original HLM CSS Restoration & Production Deployment

**Endstatus:** `HLM_INTEGRATION_P5E_DEPLOYED_USER_BROWSER_VERIFICATION_PENDING`

**Scope:** Wiederherstellung der fehlenden Freeze-CSS (`b001978f`) im Chart-iframe, Cache-Buster, Regression, Commit/Push, Production-Static-Deploy **ohne** Dashboard-Restart.

---

## 1. Wiederhergestellte CSS-Zeilen

| Metrik | Wert |
|--------|------|
| **Netto ergänzte Zeilen in `style.css`** | **66** (Commit-Stat: +68 / −2 in Selector-Gruppe) |
| Vorher (Prod P5C) | 1123 Zeilen |
| Nachher (P5E) | 1189 Zeilen |
| Freeze-Referenz | 1228 Zeilen (Differenz außerhalb HLM unverändert seit P5D) |

## 2. Wiederhergestellte Selektoren (vollständig)

- `.chart-ctx-menu .chart-ctx-section`
- `.chart-ctx-menu .chart-ctx-sep`
- `.chart-ctx-menu .hlm-ctx-swatch`
- `.chart-ctx-menu .chart-ctx-delete-line`
- `.chart-ctx-menu .chart-ctx-delete-line:hover`
- `.ov-zone-label, .ov-vline-label, .ov-hline-label, .ov-hline-hedge-label` (Gruppe)
- `.ov-hline-hedge`
- `.ov-hline-exit`
- `.ov-hline-exit-label`
- `.ov-hline-hedge-label` (Dedicated-Override)

**100 % Byte-Parität** der beiden kanonischen Blöcke mit Freeze `b001978f` (siehe `test_hlm_style_parity_v1.py`).

## 3. Original-CSS-Parität

| Block | Freeze `b001978f` | Integration/Prod P5E |
|-------|-------------------|----------------------|
| Kontextmenü (Swatch, Section, Sep, Delete) | Vorhanden | **Identisch eingefügt** |
| Hedge/Exit DOM-Labels | Vorhanden | **Identisch eingefügt** |

Keine neuen Farbwerte, keine JS-Änderungen, keine zweite Style-Registry.

## 4. Hunk-Level-Diff (Production `54a63f39` → `cc4e79f3`)

Zwei zusammenhängende Hunks in `dashboard/static/research_trp/style.css`:

1. Nach `.chart-ctx-menu button:hover` — **31 Zeilen** Kontextmenü-CSS.
2. Overlay-Label-Bereich — Wiederherstellung `.ov-hline-hedge-label` in Gruppe + **37 Zeilen** Hedge/Exit-Container und Label-Overrides.

`git diff 54a63f39..cc4e79f3 -- dashboard/static/research_trp/style.css` → 93 Diff-Zeilen (inkl. Kontext).

## 5. Unveränderte Production-CSS außerhalb HLM

- Keine Änderungen an `static/css/research.css` (HLM-Panel).
- Keine Änderungen an Pool-, EMA-, MA-, Orderbook-, Drawing-Tool-Regeln in `style.css` außer den obigen Hunks.
- `chart.js`, `research_charts.js`, P5C `pickUserHlineAtXY` / `__HLM_SIM_ENABLED` **unverändert**.

## 6. Cache-Buster

| Asset | Vorher | Nachher |
|-------|--------|---------|
| `pane.html` iframe CSS | `hlm-p6c-exit-drag-v3` | **`hlm-p5e-original-css-v1`** |
| `chart.js` (Pane) | `hlm-p5b-ctx-menu-v1` | unverändert |

**CSS-URL (Production):** `/static/research_trp/style.css?v=hlm-p5e-original-css-v1`

## 7. Regressionsergebnisse

| Suite | Ergebnis |
|-------|----------|
| `research_charts/tests/test_hlm_*.py` (Integration + Prod) | **191 passed**, **2 failed** (bekannt dev-only: nginx snippet, dash_path_shim) |
| Neu: `test_hlm_style_parity_v1.py` | **PASS** (inkl. Freeze-Block-Vergleich) |
| `test_hlm_context_menu_production_v1.py` (P5C) | **PASS** |

Keine neuen Regressionen gegenüber P5C-Baseline (175/177 → erweiterte Suite 191/193 wegen P5E-Tests).

## 8. Integration-Commit

| Feld | Wert |
|------|------|
| Worktree | `/home/telgenbuescher/projects/spread_hlm_integration_dev` |
| Branch | `feature/hlm-production-sim-integration-v1` |
| Commit | **`ce259227`** |
| Message | `HLM: restore original context menu and chart overlay styles` |
| Remote | `origin/feature/hlm-production-sim-integration-v1` @ `ce259227` |

## 9. Production-Commit

| Feld | Wert |
|------|------|
| Worktree | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| Branch | `feature/ema-touch-structure-v2` |
| Vorher | `54a63f39` |
| Nachher | **`cc4e79f3`** (Cherry-pick `ce259227`) |
| Remote | `origin/feature/ema-touch-structure-v2` @ `cc4e79f3` **verifiziert** |
| PID / Port | **1673988** / **3000** (unverändert) |

## 10. Remote-Verifikation

- Integration push: `d82beb1d..ce259227`
- Production push: `54a63f39..cc4e79f3`
- Lokaler HEAD = Remote HEAD für Production.

## 11. Restart erforderlich

**NEIN** — reine statische Dateien (`style.css`, `pane.html`). Uvicorn liefert aktualisierte Assets ohne Prozess-Neustart.

Smoke: `GET /static/research_trp/style.css?v=hlm-p5e-original-css-v1` → **200**, Größe 23762 Bytes; `pane.html` enthält `var v = "hlm-p5e-original-css-v1"`.

## 12. Trading Safety Gate

| Prüfung | Ergebnis |
|---------|----------|
| Dashboard-Restart | **Nicht durchgeführt** → kein Unterbrechungsrisiko für Worker/Watchers |
| Code-Änderung | Nur CSS + Pane-Buster + Tests — **kein** Trading-/HLM-Execution-Code |
| `GET /api/health` (:3000) | **200** |
| MASTER_PLAN | Unverändert (kein Commit) |

Vollständiger Bybit-Positions-Snapshot vor Restart entfiel (Restart nicht erforderlich). Keine Orders geändert.

## 13. Production Health

- `GET /api/health` → **200** (ohne Auth).

## 14. Pool-Parity

Keine Änderungen an Pool-Engine, `research_charts` Pool-Payloads oder Pool-CSS → **unverändert** (nur technische Regression-Suite grün).

## 15. HLM-SIM-Ledger-Isolation

| Asset | SHA-256 (vor/nach Deploy) |
|-------|---------------------------|
| `hlm_sim_prod_v1/sim_lab/DOGEUSDT_hlm-dogeusdt-baee881d-manual-sim.json` | `827534573dbf31dd5817d369105e07f5740811de5f3f80f71e8528cf40057323` (**unverändert**) |
| `user_data/drawings.json` | `ea86a9eb54dc2e9c2a57820264b18041da7475ab3d4648cbc914bc9a68b14956` (**unverändert**) |

## 16. Erhalt bestehender Hedge-Aktionslinien

Keine API-/Ledger-/Workspace-Schreibvorgänge im Deployment → Benutzer-Zuweisungen und DOGE-Simulation **erwartungsgemäß erhalten** (Hash-Nachweis).

## 17. Ausgelieferter CSS-Hash

| Datei | SHA-256 |
|-------|---------|
| `dashboard/static/research_trp/style.css` | **`c50e464fa9768239f42d81eb00d59257cf20dd45a0f2502a26ab47615fbd83b2`** |

Integration- und Production-Datei identisch; HTTP-Auslieferung bestätigt.

## 18. Single/Multi-Kompatibilität

Beide Views nutzen dasselbe `pane.html` + `style.css` im Chart-iframe → **ein** CSS-Fix gilt für Single und Multi (technisch verifiziert via Test; **keine** vollständige Browser-Parität behauptet).

## 19. Offene manuelle Browser-Verifikation

Bitte in Production prüfen:

1. **Kontextmenü:** farbige Swatches für alle Hedge-Aktionen (14×3 px).
2. **Hedge Open 50 %:** Label **an der Linie** (`ov-hline-hedge-label`), nicht nur Achsentitel.
3. **HLM-Systemlinien:** In-Chart-Labels (`.ov-hline-exit-label`) sichtbar; weniger „Legendenflut“ oben links.
4. **Hard-Reload** / Cache: `style.css?v=hlm-p5e-original-css-v1`.
5. Single + Multi jeweils mit aktivem DOGE-Symbol.

**Hinweis (P5D):** LWC `createPriceLine` mit `axisLabelVisible: true` bleibt im JS unverändert. Nach CSS-Fix kann ein schmaler Rest an Achsentiteln noch sichtbar sein — nur dokumentieren, **kein** autonomer JS-Fix in P5E.

## 20. LWC-Titel / Restabweichung

Kein zusätzlicher JavaScript-Fix durchgeführt (Grenze §12). Falls Achsentitel nach CSS-Abnahme stören: separates Ticket mit Freeze-Verhalten für `title`/`axisLabelVisible`.

---

**Rollback bei Bedarf:** `git revert cc4e79f3` auf Production + erneut statische Assets (Restart optional). Vorherige HEAD: `54a63f39`.

**Kein Stable-Tag** vor persönlicher Browser-Abnahme.