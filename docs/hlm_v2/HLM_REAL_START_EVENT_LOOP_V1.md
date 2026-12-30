# HLM REAL START Event-Loop Correction

Date: 2026-12-30

Protocol: GLOBAL V1.0.7 / HLM V5.9
Mode: CONTROLLED / DEV_ONLY

## Root cause

Synchronous REAL START processing runs inside an asynchronous
API route. The downstream WS/REST confirmation invokes
asyncio.run(), which cannot execute inside that running loop.

Observed production warning:
coroutine '_confirm_messages_async' was never awaited.

## Correction

Execute the existing synchronous trace_api_roundtrip call
through await asyncio.to_thread().

No strategy, guard, session-lock or worker changes.
Existing LONG and SHORT shared execution path preserved.

## Verification

- Focused baseline event-loop failure reproduced.
- Corrected LONG and SHORT focused tests passed.
- Concurrent focused calls passed.
- Integration comparison: 49 passed, 14 failed on both sides.
- After restoring missing fixtures: WS/REST 3/3 passed
  on both baseline and candidate.
- Twelve other original integration failures remain unresolved.
- No new failure IDs observed.

The focused test uses extracted production code with stubbed
downstream execution. It does not prove live order deduplication.

The missing Initial TP has not yet been proven resolved.

## Deployment

Pending separate operator approval.
No production changes, restart or exchange access performed.
