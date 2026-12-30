"""Guard start bot: heartbeat menahan start kedua, penanda berhenti membebaskan start."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from bot_core.config import ConfigError, Mode
from bot_core.state import HEARTBEAT_LIMIT_S, BotState, load_state, state_path
from bot_engine import cli


def _load(path: Path) -> BotState:
    state = load_state(path)
    assert state is not None
    return state


def _patch_run(tmp_path, monkeypatch, run):
    cfg = SimpleNamespace(strategy_name="EmaCrossSpot")
    monkeypatch.setattr(cli, "load_project", lambda: (tmp_path, cfg, {}))
    monkeypatch.setattr(cli, "resolve_mode", lambda cfg, get: Mode.DEMO)
    monkeypatch.setattr(cli, "_market", lambda cfg: "BTC/USDT")
    monkeypatch.setattr(cli, "_run_freqtrade", run)


def test_fresh_heartbeat_counts_as_running():
    assert BotState(updated_at=time.time()).running()


def test_stopped_state_is_not_running_even_with_fresh_heartbeat():
    assert not BotState(updated_at=time.time(), stopped=True).running()


def test_stale_heartbeat_is_not_running():
    assert not BotState(updated_at=time.time() - HEARTBEAT_LIMIT_S - 1).running()


def test_state_without_stopped_key_still_loads(tmp_path):
    path = tmp_path / "state.demo.json"
    BotState(pnl=1.5, updated_at=time.time()).save(path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    del raw["stopped"]
    path.write_text(json.dumps(raw), encoding="utf-8")
    state = _load(path)
    assert state.stopped is False
    assert state.pnl == 1.5


def test_cmd_run_refuses_start_while_heartbeat_is_fresh(tmp_path, monkeypatch):
    _patch_run(tmp_path, monkeypatch, run=lambda *a: pytest.fail("tidak boleh dijalankan"))
    BotState(updated_at=time.time()).save(state_path(tmp_path, Mode.DEMO))
    with pytest.raises(ConfigError, match="sudah berjalan"):
        cli.cmd_run(argparse.Namespace())


def test_cmd_run_starts_right_after_clean_stop(tmp_path, monkeypatch):
    seen = {}

    def child(root, cfg, mode, env, args):
        seen["state"] = load_state(state_path(tmp_path, Mode.DEMO))
        return 0

    _patch_run(tmp_path, monkeypatch, run=child)
    path = state_path(tmp_path, Mode.DEMO)
    BotState(updated_at=time.time(), stopped=True).save(path)

    assert cli.cmd_run(argparse.Namespace()) == 0
    assert seen["state"].stopped is False
    assert seen["state"].running()
    assert _load(path).stopped is True


def test_cmd_run_marks_stopped_when_child_fails(tmp_path, monkeypatch):
    def boom(*args):
        raise RuntimeError("proses anak gagal")

    _patch_run(tmp_path, monkeypatch, run=boom)
    path = state_path(tmp_path, Mode.DEMO)
    BotState(updated_at=0.0).save(path)

    with pytest.raises(RuntimeError):
        cli.cmd_run(argparse.Namespace())
    assert _load(path).stopped is True
