from __future__ import annotations

import json
import math
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from bot_core.backtest import (
    buy_and_hold,
    read_csv,
    run_breakout,
    run_ema_cross,
    simulate,
    split_by_date,
    split_holdout,
)
from bot_core.config import ConfigError, LiveNotEnabledError, Mode, PairMode, parse_config
from bot_core.costs import buy_cost, freqtrade_fee, sell_proceeds
from bot_core.orphans import find_orphans
from bot_core.pairs import pair_blacklist, pair_whitelist, pairlists, require_pair
from bot_core.risk import RiskGuard
from bot_core.signal_journal import append, pairs_record, signal_record
from bot_core.signals import (
    add_breakout_signals,
    add_random_signals,
    add_signals,
    add_trend_signals,
    candle_draws,
)
from bot_core.state import pairs_path, signals_path
from helpers import BREAKOUT, EXAMPLE, RANDOM, TREND, TRENDING, random_walk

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
        ("max_open_positions = 1", "max_open_positions = 4"),
        ("max_open_positions = 1", "max_open_positions = 0"),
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


@pytest.mark.parametrize("mode", ["demo", "dryrun"])
def test_three_positions_allowed_outside_live(mode):
    text = EXAMPLE.replace("max_open_positions = 1", "max_open_positions = 3")
    cfg = parse_config(text.replace('mode = "demo"', f'mode = "{mode}"'))
    assert cfg.risk.max_open_positions == 3


def test_live_keeps_one_position():
    text = EXAMPLE.replace("max_open_positions = 1", "max_open_positions = 2")
    with pytest.raises(ConfigError, match="hanya untuk demo atau dryrun"):
        parse_config(text.replace('mode = "demo"', 'mode = "live"'))


def test_find_orphans_reports_unknown_open_or_filled_orders():
    orders = [
        {"id": "1", "symbol": "BTC/USDT", "side": "buy", "status": "closed", "filled": 0.1},
        {"id": "2", "symbol": "ETH/USDT", "side": "buy", "status": "open", "filled": 0,
         "amount": 1, "price": 3000, "timestamp": 20},
        {"id": "3", "symbol": "SOL/USDT", "side": "sell", "status": "canceled", "filled": 0},
        {"id": "4", "symbol": "SOL/USDT", "side": "sell", "status": "canceled", "filled": 2,
         "average": 150, "timestamp": 10},
        {"id": "4", "symbol": "SOL/USDT", "side": "sell", "status": "canceled", "filled": 2,
         "average": 150, "timestamp": 10},
        {"id": None, "status": "open"},
    ]  # fmt: skip
    found = find_orphans(orders, known_ids={"1"})
    assert [o["id"] for o in found] == ["4", "2"]  # urut waktu, tanpa duplikat
    assert found[0] == {
        "id": "4", "pair": "SOL/USDT", "side": "sell", "status": "canceled",
        "amount": 0.0, "filled": 2.0, "price": 150.0, "ts_ms": 10,
    }  # fmt: skip
    assert find_orphans(orders, known_ids={"1", "2", "4"}) == []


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


def test_backtest_does_not_stop_at_total_loss_limit_but_records_it():
    """Batas rugi total bergantung pada tanggal mulai, jadi backtest hanya mencatatnya."""
    df = random_walk(4000)
    tight = replace(CFG.risk, max_total_drawdown=0.0005)
    loose = replace(CFG.risk, max_total_drawdown=0.9)
    seen = run_ema_cross(df, CFG.strategy, tight, 1000)
    quiet = run_ema_cross(df, CFG.strategy, loose, 1000)
    assert seen.total_loss_reached and not quiet.total_loss_reached
    assert replace(seen, total_loss_reached=False) == quiet

    signals = add_signals(df, CFG.strategy)
    enforced = simulate(signals, tight, 1000, enforce_total_loss=True)
    assert enforced.total_loss_reached and enforced.trades < seen.trades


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


def test_split_by_date_uses_open_time_and_cutoff_goes_right():
    df = random_walk(100)
    cut = datetime.fromtimestamp(int(df["ts"].iloc[40]) / 1000, tz=UTC)
    before, after = split_by_date(df, cut)
    assert (len(before), len(after)) == (40, 60)
    assert before["ts"].max() < df["ts"].iloc[40] == after["ts"].min()


def test_split_by_date_rejects_naive_and_non_utc_cutoff():
    df = random_walk(10)
    with pytest.raises(ValueError, match="UTC"):
        split_by_date(df, datetime(2025, 11, 23))
    with pytest.raises(ValueError, match="UTC"):
        split_by_date(df, datetime(2025, 11, 23, tzinfo=timezone(timedelta(hours=7))))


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


# --- Mode pair: statis atau dinamis (trending, hanya demo) ---


def test_pair_mode_is_static_unless_asked():
    assert 'pair_mode = "static"' in EXAMPLE
    assert CFG.pair_mode is PairMode.STATIC
    without = EXAMPLE.replace('pair_mode = "static"', "")
    assert parse_config(without).pair_mode is PairMode.STATIC


@pytest.mark.parametrize("strategy", ["TrendSpot", "EmaCrossSpot"])
def test_trending_pairs_are_allowed_in_demo(strategy):
    cfg = parse_config(TRENDING.replace('"TrendSpot"', f'"{strategy}"'))
    assert (cfg.pair_mode, cfg.effective_mode(None)) == (PairMode.TRENDING, Mode.DEMO)
    assert cfg.pair == "BTC/USDT"


@pytest.mark.parametrize("mode", ["live", "dryrun"])
def test_trending_pairs_are_refused_outside_demo(mode):
    with pytest.raises(ConfigError, match="demo"):
        parse_config(TRENDING.replace('mode = "demo"', f'mode = "{mode}"'))


def test_trending_pairs_are_refused_when_mode_is_changed_in_code():
    cfg = replace(parse_config(TRENDING), mode=Mode.LIVE, strategy_name="EmaCrossSpot")
    with pytest.raises(ConfigError, match="demo"):
        cfg.effective_mode("true")


@pytest.mark.parametrize("strategy", ["LgbmSpot", "BreakoutSpot", "RandomSpot"])
def test_trending_pairs_are_refused_for_other_strategies(strategy):
    text = TRENDING.replace('"TrendSpot"', f'"{strategy}"')
    if strategy == "BreakoutSpot":
        text = text.replace('timeframe = "1h"', 'timeframe = "4h"')
    with pytest.raises(ConfigError, match="pair_mode"):
        parse_config(text)


@pytest.mark.parametrize("value", ['"Trending"', '"dynamic"', "true", "1"])
def test_rejects_unknown_pair_mode(value):
    with pytest.raises(ConfigError, match="pair_mode"):
        parse_config(EXAMPLE.replace('pair_mode = "static"', f"pair_mode = {value}"))


def test_trend_strategy_runs_in_demo_on_1h_only_and_never_live():
    assert parse_config(TREND).effective_mode(None) is Mode.DEMO
    with pytest.raises(ConfigError, match="1h"):
        parse_config(TREND.replace('timeframe = "1h"', 'timeframe = "5m"'))
    live = parse_config(TREND.replace('mode = "demo"', 'mode = "live"'))
    with pytest.raises(ConfigError, match="riset"):
        live.effective_mode("true")


def test_static_mode_trades_exactly_the_configured_pair():
    assert pairlists(PairMode.STATIC) == [{"method": "StaticPairList"}]
    assert pair_whitelist(CFG) == ["BTC/USDT"]
    assert pair_blacklist(PairMode.STATIC) == []


def test_trending_chain_filters_by_volume_age_spread_and_capped_change():
    chain = pairlists(PairMode.TRENDING)
    assert [p["method"] for p in chain] == [
        "VolumePairList",
        "PairInformationFilter",
        "PairInformationFilter",
        "AgeFilter",
        "SpreadFilter",
        "PercentChangePairList",
    ]
    volume, xstocks, mstocks, age, spread, change = chain
    assert (volume["number_assets"], volume["sort_key"], volume["min_value"]) == (
        30,
        "quoteVolume",
        10_000_000,
    )
    for rule, kind in ((xstocks, "xstocks"), (mstocks, "mstocks")):
        assert rule["selection_mode"] == "blacklist"
        assert (rule["info_key"], rule["info_compare_value"]) == ("info.symbolType", kind)
    assert age["min_days_listed"] == 30
    assert spread["max_spread_ratio"] == 0.002
    # Tanpa batas bawah: saat pasar turun, filter "naik saja" tidak menyisakan pair sama sekali.
    assert "min_value" not in change
    assert (change["sort_direction"], change["max_value"]) == ("desc", 25)
    assert change["number_assets"] == 8
    assert pair_whitelist(parse_config(TRENDING)) == []


def test_changing_the_returned_lists_does_not_change_the_rules():
    pairlists(PairMode.TRENDING)[0]["min_value"] = 0
    pair_blacklist(PairMode.TRENDING).clear()
    assert pairlists(PairMode.TRENDING)[0]["min_value"] == 10_000_000
    assert pair_blacklist(PairMode.TRENDING)


@pytest.mark.parametrize("pair", ["BTC/USDT", "1000PEPE/USDT", "BTC3L/USDT"])
def test_accepts_usdt_spot_pair_names(pair):
    assert require_pair(pair) == pair


@pytest.mark.parametrize(
    "pair",
    ["../x", "../x/USDT", "..%2F/USDT", "BTC/USDT/../x", "BTC_USDT", "BTC/USDC", "/USDT", ""],
)
def test_rejects_pair_names_that_could_escape_a_path(pair):
    with pytest.raises(ValueError, match="pair"):
        require_pair(pair)


@pytest.mark.parametrize("symbol", ["../xUSDT", "../../USDT", "BTC/../USDT"])
def test_symbol_with_path_traversal_is_rejected(symbol):
    with pytest.raises(ConfigError, match="symbol"):
        parse_config(EXAMPLE.replace('symbol = "BTCUSDT"', f'symbol = "{symbol}"'))


# --- TrendSpot: beli selama tren naik ---


def closes(values: list[float]) -> pd.DataFrame:
    close = pd.Series(values, dtype=float)
    return pd.DataFrame(
        {"open": close, "high": close + 1, "low": close - 1, "close": close, "volume": 1.0}
    )


def test_trend_signals_do_not_look_ahead():
    df = random_walk(600)
    changed = df.copy()
    changed.loc[550:, ["open", "high", "low", "close"]] *= 3
    a = add_trend_signals(df, CFG.strategy)[:550]
    b = add_trend_signals(changed, CFG.strategy)[:550]
    pd.testing.assert_frame_equal(a, b)
    assert a["cross_up"].any() and a["cross_down"].any()


def test_trend_entry_is_a_state_that_holds_while_the_trend_lasts():
    out = add_trend_signals(closes([100.0 + i for i in range(200)]), CFG.strategy)
    warm = CFG.strategy.ema_slow + 1
    assert not out["cross_up"].iloc[:warm].any()  # EMA belum cukup data
    assert out["cross_up"].iloc[warm:].all()  # bukan hanya saat memotong
    assert not out["cross_down"].any()
    assert (out["stop_low"].iloc[10:] < out["close"].iloc[10:]).all()


def test_trend_entry_needs_price_above_fast_above_slow_and_volume():
    df = closes([100.0 + i for i in range(200)])
    df.loc[150, "volume"] = 0.0
    df.loc[180, ["close", "low"]] = 260.0  # di bawah EMA cepat, masih di atas EMA lambat
    out = add_trend_signals(df, CFG.strategy)
    assert not out["cross_up"].iloc[150] and out["cross_up"].iloc[151]
    row = out.iloc[180]
    assert row["ema_slow"] < row["close"] < row["ema_fast"]
    assert not row["cross_up"] and not row["cross_down"]


def test_trend_exit_is_a_close_below_the_slow_ema():
    df = closes([100.0 + i for i in range(200)] + [200.0])
    out = add_trend_signals(df, CFG.strategy)
    last = out.iloc[-1]
    assert last["close"] < last["ema_slow"]
    assert last["cross_down"] and not last["cross_up"]
    assert last["stop_low"] == df["low"].iloc[-CFG.strategy.stop_lookback :].min()


def test_trend_signals_follow_the_configured_ema_periods():
    text = EXAMPLE.replace("ema_fast = 20", "ema_fast = 5").replace("ema_slow = 50", "ema_slow = 8")
    cfg = parse_config(text).strategy
    df = closes([100.0 + i for i in range(40)])
    out = add_trend_signals(df, cfg)
    pd.testing.assert_series_equal(out["ema_slow"], add_signals(df, cfg)["ema_slow"])
    assert out["cross_up"].iloc[9:].all() and not out["cross_up"].iloc[:9].any()


# --- Jurnal sinyal ---


def journal_record(**change):
    args = {
        "now": datetime(2026, 1, 1, 12, 0, 5, tzinfo=UTC), "pair": "BTC/USDT", "timeframe": "1h",
        "mode": "demo", "allowed": True, "reason": "", "stake_usdt": 80.0, "rate": 100.0,
        "stop": 95.0, "candle_open": datetime(2026, 1, 1, 11, tzinfo=UTC),
        "candle": {"ret_1": 0.01, "ret_4": float("nan"), "close": 100.0},
    }  # fmt: skip
    return signal_record(**args | change)


def test_signal_record_fields_and_nan_becomes_null():
    assert journal_record() == {
        "ts_ms": 1_767_268_805_000,
        "pair": "BTC/USDT",
        "timeframe": "1h",
        "candle_open_ms": 1_767_265_200_000,
        "mode": "demo",
        "allowed": True,
        "reason": "",
        "stake_usdt": 80.0,
        "rate": 100.0,
        "stop": 95.0,
        "features": {"ret_1": 0.01, "ret_4": None},  # hanya kolom FEATURES yang ada
        "shadow_p_up": None,
    }
    scored = journal_record(shadow_p_up=0.625)
    assert scored["shadow_p_up"] == pytest.approx(0.625)
    rejected = journal_record(
        allowed=False, stop=float("nan"), rate=np.float64("inf"), shadow_p_up=float("nan")
    )
    assert rejected["stop"] is None and rejected["rate"] is None and rejected["shadow_p_up"] is None


def test_signal_record_refuses_a_malformed_pair():
    with pytest.raises(ValueError, match="pair"):
        journal_record(pair="../../.env")


def test_pairs_path_matches_signals_path(tmp_path):
    assert signals_path(tmp_path, "demo") == tmp_path / "data" / "signals.demo.jsonl"
    assert pairs_path(tmp_path, "demo") == tmp_path / "data" / "pairs.demo.jsonl"


def test_pairs_record_sorts_deduplicates_and_validates():
    now = datetime(2026, 1, 1, 12, 0, 5, tzinfo=UTC)
    assert pairs_record(
        now=now, mode="demo", timeframe="1h", pairs=["ETH/USDT", "BTC/USDT", "ETH/USDT"]
    ) == {
        "ts_ms": 1_767_268_805_000,
        "mode": "demo",
        "timeframe": "1h",
        "pairs": ["BTC/USDT", "ETH/USDT"],
    }
    with pytest.raises(ValueError, match="pair"):
        pairs_record(now=now, mode="demo", timeframe="1h", pairs=["BTC/USDT", "../x"])


def test_journal_appends_one_json_line_per_call(tmp_path):
    path = tmp_path / "data" / "signals.demo.jsonl"
    assert append(path, journal_record()) and append(path, journal_record(reason="rugi → stop"))
    text = path.read_text(encoding="utf-8")
    assert text.endswith("\n")
    first, second = [json.loads(line) for line in text.splitlines()]
    assert first == journal_record() and second["reason"] == "rugi → stop"


def test_journal_survives_a_broken_directory(tmp_path):
    (tmp_path / "data").write_text("ini file, bukan folder")
    assert append(tmp_path / "data" / "signals.demo.jsonl", journal_record()) is False
