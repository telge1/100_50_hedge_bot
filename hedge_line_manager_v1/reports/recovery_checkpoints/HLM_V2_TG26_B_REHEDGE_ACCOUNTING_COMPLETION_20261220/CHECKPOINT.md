# HLM V2 TG26-B — Re-Hedge accounting completion

**Assignment:** TG26-B ACCOUNTING ROOT CAUSE CORRECTION (CONTROLLED)  
**Baseline:** `7892a8a4` (TG26-A preserved on `hlm-v2`)  
**Pre-change recovery tag:** `recovery-pre-hlm-tg26-b-rehedge-accounting-20261220T1118Z` → `7892a8a4`  
**Production deploy:** not authorized  

## Root cause

Worker bridge recorded `record_execution_ws_fill_exchange_confirmation` for applied `RE_HEDGE_50` fills but never called `mark_action_execution_accounting_complete` for `re_hedge_50` (partial TP already calls `mark_hedge_close_25_execution_accounting_complete`).

## Correction

- `mark_re_hedge_50_execution_accounting_complete` → `mark_action_execution_accounting_complete(..., "re_hedge_50")`
- After successful worker ledger apply (`applied_exec_ids`), mirror partial TP: record exchange confirmation then mark accounting complete in `hlm_live_real_worker_bridge_v1.py`.

## Verification (automated)

```bash
export PYTHONPATH="$PWD/dashboard:$PWD"
python3 -m pytest dashboard/research_charts/tests/test_hlm_tg26_b_rehedge_accounting_completion_v1.py -q
python3 -m pytest dashboard/research_charts/tests/test_hlm_tg20_order_authority_lifecycle_v1.py -q -k "accounting"
```

## Rollback

```bash
git checkout recovery-pre-hlm-tg26-b-rehedge-accounting-20261220T1118Z
```