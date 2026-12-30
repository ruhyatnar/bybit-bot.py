from __future__ import annotations

import importlib
import importlib.util
import json
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from dotenv import dotenv_values
from freqtrade.plugins.pairlist.pairlist_helpers import expand_pairlist

from bot_core.config import ConfigError, Mode, PairMode, parse_config
from bot_core.pairs import pair_blacklist, pairlists
from bot_core.state import BotState, StateError, load_state, state_path
from bot_engine import cli, strategy
from bot_engine.ftconfig import build_config, child_env
from bot_engine.guard import TradingGuard, assert_run_allowed, pnl_after_tax
from bot_engine.protections import PROTECTIONS
from bot_engine.strategy import GuardedSpotStrategy
from helpers import (
    BREAKOUT,
    EXAMPLE,
    RANDOM,
    ROOT,
    TREND,
    TRENDING,
    make_project,
    random_walk,
)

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
    assert "rahasia-ui" not in child.values()
    assert not [name for name in child if "API_SERVER" in name]


def test_telegram_is_off_without_credentials(tmp_path):
    assert "telegram" not in build_config(CFG, Mode.DEMO, tmp_path, {})


@pytest.mark.parametrize("mode", list(Mode))
def test_freqtrade_web_api_is_never_configured(tmp_path, mode):
    """bot-web satu-satunya tampilan; FREQUI_PASSWORD yang masih ada di .env diabaikan."""
    env = {
        "FREQUI_PASSWORD": "x",
        "FREQUI_USERNAME": "y",
        "FREQTRADE__API_SERVER__ENABLED": "true",
        "BYBIT_API_KEY": "k",
        "BYBIT_API_SECRET": "s",
        "BYBIT_DEMO_API_KEY": "k",
        "BYBIT_DEMO_API_SECRET": "s",
    }
    assert "api_server" not in build_config(CFG, mode, tmp_path, env)
    assert not [name for name in child_env(mode, tmp_path, env) if "API_SERVER" in name]


def test_env_example_has_no_freqtrade_ui_settings():
    assert "FREQUI" not in (ROOT / ".env.example").read_text(encoding="utf-8")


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
        {"pairlists": []},
        {"pairlists": [{"method": "VolumePairList", "number_assets": 30}]},
        {"pairlists": [{"method": "StaticPairList", "allow_inactive": True}]},
        {"pairlists": [{"method": "StaticPairList"}, {"method": "ShuffleFilter"}]},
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
        "candle_open": NOW - timedelta(hours=1, seconds=5), "timeframe": "1h",
    }  # fmt: skip
    return guard.stake(**args | change)


def test_guard_checks_age_against_strategy_timeframe():
    g = TradingGuard(CFG)
    g.tick(NOW, 0.0, 0)
    lilin_4h = NOW - timedelta(hours=4, seconds=5)  # tutup 5 detik lalu
    assert stake(g, timeframe="4h", candle_open=lilin_4h) > 0
    assert stake(g, timeframe="1h", candle_open=lilin_4h) == 0 and g.reason == "data basi"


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


def test_guard_tells_why_it_rejected(tmp_path):
    kill = tmp_path / "KILL"
    g = TradingGuard(CFG, kill_file=kill)
    assert stake(g) == 0 and g.reason == "pengaman risiko belum siap"
    g.tick(NOW, 0.0, 0)
    assert stake(g) > 0 and g.reason == ""
    assert stake(g, candle_open=NOW - timedelta(hours=4)) == 0 and g.reason == "data basi"
    assert stake(g, min_stake=200.0) == 0 and "di bawah minimum bursa" in g.reason
    g.tick(NOW, -25.0, 0)
    assert stake(g) == 0 and g.reason == "batas rugi harian tercapai"
    kill.write_text("x")
    assert stake(g) == 0 and g.reason == "kill switch aktif"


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
    pair: str = "BTC/USDT"
    amount: float = 2.0
    open_rate: float = 100.0
    close_rate: float | None = None
    close_profit_abs: float | None = None

    def calc_profit(self, rate):
        return self.amount * (rate - self.open_rate)


def test_pnl_subtracts_tax_only_when_exchange_did_not():
    trades = [FakeTrade(False, close_rate=110.0, close_profit_abs=20.0), FakeTrade(True)]
    assert pnl_after_tax(trades, lambda pair: 105.0, 0.01, tax_in_fee=False) == pytest.approx(
        20 - 2.2 + 10 - 2.1
    )
    assert pnl_after_tax(trades, lambda pair: 105.0, 0.01, tax_in_fee=True) == pytest.approx(30)


def test_each_open_trade_is_valued_at_its_own_pair_price():
    """Koin lain tidak boleh dinilai dengan harga BTC: itu bisa menyalakan kill switch palsu."""
    prices = {"BTC/USDT": 10.0, "ETH/USDT": 105.0}
    trades = [FakeTrade(True, pair="ETH/USDT"), FakeTrade(True, pair="BTC/USDT", open_rate=10.0)]
    assert pnl_after_tax(trades, prices.__getitem__, 0.0, tax_in_fee=False) == pytest.approx(10)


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


@pytest.mark.parametrize("name", ["RandomSpot", "LgbmSpot", "BreakoutSpot", "TrendSpot"])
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


def test_main_strategy_may_run_live_when_flags_are_set(tmp_path):
    live = parse_config(LIVE)
    ft = build_config(live, Mode.LIVE, tmp_path, {})
    assert ft["pairlists"] == [{"method": "StaticPairList"}]
    assert_run_allowed(live, ft, "true", "EmaCrossSpot")  # tidak melempar


def test_live_refuses_dynamic_pairlists(tmp_path):
    live = parse_config(LIVE)
    ft = build_config(live, Mode.LIVE, tmp_path, {})
    ft["pairlists"] = pairlists(PairMode.TRENDING)
    ft["exchange"]["pair_whitelist"] = []
    with pytest.raises(ConfigError, match="ditolak"):
        assert_run_allowed(live, ft, "true", "EmaCrossSpot")


# --- Pair trending: hanya demo ---

TRENDING_CFG = parse_config(TRENDING)


def test_open_orders_are_cancelled_when_bot_stops(tmp_path):
    assert build_config(CFG, Mode.DEMO, tmp_path, {})["cancel_open_orders_on_exit"] is True


def test_static_config_is_one_fixed_pair(tmp_path):
    config = build_config(CFG, Mode.DEMO, tmp_path, {})
    assert config["pairlists"] == [{"method": "StaticPairList"}]
    assert config["exchange"]["pair_whitelist"] == ["BTC/USDT"]
    assert config["exchange"]["pair_blacklist"] == []


def test_trending_config_uses_the_filter_chain_and_one_position(tmp_path):
    config = build_config(TRENDING_CFG, Mode.DEMO, tmp_path, {})
    assert config["pairlists"] == pairlists(PairMode.TRENDING)
    assert config["exchange"]["pair_whitelist"] == []
    assert config["exchange"]["pair_blacklist"] == pair_blacklist(PairMode.TRENDING)
    assert config["max_open_trades"] == 1
    assert_run_allowed(TRENDING_CFG, config, None, "TrendSpot")


@pytest.mark.parametrize("mode", [Mode.DRYRUN, Mode.LIVE])
def test_trending_config_is_never_built_outside_demo(tmp_path, mode):
    with pytest.raises(ConfigError, match="trending"):
        build_config(TRENDING_CFG, mode, tmp_path, {})


@pytest.mark.parametrize(
    "tamper",
    [
        lambda c: c["pairlists"].pop(),  # tanpa batas kenaikan harga
        lambda c: c["pairlists"].pop(4),
        lambda c: c["pairlists"][-1].update(max_value=500),
        lambda c: c["pairlists"][0].update(min_value=0),
        lambda c: c.update(pairlists=[{"method": "StaticPairList"}]),
        lambda c: c.pop("pairlists"),
        lambda c: c["exchange"].update(pair_whitelist=["DOGE/USDT"]),
        lambda c: c["exchange"].update(pair_blacklist=[]),
        lambda c: c.update(max_open_trades=8),
    ],
)
def test_tampered_trending_config_is_refused(tmp_path, tamper):
    config = build_config(TRENDING_CFG, Mode.DEMO, tmp_path, {})
    tamper(config)
    with pytest.raises(ConfigError, match="ditolak"):
        assert_run_allowed(TRENDING_CFG, config, None, "TrendSpot")


@pytest.mark.parametrize("name", ["RandomSpot", "LgbmSpot", "BreakoutSpot"])
def test_trending_refuses_another_strategy_loaded_by_freqtrade(tmp_path, name):
    config = build_config(TRENDING_CFG, Mode.DEMO, tmp_path, {})
    with pytest.raises(ConfigError, match="ditolak"):
        assert_run_allowed(TRENDING_CFG, config, None, name)


def test_trend_strategy_refuses_another_timeframe(tmp_path):
    cfg = parse_config(EXAMPLE.replace('timeframe = "1h"', 'timeframe = "5m"'))
    config = build_config(cfg, Mode.DEMO, tmp_path, {})
    assert_run_allowed(cfg, config, None, "EmaCrossSpot")
    with pytest.raises(ConfigError, match="1h"):
        assert_run_allowed(cfg, config, None, "TrendSpot")


def test_blacklist_drops_stablecoins_and_leveraged_tokens_only():
    banned = [
        "USDC/USDT", "DAI/USDT", "FDUSD/USDT", "TUSD/USDT", "USDD/USDT", "USDE/USDT",
        "EUR/USDT", "BTC3L/USDT", "BTC3S/USDT", "ETH5L/USDT", "SOL2S/USDT", "BTCUP/USDT",
        "ETHDOWN/USDT", "BTC/USDC", "ETH/EUR",
    ]  # fmt: skip
    allowed = [
        "BTC/USDT", "ETH/USDT", "JUP/USDT", "AVAX/USDT", "1INCH/USDT", "USUAL/USDT", "L3/USDT",
        "SUPER/USDT", "EURUSD1X/USDT",
    ]  # fmt: skip
    matched = expand_pairlist(pair_blacklist(PairMode.TRENDING), banned + allowed)
    assert sorted(set(matched)) == sorted(banned)


def test_bot_runs_trending_in_demo(project, capsys):
    root, calls = project(TRENDING, DEMO_KEYS)
    assert cli.main(["run"]) == 0
    written = json.loads((root / "data" / "freqtrade.demo.json").read_text())
    assert written["pairlists"] == pairlists(PairMode.TRENDING)
    assert written["strategy"] == "TrendSpot" and len(calls) == 1
    assert "trending" in capsys.readouterr().out
    assert cli.main(["check"]) == 0
    assert "trending" in capsys.readouterr().out


def test_backtest_refuses_trending_pairs(project, capsys):
    _, calls = project(TRENDING, DEMO_KEYS)
    assert cli.main(["backtest"]) == 2
    assert "trending" in capsys.readouterr().err
    assert calls == []


def test_download_in_trending_mode_fetches_only_the_fallback_pair(project):
    root, calls = project(TRENDING)
    assert cli.main(["download"]) == 0
    written = json.loads((root / "data" / "freqtrade.dryrun.json").read_text())
    assert written["exchange"]["pair_whitelist"] == ["BTC/USDT"]
    assert written["pairlists"] == [{"method": "StaticPairList"}] and len(calls) == 1


def test_compare_refuses_trend_strategy_instead_of_reporting_ema(project, capsys):
    project(TREND)
    assert cli.main(["compare"]) == 2
    assert "TrendSpot" in capsys.readouterr().err


def test_protections_methods_exist_in_freqtrade():
    method_modules = {
        "StoplossGuard": "stoploss_guard",
        "MaxDrawdown": "max_drawdown_protection",
        "CooldownPeriod": "cooldown_period",
    }
    assert PROTECTIONS
    for entry in PROTECTIONS:
        method = entry["method"]
        assert method in method_modules
        mod = importlib.import_module(f"freqtrade.plugins.protections.{method_modules[method]}")
        cls = getattr(mod, method)
        assert isinstance(cls, type)


def test_protections_bounds_are_safe():
    has_drawdown = False
    for entry in PROTECTIONS:
        assert entry["stop_duration_candles"] >= 1
        if "lookback_period_candles" in entry:
            assert entry["lookback_period_candles"] >= 1
        if "max_allowed_drawdown" in entry:
            has_drawdown = True
            assert 0 < entry["max_allowed_drawdown"] <= 0.10
    assert has_drawdown


def test_strategy_and_subclasses_use_protections():
    assert GuardedSpotStrategy.protections == PROTECTIONS

    subclasses: list[type[GuardedSpotStrategy]] = [
        obj
        for obj in vars(strategy).values()
        if isinstance(obj, type)
        and issubclass(obj, GuardedSpotStrategy)
        and obj is not GuardedSpotStrategy
    ]
    for path in sorted((ROOT / "user_data" / "strategies").glob("*.py")):
        spec = importlib.util.spec_from_file_location(f"_test_strat_{path.stem}", path)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        subclasses.extend(
            obj
            for obj in vars(mod).values()
            if isinstance(obj, type)
            and issubclass(obj, GuardedSpotStrategy)
            and obj is not GuardedSpotStrategy
        )

    assert subclasses
    for cls in subclasses:
        assert cls.protections == PROTECTIONS


def test_protections_values_are_pinned():
    assert PROTECTIONS == [
        {"method": "CooldownPeriod", "stop_duration_candles": 1},
        {
            "method": "StoplossGuard",
            "lookback_period_candles": 24,
            "trade_limit": 2,
            "stop_duration_candles": 12,
            "only_per_pair": False,
        },
        {
            "method": "MaxDrawdown",
            "lookback_period_candles": 72,
            "trade_limit": 3,
            "stop_duration_candles": 24,
            "max_allowed_drawdown": 0.05,
        },
    ]


def test_assert_protections_pinned():
    from copy import deepcopy

    from bot_engine.protections import assert_protections_pinned

    assert_protections_pinned(PROTECTIONS)
    assert_protections_pinned(deepcopy(PROTECTIONS))

    with pytest.raises(ConfigError):
        assert_protections_pinned([])

    tampered = deepcopy(PROTECTIONS)
    tampered[0]["stop_duration_candles"] = 2
    with pytest.raises(ConfigError):
        assert_protections_pinned(tampered)


def test_bot_start_checks_pinned_protections():
    from copy import deepcopy

    inst = object.__new__(GuardedSpotStrategy)
    inst.bot_start()

    tampered = deepcopy(PROTECTIONS)
    tampered[2]["max_allowed_drawdown"] = 0.20
    inst.protections = tampered
    with pytest.raises(ConfigError):
        inst.bot_start()
