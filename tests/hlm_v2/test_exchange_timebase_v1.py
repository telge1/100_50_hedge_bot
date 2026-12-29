"""Regression tests for shared exchange timestamp authority."""

import pytest

from hlm.core.timebase import (
    parse_exchange_ms,
    exchange_ms_to_seconds,
    earliest_exchange_ms,
)

WS_TIME = 1798565009195
REST_TIME = WS_TIME + 250
MONOTONIC_MS = 8755991557


@pytest.mark.parametrize("value", [
    None, "", "invalid", True, False, 0, -1,
    MONOTONIC_MS, WS_TIME / 1000,
    float("nan"), float("inf"),
    1798565009195.5, 10**13,
])
def test_invalid_exchange_time(value):
    assert parse_exchange_ms(value) is None
    assert exchange_ms_to_seconds(value) is None


@pytest.mark.parametrize("value", [REST_TIME, str(REST_TIME)])
def test_valid_exchange_time(value):
    assert parse_exchange_ms(value) == REST_TIME
    assert exchange_ms_to_seconds(value) == REST_TIME / 1000


def test_original_monotonic_domain_regression():
    assert parse_exchange_ms(MONOTONIC_MS) is None
    assert parse_exchange_ms(REST_TIME) > WS_TIME


def test_oldest_rest_response_controls_freshness():
    assert earliest_exchange_ms([
        REST_TIME, WS_TIME - 100, REST_TIME + 500
    ]) == WS_TIME - 100


@pytest.mark.parametrize("values", [
    [], [None], [REST_TIME, None],
    [REST_TIME, MONOTONIC_MS],
])
def test_missing_or_invalid_section_time(values):
    assert earliest_exchange_ms(values) is None


def test_multiple_valid_rest_responses():
    assert earliest_exchange_ms([
        REST_TIME + 500, REST_TIME, REST_TIME + 100
    ]) == REST_TIME
