"""Agen diuji dengan model tiruan: tanpa jaringan dan tanpa biaya."""

from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

import pytest
from pydantic_ai import ModelResponse, TextPart, ToolCallPart, models
from pydantic_ai.models.function import AgentInfo, FunctionModel

from bot_agent import agent as mod
from bot_core.config import ConfigError, parse_config
from helpers import EXAMPLE, HOUR, ROOT, make_project, random_walk

models.ALLOW_MODEL_REQUESTS = False
CFG = parse_config(EXAMPLE)


@pytest.fixture(autouse=True)
def _pulihkan_lingkungan():
    """Kembalikan os.environ setelah tiap tes; main() menghapus variabel rahasia."""
    simpan = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(simpan)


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


def _ms(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


def test_agent_never_sees_candles_from_holdout_start():
    cut = mod.HOLDOUT_START
    df = random_walk(1000, end_ms=_ms(cut) + 99 * HOUR)
    lab = mod.make_lab(df, CFG)
    assert len(lab.candles) == 900
    assert lab.candles["ts"].max() < _ms(cut)
    assert _ms(cut) not in set(lab.candles["ts"])


def test_candle_exactly_at_cutoff_is_not_visible():
    cut = mod.HOLDOUT_START
    df = random_walk(10, end_ms=_ms(cut))
    lab = mod.make_lab(df, CFG)
    assert len(lab.candles) == 9
    assert lab.candles["ts"].max() == _ms(cut) - HOUR


def test_no_candles_before_cutoff_is_an_error():
    df = random_walk(50, end_ms=_ms(mod.HOLDOUT_START) + 100 * HOUR)
    df = df[df["ts"] >= _ms(mod.HOLDOUT_START)].reset_index(drop=True)
    with pytest.raises(ValueError, match="tidak ada lilin"):
        mod.make_lab(df, CFG)


def test_main_exits_with_error_when_all_data_after_cutoff(tmp_path, monkeypatch, capsys):
    root = make_project(tmp_path / "p")
    csv = tmp_path / "x.csv"
    random_walk(50, end_ms=_ms(mod.HOLDOUT_START) + 100 * HOUR).to_csv(csv, index=False)
    monkeypatch.setenv("BOT_ROOT", str(root))
    monkeypatch.setattr(sys, "argv", ["bot-agent", str(csv)])
    assert mod.main() == 2
    assert "tidak ada lilin" in capsys.readouterr().err


def test_agent_loads_only_its_own_key(tmp_path, monkeypatch, capsys):
    env = "BYBIT_API_KEY=rahasia\nBYBIT_DEMO_API_KEY=rahasia\nANTHROPIC_API_KEY=\n"
    root = make_project(tmp_path / "p", env=env)
    csv = tmp_path / "x.csv"
    random_walk(500).to_csv(csv, index=False)
    monkeypatch.setenv("BOT_ROOT", str(root))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", ["bot-agent", "--provider", "anthropic", str(csv)])
    assert mod.main() == 2
    out = capsys.readouterr()
    assert "ANTHROPIC_API_KEY belum diisi" in out.err and "rahasia" not in out.out + out.err
    assert "BYBIT_API_KEY" not in os.environ


@pytest.mark.parametrize(("fast", "slow"), [(0, 10), (50, 20), (10, 500)])
def test_bad_parameters_do_not_use_a_trial(fast, slow):
    class Ctx:
        deps = mod.make_lab(random_walk(500), CFG)

    assert "ditolak" in mod.run_backtest(Ctx, fast, slow)
    assert "ditolak" in mod.run_breakout_backtest(Ctx, slow + 400, fast)
    assert Ctx.deps.trials == []


def test_provider_default_claude_agent_tanpa_kunci(tmp_path, monkeypatch):
    root = make_project(tmp_path / "p")
    csv = tmp_path / "x.csv"
    random_walk(500).to_csv(csv, index=False)
    monkeypatch.setenv("BOT_ROOT", str(root))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", ["bot-agent", str(csv)])
    seen: dict[str, object] = {}

    def fake_build_model(provider: str, name: str, model_root: Path, empty_dir: Path):
        resolved = empty_dir.resolve()
        seen["provider"] = provider
        seen["empty_dir"] = empty_dir
        seen["exists"] = empty_dir.is_dir()
        seen["empty"] = list(empty_dir.iterdir()) == []
        seen["not_project"] = (
            resolved != model_root.resolve()
            and model_root.resolve() not in resolved.parents
            and resolved != ROOT.resolve()
            and ROOT.resolve() not in resolved.parents
        )
        return FunctionModel(lambda _messages, _info: ModelResponse(parts=[TextPart("laporan")]))

    monkeypatch.setattr(mod, "build_model", fake_build_model)
    assert mod.main() == 0
    assert seen["provider"] == "claude-agent"
    assert seen["exists"] is True
    assert seen["empty"] is True
    assert seen["not_project"] is True


def test_build_model_claude_agent_tanpa_kunci(tmp_path, monkeypatch):
    from pydantic_ai.models.claude_agent import ClaudeAgentModel

    root = make_project(tmp_path / "p")
    empty = tmp_path / "kosong"
    empty.mkdir()
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    # Hanya membuat objek model, tidak pernah memanggil proses claude sungguhan.
    model = mod.build_model("claude-agent", mod.DEFAULT_MODEL, root, empty)
    assert isinstance(model, ClaudeAgentModel)


def test_build_model_anthropic_tanpa_kunci_gagal(tmp_path, monkeypatch):
    root = make_project(tmp_path / "p", env="")
    empty = tmp_path / "kosong"
    empty.mkdir()
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY belum diisi"):
        mod.build_model("anthropic", mod.DEFAULT_MODEL, root, empty)


def test_scrub_env_hapus_rahasia_simpan_path(monkeypatch):
    secret_vars = (
        "BYBIT_API_SECRET",
        "TELEGRAM_BOT_TOKEN",
        "WEB_PASSWORD",
        "FREQUI_PASSWORD",
    )
    for name in secret_vars:
        monkeypatch.setenv(name, "nilai-uji")
    path_before = os.environ.get("PATH")
    mod.scrub_env()
    for name in secret_vars:
        assert name not in os.environ
    assert "PATH" in os.environ
    assert os.environ["PATH"] == path_before


def test_main_memanggil_scrub_env(tmp_path, monkeypatch):
    root = make_project(tmp_path / "p")
    csv = tmp_path / "x.csv"
    random_walk(500).to_csv(csv, index=False)
    monkeypatch.setenv("BOT_ROOT", str(root))
    monkeypatch.setenv("BYBIT_API_KEY", "nilai-uji")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", ["bot-agent", str(csv)])
    called = False

    def fake_build_model(provider: str, name: str, model_root: Path, empty_dir: Path):
        nonlocal called
        called = True
        assert "BYBIT_API_KEY" not in os.environ
        return FunctionModel(lambda _messages, _info: ModelResponse(parts=[TextPart("laporan")]))

    monkeypatch.setattr(mod, "build_model", fake_build_model)
    assert mod.main() == 0
    assert called
