"""State machine facade equivalence vs legacy derivation (same process, isolated session copies)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from hlm.core.models.session import TradingSessionView
from hlm.core.state_machine.facade import TradingStateMachineFacade
from hlm.core.state_machine.constants import ALL_MAIN_STATES
from hlm.core.state_machine.lifecycle_merge import merge_lifecycle
from hlm.core.state_machine.snapshot_derive import build_central_state_snapshot, derive_hlm_main_state


_REPO = Path(__file__).resolve().parents[2]
_CHECKPOINT_FIXTURES = [
    _REPO
    / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V1_TG21_CANONICAL_HISTORICAL_RETIREMENT_20261212/pre_recovery/state/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json",
    _REPO
    / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V1_TG23_CANONICAL_HISTORICAL_RETIREMENT_20261212/pre_recovery/state/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json",
]


def _load_fixture(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


_VOLATILE_KEYS = frozenset(
    {
        "age_sec",
        "received_timestamp",
        "snapshot_timestamp",
        "last_confirmed_snapshot_timestamp",
        "observation_timestamp",
    }
)


def _strip_volatile(obj: object) -> object:
    if isinstance(obj, dict):
        return {k: _strip_volatile(v) for k, v in obj.items() if k not in _VOLATILE_KEYS}
    if isinstance(obj, list):
        return [_strip_volatile(x) for x in obj]
    return obj


@pytest.fixture
def sm_facade() -> TradingStateMachineFacade:
    return TradingStateMachineFacade()


@pytest.mark.parametrize("fixture_path", _CHECKPOINT_FIXTURES, ids=lambda p: p.parent.parent.name)
def test_build_snapshot_equivalence(fixture_path: Path, sm_facade: TradingStateMachineFacade) -> None:
    if not fixture_path.is_file():
        pytest.skip(f"missing fixture {fixture_path}")
    raw = _load_fixture(fixture_path)
    view = TradingSessionView.from_mapping(raw)
    legacy_doc = copy.deepcopy(raw)
    expected = build_central_state_snapshot(legacy_doc, open_orders=[])
    got = sm_facade.build_snapshot(view, open_orders=[]).to_comparable_dict()
    expected_cmp = {
        "schema": expected.get("schema"),
        "main_state": expected.get("main_state"),
        "order_substates": expected.get("order_substates"),
        "flat_evidence": expected.get("flat_evidence"),
        "derivation_reasons": list(expected.get("derivation_reasons") or []),
        "legacy_main_state_hint": expected.get("legacy_main_state_hint"),
        "dual_write_mismatch": expected.get("dual_write_mismatch"),
    }
    assert _strip_volatile(got) == _strip_volatile(expected_cmp)
    assert got["main_state"] in ALL_MAIN_STATES


def test_merge_lifecycle_equivalence(sm_facade: TradingStateMachineFacade) -> None:
    path = _CHECKPOINT_FIXTURES[0]
    if not path.is_file():
        pytest.skip("missing tg21 fixture")
    raw = _load_fixture(path)
    view = TradingSessionView.from_mapping(raw)
    assert sm_facade.merge_order_lifecycle(view) == merge_lifecycle(copy.deepcopy(raw))


def test_conflicting_position_authority_session(sm_facade: TradingStateMachineFacade) -> None:
    path = _CHECKPOINT_FIXTURES[0]
    if not path.is_file():
        pytest.skip("missing tg21 fixture")
    raw = _load_fixture(path)
    raw = copy.deepcopy(raw)
    pa = dict(raw.get("position_authority") or {})
    pa["conflicts"] = ["accounting_long_mismatch"]
    pa["current_long_qty"] = "0"
    pa["observed_rest_long_qty"] = "500"
    raw["position_authority"] = pa
    raw["real_session_active"] = True
    view = TradingSessionView.from_mapping(raw)
    legacy = copy.deepcopy(raw)
    assert sm_facade.derive_main_state(view) == derive_hlm_main_state(legacy, open_orders=[])[
        "main_state"
    ]


def test_generation_preserved_in_view(sm_facade: TradingStateMachineFacade) -> None:
    path = _CHECKPOINT_FIXTURES[0]
    if not path.is_file():
        pytest.skip("missing tg21 fixture")
    raw = _load_fixture(path)
    view = TradingSessionView.from_mapping(raw)
    assert view.trade_generation() == raw.get("trade_generation")
    sm_facade.build_snapshot(view)
    assert view.trade_generation() == raw.get("trade_generation")