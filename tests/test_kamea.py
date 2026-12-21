from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from core.game.engine import GameEngine
from core.game.handlers import kamea
from core.llm.production_llm_client import ProductionLLMClient


def scripted_api(monkeypatch, moves):
    api = MagicMock()
    create = api.chat.completions.create
    create.side_effect = [
        SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=f"[[{move}]]"))]
        )
        for move in moves
    ]
    monkeypatch.setattr(
        kamea,
        "ProductionLLMClient",
        lambda chat_logger: ProductionLLMClient(chat_logger, api_client=api),
    )
    return create


@pytest.mark.parametrize(
    "moves,winner,reason",
    [
        (
            "f1-f3 e7-e4 b1-e4 g7-e5 e4-b7 a7-d4 g1-d4 e5-e2 d4-d7",
            "player_1",
            "territory",
        ),
        (
            "c1-c4 f7-c4 g1-e3 c4-f1 e1-d3 f1-d1 d3-e2 d1-e3 a1-d4 g7-d4 e2-e3 d4-e3",
            "player_2",
            "capture",
        ),
        ("f1-f4 b7-b4 f4-f1 b4-b7 " * 2, "tie", "repetition"),
        ("a1-a7", "player_2", "illegal move"),
        ("a1-d4 invalid", "player_1", "illegal move"),
    ],
)
def test_kamea_game(tmp_path, monkeypatch, moves, winner, reason):
    create = scripted_api(monkeypatch, moves.split())
    engine = GameEngine("config/games/kamea.yaml", base_output_dir=str(tmp_path))
    engine.run_game()
    assert engine.state.get_winner()["id"] == winner
    assert engine.state.shared_state["reason"] == reason
    assert create.call_count == len(moves.split())
    for i, call in enumerate(create.call_args_list):
        prompt = call.kwargs["messages"][-1]["content"]
        assert ("You play Black" if i % 2 else "You play White") in prompt
        if i:
            assert moves.split()[i - 1] in prompt


def test_parser():
    parser = kamea.KameaParser()
    assert parser.parse("[[a1-d4]] then [[F1-F3]]", {}) == "f1-f3"
    assert parser.parse("[[a1-d4]] then [[unknown]]", {}) is None
    assert parser.parse("a1-d4", {}) is None


def test_benchmark(tmp_path, monkeypatch):
    from core.benchmark.config import BenchmarkConfig
    from core.benchmark.runner import BenchmarkRunner

    config = BenchmarkConfig("config/benchmarks/kamea.yaml")
    config.config["benchmark"]["output_dir"] = str(tmp_path)
    runner = BenchmarkRunner(config)
    first, second = config.get_models()
    assert runner.matchups_to_run == [(first, second, 1), (second, first, 1)]
    moves = "f1-f3 e7-e4 b1-e4 g7-e5 e4-b7 a7-d4 g1-d4 e5-e2 d4-d7".split()
    create = scripted_api(monkeypatch, moves * 2)
    runner.run_benchmark()
    assert runner.games_run == 2
    assert [c.kwargs["model"] for c in create.call_args_list] == [first, second] * 9
    assert not BenchmarkRunner(config).matchups_to_run
