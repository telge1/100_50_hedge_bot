# Final evidence check — candidate `fac2d8ab` (2026-12-20)

## Protocol

**Global Master Development Protocol V1.0.2** · **HLM Master Operating Protocol V5** · **CONTROLLED**

| Field | Value |
|-------|--------|
| Candidate SHA | `fac2d8ab09c1d54aef54e8c658c21c5b4f381c1e` |
| Branch | `hlm-v2` |
| Execution | Isolated COLS browser harness (ColsFakeOM mock); **no production deployment** |
| Application changes | **None** (evidence commit only) |

## Evidence sources (on disk)

| Artifact | Role |
|----------|------|
| [`BROWSER_VERIFICATION_EVIDENCE_fac2d8ab_tg26_qa.json`](BROWSER_VERIFICATION_EVIDENCE_fac2d8ab_tg26_qa.json) | `tg26_browser_drag_qa.mjs` per-line summary |
| [`BROWSER_VERIFICATION_EVIDENCE_fac2d8ab_tg26_integrated.json`](BROWSER_VERIFICATION_EVIDENCE_fac2d8ab_tg26_integrated.json) | `tg26_integrated_browser_e2e.mjs` integrated gate |
| [`BROWSER_VERIFICATION_REPORT_fac2d8ab_20261220.md`](BROWSER_VERIFICATION_REPORT_fac2d8ab_20261220.md) | Run narrative + env correction |
| [`BROWSER_VERIFICATION_REPORT.md`](BROWSER_VERIFICATION_REPORT.md) / [`BROWSER_VERIFICATION_EVIDENCE.json`](BROWSER_VERIFICATION_EVIDENCE.json) | Preserved **BLOCKED** @ `77205877` |
| [`run_isolated_browser_verification_env.sh`](run_isolated_browser_verification_env.sh) | Harness env (`unset HLM_V2_BYBIT_REST_PORT`, dev pools, venv python) |

Tool gate thresholds (read-only): Initial TP requires `trading_stop_delta >= 1` and `accepted_drags >= 1`; BE legs require `trading_stop_delta >= 1` and `real_exit_drag.ok` — see `hedge_line_manager_v1/tools/tg26_browser_drag_qa.mjs`.

---

## 1. Three distinct successful **exchange amendments** (not only accepted drags)

| Line | Verdict | Evidence |
|------|---------|----------|
| **Initial LONG TP** | **NOT CONFIRMED** | `accepted_drags: 3` but **`trading_stop_delta: 1`** — only one mock `trading_stop` write across three handler-accepted drags (`BROWSER_VERIFICATION_EVIDENCE_fac2d8ab_tg26_qa.json`; integrated step `initial_long_tp_drags: 3`, `trading_stop_delta: 1`). Does **not** prove three separate exchange amendments. |
| **BE LONG TP** | **CONFIRMED** | **`trading_stop_delta: 3`**, `leg: long_tp`, `real_exit_drag` OK (`tg26_qa` evidence). |
| **BE SHORT SL** | **CONFIRMED** | **`trading_stop_delta: 3`**, `leg: short_sl`, `real_exit_drag` OK (`tg26_qa` evidence). |

**Overall check 1:** **PARTIAL** (2/3 lines meet strict amendment-count criterion).

---

## 2. Requested vs exchange-confirmed price match **after every amendment** (all three lines)

**Verdict: NOT CONFIRMED** from preserved JSON artifacts.

Saved harness outputs record aggregate counters (`trading_stop_delta`, `accepted_drags`, `writes` on final BE handler snapshot) but **do not** capture per-drag:

- requested drag price,
- mock exchange `takeProfit` / `stopLoss` (or `trading_stops` tail),
- chart overlay / session `exit_legs` price fields,
- per-step equality assertion.

Extended matrix runner [`tg28_b2_browser_verification.mjs`](tg28_b2_browser_verification.mjs) did not complete successfully ([`BROWSER_VERIFICATION_EVIDENCE_fac2d8ab_matrix.json`](BROWSER_VERIFICATION_EVIDENCE_fac2d8ab_matrix.json) — Playwright resolve from checkpoint path). **No unnecessary rerun** was performed for this gate.

**Overall check 2:** **BLOCKED** (strict per-amendment price parity not in evidence).

---

## 3. Disabling / unsetting `HLM_V2_BYBIT_REST_PORT` — production trading logic

**Verdict: CONFIRMED** (read-only code + harness RCA).

- `v2_rest_port_enabled()` is **true only** when `HLM_V2_BYBIT_REST_PORT=1`; docstring: default off preserves legacy production paths (`dashboard/research_charts/hlm_v2_bybit_rest_bridge_v1.py`).
- Flag use in `fetch_exchange_bundle` selects **read-only** exchange snapshot composition vs legacy coalesced Bybit reads — not order placement, REAL arm, or exit-drag write paths (`dashboard/research_charts/hlm_live_exchange_bundle_v1.py`).
- Prior browser **BLOCKED** @ `77205877`: parent shell `HLM_V2_BYBIT_REST_PORT=1` caused V2 snapshot shape mismatch with ColsFakeOM during **seed** (`live_prepare`). **`unset`** in [`run_isolated_browser_verification_env.sh`](run_isolated_browser_verification_env.sh) restores legacy bundle behavior for **mock harness compatibility** only; it does **not** remove or bypass production-relevant trading logic on `:3000`.
- Production may still set `HLM_V2_BYBIT_REST_PORT=1` for modular REST **reads** (documented activation checkpoints); that is orthogonal to unsetting the variable in isolated E2E.

**Overall check 3:** **PASS**.

---

## Gate summary

| Criterion | Result |
|-----------|--------|
| 1 — 3× exchange amendments, Initial LONG TP | **NOT CONFIRMED** |
| 1 — BE lines | **CONFIRMED** |
| 2 — Per-amendment requested vs confirmed prices | **BLOCKED** (missing capture) |
| 3 — `HLM_V2_BYBIT_REST_PORT` scope | **PASS** |

**Final strict matrix gate:** **PARTIAL / BLOCKED** — harness-level PASS for drag acceptance and BE mock writes; **does not** satisfy operator strict criteria for Initial TP amendment count or per-step price parity without additional captured evidence.

**STOP** — no application changes, no deployment, no test reruns in this assignment.