# HLM Simple Trading Panel — production UI regression fixed

**Status:** `HLM_SIMPLE_TRADING_PANEL_PRODUCTION_UI_REGRESSION_FIXED`  
**Root cause commit:** `0e96d1d0`  
**Fix:** invalid HTML closing tags in `dashboard/templates/research_charts.html`

## Root cause

Two typos introduced in the Simple Trading panel markup:

| Location | Broken | Effect |
|----------|--------|--------|
| SHORT position card | `</motion.div>` instead of `</div>` | HTML parser recovered by closing ancestors incorrectly |
| Ergebnis grid | `</motion.div>` instead of `</div>` | Same — DOM tree shifted |

Invalid tags are not valid HTML elements. Browsers rebuild the tree so content after the typo (draw toolbar, chart dock, etc.) was absorbed under `#hlmManagerPanel` instead of closing the panel first.

**Structural proof** (markup between `hlmManagerPanel` and `trpDrawToolbarPool`):

| Revision | `<div` open | `</div>` close | Δ | `motion` |
|----------|------------|----------------|---|----------|
| `bcbffd34` (pre-panel) | 26 | 26 | **0** | 0 |
| `0e96d1d0` (broken) | 36 | 34 | **+2** | 2 |
| fixed worktree | 36 | 36 | **0** | 0 |

**Not** caused by LIVE sync logic, CSS-only changes, or pool/indicator code.

## Fix (minimal)

Replace both `</motion.div>` with `</div>` — no JS or trading-logic changes.

Regression guard: `test_panel_html_has_no_invalid_motion_closing_tags` in `test_hlm_panel_ui_v1.py`.

## Verification

- Static HTML guard: pytest **pass**
- DOM isolation probe: `archiveOutsideHlm`, `toolbarOutsideHlm`, `!poolInsideHlm`, `!chartInsideHlm`, `!bodyHtmlHasMotion` — **pass** on fixed template
- Screenshot (full-page research template probe): `HLM_SIMPLE_TRADING_PANEL_PRODUCTION_UI_REGRESSION_FIXED.png`

## Production rollout (operator)

1. Pull commit containing the fix (after push).
2. **Hard refresh** may suffice if Jinja reloads templates from disk; if layout unchanged, `systemctl --user restart dashboard.service` per `DASHBOARD_RESTART.md` (requires explicit approval).
3. Confirm: charts visible, `researchArchivePanel` outside HLM panel, compact trading core visible, Details & Diagnose collapsible.

## Boundaries

No trading logic, order engine, LIVE sync, pool, or indicator changes. No exchange writes.