"""Batas rugi total tidak boleh membentuk hasil backtest, tetapi tetap berlaku saat trading.

Di backtest, ekuitas awal guard adalah modal pada lilin pertama run, jadi kapan kill switch menyala
bergantung pada tanggal mulai. Run non-trading hanya mencatatnya; demo, dryrun, dan live tetap
memblokir entry dan menutup posisi.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest
from freqtrade.commands import Arguments
from freqtrade.configuration import Configuration
from freqtrade.enums import RunMode
from freqtrade.freqtradebot import FreqtradeBot
from freqtrade.optimize.backtesting import Backtesting

from bot_core.config import ConfigError, Mode, parse_config
from bot_engine import strategy
from bot_engine.ftconfig import build_config
from bot_engine.guard import TradingGuard
from fake_bybit import FakeBybit, now_ms
from helpers import EXAMPLE, candles_ending_in_buy_signal, make_project, random_walk

NOW = datetime(2026, 1, 1, 12, 0, 5, tzinfo=UTC)
NEXT_DAY = NOW + timedelta(days=1)
# 0,05% dari modal 1000 = 0,5 USDT: satu trade rugi saja sudah melewatinya.
TIGHT = EXAMPLE.replace("max_total_drawdown = 0.10", "max_total_drawdown = 0.0005")
LOOSE = EXAMPLE.replace("max_total_drawdown = 0.10", "max_total_drawdown = 0.5")


def entry(guard: TradingGuard, now: datetime) -> float:
    return guard.stake(
        now=now, rate=100.0, stop=95.0, min_stake=5.0, max_stake=1000.0,
        candle_open=now - timedelta(hours=1, seconds=5), timeframe="1h",
    )  # fmt: skip


def lose_everything_by_next_day(guard: TradingGuard) -> None:
    """Hari kedua dibuka sudah rugi 101 USDT, jadi batas harian tidak ikut menolak."""
    guard.tick(NOW, 0.0, 0)
    guard.tick(NEXT_DAY, -101.0, 0)


# --- TradingGuard ---


def test_guard_blocks_entry_after_total_loss_by_default():
    g = TradingGuard(parse_config(EXAMPLE))
    lose_everything_by_next_day(g)
    assert g.killed and g.enforce_total_loss
    assert entry(g, NEXT_DAY) == 0 and g.reason == "kill switch aktif"


def test_guard_without_enforcement_records_total_loss_once_and_keeps_trading(caplog):
    g = TradingGuard(parse_config(EXAMPLE), enforce_total_loss=False)
    with caplog.at_level(logging.WARNING, logger="bot.guard"):
        lose_everything_by_next_day(g)
        # Tetap di bawah batas harian 2% dari ekuitas awal hari (899), supaya entry masih terbuka.
        g.tick(NEXT_DAY + timedelta(hours=1), -110.0, 0)
    assert not g.killed and g.would_kill_at == NEXT_DAY
    assert entry(g, NEXT_DAY + timedelta(hours=1)) > 0 and g.reason == ""
    logged = [r for r in caplog.records if "batas rugi total" in r.getMessage()]
    assert len(logged) == 1 and logged[0].levelno == logging.WARNING
    assert not [r for r in caplog.records if r.levelno >= logging.CRITICAL]


def test_guard_without_enforcement_stays_unrecorded_below_the_limit():
    g = TradingGuard(parse_config(EXAMPLE), enforce_total_loss=False)
    g.tick(NOW, 0.0, 0)
    g.tick(NEXT_DAY, -99.0, 0)
    assert g.would_kill_at is None and not g.killed


def test_guard_without_enforcement_still_applies_daily_loss_and_position_limit():
    g = TradingGuard(parse_config(EXAMPLE), enforce_total_loss=False)
    g.tick(NOW, 0.0, 0)
    g.tick(NOW, -25.0, 0)
    assert entry(g, NOW) == 0 and g.reason == "batas rugi harian tercapai"
    g.tick(NEXT_DAY, -25.0, 1)
    assert entry(g, NEXT_DAY) == 0 and g.reason == "jumlah posisi maksimum"


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_guard_without_enforcement_still_fails_closed_on_nonsense_equity(bad):
    g = TradingGuard(parse_config(EXAMPLE), enforce_total_loss=False)
    g.tick(NOW, bad, 0)
    assert g.killed and entry(g, NOW) == 0


def test_guard_refuses_to_skip_enforcement_when_it_has_state_or_kill_file(tmp_path):
    cfg = parse_config(EXAMPLE)
    with pytest.raises(ConfigError, match="trading"):
        TradingGuard(cfg, state_file=tmp_path / "s.json", enforce_total_loss=False)
    with pytest.raises(ConfigError, match="trading"):
        TradingGuard(cfg, kill_file=tmp_path / "KILL", enforce_total_loss=False)


# --- Strategi di dalam Freqtrade ---


def ft_config(root: Path, fake: FakeBybit, mode: Mode, runmode: RunMode, cfg, **override) -> dict:
    config = build_config(cfg, mode, root, {}) | override
    config["exchange"] = config["exchange"] | {
        "ccxt_config": fake.ccxt_config(), "enable_ws": False, "key": "KEY", "secret": "SECRET",
    }  # fmt: skip
    path = root / "data" / "test.json"
    path.write_text(json.dumps(config))
    command = "trade" if runmode is RunMode.LIVE else "backtesting"
    args = Arguments([command, "--config", str(path)]).get_parsed_arg()
    return Configuration(args, runmode).get_config()


@pytest.fixture(autouse=True)
def restore_database_mode():
    yield
    Backtesting.cleanup()


def project(tmp_path, monkeypatch, config: str) -> Path:
    root = make_project(tmp_path / "proyek", config)
    monkeypatch.setenv("BOT_ROOT", str(root))
    monkeypatch.delenv("LIVE_TRADING_ENABLED", raising=False)
    return root


def run_backtest(root: Path, config: str, rows) -> tuple[pd.DataFrame, TradingGuard]:
    (root / "config" / "bot.toml").write_text(config, encoding="utf-8")
    with FakeBybit(rows) as fake:
        ft = ft_config(
            root, fake, Mode.DRYRUN, RunMode.BACKTEST, parse_config(config), export="none"
        )
        backtest = Backtesting(ft)
        backtest.start()
        trades = backtest.all_bt_content["EmaCrossSpot"]["results"]
        guard = backtest.strategy.guard
    Backtesting.cleanup()
    return trades, guard


def candles_to_feather(root: Path, df: pd.DataFrame) -> None:
    data = df.rename(columns={"ts": "date"}).assign(
        date=pd.to_datetime(df["ts"], unit="ms", utc=True).astype("datetime64[ms, UTC]")
    )
    folder = root / "user_data" / "data" / "bybit"
    folder.mkdir(parents=True)
    data.to_feather(folder / "BTC_USDT-1h.feather")


def identity(trades: pd.DataFrame) -> list[tuple]:
    cols = ["pair", "open_date", "close_date", "exit_reason", "profit_ratio"]
    return list(trades[cols].itertuples(index=False, name=None))


def test_backtest_result_does_not_depend_on_the_total_loss_limit(tmp_path, monkeypatch):
    root = project(tmp_path, monkeypatch, TIGHT)
    df = random_walk(4000)
    candles_to_feather(root, df)
    rows = list(df.itertuples(index=False, name=None))

    tight, guard = run_backtest(root, TIGHT, rows)
    loose, quiet = run_backtest(root, LOOSE, rows)

    assert not guard.enforce_total_loss and not guard.killed
    assert guard.would_kill_at is not None  # batasnya terlewati dan dicatat, bukan diberlakukan
    assert quiet.would_kill_at is None
    assert "kill_switch" not in set(tight["exit_reason"]) and len(tight) > 5
    assert identity(tight) == identity(loose)


def test_backtest_with_enforcement_would_have_changed_the_trades(tmp_path, monkeypatch):
    """Pembanding: tanpa perbaikan, data yang sama berhenti di kill switch. Tes di atas bermakna."""
    root = project(tmp_path, monkeypatch, TIGHT)
    df = random_walk(4000)
    candles_to_feather(root, df)
    rows = list(df.itertuples(index=False, name=None))
    plain = strategy.TradingGuard
    with monkeypatch.context() as patch:
        patch.setattr(
            strategy,
            "TradingGuard",
            lambda cfg, state, kill, enforce_total_loss: plain(cfg, state, kill),
        )
        old, guard = run_backtest(root, TIGHT, rows)
    new, _ = run_backtest(root, TIGHT, rows)

    assert guard.enforce_total_loss and guard.killed
    assert len(old) < len(new)


def test_demo_bot_still_enforces_total_loss(tmp_path, monkeypatch):
    project(tmp_path, monkeypatch, EXAMPLE)
    root = tmp_path / "proyek"
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        bot = FreqtradeBot(ft_config(root, fake, Mode.DEMO, RunMode.LIVE, parse_config(EXAMPLE)))
        bot.startup()
        assert bot.strategy.trading and bot.strategy.guard.enforce_total_loss
