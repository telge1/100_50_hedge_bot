"""Cumulative open P&L display rules (UI contract, no exchange)."""

from __future__ import annotations


def _fmt_cumulative_usdt(combined: float) -> str:
  if abs(combined) < 0.005:
    return "+0.00 USDT"
  sign = "+" if combined > 0 else ""
  return f"{sign}{combined:.2f} USDT"


def test_cumulative_pnl_format_positive_negative_zero():
  assert _fmt_cumulative_usdt(0.55) == "+0.55 USDT"
  assert _fmt_cumulative_usdt(-0.55) == "-0.55 USDT"
  assert _fmt_cumulative_usdt(0.0) == "+0.00 USDT"