"""Numeric checks for HLM_P3B combined break-even specification."""

from __future__ import annotations

FO = 0.00055  # opening fee rate
FC = 0.00055  # closing fee rate


def pi_pnl(
    p: float,
    q_l: float,
    q_s: float,
    p_l: float,
    p_s: float,
    r: float,
    f_o: float,
) -> float:
    return q_l * (p - p_l) + q_s * (p_s - p) + r - f_o - FC * (q_l + q_s) * p


def p_be(q_l, q_s, p_l, p_s, r, f_o) -> float:
    num = q_l * p_l - q_s * p_s - r + f_o
    den = q_l - q_s - FC * (q_l + q_s)
    return num / den


def test_example1_long_only():
    q_l, p_l = 1000.0, 0.10
    f_o = FO * q_l * p_l
    p = p_be(q_l, 0.0, p_l, 0.0, 0.0, f_o)
    assert abs(p - 0.10011006) < 1e-6
    assert abs(pi_pnl(p, q_l, 0.0, p_l, 0.0, 0.0, f_o)) < 1e-4


def test_example2_partial_hedge():
    q_l, q_s = 10000.0, 5000.0
    p_l, p_s = 0.20, 0.201
    f_o = FO * (q_l * p_l + q_s * p_s)
    p = p_be(q_l, q_s, p_l, p_s, 0.0, f_o)
    assert abs(p - 0.19966045) < 1e-6
    assert abs(pi_pnl(p, q_l, q_s, p_l, p_s, 0.0, f_o)) < 1e-3


def test_positive_r_lowers_be_for_net_long():
    q_l, q_s = 10000.0, 5000.0
    p_l, p_s = 0.20, 0.201
    f_o = FO * (q_l * p_l + q_s * p_s)
    p0 = p_be(q_l, q_s, p_l, p_s, 0.0, f_o)
    p_pos = p_be(q_l, q_s, p_l, p_s, 10.0, f_o)
    assert p_pos < p0


def test_negative_r_raises_be():
    q_l, q_s = 10000.0, 5000.0
    p_l, p_s = 0.20, 0.201
    f_o = FO * (q_l * p_l + q_s * p_s)
    p0 = p_be(q_l, q_s, p_l, p_s, 0.0, f_o)
    p_neg = p_be(q_l, q_s, p_l, p_s, -10.0, f_o)
    assert p_neg > p0