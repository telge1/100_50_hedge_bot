# Known open points — LONG best live baseline (TG52)

This checkpoint freezes the **best observed live LONG stand** after TG51 trade + TG52 retirement. It is **not** a claim of full correctness.

| Area | Status |
|------|--------|
| Initial TP first placement | Still **delayed** (worker `setup_lock` / serialisation; TG52 RCA §3) |
| Market entry SSE projection | **Not early enough** confirmed; entry line often via **poll** after fill |
| Worker locks | Long holds (`setup_lock` median ~5.5 ms, max ~23 ms in TG52 trade window) |
| Terminal overlay cleanup | **Delayed** after close (poll-driven) |
| SSE latency | Build ~600 ms; receipt gaps; measurement gaps remain |
| Hedge `label_text` on pure SSE push | **Known gap** (poll enriches) |
| Browser E2E acceptance | **Not complete** (TG50 harness blocked) |
| Further order-lifecycle cases | **Not** live-accepted |

Operator manual START required for any new live trade after re-arm.