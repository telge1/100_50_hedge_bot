# HLM V2 UI-1A — chart iframe pointer policy

## Baseline

- **Pre-change:** `9cb5becb` · tag `recovery-pre-hlm-ui-1a-pointer-policy-20261219T1205Z`
- **Scope:** Correction A only (`dashboard/static/research_trp/chart.js`)

## Change summary

Iframe `onPointerDown` respects backend-synced flags:

- `__HLM_REHEDGE_PREVIEW_STRATEGY_EDITABLE`
- `__HLM_PARTIAL_TP_PREVIEW_STRATEGY_EDITABLE`

`hedge_open_50` SIM remains blocked when REAL hedge stop overlay is present.
Planned `re_hedge_50` / `hedge_close_25` SIM lines stay draggable when strategy-editable;
obsolete SIM duplicates blocked when REAL re-hedge / partial TP is exchange-owned.

## Regression (automated)

```bash
python3 -m pytest dashboard/research_charts/tests/test_hlm_p5b_chart_panel_corrections_v1.py -q
```

## Manual matrix (operator browser)

| Phase | Re-Hedge SIM | Partial TP SIM | Hedge open SIM | REAL overlays |
|-------|--------------|----------------|----------------|---------------|
| Before LONG entry | preview/drag if preview active | same | preview/drag | N/A |
| After entry, before hedge fill | draggable if `re_hedge_50` editable | draggable if `hedge_close_25` editable | blocked (use REAL hedge stop) | hedge_open_real amend via drawings/event |
| After hedge fill | preview until re-hedge order; then `re_hedge_real` | preview until TP order; then `hedge_close_25_real` | blocked | native amend paths |
| Exchange-owned | SIM blocked; use REAL overlay | SIM blocked when not editable | blocked | drawings/event → `live_real_*_amend` |

## READ_ONLY follow-ups (B/C, not in this commit)

See assignment response: revision 13→15 stale handling; initial LONG TP routing; `real_rehedge_amend` UI gap.