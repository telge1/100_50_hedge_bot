# HLM FINAL REAL ARMED — ready for personal operator test (2026-12-13)

**Status:** `HLM_FINAL_REAL_ARMED_READY_FOR_PERSONAL_OPERATOR_TEST`

**Functional candidate:** `729ced44a35753a78fa851fe8b9f8d3b98d10484`

**Semantics fix deploy:** `HLM_CLOSE_REST_SIGNED_V2_PREPARE_STAMP_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST_20261213`

## Protected baselines (immutable)

| Tag | Commit |
|-----|--------|
| `HLM_LINE_MANAGEMENT_STALE_REVISION_GUARD_PERSONALLY_VERIFIED_20261213` | `263e6f3b` |
| `HLM_TRADING_BOX_2X2_UI_PERSONALLY_VERIFIED_20261213` | `b066ab34` |

## Arming action

Removed (backed up): `~/.config/systemd/user/dashboard.service.d/zz-hlm-unified-controlled-deploy-disarm.conf` → `.disabled_20261213_real_arm`

`systemctl --user daemon-reload` + `systemctl --user restart dashboard.service`

| MainPID pre (byte-deploy) | **1164514** |
| MainPID post (REAL armed) | **1200413** |

## Effective HLM flags (post-arm)

See `post_arm/evidence/hlm_env_effective.txt`. Confirmed:

- `HLM_LIVE_USER_REAL_ARMED=1`
- `HLM_LIVE_REAL_WRITES=1`
- `HLM_HEDGE_EXECUTION_ENABLED=1` / `HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg`
- `HLM_HEDGE_STOP_NATIVE_AMEND=1`
- `HLM_PARTIAL_TP_NATIVE_AMEND=1`
- `HLM_REHEDGE_EXECUTION_ENABLED=1` / `HLM_REHEDGE_NATIVE_AMEND=1`
- `HLM_CLOSE_REST_EXECUTION_ENABLED=1` / `HLM_CLOSE_REST_NATIVE_AMEND=1`
- `HLM_AUTONOMOUS_OBSERVE_ONLY=0`
- `HLM_PRIVATE_READ_ENABLED=1`
- `HLM_EXECUTION_TRACE_MODE=FULL`
- `HLM_TRADE_COORDINATOR_ENFORCEMENT=1`
- `HLM_COOPERATIVE_YIELD_ENABLED=1`
- `HLM_WS_FAST_EXECUTION_ENABLED` — **unset**

## Safety gates (`post_arm/evidence/real_safety_gates.json`)

**`all_pass`: true** — flat REST, zero orders, private WS READY, worker online, ledger 0/0, Close Rest `signed_v2` + trigger `0.04849`, `real_execution_armed` true.

## Runtime lineage

Static UI + JS unchanged vs `HLM_TRADING_BOX_2X2_UI_PERSONALLY_VERIFIED` manifest except **3 Python modules** from semantics fix (`729ced44`). Pool JS unchanged.

## Operator constraints

- **No automatic START** — operator initiates REAL START manually.
- Agent performed **zero exchange order writes**.

## Exchange writes by agent

**None.**