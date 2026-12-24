# QA_PENDING — SHORT S2 functional candidate (chart binding)

| Field | Value |
|--------|--------|
| **Functional commit** | `a866081e729f7b30a7d66de8b8125e21727f5e8a` |
| **Tag** | `qa-pending-short-s2-be-chart-a866081e-20261224` |
| **Branch** | `dev/hlm-v2-short-s2-browser-acceptance-20261224` |
| **Cherry-pick source** | `8dd2564b` on integration baseline `6c45d067` |
| **Status** | **QA_PENDING** — awaits independent QA; **not** DEV_VERIFIED |

## Scope (functional)

- `dashboard/research_charts/hlm_exit_service_v1.py`
- `dashboard/static/js/research/research_charts.js`
- `dashboard/static/research_trp/chart.js`
- S2 pytest additions on candidate

## Acceptance limitations (documented)

- Automated SHORT browser A/B/C: **waived** per `OPERATOR_BROWSER_ACCEPTANCE_WAIVER.md`
- Follow-up: isolated **manual Live/Testnet** SHORT BE chart drag + reload

## Recovery

- Pre-functional: `recovery-pre-short-s2-browser-acceptance-6c45d067-20261224T1855Z` → `9a9a10ed15d8b8b06210752edca12bd7606beba5`
- Post-harness secure: see finalization recovery tag on branch tip (harness-only commit)