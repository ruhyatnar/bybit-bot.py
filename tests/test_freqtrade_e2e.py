"""Freqtrade + CCXT asli dengan server Bybit tiruan: entry, stop, kill switch, dan penolakan live.

Ini membuktikan alurnya, bukan sambungan ke Bybit sungguhan.
"""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from freqtrade.commands import Arguments
from freqtrade.configuration import Configuration
from freqtrade.enums import RunMode, TradingMode
from freqtrade.exceptions import OperationalException
from freqtrade.freqtradebot import FreqtradeBot
from freqtrade.optimize.backtesting import Backtesting
from freqtrade.persistence import Trade
from freqtrade.plugins.pairlistmanager import PairListManager

import train_example as lab
from bot_core import signals
from bot_core.config import Mode, parse_config
from bot_core.costs import freqtrade_fee
from bot_core.features import FEATURES, HORIZON
from bot_core.journal import read_closed_trades, read_open_trades
from bot_core.model import ModelInfo, SignalModel, model_path, save_model
from bot_core.signals import add_breakout_signals, add_random_signals, add_trend_signals
from bot_core.state import chart_path, db_path, kill_path, load_state, state_path
from bot_engine import cli
from bot_engine.ftconfig import build_config
from fake_bybit import FakeBybit, Market, now_ms
from helpers import (
    BREAKOUT,
    EXAMPLE,
    RANDOM,
    TREND,
    TRENDING,
    candles_ending_in_breakout,
    candles_ending_in_buy_signal,
    candles_flat_with_dip,
    candles_in_uptrend,
    make_project,
    random_walk,
    scaled,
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
        closed = [fake.candles[-2][0] / 1000, *fake.candles[-2][1:5]]
        # Penulisan lilin live dibatasi interval; grafik berakhir di lilin tutup atau lilin live.
        if chart[-1][0] == closed[0]:
            assert chart[-1][:5] == closed
        else:
            assert chart[-2][:5] == closed
            assert chart[-1][4] == fake.price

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


def test_kill_while_bot_is_down_closes_position_on_next_start(root):
    """`bot kill` saat bot mati: posisi tetap di bursa dan di database sampai bot hidup lagi."""
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        first = start_bot(root, fake)
        loop(first, 2)
        (before,) = Trade.get_trades_proxy(is_open=True)
        del first  # bot mati: tidak ada putaran lagi

        assert cli.main(["kill"]) == 0
        assert kill_path(root).exists()
        assert [o["side"] for o in fake.orders] == ["Buy"]

        fake.price *= 0.97  # harga turun selama bot mati; stop tidak dijaga
        again = start_bot(root, fake)
        (open_now,) = Trade.get_trades_proxy(is_open=True)
        assert open_now.id == before.id
        loop(again, 2)
        assert again.strategy.guard.killed
        assert [o["side"] for o in fake.orders] == ["Buy", "Sell"]
        (closed,) = Trade.get_trades_proxy(is_open=False)
        assert closed.id == before.id and closed.exit_reason == "kill_switch"
        assert not Trade.get_trades_proxy(is_open=True)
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


# --- Jurnal sinyal: hanya pengamatan, tidak boleh mengubah keputusan ---


def journal(root: Path) -> list[dict]:
    path = root / "data" / "signals.demo.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def stake_now(bot: FreqtradeBot, price: float, pair: str = "BTC/USDT") -> float:
    return bot.strategy.custom_stake_amount(
        pair, datetime.now(UTC), price, 100.0, 5.0, 1000.0, 1.0, None, "long"
    )


def test_accepted_entry_is_journalled_with_decision_candle(root):
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        bot = start_bot(root, fake)
        loop(bot, 2)
        (line,) = journal(root)
        trade = Trade.get_trades_proxy(is_open=True)[0]
        assert (line["pair"], line["timeframe"], line["mode"]) == ("BTC/USDT", "1h", "demo")
        assert line["allowed"] is True and line["reason"] == ""
        assert line["stake_usdt"] == pytest.approx(trade.stake_amount, rel=0.01)
        assert line["candle_open_ms"] == fake.candles[-2][0]
        assert line["stop"] == pytest.approx(min(c[3] for c in fake.candles[:-1][-10:]))
        assert line["rate"] == pytest.approx(fake.price, rel=0.01)
        assert list(line["features"]) == FEATURES
        closes = [c[4] for c in fake.candles[:-1]]
        assert line["features"]["ret_1"] == pytest.approx(closes[-1] / closes[-2] - 1)
        assert line["shadow_p_up"] is None


@pytest.mark.parametrize("why", ["kill switch aktif", "batas rugi harian tercapai"])
def test_rejected_entry_is_journalled_once_per_candle(root, why):
    """Freqtrade mencoba lagi tiap putaran; keputusan yang sama tidak ditulis berulang."""
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        bot = start_bot(root, fake)
        if why == "kill switch aktif":
            kill_path(root).write_text("x")
        else:
            bot.strategy.guard.risk.day = datetime.now(UTC).date()
            bot.strategy.guard.risk.day_start_equity = 1100.0
        loop(bot, 4)
        assert fake.orders == []
        (line,) = journal(root)
        assert (line["allowed"], line["reason"], line["stake_usdt"]) == (False, why, 0.0)


@pytest.mark.parametrize("broken", ["signal_record", "append", "add_features"])
def test_journal_failure_changes_neither_stake_nor_order(root, monkeypatch, broken):
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        bot = start_bot(root, fake)
        loop(bot, 2)
        Trade.get_trades_proxy(is_open=True)[0].is_open = False  # beri ruang satu posisi lagi
        Trade.commit()
        bot.strategy.guard.tick(datetime.now(UTC), 0.0, 0)
        expected = stake_now(bot, fake.price)
        assert expected > 0

        def boom(*args, **kwargs):
            raise RuntimeError("jurnal rusak")

        monkeypatch.setattr(f"bot_engine.strategy.{broken}", boom)
        bot.strategy._journaled.clear()
        assert stake_now(bot, fake.price) == expected


def test_journal_failure_does_not_block_the_order(root):
    (root / "data" / "signals.demo.jsonl").mkdir()  # tidak bisa ditulis
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        bot = start_bot(root, fake)
        loop(bot, 2)
        assert [o["side"] for o in fake.orders] == ["Buy"]


def pairs_journal(root: Path) -> list[dict]:
    path = root / "data" / "pairs.demo.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def save_shadow_model(root: Path, **change) -> None:
    df = lab.add_label(lab.add_features(lab.synthetic(800)), 0.0)
    booster = lab.fit(df, lab.DEFAULTS | {"n_estimators": 5}).booster_
    info = ModelInfo(FEATURES, HORIZON, "BTCUSDT", "1h", 0.55, 0)
    save_model(booster, replace(info, **change), model_path(root))


def test_whitelist_is_journalled_on_change_and_new_utc_day(root, monkeypatch):
    cfg = use_config(root, TRENDING)
    with trending_exchange() as fake:
        bot = start_trend_bot(root, fake, cfg)
        day1 = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
        bot.strategy.bot_loop_start(day1)
        (first,) = pairs_journal(root)
        assert first == {
            "ts_ms": int(day1.timestamp() * 1000),
            "mode": "demo",
            "timeframe": "1h",
            "pairs": ["BTC/USDT", "DOWNER/USDT", "ETH/USDT"],
        }

        # Urutan berbeda pada hari UTC yang sama tidak menambah baris baru.
        monkeypatch.setattr(
            bot.strategy.dp, "current_whitelist", lambda: ["ETH/USDT", "DOWNER/USDT", "BTC/USDT"]
        )
        bot.strategy.bot_loop_start(day1 + timedelta(minutes=10))
        assert len(pairs_journal(root)) == 1

        # Daftar berubah -> dicatat lagi.
        monkeypatch.setattr(bot.strategy.dp, "current_whitelist", lambda: ["ETH/USDT", "BTC/USDT"])
        t_change = day1 + timedelta(minutes=20)
        bot.strategy.bot_loop_start(t_change)
        rows = pairs_journal(root)
        assert len(rows) == 2 and rows[-1]["pairs"] == ["BTC/USDT", "ETH/USDT"]
        assert rows[-1]["ts_ms"] == int(t_change.timestamp() * 1000)

        # Hari UTC berikutnya dengan daftar sama -> dicatat sekali lagi.
        day2 = day1 + timedelta(days=1)
        bot.strategy.bot_loop_start(day2)
        rows = pairs_journal(root)
        assert len(rows) == 3 and rows[-1]["ts_ms"] == int(day2.timestamp() * 1000)


def test_pairs_journal_failure_does_not_stop_trading(root):
    (root / "data" / "pairs.demo.jsonl").mkdir()  # tidak bisa ditulis
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        bot = start_bot(root, fake)
        loop(bot, 2)
        assert [o["side"] for o in fake.orders] == ["Buy"]


def test_shadow_score_is_logged_and_failure_changes_neither_stake_nor_order(root, monkeypatch):
    save_shadow_model(root)
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        bot = start_bot(root, fake)
        loop(bot, 2)
        (first,) = journal(root)
        df, _ = bot.strategy.dp.get_analyzed_dataframe("BTC/USDT", "1h")
        expected_p = float(SignalModel(model_path(root), CFG).probability(df).iloc[-1])
        assert 0.0 <= first["shadow_p_up"] <= 1.0
        assert first["shadow_p_up"] == pytest.approx(expected_p)

        # Error saat menghitung skor bayangan hanya membuat shadow_p_up null, stake tetap sama.
        Trade.get_trades_proxy(is_open=True)[0].is_open = False
        Trade.commit()
        bot.strategy.guard.tick(datetime.now(UTC), 0.0, 0)
        bot.strategy._journaled.clear()
        expected_stake = stake_now(bot, fake.price)
        assert expected_stake > 0

        def boom(*args, **kwargs):
            raise RuntimeError("skor rusak")

        monkeypatch.setattr(bot.strategy._shadow_model, "probability", boom)
        bot.strategy._journaled.clear()
        assert stake_now(bot, fake.price) == expected_stake
        last = journal(root)[-1]
        assert last["allowed"] is True and last["stake_usdt"] == pytest.approx(expected_stake)
        assert last["shadow_p_up"] is None


def test_shadow_model_load_error_does_not_stop_the_strategy(root, monkeypatch):
    """Error saat mengecek file model (mis. izin ditolak) hanya membuat shadow_p_up null."""

    class BrokenPath:
        name = "lgbm.txt"

        def exists(self):
            raise PermissionError("tidak boleh membaca")

    monkeypatch.setattr("bot_engine.strategy.model_path", lambda _root: BrokenPath())
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        bot = start_bot(root, fake)
        loop(bot, 2)
        assert [o["side"] for o in fake.orders] == ["Buy"]
        (line,) = journal(root)
        assert line["allowed"] is True and line["shadow_p_up"] is None


@pytest.mark.parametrize("mismatched", [False, True])
def test_shadow_score_is_null_and_logged_once_when_model_missing_or_mismatched(
    root, caplog, mismatched
):
    if mismatched:
        save_shadow_model(root, timeframe="4h")
    with (
        caplog.at_level(logging.INFO, logger="bot.strategy"),
        FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake,
    ):
        bot = start_bot(root, fake)
        loop(bot, 3)
        assert [o["side"] for o in fake.orders] == ["Buy"]
        (line,) = journal(root)
        assert line["shadow_p_up"] is None
        bot.strategy._journaled.clear()
        stake_now(bot, fake.price)
    messages = [r.getMessage() for r in caplog.records if "Model bayangan" in r.getMessage()]
    assert len(messages) == 1


def test_shadow_score_is_null_for_other_pair_in_trending_mode(root):
    cfg = use_config(root, TRENDING)
    save_shadow_model(root)
    with trending_exchange() as fake:
        bot = start_trend_bot(root, fake, cfg)
        loop(bot, 2)
        assert [o["symbol"] for o in fake.orders] == ["ETHUSDT"]
        (eth_row,) = journal(root)
        assert eth_row["pair"] == "ETH/USDT" and eth_row["shadow_p_up"] is None

        # Pair yang cocok dengan model (BTC/USDT) tetap mendapat skor bayangan.
        stake_now(bot, fake.price, "BTC/USDT")
        btc_row = journal(root)[-1]
        assert btc_row["pair"] == "BTC/USDT"
        assert 0.0 <= btc_row["shadow_p_up"] <= 1.0


def test_nothing_is_journalled_for_pairs_that_were_never_evaluated(root):
    with FakeBybit(candles_in_uptrend(now_ms())) as fake:  # tidak ada sinyal
        bot = start_bot(root, fake)
        loop(bot, 2)
        assert stake_now(bot, fake.price, "../../x") == 0
        assert stake_now(bot, fake.price, "ETH/USDT") == 0  # tidak ada lilinnya
        assert journal(root) == []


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


def test_lgbm_refuses_shadow_only_model(root):
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        install_model(root, trained_until=0, shadow_only=True)
        with pytest.raises(OperationalException, match="shadow_only"):
            start_bot(root, fake, parse_config(LGBM))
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
    assert not list((root / "data").glob("signals.*"))  # backtest tidak mengisi jurnal
    assert not list((root / "data").glob("pairs.*"))  # backtest tidak mengisi jurnal whitelist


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
        guard = backtest.strategy.guard
    expected = add_random_signals(df, cfg.strategy)
    expected.index = data["date"]
    step = pd.Timedelta(hours=1)
    # Trade acak kalah oleh biaya dan pajak sampai batas rugi total terlewati. Di backtest batas itu
    # hanya dicatat, jadi run berjalan sampai lilin terakhir tanpa exit kill_switch.
    assert len(trades) > 10
    assert guard.would_kill_at is not None and not guard.killed
    assert "kill_switch" not in set(trades["exit_reason"])
    assert all(expected.loc[t - step, "cross_up"] for t in trades["open_date"])
    by_signal = trades[trades["exit_reason"] == "exit_signal"]
    assert len(by_signal) > 0
    assert all(expected.loc[t - step, "cross_down"] for t in by_signal["close_date"])


# --- Banyak pasar: harga selalu dari pair milik trade ---


def flat_market(price: float, **change) -> Market:
    """Pasar datar 500 lilin 1 jam di harga `price`."""
    start = now_ms() // 3_600_000 * 3_600_000 - 499 * 3_600_000
    rows = [(start + i * 3_600_000, price, price, price, price, 3.0) for i in range(500)]
    return Market(rows, **change)


def open_trade(pair: str, open_rate: float, amount: float) -> Trade:
    trade = Trade(
        pair=pair,
        exchange="bybit",
        open_rate=open_rate,
        amount=amount,
        stake_amount=open_rate * amount,
        fee_open=0.001,
        fee_close=0.001,
        is_open=True,
        is_short=False,
        leverage=1.0,
        trading_mode=TradingMode.SPOT,
        open_date=datetime.now(UTC),
    )
    Trade.session.add(trade)
    Trade.commit()
    return trade


def test_open_position_is_valued_at_the_price_of_its_own_pair(root):
    others = {"ETHUSDT": flat_market(3000.0)}
    with FakeBybit(candles_ending_in_buy_signal(now_ms()), others=others) as fake:
        bot = start_bot(root, fake)
        trade = open_trade("ETH/USDT", 3000.0, 0.1)
        bot.strategy.bot_loop_start(datetime.now(UTC))
        expected = trade.calc_profit(3000.0) - 0.1 * 3000.0 * 0.01
        assert bot.strategy.guard.state.pnl == pytest.approx(expected)


def test_rate_from_custom_exit_applies_only_to_that_trades_pair(root):
    others = {"ETHUSDT": flat_market(3000.0)}
    with FakeBybit(candles_ending_in_buy_signal(now_ms()), others=others) as fake:
        bot = start_bot(root, fake)
        eth = open_trade("ETH/USDT", 3000.0, 0.1)
        btc = open_trade("BTC/USDT", fake.price, 0.001)
        bot.strategy.custom_exit("ETH/USDT", eth, datetime.now(UTC), 2900.0, 0.0)
        expected = eth.calc_profit(2900.0) - 0.1 * 2900.0 * 0.01
        expected += btc.calc_profit(fake.price) - 0.001 * fake.price * 0.01
        assert bot.strategy.guard.state.pnl == pytest.approx(expected)


def test_entry_is_refused_when_a_position_is_already_open(root):
    """Dua sinyal dalam satu putaran: hitungan posisi dari tick sudah basi, jadi dihitung ulang."""
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        bot = start_bot(root, fake)
        loop(bot)
        Trade.get_trades_proxy(is_open=True)[0].is_open = False
        Trade.commit()
        bot.strategy.bot_loop_start(datetime.now(UTC))

        def stake() -> float:
            return bot.strategy.custom_stake_amount(
                "BTC/USDT", datetime.now(UTC), fake.price, 10.0, 5.0, 1000.0, 1.0, None, "long"
            )

        assert stake() > 0
        open_trade("ETH/USDT", 3000.0, 0.1)  # posisi muncul sesudah tick
        assert stake() == 0


# --- TrendSpot: beli selama tren naik ---


def use_config(root: Path, text: str):
    (root / "config" / "bot.toml").write_text(text, encoding="utf-8")
    return parse_config(text)


def start_trend_bot(root: Path, fake: FakeBybit, cfg) -> FreqtradeBot:
    bot = start_bot(root, fake, cfg)
    bot.strategy.ignore_buying_expired_candle_after = 0  # tes berjalan di menit berapa pun
    return bot


def test_trend_buys_an_uptrend_that_crossed_long_ago(root):
    candles = candles_in_uptrend(now_ms())
    with FakeBybit(candles) as fake:
        loop(start_bot(root, fake), 2)
        assert fake.orders == []  # EmaCrossSpot menunggu perpotongan baru
    cfg = use_config(root, TREND)
    with FakeBybit(candles) as fake:
        bot = start_bot(root, fake, cfg)
        assert bot.strategy.ignore_buying_expired_candle_after == 900
        assert bot.strategy.timeframe == "1h"
        bot.strategy.ignore_buying_expired_candle_after = 0
        loop(bot, 2)
        assert [o["side"] for o in fake.orders] == ["Buy"]
        trade = Trade.get_trades_proxy(is_open=True)[0]
        stop = min(c[3] for c in candles[:-1][-10:])
        per_unit = fake.price - stop + fake.price * (0.002 + 0.01)
        assert trade.amount * per_unit == pytest.approx(5.0, rel=0.01)
        assert trade.stop_loss == pytest.approx(stop, rel=1e-3)
        chart = json.loads(chart_path(root, "demo").read_text())
        assert (chart["pair"], chart["lines"]) == ("BTC/USDT", ["EMA cepat", "EMA lambat"])


def test_trend_skips_a_signal_older_than_15_minutes(root):
    cfg = use_config(root, TREND)
    with FakeBybit(candles_in_uptrend(now_ms())) as fake:
        strategy = start_bot(root, fake, cfg).strategy
        opened = pd.Timestamp("2026-01-01T00:00Z").to_pydatetime()
        closed = opened + timedelta(hours=1)
        for late, expired in ((600, False), (1200, True)):
            now = closed + timedelta(seconds=late)
            assert strategy.ignore_expired_candle(opened, now, 3_600, True) is expired


def test_trend_backtest_trades_the_signals_from_bot_core(root):
    cfg = use_config(root, TREND)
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
        trades = backtest.all_bt_content["TrendSpot"]["results"]
    expected = add_trend_signals(df, cfg.strategy)
    expected.index = data["date"]
    step = pd.Timedelta(hours=1)
    assert len(trades) > 3
    assert all(expected.loc[t - step, "cross_up"] for t in trades["open_date"])
    by_signal = trades[trades["exit_reason"] == "exit_signal"]
    assert len(by_signal) > 0
    assert all(expected.loc[t - step, "cross_down"] for t in by_signal["close_date"])


def test_entry_is_refused_for_a_pair_name_that_could_escape_a_path(root, monkeypatch):
    with FakeBybit(candles_ending_in_buy_signal(now_ms())) as fake:
        bot = start_bot(root, fake)
        loop(bot)
        Trade.get_trades_proxy(is_open=True)[0].is_open = False
        Trade.commit()
        bot.strategy.bot_loop_start(datetime.now(UTC))
        good = bot.strategy.dp.get_analyzed_dataframe("BTC/USDT", "1h")
        monkeypatch.setattr(bot.strategy.dp, "get_analyzed_dataframe", lambda *a: good)

        def stake(pair: str) -> float:
            return bot.strategy.custom_stake_amount(
                pair, datetime.now(UTC), fake.price, 10.0, 5.0, 1000.0, 1.0, None, "long"
            )

        assert stake("BTC/USDT") > 0
        assert stake("../x/USDT") == 0


# --- Pair trending: banyak pasar, tetap satu posisi ---


def trending_exchange() -> FakeBybit:
    """BTC (+3%) dan ETH (+5%) sama-sama memberi sinyal; yang lain harus tersaring."""
    now = now_ms()
    btc = candles_ending_in_buy_signal(now)
    other = scaled(btc, 1 / 20)
    rejected = {
        "USDCUSDT": {},  # stablecoin
        "BTC3LUSDT": {},  # token leverage
        "AAPLXUSDT": {"symbol_type": "xstocks"},  # saham bertoken
        "NEWUSDT": {"days": 10},
        "WIDEUSDT": {"spread": 0.01},
        "DOWNERUSDT": {"change": -0.02},
        "PUMPUSDT": {"change": 0.40},
        "THINUSDT": {"turnover": 5e6},
    }
    others = {name: Market(other, **{"change": 0.10} | kw) for name, kw in rejected.items()}
    others["ETHUSDT"] = Market(other, change=0.05)
    return FakeBybit(btc, others=others)


def test_trending_two_signals_make_one_order_for_the_top_gainer(root):
    cfg = use_config(root, TRENDING)
    with trending_exchange() as fake:
        bot = start_trend_bot(root, fake, cfg)
        # Urut menurut kenaikan harian. DOWNER (-2%) ikut: filter tak lagi membuang yang turun.
        assert bot.pairlists.whitelist == ["ETH/USDT", "BTC/USDT", "DOWNER/USDT"]
        loop(bot)
        for pair in ("ETH/USDT", "BTC/USDT"):
            df, _ = bot.dataprovider.get_analyzed_dataframe(pair, "1h")
            assert df["enter_long"].iloc[-1] == 1
        loop(bot, 2)
        assert [(o["side"], o["symbol"]) for o in fake.orders] == [("Buy", "ETHUSDT")]

        eth = fake.markets["ETHUSDT"]
        trade = Trade.get_trades_proxy(is_open=True)[0]
        stop = min(c[3] for c in eth.candles[:-1][-10:])
        per_unit = eth.price - stop + eth.price * (0.002 + 0.01)
        assert trade.amount * per_unit == pytest.approx(5.0, rel=0.01)
        assert trade.stop_loss == pytest.approx(stop, rel=1e-3)

        state = load_state(state_path(root, "demo"))
        expected = trade.calc_profit(eth.price) - trade.amount * eth.price * 0.01
        assert state.pnl == pytest.approx(expected) and not state.killed
        chart = json.loads(chart_path(root, "demo").read_text())
        assert chart["pair"] == "ETH/USDT"
        assert chart["candles"][-1][4] == eth.price
        assert fake.unknown == []


def test_held_pair_that_left_the_trending_list_still_gets_its_exit(root):
    cfg = use_config(root, TRENDING)
    with trending_exchange() as fake:
        bot = start_trend_bot(root, fake, cfg)
        loop(bot, 2)
        assert [o["symbol"] for o in fake.orders] == ["ETHUSDT"]

        # Semua pasar di atas batas 25%: keluar dari daftar, kecuali posisi yang sedang dipegang.
        eth = fake.markets["ETHUSDT"]
        for market in fake.markets.values():
            market.change = 0.30
        PairListManager._get_cached_tickers.cache.clear()
        bot.pairlists._pairlist_handlers[0]._pair_cache.clear()
        loop(bot, 2)
        assert bot.active_pair_whitelist == ["ETH/USDT"]  # hanya karena posisinya masih ada
        assert len(fake.orders) == 1

        # Lilin tutup terakhir jatuh ke bawah EMA lambat: sinyal keluar, bukan stop.
        t, o, h, _, _, v = eth.candles[-2]
        low = min(c[3] for c in eth.candles) * 0.99
        eth.candles[-2] = (t, o, h, low, low, v)
        again = start_trend_bot(root, fake, cfg)
        loop(again, 2)
        assert [(o["side"], o["symbol"]) for o in fake.orders] == [
            ("Buy", "ETHUSDT"),
            ("Sell", "ETHUSDT"),
        ]
        assert Trade.get_trades_proxy(is_open=False)[0].exit_reason == "exit_signal"
