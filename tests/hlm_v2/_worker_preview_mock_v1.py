"""Minimal LIVE preview document for worker tick tests (save_preview-safe)."""

from __future__ import annotations


def worker_tick_preview_loader(*, symbol: str, live_setup_id: str):
    sym = symbol.upper()
    sid = str(live_setup_id)

    def _load(*_a, **_k):
        return {
            "symbol": sym,
            "live_setup_id": sid,
            "preview_id": f"hlm-prev-worker-mock-{sym.lower()}",
            "revision": 0,
            "action_lines": [],
            "strategy": {},
        }

    return _load