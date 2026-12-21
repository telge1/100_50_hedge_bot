# HLM V2 TG38 — pre-start C1 canonical collection fix (DEV)

**Baseline:** `0a633a4d` · **Reference:** `167a86cc` (collection semantics)  
**Date:** 2026-12-21  
**Scope:** F1 primary, F2 equal-revision worker field ownership

## Root cause (F1)

`sim_hline_suppressed_for_canonical_real` used presentation helper `strategy_preview_order_line_suppressed` (`not display-active`), which treated inactive TG37 pre-start session as “retired” and emptied `action_lines` on chart assign rebind.

## Correction

- **`strategy_hline_retired_for_canonical_collection`:** suppress chart hlines for preview `action_lines` only on confirmed terminal/fill (restores `167a86cc` hedge-open/partial rules + explicit re-hedge terminal).
- **`sim_hline_suppressed_for_canonical_real`:** uses collection helper only; overlay exclusivity bindings unchanged.
- **`strategy_preview_order_line_suppressed`:** unchanged for REAL overlay presentation.

## F2

`save_worker_preview_persist`: at `cand_rev == disk_rev`, do not merge `action_lines`, `order_plan`, or `chart_line_unified` from worker (chart/operator owns same revision).

## Rollback

Tag `recovery-pre-hlm-tg38-c1-prestart-collection-fix-20261221T113500Z` → `0a633a4d`.