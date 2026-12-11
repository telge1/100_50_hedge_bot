"""P5B production operational policy resolution (no real backfill)."""

from __future__ import annotations

import pytest

from signal_generator.bybit.live.operational_collection import (
    ENV_LEGACY_RESEARCH_BACKFILL_AUTHORIZED,
    ENV_PRODUCTION_OPERATIONAL_COLLECTION,
    OperationalPolicyError,
    PublicTradeOperationalPolicy,
    assert_legacy_research_backfill_explicitly_authorized,
    filter_public_trade_backfill_symbols,
    resolve_effective_public_trade_policy,
)


def test_unset_policy_defaults_legacy_off_production(monkeypatch):
    monkeypatch.delenv(ENV_PRODUCTION_OPERATIONAL_COLLECTION, raising=False)
    assert (
        resolve_effective_public_trade_policy(None)
        == PublicTradeOperationalPolicy.LEGACY_RESEARCH
    )


def test_production_env_defaults_pool_centric_without_cli(monkeypatch):
    monkeypatch.setenv(ENV_PRODUCTION_OPERATIONAL_COLLECTION, "1")
    assert (
        resolve_effective_public_trade_policy(None)
        == PublicTradeOperationalPolicy.POOL_CENTRIC
    )


def test_explicit_cli_overrides_production_default(monkeypatch):
    monkeypatch.setenv(ENV_PRODUCTION_OPERATIONAL_COLLECTION, "1")
    assert (
        resolve_effective_public_trade_policy("legacy_research")
        == PublicTradeOperationalPolicy.LEGACY_RESEARCH
    )


def test_legacy_on_production_requires_ack(monkeypatch):
    monkeypatch.setenv(ENV_PRODUCTION_OPERATIONAL_COLLECTION, "1")
    with pytest.raises(OperationalPolicyError, match="legacy_research backfill is blocked"):
        assert_legacy_research_backfill_explicitly_authorized(
            PublicTradeOperationalPolicy.LEGACY_RESEARCH,
            cli_legacy_ack=False,
        )


def test_legacy_on_production_allowed_with_env_ack(monkeypatch):
    monkeypatch.setenv(ENV_PRODUCTION_OPERATIONAL_COLLECTION, "1")
    monkeypatch.setenv(ENV_LEGACY_RESEARCH_BACKFILL_AUTHORIZED, "1")
    assert_legacy_research_backfill_explicitly_authorized(
        PublicTradeOperationalPolicy.LEGACY_RESEARCH,
        cli_legacy_ack=False,
    )


def test_omitted_cli_on_production_blocks_non_btc_universe(monkeypatch):
    monkeypatch.setenv(ENV_PRODUCTION_OPERATIONAL_COLLECTION, "1")
    policy = resolve_effective_public_trade_policy(None)
    with pytest.raises(OperationalPolicyError):
        filter_public_trade_backfill_symbols(
            ["BTCUSDT", "ETHUSDT"],
            policy=policy,
        )