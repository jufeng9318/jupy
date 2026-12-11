"""
Tests of the multi tenant isolation of the web service.
"""

from pathlib import Path

import pytest

from vnpy.strategy_manager.engine import StrategyManagerEngine

from vnpy.web.core import paths as web_paths
from vnpy.web.security.ast_guard import assert_safe


STRATEGY_SOURCE: str = '''"""
Demo strategy for the multi tenant test.
"""

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData


class TenantStrategy(AlphaStrategy):
    """Demo strategy"""

    top_k: int = 5

    def on_init(self) -> None:
        """Strategy initialization callback"""
        pass

    def on_trade(self, trade: TradeData) -> None:
        """Trade execution callback"""
        pass

    def on_bars(self, bars: dict[str, BarData]) -> None:
        """Bar slice callback"""
        pass
'''


@pytest.fixture(autouse=True)
def isolated_data_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """
    Point the web paths to an isolated directory.
    """
    data_root: Path = tmp_path.joinpath("web_data")
    data_root.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(
        web_paths,
        "get_data_root",
        lambda: data_root
    )

    return data_root


def test_user_paths_are_isolated(isolated_data_root: Path) -> None:
    """
    Two users must never share a directory.
    """
    alice: Path = web_paths.get_user_root("alice")
    bob: Path = web_paths.get_user_root("bob")

    assert alice != bob
    assert alice.is_dir()
    assert bob.is_dir()

    assert web_paths.get_user_strategy_manager_path("alice") != \
        web_paths.get_user_strategy_manager_path("bob")

    assert web_paths.get_user_lab_path("alice") != \
        web_paths.get_user_lab_path("bob")


def test_strategy_engines_are_isolated() -> None:
    """
    The registry of two users must not overlap.
    """
    alice_engine: StrategyManagerEngine = StrategyManagerEngine(
        base_path=web_paths.get_user_strategy_manager_path("alice")
    )
    bob_engine: StrategyManagerEngine = StrategyManagerEngine(
        base_path=web_paths.get_user_strategy_manager_path("bob")
    )

    alice_path = alice_engine.create_strategy_file("shared_name", STRATEGY_SOURCE)
    alice_engine.register_strategy(
        name="shared_name",
        module_name="shared_name",
        class_name="TenantStrategy",
        file_path=str(alice_path)
    )

    assert "shared_name" in alice_engine.get_strategy_names()
    assert "shared_name" not in bob_engine.get_strategy_names()

    # The registry files must be separate as well
    assert alice_engine.setting_path != bob_engine.setting_path
    assert alice_engine.setting_path.exists()


def test_runs_are_isolated() -> None:
    """
    The backtest records of two users must not overlap.
    """
    alice_engine: StrategyManagerEngine = StrategyManagerEngine(
        base_path=web_paths.get_user_strategy_manager_path("alice")
    )
    bob_engine: StrategyManagerEngine = StrategyManagerEngine(
        base_path=web_paths.get_user_strategy_manager_path("bob")
    )

    run_id: str = alice_engine.recorder.generate_run_id()
    alice_engine.recorder.start_run(run_id, {"strategy_name": "demo"})

    assert len(alice_engine.recorder.load_index()) == 1
    assert len(bob_engine.recorder.load_index()) == 0

    assert alice_engine.recorder.get_run_dir(run_id) != \
        bob_engine.recorder.get_run_dir(run_id)


def test_user_profile_round_trip(isolated_data_root: Path) -> None:
    """
    The user profile must be persisted per user.
    """
    web_paths.save_user_profile("alice", {"username": "alice", "role": "trader"})

    profile: dict = web_paths.load_user_profile("alice")

    assert profile["username"] == "alice"
    assert profile["role"] == "trader"

    assert web_paths.load_user_profile("bob") == {}
    assert "alice" in web_paths.list_users()


def test_safety_validator_is_injected() -> None:
    """
    The engine must call the injected safety validator.
    """
    engine: StrategyManagerEngine = StrategyManagerEngine(
        base_path=web_paths.get_user_strategy_manager_path("carol"),
        safety_validator=assert_safe
    )

    with pytest.raises(Exception) as exc_info:
        engine.create_strategy_file("unsafe", "import os\n")

    assert "策略源码不安全" in str(exc_info.value)


def test_safety_validator_is_optional() -> None:
    """
    Without a validator the engine must keep its original behaviour.
    """
    engine: StrategyManagerEngine = StrategyManagerEngine(
        base_path=web_paths.get_user_strategy_manager_path("dave")
    )

    # A source without the AlphaStrategy base class is accepted by the
    # desktop engine, since it only checks the syntax
    path = engine.create_strategy_file("plain", "value = 1\n")

    assert path.exists()
