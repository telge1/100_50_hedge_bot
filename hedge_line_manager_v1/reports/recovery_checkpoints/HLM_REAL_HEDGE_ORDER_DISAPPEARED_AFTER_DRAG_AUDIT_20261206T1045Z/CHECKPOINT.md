# HLM REAL hedge disappeared after drag — read-only audit 20261206T1045Z

**Code:** `5bdf0512` · MainPID **3046598**  
**Cycle:** g26 · hedge order `fe0c0cca-a1e2-4201-a3b4-5505819b5534`  
**Exchange writes (audit):** **0**

## Method

`HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` · no restart · no state mutation

## Key finding

P1HF-H **`cancel_on_long_flat`** / **`execute_open_hedge_cancel_batch`** (`hedge_open_cancel_last.at=p1hfh`) deactivated hedge **~11 s** after create. Hedge-open chart drags **did not** perform native amend (0 writes; journal amend **110001**).

## Artifacts

See `files/` — cycle extract, full audit copies, pre-flat session, journal slice, exchange snapshot, live monitor.

**Report:** `../HLM_REAL_HEDGE_ORDER_DISAPPEARED_AFTER_DRAG_AUDITED.md`