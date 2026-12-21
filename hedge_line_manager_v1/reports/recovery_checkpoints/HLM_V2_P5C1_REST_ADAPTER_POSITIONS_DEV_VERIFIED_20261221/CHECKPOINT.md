# HLM V2 P5C.1 — DashboardReadonlyRestTransport positions REST adapter (DEV verified)

**Baseline:** `bcd1a74b`  
**Recovery pre-change tag:** `recovery-pre-hlm-p5c1-rest-adapter-positions-20261221T1705Z`  
**Scope:** Restore `fetch_position_list` transport payload to long/short bundle expected by `_parse_positions_envelope` (no canonical parser change).

## Root cause

`DashboardReadonlyRestTransport.fetch_position_list` returned `{"retCode": 0, "result": {"list": [...]}}`. The REST port parser accepts long/short bundle or bare list only → `INVALID_PAYLOAD`.

## Verification

| Check | Result |
|-------|--------|
| `test_hlm_p5c1_dashboard_readonly_rest_transport_positions_v1.py` | 5 PASS |
| Focused WS-REST / PA / post-fill (`49` module subset) | 49 PASS |
| Mandatory 115-test regression (worker OFF) + P5C.1 | **120 PASS** (local `battery_run.log`, gitignored) |

## Rollback

`git checkout recovery-pre-hlm-p5c1-rest-adapter-positions-20261221T1705Z`

Independent operator verification required before next phase. No deploy or REAL activation.