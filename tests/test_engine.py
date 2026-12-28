from __future__ import annotations

import json
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from dotenv import dotenv_values

from bot_core.config import ConfigError, Mode, parse_config
from bot_core.state import BotState, StateError, load_state, state_path
from bot_engine import cli
from bot_engine.ftconfig import build_config, child_env
from bot_engine.guard import TradingGuard, assert_run_allowed, pnl_after_tax
from helpers import BREAKOUT, EXAMPLE, RANDOM, ROOT, make_project, random_walk

CFG = parse_config(EXAMPLE)
LIVE = EXAMPLE.replace('mode = "demo"', 'mode = "live"')
NOW = datetime(2026, 1, 1, 12, 0, 5, tzinfo=UTC)
DEMO_KEYS = "BYBIT_DEMO_API_KEY=rahasia-demo-1\nBYBIT_DEMO_API_SECRET=rahasia-demo-2\n"
LIVE_KEYS = "BYBIT_API_KEY=rahasia-live-1\nBYBIT_API_SECRET=rahasia-live-2\n"


@pytest.fixture
def project(tmp_path, monkeypatch):
    """Buat proyek sementara; proses Freqtrade diganti perekam."""
    calls = []

    def make(config=EXAMPLE, env=""):
        root = make_project(tmp_path / "p", config, env)
        monkeypatch.setenv("BOT_ROOT", str(root))
        for name in (*DEMO_KEYS.split(), *LIVE_KEYS.split(), "LIVE_TRADING_ENABLED="):
            monkeypatch.delenv(name.split("=")[0], raising=False)
        return root, calls

    def fake_child(command, cwd, env):
        calls.append((command, env))
        return 0

    def no_process(*args, **kwargs):
        pytest.fail("tes ini tidak boleh menjalankan proses sungguhan")

    monkeypatch.setattr(cli, "_run_child", fake_child)
    monkeypatch.setattr(cli.subprocess, "Popen", no_process)
    return make


# --- Mode live hanya dengan dua saklar dan kunci live ---


@pytest.mark.parametrize(
    ("config", "env", "message"),
    [
        (LIVE, (ROOT / ".env.example").read_text(encoding="utf-8"), "mode live ditolak"),
        (LIVE, LIVE_KEYS, "mode live ditolak"),
        (LIVE, LIVE_KEYS + "LIVE_TRADING_ENABLED=false\n", "mode live ditolak"),
        (LIVE, DEMO_KEYS + "LIVE_TRADING_ENABLED=true\n", "BYBIT_API_KEY, BYBIT_API_SECRET"),
        (EXAMPLE, "LIVE_TRADING_ENABLED=true\n" + LIVE_KEYS, "BYBIT_DEMO_API_KEY"),
    ],
)
def test_run_refused(project, capsys, config, env, message):
    _, calls = project(config, env)
    assert cli.main(["run"]) == 2
    out = capsys.readouterr()
    assert message in out.err and "rahasia" not in out.out + out.err
    assert calls == []


def test_environment_overrides_env_file(project, monkeypatch, capsys):
    project(LIVE, LIVE_KEYS + "LIVE_TRADING_ENABLED=true\n")
    monkeypatch.setenv("LIVE_TRADING_ENABLED", "false")
    assert cli.main(["run"]) == 2


def test_live_flag_does_not_turn_demo_into_live(project):
    root, calls = project(EXAMPLE, DEMO_KEYS + LIVE_KEYS + "LIVE_TRADING_ENABLED=true\n")
    assert cli.main(["run"]) == 0
    ((command, env),) = calls
    written = json.loads((root / "data" / "freqtrade.demo.json").read_text())
    assert command[1:4] == ["-m", "bot_engine.ft", "trade"]
    assert written["exchange"]["demo_trading"] is True and written["dry_run"] is False
    assert written["available_capital"] == 1000
    assert env["FREQTRADE__EXCHANGE__KEY"] == "rahasia-demo-1"


def test_live_runs_only_when_everything_is_set(project):
    root, calls = project(LIVE, LIVE_KEYS + "LIVE_TRADING_ENABLED=true\n")
    assert cli.main(["run"]) == 0
    assert len(calls) == 1
    written = json.loads((root / "data" / "freqtrade.live.json").read_text())
    assert written["exchange"]["demo_trading"] is False and "fee" not in written


def test_dryrun_needs_no_keys(project):
    _, calls = project(EXAMPLE.replace('mode = "demo"', 'mode = "dryrun"'))
    assert cli.main(["run"]) == 0
    assert "FREQTRADE__EXCHANGE__KEY" not in calls[0][1]


def test_missing_bot_toml_is_explained(project, capsys):
    root, _ = project()
    (root / "config" / "bot.toml").unlink()
    assert cli.main(["check"]) == 2
    assert "bot.example.toml" in capsys.readouterr().err


# --- Rahasia ---


def test_secrets_stay_out_of_files_and_output(project, capsys):
    env = (
        DEMO_KEYS + LIVE_KEYS + "ANTHROPIC_API_KEY=rahasia-ai\n"
        "FREQUI_PASSWORD=rahasia-ui\nTELEGRAM_BOT_TOKEN=rahasia-tg\nTELEGRAM_CHAT_ID=1\n"
    )
    root, calls = project(EXAMPLE, env)
    assert cli.main(["check"]) == 0
    assert cli.main(["run"]) == 0
    assert "rahasia" not in "".join(capsys.readouterr())
    for path in (root / "data").iterdir():
        assert "rahasia" not in path.read_text()
    child = calls[0][1]
    assert "rahasia-live-1" not in child.values() and "rahasia-ai" not in child.values()
    assert child["FREQTRADE__API_SERVER__PASSWORD"] == "rahasia-ui"


def test_ui_and_telegram_are_off_without_credentials(tmp_path):
    config = build_config(CFG, Mode.DEMO, tmp_path, {})
    assert "api_server" not in config and "telegram" not in config
    on = build_config(CFG, Mode.DEMO, tmp_path, {"FREQUI_PASSWORD": "x"})
    assert on["api_server"]["listen_ip_address"] == "127.0.0.1"


# --- Pengaman di dalam strategi ---


@pytest.mark.parametrize(
    "change",
    [
        {"dry_run": True},
        {"exchange": {"name": "bybit", "demo_trading": False, "pair_whitelist": ["BTC/USDT"]}},
        {"exchange": {"name": "okx", "demo_trading": True, "pair_whitelist": ["BTC/USDT"]}},
        {"exchange": {"name": "bybit", "demo_trading": True, "pair_whitelist": ["ETH/USDT"]}},
        {"trading_mode": "futures"},
        {"max_open_trades": 5},
        {"position_adjustment_enable": True},
        {"force_entry_enable": True},
    ],
)
def test_strategy_refuses_mismatched_freqtrade_config(tmp_path, change):
    good = build_config(CFG, Mode.DEMO, tmp_path, {})
    assert_run_allowed(CFG, good, None, "EmaCrossSpot")
    with pytest.raises(ConfigError, match="ditolak"):
        assert_run_allowed(CFG, good | change, "true", "EmaCrossSpot")


def stake(guard, **change):
    args = {
        "now": NOW, "rate": 100.0, "stop": 95.0, "min_stake": 5.0, "max_stake": 1000.0,
        "candle_open": NOW - timedelta(hours=1, seconds=5),
    }  # fmt: skip
    return guard.stake(**args | change)


def test_guard_refuses_until_tick_succeeds():
    g = TradingGuard(CFG)
    assert stake(g) == 0
    g.tick(NOW, 0.0, 0)
    assert stake(g) == pytest.approx(5 / 6.2 * 100)
    assert stake(g, candle_open=NOW - timedelta(hours=4)) == 0
    assert stake(g, min_stake=200.0) == 0  # tidak dibulatkan ke atas
    assert stake(g, max_stake=30.0) == 30
    g.tick(NOW, 0.0, 1)
    assert stake(g) == 0


def test_guard_state_survives_restart(tmp_path):
    path = tmp_path / "s.json"
    g = TradingGuard(CFG, path)
    g.tick(NOW, 0.0, 0)
    g.tick(NOW, -25.0, 0)
    again = TradingGuard(CFG, path)
    again.tick(NOW, -25.0, 0)
    assert stake(again) == 0  # batas rugi harian masih berlaku setelah restart
    again.tick(NOW + timedelta(days=1), -25.0, 0)
    assert again.ready and not again.killed
    again.tick(NOW + timedelta(days=1), -101.0, 0)
    assert TradingGuard(CFG, path).killed


def test_corrupt_state_stops_bot(tmp_path):
    path = tmp_path / "s.json"
    for text in ("{", "{}", '{"pnl": "x"}'):
        path.write_text(text)
        with pytest.raises(StateError):
            TradingGuard(CFG, path)


def test_resume_only_when_stopped_and_resets_baseline(project, capsys):
    root, _ = project()
    path = state_path(root, "demo")
    BotState(pnl=-120, killed=True, updated_at=time.time()).save(path)
    assert cli.main(["resume", "--yes"]) == 2
    BotState(pnl=-120, killed=True, updated_at=time.time() - 300).save(path)
    assert cli.main(["kill"]) == 0
    assert cli.main(["resume", "--yes"]) == 0
    state = load_state(path)
    assert (state.killed, state.baseline_pnl) == (False, -120)
    g = TradingGuard(CFG, path)
    g.tick(NOW, -120.0, 0)
    assert not g.killed


@dataclass
class FakeTrade:
    is_open: bool
    amount: float = 2.0
    open_rate: float = 100.0
    close_rate: float | None = None
    close_profit_abs: float | None = None

    def calc_profit(self, rate):
        return self.amount * (rate - self.open_rate)


def test_pnl_subtracts_tax_only_when_exchange_did_not():
    trades = [FakeTrade(False, close_rate=110.0, close_profit_abs=20.0), FakeTrade(True)]
    assert pnl_after_tax(trades, lambda: 105.0, 0.01, tax_in_fee=False) == pytest.approx(
        20 - 2.2 + 10 - 2.1
    )
    assert pnl_after_tax(trades, lambda: 105.0, 0.01, tax_in_fee=True) == pytest.approx(30)


def test_bot_command_is_installed():
    done = subprocess.run([sys.executable, "-m", "bot_engine.cli", "--help"], capture_output=True)
    assert done.returncode == 0


def test_child_env_drops_unrelated_variables(tmp_path):
    env = {"PATH": "x", "AWS_SECRET_ACCESS_KEY": "y", "FREQTRADE__DRY_RUN": "false"}
    child = child_env(Mode.DRYRUN, tmp_path, env)
    assert child == {"PATH": "x", "BOT_ROOT": str(tmp_path), "LIVE_TRADING_ENABLED": "false"}


def test_freqtrade_process_ends_when_it_cannot_start(tmp_path):
    done = subprocess.run(
        [sys.executable, "-m", "bot_engine.ft", "trade", "--config", str(tmp_path / "tidak-ada")],
        capture_output=True,
        timeout=60,
    )
    assert done.returncode != 0


def test_compare_uses_both_tax_rates_and_locks_holdout(project, tmp_path, capsys):
    project()
    csv = tmp_path / "x.csv"
    random_walk(2000).to_csv(csv, index=False)
    assert cli.main(["compare", str(csv)]) == 0
    out = capsys.readouterr().out
    assert out.count("beli lalu simpan, pajak") == 2 and "pajak 0.21%" in out
    assert "400 lilin terakhir" in out
    assert cli.main(["compare", "tidak-ada.csv"]) == 2


def test_compare_follows_configured_strategy_and_timeframe(project, capsys):
    root, _ = project(BREAKOUT)
    bars = random_walk(2000)
    bars["ts"] = bars["ts"].iloc[0] + (bars["ts"] - bars["ts"].iloc[0]) * 4
    bars.to_csv(root / "data" / "BTCUSDT_4h.csv", index=False)
    assert cli.main(["compare"]) == 0
    out = capsys.readouterr().out
    assert "BTCUSDT 4h" in out and out.count("breakout 100/50, pajak") == 2
    assert "EMA" not in out


def test_compare_refuses_csv_with_another_timeframe(project, tmp_path, capsys):
    project(BREAKOUT)
    csv = tmp_path / "x.csv"
    random_walk(2000).to_csv(csv, index=False)  # lilin 1 jam
    assert cli.main(["compare", str(csv)]) == 2
    assert "4h" in capsys.readouterr().err


def test_compare_refuses_strategy_without_a_simple_backtest(project, capsys):
    project(EXAMPLE.replace('strategy_name = "EmaCrossSpot"', 'strategy_name = "LgbmSpot"'))
    assert cli.main(["compare"]) == 2
    assert "LgbmSpot" in capsys.readouterr().err


def test_compare_refuses_random_strategy_instead_of_reporting_ema(project, capsys):
    project(RANDOM)
    assert cli.main(["compare"]) == 2
    assert "RandomSpot" in capsys.readouterr().err


def test_watch_and_backup_commands(project, capsys):
    root, calls = project(EXAMPLE, DEMO_KEYS)
    assert cli.main(["watch", "--once"]) == 0
    assert cli.main(["backup"]) == 0
    assert len(list((root / "backups").glob("*.zip"))) == 1
    out = capsys.readouterr()
    assert "Telegram belum diisi" in out.out and "rahasia" not in out.out + out.err
    assert calls == []


def test_setup_writes_private_env_without_showing_values(project, monkeypatch, capsys):
    root, _ = project(EXAMPLE, "# catatan\nTELEGRAM_CHAT_ID=77\nBYBIT_DEMO_API_KEY=\n")
    answers = iter(["pendek", "sandi-rahasia-$1#x", "kunci-rahasia", "", "", ""])
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: next(answers))
    assert cli.main(["setup"]) == 0
    values = dotenv_values(root / ".env")
    assert values["WEB_PASSWORD"] == "sandi-rahasia-$1#x"
    assert values["BYBIT_DEMO_API_KEY"] == "kunci-rahasia"
    assert values["TELEGRAM_CHAT_ID"] == "77" and "BYBIT_API_KEY" not in values
    assert "# catatan" in (root / ".env").read_text()
    if sys.platform != "win32":
        assert (root / ".env").stat().st_mode & 0o777 == 0o600
    out = capsys.readouterr().out
    assert "minimal 12" in out and "rahasia-" not in out and "kunci-" not in out


def test_setup_needs_a_terminal(project, monkeypatch):
    root, _ = project(EXAMPLE, "A=1\n")
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: False, raising=False)
    assert cli.main(["setup"]) == 2
    assert (root / ".env").read_text() == "A=1\n"


def test_systemd_units_run_existing_commands():
    units = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "deploy").glob("*.service")}
    assert sorted(units) == [
        "bybit-bot-watch.service",
        "bybit-bot-web.service",
        "bybit-bot.service",
    ]
    for text in units.values():
        assert "Restart=always" in text and "LIVE_TRADING_ENABLED" not in text
        assert "resume" not in text and "kill" not in text.replace("KillMode", "")


@pytest.mark.parametrize("name", ["RandomSpot", "LgbmSpot", "BreakoutSpot"])
def test_research_strategy_loaded_by_freqtrade_cannot_run_live(name):
    """Yang dicek adalah strategi yang benar-benar dimuat, bukan yang tertulis di bot.toml."""
    live = parse_config(
        EXAMPLE.replace('mode = "demo"', 'mode = "live"')
    )  # strategy_name EmaCrossSpot
    ft = {
        "dry_run": False,
        "exchange": {"name": "bybit", "demo_trading": False, "pair_whitelist": ["BTC/USDT"]},
        "trading_mode": "spot",
        "max_open_trades": 1,
    }
    with pytest.raises(ConfigError, match="riset"):
        assert_run_allowed(live, ft, "true", name)


def test_main_strategy_may_run_live_when_flags_are_set():
    live = parse_config(EXAMPLE.replace('mode = "demo"', 'mode = "live"'))
    ft = {
        "dry_run": False,
        "exchange": {"name": "bybit", "demo_trading": False, "pair_whitelist": ["BTC/USDT"]},
        "trading_mode": "spot",
        "max_open_trades": 1,
    }
    assert_run_allowed(live, ft, "true", "EmaCrossSpot")  # tidak melempar
