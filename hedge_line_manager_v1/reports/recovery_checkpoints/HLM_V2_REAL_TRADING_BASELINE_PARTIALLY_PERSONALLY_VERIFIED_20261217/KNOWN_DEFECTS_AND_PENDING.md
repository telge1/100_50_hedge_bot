# Known defects and pending acceptance — TG5 REAL baseline

## Confirmed defects (RCA-backed)

### A — Close Rest incorrectly cancelled after Partial TP

After confirmed Partial TP with **remaining hedge exposure** (~125 DOGE), `process_exit_order_coordination_v1` issued **`partial_tp_obsolete`** Close Rest cancel despite remaining short leg. Operator: no durable Close Rest on Bybit; trace showed create then cancel (~`11:48:44`–`11:48:46Z`).

### B — Orphan Re-Hedge after confirmed dual-flat

Authoritative REST/PA **0/0** but stale accounting (500/125) blocked `flat_reconcile_decision` (`position_authority_conflict`). Re-Hedge order remained on exchange; session stuck **S8** / **REHEDGE_ACTIVE** without completing flat release.

## Operator-reported functional defects

### C — Dynamic LONG TP manual chart amend

Operator: cannot amend dynamic LONG TP through chart drag/API as expected.

### D — Dynamic SHORT SL manual chart amend

Operator: cannot amend dynamic SHORT SL through chart drag/API as expected.

## Pending personal verification

| ID | Item |
|----|------|
| E | Initial LONG TP cancellation when dynamic BE exit orders replace it |
| F | Re-Hedge confirmed fill (placement verified; fill not separately signed off) |
| G | Second productive REAL START after trade completion |

## Unverified development (out of baseline)

Defect A/B candidate commits `115dcd79`, `b98c002a` and WIP evidence:  
`../HLM_V2_TG5_DEFECT_AB_BLOCKED_UNVERIFIED_20261217/` — **BLOCKED_UNVERIFIED**, chain regression at step `7_hedge_coordination_cycle_1`.