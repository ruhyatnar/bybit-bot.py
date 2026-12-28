"""Freqtrade + CCXT asli dengan server Bybit tiruan: entry, stop, kill switch, dan penolakan live.

Ini membuktikan alurnya, bukan sambungan ke Bybit sungguhan.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from freqtrade.commands import Arguments
from freqtrade.configuration import Configuration
from freqtrade.enums import RunMode
from freqtrade.exceptions import OperationalException
from freqtrade.freqtradebot import FreqtradeBot
from freqtrade.optimize.backtesting import Backtesting
from freqtrade.persistence import Trade

import train_example as lab
from bot_core import signals
from bot_core.config import Mode, parse_config
from bot_core.costs import freqtrade_fee
from bot_core.features import FEATURES, HORIZON
from bot_core.journal import read_closed_trades, read_open_trades
from bot_core.model import ModelInfo, model_path, save_model
from bot_core.signals import add_breakout_signals, add_random_signals
from bot_core.state import chart_path, db_path, kill_path, load_state, state_path
from bot_engine.ftconfig import build_config
from fake_bybit import FakeBybit, now_ms
from helpers import (
    BREAKOUT,
    EXAMPLE,
    RANDOM,
    candles_ending_in_breakout,
    candles_ending_in_buy_signal,
    candles_flat_with_dip,
    make_project,
    random_walk,
)

CFG = parse_config(EXAMPLE)


def ft_config(
    root: Path, fake: FakeBybit, mode: Mode, runmode: RunMode, cfg=CFG, **override
) -> dict:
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
    """Backtest mematikan database Freqtrade secara global; kembalikan untuk tes berikutnya."""
    yield
    Backtesting.cleanup()


@pytest.fixture
def root(tmp_path, monkeypatch) -> Path:
    project = make_project(tmp_path / "proyek")
    monkeypatch.setenv("BOT_ROOT", str(project))
    monkeypatch.delenv("LIVE_TRADING_ENABLED", raising=False)
    return project


def start_bot(root: Path, fake: FakeBybit, cfg=CFG) -> FreqtradeBot:
    bot = FreqtradeBot(ft_config(root, fake, Mode.DEMO, RunMode.LIVE, cfg))
    bot.startup()
    return bot


def loop(bot: FreqtradeBot, times: int = 1) -> None:
    for _ in range(times):
        bot.exchange._fetch_tickers_cache.clear()
        for cache in (bot.exchange._entry_rate_cache, bot.exchange._exit_rate_cache):
            cache.clear()
        bot.process()


def test_demo_entry_is_sized_by_risk_guard_then_stopped(root):
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        bot = start_bot(root, fake)
        loop(bot, 2)
        assert [o["side"] for o in fake.orders] == ["Buy"]
        request = fake.orders[0]["_request"]
        assert request["category"] == "spot" and request["orderType"] == "Market"
        trade = Trade.get_trades_proxy(is_open=True)[0]

        # Rugi sampai stop, termasuk biaya dan pajak, paling banyak 0,5% dari modal 1000 USDT.
        stop = min(c[3] for c in fake.candles[:-1][-10:])
        per_unit = fake.price - stop + fake.price * (0.002 + 0.01)
        assert trade.amount * per_unit == pytest.approx(5.0, rel=0.01)
        assert trade.stop_loss == pytest.approx(stop, rel=1e-3)

        # Dashboard membaca posisi dan lilin yang sama dari file, tanpa lewat Freqtrade.
        (shown,) = read_open_trades(db_path(root, "demo"))
        assert (shown.amount, shown.stop_loss) == (trade.amount, trade.stop_loss)
        chart = json.loads(chart_path(root, "demo").read_text())["candles"]
        assert chart[-1][:5] == [fake.candles[-2][0] / 1000, *fake.candles[-2][1:5]]

        # Harga menembus stop: bot menjual, tidak membuka posisi baru di lilin yang sama.
        fake.price = stop * 0.995
        loop(bot, 3)
        assert [o["side"] for o in fake.orders] == ["Buy", "Sell"]
        assert not Trade.get_trades_proxy(is_open=True)
        closed = Trade.get_trades_proxy(is_open=False)[0]
        loop(bot)
        state = load_state(state_path(root, "demo"))
        tax = closed.amount * closed.close_rate * 0.01
        assert state.pnl == pytest.approx(closed.close_profit_abs - tax, abs=1e-6)
        (sold,) = read_closed_trades(db_path(root, "demo"), 0.01)
        assert sold.profit_after_tax == pytest.approx(state.pnl, abs=1e-6)
        assert fake.unknown == []
        assert not bot.config.get("fee")


def test_kill_file_closes_position_and_survives_restart(root):
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        bot = start_bot(root, fake)
        loop(bot, 2)
        assert Trade.get_trades_proxy(is_open=True)
        kill_path(root).write_text("x")
        loop(bot, 2)
        assert [o["side"] for o in fake.orders] == ["Buy", "Sell"]
        assert Trade.get_trades_proxy(is_open=False)[0].exit_reason == "kill_switch"

        # File KILL dihapus lalu bot dinyalakan ulang: kill switch tetap aktif sampai `bot resume`.
        kill_path(root).unlink()
        again = start_bot(root, fake)
        assert again.strategy.guard.killed
        loop(again, 2)
        assert len(fake.orders) == 2


def test_total_loss_triggers_kill_switch(root):
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        bot = start_bot(root, fake)
        bot.strategy.guard.risk.start_equity = 1200.0  # seolah sudah rugi lebih dari 10%
        loop(bot, 2)
        assert bot.strategy.guard.killed and fake.orders == []


@pytest.mark.parametrize("broken", ["pnl", "stake"])
def test_error_in_risk_code_means_no_order(root, monkeypatch, broken):
    """Freqtrade sendiri melanjutkan order jika callback error; bot ini harus menolaknya."""
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        bot = start_bot(root, fake)

        def boom(*args, **kwargs):
            raise RuntimeError("rusak")

        name = "tick" if broken == "pnl" else "stake"
        monkeypatch.setattr(bot.strategy.guard, name, boom)
        loop(bot, 2)
        assert fake.orders == []


def test_chart_file_failure_does_not_stop_trading(root, monkeypatch):
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        bot = start_bot(root, fake)
        monkeypatch.setattr(bot.strategy, "_chart_file", root / "config" / "bot.toml" / "x")
        loop(bot, 2)
        assert [o["side"] for o in fake.orders] == ["Buy"]


@pytest.mark.parametrize("flag", [None, "true"])
def test_freqtrade_direct_live_is_refused(root, monkeypatch, flag):
    """Menjalankan Freqtrade langsung dengan konfigurasi live tetap ditolak oleh strategi."""
    if flag:
        monkeypatch.setenv("LIVE_TRADING_ENABLED", flag)
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        config = ft_config(root, fake, Mode.LIVE, RunMode.LIVE)
        with pytest.raises(OperationalException, match="ditolak"):
            FreqtradeBot(config)
        assert fake.orders == []


# --- Strategi riset LightGBM ---

LGBM = EXAMPLE.replace('strategy_name = "EmaCrossSpot"', 'strategy_name = "LgbmSpot"')


def install_model(root: Path, trained_until: int, **change) -> None:
    """Model sungguhan dengan ambang sangat rendah, jadi selalu memberi sinyal beli."""
    df = lab.add_label(lab.add_features(lab.synthetic(800)), 0.0)
    booster = lab.fit(df, lab.DEFAULTS | {"n_estimators": 5}).booster_
    info = ModelInfo(FEATURES, HORIZON, "BTCUSDT", "1h", 0.0001, trained_until)
    save_model(booster, replace(info, **change), model_path(root))
    (root / "config" / "bot.toml").write_text(LGBM, encoding="utf-8")


def test_lgbm_strategy_uses_guard_and_exits_after_horizon(root):
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        install_model(root, trained_until=0)
        bot = start_bot(root, fake, parse_config(LGBM))
        loop(bot, 2)
        trade = Trade.get_trades_proxy(is_open=True)[0]
        stop = min(c[3] for c in fake.candles[:-1][-10:])
        per_unit = fake.price - stop + fake.price * (0.002 + 0.01)
        assert trade.amount * per_unit == pytest.approx(5.0, rel=0.01)
        loop(bot)
        assert len(fake.orders) == 1  # belum waktunya keluar
        trade.open_date -= timedelta(hours=HORIZON)
        Trade.commit()
        loop(bot, 2)
        assert Trade.get_trades_proxy(is_open=False)[0].exit_reason == "horizon"


def test_lgbm_refuses_wrong_model_and_never_trades_on_training_data(root):
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        install_model(root, trained_until=0, timeframe="4h")
        with pytest.raises(OperationalException, match="model ditolak"):
            start_bot(root, fake, parse_config(LGBM))
        install_model(root, trained_until=now_ms())
        loop(start_bot(root, fake, parse_config(LGBM)), 2)
        assert fake.orders == []


def test_backtest_counts_fee_and_sell_tax(root):
    df = random_walk(4000)
    data = df.rename(columns={"ts": "date"}).assign(
        date=pd.to_datetime(df["ts"], unit="ms", utc=True).astype("datetime64[ms, UTC]")
    )
    folder = root / "user_data" / "data" / "bybit"
    folder.mkdir(parents=True)
    data.to_feather(folder / "BTC_USDT-1h.feather")
    rows = list(df.itertuples(index=False, name=None))
    with FakeBybit(rows) as fake:
        config = ft_config(root, fake, Mode.DRYRUN, RunMode.BACKTEST, export="none")
        backtest = Backtesting(config)
        backtest.start()
        trades = backtest.all_bt_content["EmaCrossSpot"]["results"]
    assert len(trades) > 5
    fee = freqtrade_fee(CFG.risk)
    assert (trades["fee_open"] == fee).all() and (trades["fee_close"] == fee).all()
    # Hasil tiap trade = beli kena biaya 0,1%, jual kena biaya 0,1% dan pajak 1%.
    expected = trades["close_rate"] * 0.989 / (trades["open_rate"] * 1.001) - 1
    assert trades["profit_ratio"].to_numpy() == pytest.approx(expected.to_numpy(), abs=1e-6)
    assert (trades["stake_amount"] <= 950).all()


# --- Strategi sendiri: penembusan 4 jam ---


def use_breakout(root: Path):
    (root / "config" / "bot.toml").write_text(BREAKOUT, encoding="utf-8")
    return parse_config(BREAKOUT)


def test_breakout_entry_keeps_a_stop_wider_than_15_percent(root):
    cfg = use_breakout(root)
    with FakeBybit(candles_ending_in_breakout(now_ms())) as fake:
        bot = start_bot(root, fake, cfg)
        bot.strategy.ignore_buying_expired_candle_after = 0  # tes berjalan di jam berapa pun
        loop(bot, 2)
        assert [o["side"] for o in fake.orders] == ["Buy"]
        trade = Trade.get_trades_proxy(is_open=True)[0]
        per_unit = fake.price - 40_000 + fake.price * (0.002 + 0.01)
        assert trade.amount * per_unit == pytest.approx(5.0, rel=0.02)
        assert trade.stop_loss == pytest.approx(40_000, rel=1e-3)
        chart = json.loads(chart_path(root, "demo").read_text())
        assert chart["lines"] == ["Batas beli", "Batas jual"]
        assert chart["candles"][-1][5:] == [50_005.0, 40_000.0]

        fake.price = 43_000.0  # turun 16%: stop -15% bawaan tidak boleh ikut campur
        loop(bot, 2)
        assert len(fake.orders) == 1
        fake.price = 39_900.0
        loop(bot, 3)
        assert [o["side"] for o in fake.orders] == ["Buy", "Sell"]


def test_breakout_ignores_a_signal_older_than_15_minutes(root):
    cfg = use_breakout(root)
    with FakeBybit(candles_ending_in_breakout(now_ms())) as fake:
        strategy = start_bot(root, fake, cfg).strategy
        opened = pd.Timestamp("2026-01-01T00:00Z").to_pydatetime()
        closed = opened + timedelta(hours=4)
        for late, expired in ((600, False), (1200, True)):
            now = closed + timedelta(seconds=late)
            assert strategy.ignore_expired_candle(opened, now, 14_400, True) is expired


def test_breakout_backtest_trades_the_signals_from_bot_core(root):
    cfg = use_breakout(root)
    df = random_walk(4000)
    df["ts"] = df["ts"].iloc[0] // 14_400_000 * 14_400_000 + np.arange(len(df)) * 14_400_000
    data = df.rename(columns={"ts": "date"}).assign(
        date=pd.to_datetime(df["ts"], unit="ms", utc=True).astype("datetime64[ms, UTC]")
    )
    folder = root / "user_data" / "data" / "bybit"
    folder.mkdir(parents=True)
    data.to_feather(folder / "BTC_USDT-4h.feather")
    with FakeBybit(list(df.itertuples(index=False, name=None))) as fake:
        config = ft_config(root, fake, Mode.DRYRUN, RunMode.BACKTEST, cfg, export="none")
        backtest = Backtesting(config)
        backtest.start()
        trades = backtest.all_bt_content["BreakoutSpot"]["results"]
    signals = add_breakout_signals(df, 100, 50)
    signals.index = data["date"]
    step = pd.Timedelta(hours=4)
    assert len(trades) > 3
    # Beli di open lilin sesudah sinyal; jual-sinyal juga di open lilin sesudah sinyal keluar.
    assert all(signals.loc[t - step, "cross_up"] for t in trades["open_date"])
    by_signal = trades[trades["exit_reason"] == "exit_signal"]
    assert len(by_signal) > 0
    assert all(signals.loc[t - step, "cross_down"] for t in by_signal["close_date"])


# --- RandomSpot: hanya untuk menguji alur order ---


def use_random(root: Path):
    (root / "config" / "bot.toml").write_text(RANDOM, encoding="utf-8")
    return parse_config(RANDOM)


def force_draw(monkeypatch, open_ms: int, value: float) -> None:
    """Paksa undian satu lilin (0 = beli, 0.99 = jual); lilin lain netral.

    Lilin sinyal harus yang baru saja tutup, kalau tidak pengaman menolaknya sebagai data basi,
    jadi waktunya tidak bisa dipilih agar undian aslinya cocok.
    """
    monkeypatch.setattr(
        signals,
        "candle_draws",
        lambda times: np.array([value if int(t) == open_ms else 0.5 for t in times]),
    )


def test_random_demo_entry_is_sized_by_risk_guard_then_stopped(root, monkeypatch):
    cfg = use_random(root)
    with FakeBybit(candles_flat_with_dip(now_ms())) as fake:
        force_draw(monkeypatch, fake.candles[-2][0], 0.0)
        bot = start_bot(root, fake, cfg)
        loop(bot, 2)
        assert [o["side"] for o in fake.orders] == ["Buy"]
        request = fake.orders[0]["_request"]
        assert request["category"] == "spot" and request["orderType"] == "Market"
        trade = Trade.get_trades_proxy(is_open=True)[0]
        per_unit = fake.price - 49_000 + fake.price * (0.002 + 0.01)
        assert trade.amount * per_unit == pytest.approx(5.0, rel=0.01)
        assert trade.stop_loss == pytest.approx(49_000, rel=1e-3)
        chart = json.loads(chart_path(root, "demo").read_text())
        assert chart["lines"] == ["Batas atas", "Stop"]
        assert chart["candles"][-1][5:] == [50_005.0, 49_000.0]

        fake.price = 48_900.0
        loop(bot, 3)
        assert [o["side"] for o in fake.orders] == ["Buy", "Sell"]
        assert not Trade.get_trades_proxy(is_open=True)
        assert fake.unknown == []


def test_random_exit_signal_sells_after_restart(root, monkeypatch):
    cfg = use_random(root)
    with FakeBybit(candles_flat_with_dip(now_ms())) as fake:
        force_draw(monkeypatch, fake.candles[-2][0], 0.0)
        loop(start_bot(root, fake, cfg), 2)
        assert Trade.get_trades_proxy(is_open=True)
        force_draw(monkeypatch, fake.candles[-2][0], 0.99)
        loop(start_bot(root, fake, cfg), 2)
        assert [o["side"] for o in fake.orders] == ["Buy", "Sell"]
        assert Trade.get_trades_proxy(is_open=False)[0].exit_reason == "exit_signal"


def test_random_backtest_trades_the_signals_from_bot_core(root):
    """Undian asli, tanpa tiruan: Freqtrade (kolom date) sama dengan bot_core (kolom ts)."""
    cfg = use_random(root)
    df = random_walk(4000)
    data = df.rename(columns={"ts": "date"}).assign(
        date=pd.to_datetime(df["ts"], unit="ms", utc=True).astype("datetime64[ms, UTC]")
    )
    folder = root / "user_data" / "data" / "bybit"
    folder.mkdir(parents=True)
    data.to_feather(folder / "BTC_USDT-1h.feather")
    with FakeBybit(list(df.itertuples(index=False, name=None))) as fake:
        config = ft_config(root, fake, Mode.DRYRUN, RunMode.BACKTEST, cfg, export="none")
        backtest = Backtesting(config)
        backtest.start()
        trades = backtest.all_bt_content["RandomSpot"]["results"]
    expected = add_random_signals(df, cfg.strategy)
    expected.index = data["date"]
    step = pd.Timedelta(hours=1)
    # Trade acak kalah oleh biaya dan pajak, jadi pengaman menghentikannya di batas rugi total.
    assert len(trades) > 10
    assert trades["exit_reason"].iloc[-1] == "kill_switch"
    assert all(expected.loc[t - step, "cross_up"] for t in trades["open_date"])
    by_signal = trades[trades["exit_reason"] == "exit_signal"]
    assert len(by_signal) > 0
    assert all(expected.loc[t - step, "cross_down"] for t in by_signal["close_date"])
