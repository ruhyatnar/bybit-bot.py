from __future__ import annotations

import math
from dataclasses import replace
from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest

from bot_core.backtest import (
    buy_and_hold,
    read_csv,
    run_breakout,
    run_ema_cross,
    split_holdout,
)
from bot_core.config import ConfigError, LiveNotEnabledError, Mode, parse_config
from bot_core.costs import buy_cost, freqtrade_fee, sell_proceeds
from bot_core.risk import RiskGuard
from bot_core.signals import add_breakout_signals, add_random_signals, add_signals, candle_draws
from helpers import BREAKOUT, EXAMPLE, RANDOM, random_walk

CFG = parse_config(EXAMPLE)
NO_TAX = replace(CFG.risk, sell_tax_rate=0.0)


def test_example_is_demo_with_one_percent_sell_tax():
    assert CFG.mode is Mode.DEMO
    assert CFG.effective_mode(None) is Mode.DEMO
    assert CFG.risk.sell_tax_rate == 0.01
    assert CFG.pair == "BTC/USDT"


def test_mode_defaults_to_demo_when_missing():
    assert parse_config(EXAMPLE.replace('mode = "demo"', "")).mode is Mode.DEMO


@pytest.mark.parametrize("flag", [None, "", "1", "TRUE", "True", " true"])
def test_live_needs_exact_flag(flag):
    cfg = parse_config(EXAMPLE.replace('mode = "demo"', 'mode = "live"'))
    with pytest.raises(LiveNotEnabledError):
        cfg.effective_mode(flag)
    assert cfg.effective_mode("true") is Mode.LIVE


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("risk_per_trade = 0.005", "risk_per_trade = 0.5"),
        ("risk_per_trade = 0.005", "risk_per_trade = nan"),
        ("max_daily_loss = 0.02", "max_daily_loss = 0"),
        ("max_open_positions = 1", "max_open_positions = 3"),
        ("fee_rate = 0.001", "fee_rate = -0.001"),
        ("sell_tax_rate = 0.01", ""),
        ("sell_tax_rate = 0.01", 'sell_tax_rate = "1%"'),
        ("sell_tax_rate = 0.01", "sell_tax = 0.01\nsell_tax_rate = 0.01"),
        ('symbol = "BTCUSDT"', 'symbol = "BTC/USDT"'),
        ('timeframe = "1h"', 'timeframe = "7h"'),
        ("capital_usdt = 1000.0", "capital_usdt = 0"),
        ("ema_fast = 20", "ema_fast = 60"),
        ('mode = "demo"', 'mode = "Live"'),
    ],
)
def test_rejects_bad_config(old, new):
    assert old in EXAMPLE
    with pytest.raises(ConfigError):
        parse_config(EXAMPLE.replace(old, new))


# --- Ukuran posisi dan batas rugi ---


def test_size_counts_fee_and_tax():
    # rugi per unit = 5 + 0,2 biaya + 1 pajak = 6,2; tanpa pajak 5,2
    assert RiskGuard(CFG.risk, 1000).position_size(1000, 100, 95) == pytest.approx(5 / 6.2)
    assert RiskGuard(NO_TAX, 1000).position_size(1000, 100, 95) == pytest.approx(5 / 5.2)


def test_size_never_exceeds_balance():
    assert RiskGuard(NO_TAX, 1000).position_size(1000, 100, 99.99) * 100 <= 950 + 1e-9


@pytest.mark.parametrize("stop", [100, 101, 0, -1, math.nan, math.inf])
def test_bad_stop_is_rejected(stop):
    assert not RiskGuard(CFG.risk, 1000).check_entry(1000, 100, stop, 0, 60).allowed


def test_daily_loss_blocks_until_next_utc_day():
    g = RiskGuard(CFG.risk, 1000)
    g.on_time(datetime(2026, 1, 1, 10, tzinfo=UTC), 1000)
    assert g.check_entry(985, 100, 95, 0, 60).allowed
    assert g.check_entry(979, 100, 95, 0, 60).reason == "batas rugi harian tercapai"
    g.on_time(datetime(2026, 1, 1, 23, 59, tzinfo=UTC), 979)
    assert not g.check_entry(979, 100, 95, 0, 60).allowed
    g.on_time(datetime(2026, 1, 2, 0, 0, tzinfo=UTC), 979)
    assert g.check_entry(979, 100, 95, 0, 60).allowed


def test_total_loss_kills_and_stays_killed():
    g = RiskGuard(CFG.risk, 1000)
    assert g.check_entry(899, 100, 95, 0, 60).reason == "kill switch aktif"
    assert not g.check_entry(1100, 100, 95, 0, 60).allowed


def test_stale_data_max_positions_and_bad_equity():
    g = RiskGuard(CFG.risk, 1000)
    assert g.check_entry(1000, 100, 95, 7201, 7200).reason == "data basi"
    assert g.check_entry(1000, 100, 95, -5, 7200).reason == "data basi"
    g.open_positions = 1
    assert g.check_entry(1000, 100, 95, 0, 60).reason == "jumlah posisi maksimum"
    g.open_positions = 0
    assert not g.check_entry(math.nan, 100, 95, 0, 60).allowed


# --- Biaya, sinyal, backtest ---


def test_freqtrade_fee_matches_real_round_trip():
    f = freqtrade_fee(CFG.risk)
    real = sell_proceeds(110, CFG.risk) / buy_cost(100, CFG.risk)
    assert 110 * (1 - f) / (100 * (1 + f)) == pytest.approx(real, rel=1e-12)
    assert freqtrade_fee(NO_TAX) == pytest.approx(0.001)


def test_signals_do_not_look_ahead():
    df = random_walk(600)
    changed = df.copy()
    changed.loc[550:, ["open", "high", "low", "close"]] *= 3
    a, b = add_signals(df, CFG.strategy)[:550], add_signals(changed, CFG.strategy)[:550]
    pd.testing.assert_frame_equal(a, b)
    assert a["cross_up"].any() and a["cross_down"].any()


def test_backtest_trades_and_tax_lowers_return():
    df = random_walk(3000)
    taxed = run_ema_cross(df, CFG.strategy, CFG.risk, 1000)
    free = run_ema_cross(df, CFG.strategy, NO_TAX, 1000)
    assert taxed.trades > 5 and 0 <= taxed.win_rate <= 1 and 0 <= taxed.max_drawdown_pct < 100
    assert taxed.return_pct < free.return_pct


def test_backtest_fills_at_next_open_not_signal_close():
    """Lonjakan harga di open berikutnya harus menaikkan harga beli."""
    df = random_walk(3000)
    base = run_ema_cross(df, CFG.strategy, CFG.risk, 1000)
    worse = df.copy()
    buys = add_signals(df, CFG.strategy)["cross_up"].shift(1, fill_value=False)
    worse.loc[buys, "open"] = worse.loc[buys, "high"]
    assert run_ema_cross(worse, CFG.strategy, CFG.risk, 1000).return_pct < base.return_pct


def test_stop_is_always_below_buy_price():
    df = add_signals(random_walk(3000), CFG.strategy).iloc[10:]
    assert (df["stop_low"] <= df["low"]).all()
    # Jika harga dibuka di bawah stop setelah sinyal, entry ditolak dan bukan digeser.
    gap = random_walk(3000)
    buys = add_signals(gap, CFG.strategy)["cross_up"].shift(1, fill_value=False)
    gap.loc[buys, ["open", "high", "low", "close"]] *= 0.5
    first = int(buys.to_numpy().argmax())
    assert run_ema_cross(gap[: first + 1], CFG.strategy, CFG.risk, 1000).trades == 0
    assert run_ema_cross(gap[: first + 1], CFG.strategy, CFG.risk, 1000).return_pct == 0


def test_breakout_does_not_look_ahead_and_trades():
    df = random_walk(600)
    changed = df.copy()
    changed.loc[550:, ["open", "high", "low", "close"]] *= 3
    a, b = add_breakout_signals(df, 20, 10)[:550], add_breakout_signals(changed, 20, 10)[:550]
    pd.testing.assert_frame_equal(a, b)
    assert run_breakout(random_walk(3000), 20, 10, CFG.risk, 1000).trades > 5


def test_buy_and_hold_pays_fee_and_tax():
    df = random_walk(100)
    df[["open", "high", "low", "close"]] = 100.0
    df.loc[50, "close"] = 80.0
    df.loc[99, "close"] = 200.0
    r = buy_and_hold(df, CFG.risk, 1000)
    assert r.return_pct == pytest.approx((2 * 0.989 / 1.001 - 1) * 100)
    assert r.max_drawdown_pct == pytest.approx((1 - 0.8 * 0.989 / 1.001) * 100)


def test_research_strategy_cannot_go_live():
    text = EXAMPLE.replace('strategy_name = "EmaCrossSpot"', 'strategy_name = "LgbmSpot"')
    assert parse_config(text).effective_mode(None) is Mode.DEMO
    live = parse_config(text.replace('mode = "demo"', 'mode = "live"'))
    with pytest.raises(ConfigError, match="riset"):
        live.effective_mode("true")
    with pytest.raises(ConfigError, match="strategy_name"):
        parse_config(EXAMPLE.replace('"EmaCrossSpot"', '"Lain"'))


def test_flat_market_does_nothing():
    df = random_walk(300)
    df[["open", "high", "low", "close"]] = 100.0
    r = run_ema_cross(df, CFG.strategy, CFG.risk, 1000)
    assert (r.trades, r.return_pct) == (0, 0.0)


def test_read_csv_and_holdout(tmp_path):
    df = random_walk(100)
    path = tmp_path / "x.csv"
    df.to_csv(path, index=False)
    visible, holdout = split_holdout(read_csv(path))
    assert (len(visible), len(holdout)) == (80, 20)
    assert visible["ts"].max() < holdout["ts"].min()
    df.iloc[::-1].to_csv(path, index=False)
    with pytest.raises(ValueError, match="urut"):
        read_csv(path)
    df.drop(columns="low").to_csv(path, index=False)
    with pytest.raises(ValueError, match="low"):
        read_csv(path)


# --- Strategi sendiri: penembusan 100/50 lilin 4 jam ---


def test_config_without_breakout_keys_keeps_loading():
    """config/bot.toml lama (tanpa kunci baru) harus tetap terbaca saat bot di-restart."""
    old = "\n".join(x for x in EXAMPLE.splitlines() if not x.startswith("breakout_"))
    strategy = parse_config(old).strategy
    assert (strategy.breakout_entry, strategy.breakout_exit) == (100, 50)


def test_breakout_periods_come_from_config():
    text = EXAMPLE.replace("breakout_entry = 100", "breakout_entry = 55")
    text = text.replace("breakout_exit = 50", "breakout_exit = 20")
    strategy = parse_config(text).strategy
    assert (strategy.breakout_entry, strategy.breakout_exit) == (55, 20)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("breakout_entry = 100", "breakout_entry = 40"),  # lebih kecil dari exit
        ("breakout_entry = 100", "breakout_entry = 401"),
        ("breakout_exit = 50", "breakout_exit = 1"),
        ("breakout_exit = 50", "breakout_exit = 2.5"),
    ],
)
def test_rejects_bad_breakout_periods(old, new):
    assert old in EXAMPLE
    with pytest.raises(ConfigError):
        parse_config(EXAMPLE.replace(old, new))


def test_breakout_strategy_is_only_tested_on_4h():
    with pytest.raises(ConfigError, match="4h"):
        parse_config(BREAKOUT.replace('timeframe = "4h"', 'timeframe = "1h"'))


def test_breakout_strategy_cannot_go_live():
    cfg = parse_config(BREAKOUT.replace('mode = "demo"', 'mode = "live"'))
    with pytest.raises(ConfigError, match="riset"):
        cfg.effective_mode("true")


def test_breakout_channel_uses_only_earlier_candles():
    df = random_walk(400)
    out = add_breakout_signals(df, 100, 50)
    assert out["channel_high"].iloc[300] == df["high"].iloc[200:300].max()
    assert out["channel_low"].iloc[300] == df["low"].iloc[250:300].min()


# --- RandomSpot: hanya untuk menguji alur order ---


def test_random_strategy_runs_in_demo_but_never_live():
    assert parse_config(RANDOM).effective_mode(None) is Mode.DEMO
    live = parse_config(RANDOM.replace('mode = "demo"', 'mode = "live"'))
    with pytest.raises(ConfigError, match="riset"):
        live.effective_mode("true")


def test_random_draw_depends_only_on_candle_time():
    df = random_walk(600)
    draws = candle_draws(df["ts"])
    np.testing.assert_array_equal(draws, candle_draws(df["ts"].tolist()))
    # Jendela data lain (seperti sesudah restart) memberi undian yang sama untuk lilin yang sama.
    np.testing.assert_array_equal(draws[200:], candle_draws(df["ts"].iloc[200:]))
    assert ((draws >= 0) & (draws < 1)).all() and len(set(draws)) == len(df)


def test_random_signals_do_not_look_ahead():
    df = random_walk(600)
    changed = df.copy()
    changed.loc[550:, ["open", "high", "low", "close"]] *= 3
    columns = ["cross_up", "cross_down", "stop_low"]
    a = add_random_signals(df, CFG.strategy)[columns]
    b = add_random_signals(changed, CFG.strategy)[columns]
    pd.testing.assert_frame_equal(a[:550], b[:550])
    # Lilin baru tidak mengubah baris lama.
    pd.testing.assert_frame_equal(add_random_signals(df[:550], CFG.strategy)[columns], a[:550])
    lowest = df["low"].rolling(CFG.strategy.stop_lookback).min()
    np.testing.assert_array_equal(a["stop_low"], lowest)


def test_random_signals_are_the_same_from_ts_and_from_freqtrade_date():
    df = random_walk(500)
    dated = df.drop(columns="ts").assign(
        date=pd.to_datetime(df["ts"], unit="ms", utc=True).astype("datetime64[ms, UTC]")
    )
    a, b = add_random_signals(df, CFG.strategy), add_random_signals(dated, CFG.strategy)
    for column in ("cross_up", "cross_down"):
        np.testing.assert_array_equal(a[column], b[column])


def test_random_signal_rate_follows_probability():
    out = add_random_signals(random_walk(4000), CFG.strategy)
    assert 0.07 <= out["cross_up"].mean() <= 0.13
    assert 0.07 <= out["cross_down"].mean() <= 0.13
    assert not (out["cross_up"] & out["cross_down"]).any()
    often = add_random_signals(random_walk(4000), CFG.strategy, p_entry=0.5, p_exit=0.3)
    assert 0.45 <= often["cross_up"].mean() <= 0.55
    assert 0.25 <= often["cross_down"].mean() <= 0.35
