"""Agen diuji dengan model tiruan: tanpa jaringan dan tanpa biaya."""

from __future__ import annotations

import sys

import pytest
from pydantic_ai import ModelResponse, TextPart, ToolCallPart, models
from pydantic_ai.models.function import AgentInfo, FunctionModel

from bot_agent import agent as mod
from bot_core.config import parse_config
from helpers import EXAMPLE, make_project, random_walk

models.ALLOW_MODEL_REQUESTS = False
CFG = parse_config(EXAMPLE)


def test_agent_only_has_backtest_tool_and_trials_are_capped():
    seen = {}

    def model(messages, info: AgentInfo) -> ModelResponse:
        seen["tools"] = [t.name for t in info.function_tools]
        if len(messages) > 1:
            return ModelResponse(parts=[TextPart("laporan")])
        calls = [ToolCallPart("run_backtest", {"fast": 5 + i, "slow": 50}) for i in range(5)]
        calls += [
            ToolCallPart("run_breakout_backtest", {"entry": 20 + i, "exit_": 10}) for i in range(15)
        ]
        return ModelResponse(parts=calls)

    lab = mod.make_lab(random_walk(1000), CFG)
    result = mod.agent.run_sync(
        "uji", deps=lab, model=FunctionModel(model), usage_limits=mod.LIMITS
    )
    assert result.output == "laporan"
    assert sorted(seen["tools"]) == ["run_backtest", "run_breakout_backtest"]
    assert len(lab.trials) == mod.MAX_TRIALS


def test_agent_never_sees_last_twenty_percent():
    df = random_walk(1000)
    lab = mod.make_lab(df, CFG)
    assert len(lab.candles) == 800
    assert lab.candles["ts"].max() < df["ts"].iloc[800]


def test_agent_loads_only_its_own_key(tmp_path, monkeypatch, capsys):
    env = "BYBIT_API_KEY=rahasia\nBYBIT_DEMO_API_KEY=rahasia\nANTHROPIC_API_KEY=\n"
    root = make_project(tmp_path / "p", env=env)
    csv = tmp_path / "x.csv"
    random_walk(500).to_csv(csv, index=False)
    monkeypatch.setenv("BOT_ROOT", str(root))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", ["bot-agent", str(csv)])
    assert mod.main() == 2
    out = capsys.readouterr()
    assert "ANTHROPIC_API_KEY belum diisi" in out.err and "rahasia" not in out.out + out.err
    import os

    assert "BYBIT_API_KEY" not in os.environ


@pytest.mark.parametrize(("fast", "slow"), [(0, 10), (50, 20), (10, 500)])
def test_bad_parameters_do_not_use_a_trial(fast, slow):
    class Ctx:
        deps = mod.make_lab(random_walk(500), CFG)

    assert "ditolak" in mod.run_backtest(Ctx, fast, slow)
    assert "ditolak" in mod.run_breakout_backtest(Ctx, slow + 400, fast)
    assert Ctx.deps.trials == []
