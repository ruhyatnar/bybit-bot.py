from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from bot_core.config import TIMEFRAME_SECONDS, parse_config
from bot_core.state import chart_path, pairs_path
from bot_engine import strategy as strategy_mod
from bot_engine.guard import TradingGuard
from bot_engine.strategy import CHART_CANDLES, CHART_WRITE_INTERVAL_S, GuardedSpotStrategy

EXAMPLE = (Path(__file__).resolve().parent.parent / "config" / "bot.example.toml").read_text(
    encoding="utf-8"
)


@dataclass
class FakeTrade:
    pair: str
    is_open: bool = True
    amount: float = 1.0
    open_rate: float = 100.0
    close_rate: float | None = None
    close_profit_abs: float | None = None

    def calc_profit(self, rate: float) -> float:
        return self.amount * (rate - self.open_rate)


class FakeDP:
    def __init__(
        self,
        whitelist: list[str],
        prices: dict[str, float] | None = None,
        ticker_error: Exception | None = None,
    ) -> None:
        self._whitelist = whitelist
        self._prices = prices or {}
        self._ticker_error = ticker_error
        self.ticker_calls: list[str] = []
        self.messages: list[str] = []
        self._exchange: Any = None

    def current_whitelist(self) -> list[str]:
        return list(self._whitelist)

    def ticker(self, pair: str) -> dict[str, float]:
        self.ticker_calls.append(pair)
        if self._ticker_error is not None:
            raise self._ticker_error
        return {"last": self._prices[pair]}

    def get_analyzed_dataframe(self, pair: str, timeframe: str) -> tuple[pd.DataFrame, datetime]:
        return pd.DataFrame({"close": [100.0]}), datetime(2026, 12, 29, 12, 0, tzinfo=UTC)

    def send_msg(self, msg: str, *, always_send: bool = False) -> None:
        self.messages.append(msg)


def make_df(start: datetime, count: int, base_price: float = 100.0) -> pd.DataFrame:
    dates = [start + timedelta(hours=i) for i in range(count)]
    return pd.DataFrame(
        {
            "date": pd.to_datetime(dates, utc=True),
            "open": [base_price + i for i in range(count)],
            "high": [base_price + i + 2.0 for i in range(count)],
            "low": [base_price + i - 2.0 for i in range(count)],
            "close": [base_price + i + 0.5 for i in range(count)],
            "ema_fast": [base_price + i + 0.1 for i in range(count)],
            "ema_slow": [base_price + i - 0.1 for i in range(count)],
        }
    )


def make_strategy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    whitelist: list[str] | None = None,
    prices: dict[str, float] | None = None,
    trades: list[FakeTrade] | None = None,
    trading: bool = True,
) -> tuple[GuardedSpotStrategy, FakeDP, list[FakeTrade]]:
    cfg = parse_config(EXAMPLE)
    strat = object.__new__(GuardedSpotStrategy)
    strat.bot_cfg = cfg
    strat.guard = TradingGuard(cfg)
    strat.tax_in_fee = True
    strat.trading = trading
    strat.exchange_orders = False
    strat.timeframe = "1h"
    strat._chart_file = chart_path(tmp_path, cfg.mode)
    strat._pairs_file = pairs_path(tmp_path, cfg.mode)
    strat._pairs_journaled = None
    strat._kill_sent = False
    strat._charts = {}
    strat._chart_written = None
    strat._chart_written_at = None

    dp = FakeDP(whitelist if whitelist is not None else [cfg.pair], prices=prices)
    strat.dp = dp
    trade_list = trades if trades is not None else []

    def fake_get_trades_proxy(*, is_open: bool | None = None) -> list[FakeTrade]:
        if is_open is None:
            return list(trade_list)
        return [t for t in trade_list if t.is_open is is_open]

    monkeypatch.setattr(strategy_mod.Trade, "get_trades_proxy", fake_get_trades_proxy)
    return strat, dp, trade_list


def freeze_clock(monkeypatch: pytest.MonkeyPatch, initial: datetime) -> list[datetime]:
    """Jam palsu untuk `bot_engine.strategy.datetime` agar throttle terukur pasti."""
    box = [initial]

    class FakeDateTime(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> FakeDateTime:
            return cls.fromtimestamp(box[0].timestamp(), tz=tz)

    monkeypatch.setattr(strategy_mod, "datetime", FakeDateTime)
    return box


def read_chart(strat: GuardedSpotStrategy) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(strat._chart_file.read_text(encoding="utf-8"))
    return data


def test_same_bucket_updates_close_high_low_and_payload_schema(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    t0 = datetime(2026, 12, 29, 12, 0, 10, tzinfo=UTC)
    clock = freeze_clock(monkeypatch, t0)
    strat, dp, _ = make_strategy(tmp_path, monkeypatch)

    df = make_df(datetime(2026, 12, 29, 10, 0, tzinfo=UTC), count=3, base_price=100.0)
    strat._publish_chart("BTC/USDT", df)
    initial = read_chart(strat)
    assert set(initial.keys()) == {"pair", "candles", "lines", "updated_at"}
    assert initial["pair"] == "BTC/USDT"
    assert initial["lines"] == ["EMA cepat", "EMA lambat"]
    assert initial["updated_at"] == pytest.approx(t0.timestamp())
    orig_last = list(initial["candles"][-1])

    # Harga naik melewati high lama -> high & close ikut naik, open & garis tetap.
    t1 = t0 + timedelta(seconds=CHART_WRITE_INTERVAL_S + 1)
    clock[0] = t1
    strat._tick(t1, {"BTC/USDT": 110.0})
    after_high = read_chart(strat)
    assert len(after_high["candles"]) == 3
    assert after_high["candles"][-1] == [
        orig_last[0],
        orig_last[1],
        110.0,
        orig_last[3],
        110.0,
        orig_last[5],
        orig_last[6],
    ]
    assert after_high["updated_at"] == pytest.approx(t1.timestamp())

    # Harga turun di bawah low lama -> low & close turun, high tetap 110.0.
    t2 = t1 + timedelta(seconds=CHART_WRITE_INTERVAL_S + 1)
    clock[0] = t2
    strat._tick(t2, {"BTC/USDT": 95.0})
    after_low = read_chart(strat)
    assert after_low["candles"][-1] == [
        orig_last[0],
        orig_last[1],
        110.0,
        95.0,
        95.0,
        orig_last[5],
        orig_last[6],
    ]

    # Harga di antara low dan high -> hanya close yang berubah.
    t3 = t2 + timedelta(seconds=CHART_WRITE_INTERVAL_S + 1)
    clock[0] = t3
    strat._tick(t3, {"BTC/USDT": 103.0})
    after_mid = read_chart(strat)
    assert after_mid["candles"][-1][1:5] == [orig_last[1], 110.0, 95.0, 103.0]
    assert dp.ticker_calls == []
    assert not strat._chart_file.with_suffix(".tmp").exists()


def test_new_bucket_appends_candle_and_caps_at_chart_candles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    interval = TIMEFRAME_SECONDS["1h"]
    start = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
    clock = freeze_clock(monkeypatch, start + timedelta(hours=CHART_CANDLES - 1, seconds=5))
    strat, _, _ = make_strategy(tmp_path, monkeypatch)

    df = make_df(start, count=CHART_CANDLES + 10, base_price=100.0)
    strat._publish_chart("BTC/USDT", df)
    before = read_chart(strat)
    assert len(before["candles"]) == CHART_CANDLES
    prev_last = before["candles"][-1]
    expected_bucket = prev_last[0] + interval

    # Masuk bucket baru: tambah lilin berjalan dan buang yang paling lama.
    t_new = datetime.fromtimestamp(expected_bucket + 30, tz=UTC)
    clock[0] = t_new
    strat._tick(t_new, {"BTC/USDT": 750.0})
    after = read_chart(strat)
    assert len(after["candles"]) == CHART_CANDLES
    assert after["candles"][0][0] == before["candles"][1][0]
    assert after["candles"][-1] == [
        expected_bucket,
        750.0,
        750.0,
        750.0,
        750.0,
        prev_last[5],
        prev_last[6],
    ]

    # Timestamp lebih lama dari lilin terakhir diabaikan.
    t_old = datetime.fromtimestamp(expected_bucket - 60, tz=UTC)
    clock[0] = t_old
    strat._tick(t_old, {"BTC/USDT": 1.0})
    assert strat._charts["BTC/USDT"]["candles"][-1][0] == expected_bucket
    assert strat._charts["BTC/USDT"]["candles"][-1][4] == 750.0


def test_publish_chart_preserves_newer_live_candle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    interval = TIMEFRAME_SECONDS["1h"]
    start = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
    clock = freeze_clock(monkeypatch, start + timedelta(hours=CHART_CANDLES - 1, seconds=5))
    strat, _, _ = make_strategy(tmp_path, monkeypatch)

    df = make_df(start, count=CHART_CANDLES, base_price=100.0)
    strat._publish_chart("BTC/USDT", df)
    closed_before = read_chart(strat)["candles"]
    expected_bucket = closed_before[-1][0] + interval

    # Masuk bucket baru dan gerakkan harga agar open, high, low, close berbeda.
    t1 = datetime.fromtimestamp(expected_bucket + 10, tz=UTC)
    clock[0] = t1
    strat._tick(t1, {"BTC/USDT": 750.0})
    t2 = t1 + timedelta(seconds=CHART_WRITE_INTERVAL_S + 1)
    clock[0] = t2
    strat._tick(t2, {"BTC/USDT": 760.0})
    t3 = t2 + timedelta(seconds=CHART_WRITE_INTERVAL_S + 1)
    clock[0] = t3
    strat._tick(t3, {"BTC/USDT": 740.0})
    t4 = t3 + timedelta(seconds=CHART_WRITE_INTERVAL_S + 1)
    clock[0] = t4
    strat._tick(t4, {"BTC/USDT": 755.0})

    # Analisis ulang yang masih berakhir di lilin tutup lama tidak membuang lilin berjalan.
    df_refreshed = df.copy()
    df_refreshed.loc[df_refreshed.index[-1], "ema_fast"] = 999.0
    df_refreshed.loc[df_refreshed.index[-1], "ema_slow"] = 888.0
    strat._publish_chart("BTC/USDT", df_refreshed)
    after = read_chart(strat)
    assert len(after["candles"]) == CHART_CANDLES
    assert after["candles"][0][0] == closed_before[1][0]
    assert after["candles"][-2][0] == closed_before[-1][0]
    assert after["candles"][-2][5:] == [999.0, 888.0]
    assert after["candles"][-1] == [expected_bucket, 750.0, 760.0, 740.0, 755.0, 999.0, 888.0]

    # Saat lilin tutup untuk bucket tersebut akhirnya tersedia, data tutup menggantikan lilin live.
    df_next = make_df(start, count=CHART_CANDLES + 1, base_price=100.0)
    strat._publish_chart("BTC/USDT", df_next)
    final = read_chart(strat)["candles"]
    assert len(final) == CHART_CANDLES
    assert final[-1][0] == expected_bucket
    assert final[-1][4] == float(df_next["close"].iloc[-1])


def test_throttle_interval_pair_change_and_publish_force(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    t0 = datetime(2026, 12, 29, 12, 1, 10, tzinfo=UTC)
    clock = freeze_clock(monkeypatch, t0)
    writes: list[dict[str, Any]] = []
    real_write = strategy_mod.write_json

    def spy_write(path: Path, data: Any) -> None:
        writes.append(json.loads(json.dumps(data)))
        real_write(path, data)

    monkeypatch.setattr(strategy_mod, "write_json", spy_write)

    strat, dp, trades = make_strategy(
        tmp_path,
        monkeypatch,
        whitelist=["ETH/USDT", "BTC/USDT"],
        prices={"BTC/USDT": 100.0, "ETH/USDT": 20.0},
    )
    df_btc = make_df(datetime(2026, 12, 29, 10, 0, tzinfo=UTC), count=3, base_price=100.0)
    df_eth = make_df(datetime(2026, 12, 29, 10, 0, tzinfo=UTC), count=3, base_price=20.0)

    # BTC adalah pair config sehingga diprioritaskan di atas ETH di whitelist.
    strat._publish_chart("BTC/USDT", df_btc)
    assert len(writes) == 1
    assert writes[-1]["pair"] == "BTC/USDT"

    # _publish_chart untuk pair non-aktif tidak memaksa tulis ulang pair aktif.
    strat._publish_chart("ETH/USDT", df_eth)
    assert len(writes) == 1

    # Perubahan harga dalam interval throttle tidak langsung menulis ke disk.
    t1 = t0 + timedelta(seconds=CHART_WRITE_INTERVAL_S - 1)
    clock[0] = t1
    strat._tick(t1, {"BTC/USDT": 108.0})
    assert len(writes) == 1
    assert strat._charts["BTC/USDT"]["candles"][-1][4] == 108.0

    # Setelah interval lewat, perubahan yang tertahan ditulis walau harga sama.
    t2 = t0 + timedelta(seconds=CHART_WRITE_INTERVAL_S)
    clock[0] = t2
    strat._tick(t2, {"BTC/USDT": 108.0})
    assert len(writes) == 2
    assert writes[-1]["candles"][-1][4] == 108.0

    # Interval lewat tanpa perubahan isi: tidak menulis ulang.
    t3 = t2 + timedelta(seconds=CHART_WRITE_INTERVAL_S + 2)
    clock[0] = t3
    strat._tick(t3, {"BTC/USDT": 108.0})
    assert len(writes) == 2

    # Pair aktif berubah (posisi ETH dibuka) -> tulis langsung tanpa menunggu throttle.
    t4 = t2 + timedelta(seconds=1)
    clock[0] = t4
    trades.append(FakeTrade(pair="ETH/USDT", open_rate=20.0))
    dp._prices["ETH/USDT"] = 25.0
    strat._tick(t4)
    assert len(writes) == 3
    assert writes[-1]["pair"] == "ETH/USDT"
    assert writes[-1]["candles"][-1][4] == 25.0

    # _publish_chart untuk pair aktif langsung menulis walau baru 1 detik sejak tulisan terakhir.
    t5 = t4 + timedelta(seconds=1)
    clock[0] = t5
    strat._publish_chart("ETH/USDT", df_eth)
    assert len(writes) == 4
    assert writes[-1]["pair"] == "ETH/USDT"
    assert writes[-1]["candles"][-1][4] == float(df_eth["close"].iloc[-1])

    # Jam mundur (mis. koreksi NTP) tidak membekukan penulisan berikutnya.
    t_back = t5 - timedelta(seconds=30)
    clock[0] = t_back
    strat._tick(t_back, {"ETH/USDT": 27.0})
    assert len(writes) == 5
    assert writes[-1]["updated_at"] == pytest.approx(t_back.timestamp())


def test_reuses_price_without_redundant_ticker_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    t0 = datetime(2026, 12, 29, 12, 0, 10, tzinfo=UTC)
    clock = freeze_clock(monkeypatch, t0)
    strat, dp, _ = make_strategy(
        tmp_path,
        monkeypatch,
        whitelist=["ETH/USDT"],
        prices={"ETH/USDT": 30.0},
        trades=[FakeTrade(pair="ETH/USDT", open_rate=25.0)],
    )
    strat._publish_chart(
        "ETH/USDT", make_df(datetime(2026, 12, 29, 10, 0, tzinfo=UTC), count=3, base_price=25.0)
    )
    dp.ticker_calls.clear()

    # bot_loop_start: ticker ETH dipanggil sekali untuk risiko dan grafik sekaligus.
    t1 = t0 + timedelta(seconds=CHART_WRITE_INTERVAL_S + 1)
    clock[0] = t1
    strat.bot_loop_start(t1)
    assert dp.ticker_calls == ["ETH/USDT"]
    assert read_chart(strat)["candles"][-1][4] == 30.0

    # rates sudah tersedia: tidak memanggil ticker lagi.
    t2 = t1 + timedelta(seconds=CHART_WRITE_INTERVAL_S + 1)
    clock[0] = t2
    strat._tick(t2, {"ETH/USDT": 32.0})
    assert dp.ticker_calls == ["ETH/USDT"]
    assert read_chart(strat)["candles"][-1][4] == 32.0


def test_errors_are_caught_logged_and_do_not_break_trading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    t0 = datetime(2026, 12, 29, 12, 0, 10, tzinfo=UTC)
    clock = freeze_clock(monkeypatch, t0)
    strat, dp, _ = make_strategy(tmp_path, monkeypatch, prices={"BTC/USDT": 105.0})
    df = make_df(datetime(2026, 12, 29, 10, 0, tzinfo=UTC), count=3, base_price=100.0)
    strat._publish_chart("BTC/USDT", df)
    saved_snapshot = strat._chart_written
    saved_at = strat._chart_written_at

    # 1) write_json gagal: error tertangkap, snapshot tidak maju sehingga retry berhasil.
    def fail_write(*args: Any, **kwargs: Any) -> None:
        raise OSError("disk penuh")

    monkeypatch.setattr(strategy_mod, "write_json", fail_write)
    t1 = t0 + timedelta(seconds=CHART_WRITE_INTERVAL_S + 1)
    clock[0] = t1
    with caplog.at_level(logging.ERROR, logger="bot.strategy"):
        strat.bot_loop_start(t1)
    assert strat.guard.ready is True
    assert strat._chart_written == saved_snapshot
    assert strat._chart_written_at == saved_at
    assert "gagal ditulis" in caplog.text

    # 2) Ticker gagal saat tidak ada posisi terbuka: error tertangkap, guard tetap siap.
    dp._ticker_error = RuntimeError("jaringan putus")
    caplog.clear()
    with caplog.at_level(logging.ERROR, logger="bot.strategy"):
        strat.bot_loop_start(t1 + timedelta(seconds=1))
    assert strat.guard.ready is True
    assert "Harga live untuk lilin berjalan gagal diambil" in caplog.text

    # 3) Whitelist gagal: error tertangkap, guard tetap siap.
    def fail_whitelist() -> list[str]:
        raise RuntimeError("whitelist rusak")

    monkeypatch.setattr(dp, "current_whitelist", fail_whitelist)
    caplog.clear()
    with caplog.at_level(logging.ERROR, logger="bot.strategy"):
        strat.bot_loop_start(t1 + timedelta(seconds=2))
    assert strat.guard.ready is True
    assert "Lilin berjalan untuk dashboard gagal diperbarui" in caplog.text


def test_ignores_invalid_price_empty_candles_and_backtest_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    t0 = datetime(2026, 12, 29, 12, 0, 10, tzinfo=UTC)
    clock = freeze_clock(monkeypatch, t0)
    strat, dp, _ = make_strategy(tmp_path, monkeypatch, prices={"BTC/USDT": 100.0})
    strat._charts["BTC/USDT"] = {"pair": "BTC/USDT", "candles": [], "lines": ["A", "B"]}
    strat._tick(t0, {"BTC/USDT": 100.0})
    assert read_chart(strat)["candles"] == []
    assert dp.ticker_calls == []

    df = make_df(datetime(2026, 12, 29, 10, 0, tzinfo=UTC), count=2, base_price=100.0)
    strat._publish_chart("BTC/USDT", df)
    before = read_chart(strat)["candles"][-1]
    t1 = t0 + timedelta(seconds=CHART_WRITE_INTERVAL_S + 1)
    clock[0] = t1
    for bad in (0.0, -5.0, float("nan"), float("inf")):
        strat._tick(t1, {"BTC/USDT": bad})
    assert read_chart(strat)["candles"][-1] == before

    # Mode backtest tidak menyentuh ticker atau file grafik.
    strat_bt, dp_bt, _ = make_strategy(tmp_path / "bt", monkeypatch, trading=False)
    strat_bt._charts["BTC/USDT"] = {"pair": "BTC/USDT", "candles": [before], "lines": ["A", "B"]}
    strat_bt._tick(t1)
    assert dp_bt.ticker_calls == []
    assert not strat_bt._chart_file.exists()


# --- Order orphan ---


@dataclass
class FakeOrder:
    order_id: str


class FakeExchange:
    def __init__(self, orders: dict[str, list[dict[str, Any]]], error: Exception | None = None):
        self.orders = orders
        self.error = error
        self.calls: list[tuple[str, datetime]] = []

    def fetch_orders(self, pair: str, since: datetime) -> list[dict[str, Any]]:
        self.calls.append((pair, since))
        if self.error is not None:
            raise self.error
        return self.orders.get(pair, [])


def make_orphan_strategy(tmp_path, monkeypatch, exchange, trades):
    strat, dp, _ = make_strategy(
        tmp_path, monkeypatch, whitelist=["BTC/USDT", "ETH/USDT"], trades=trades
    )
    strat.exchange_orders = True
    strat._orphans_file = tmp_path / "data" / "orphans.demo.json"
    strat._orphan_checked_at = None
    strat._orphans_reported = set()
    dp._exchange = exchange
    return strat, dp


def test_orphan_check_reports_unknown_orders_once_and_is_throttled(tmp_path, monkeypatch):
    now = datetime(2026, 12, 30, 2, 0, tzinfo=UTC)
    known = FakeTrade("SOL/USDT", is_open=True)
    known.orders = [FakeOrder("k1")]  # type: ignore[attr-defined]
    known.close_date_utc = None  # type: ignore[attr-defined]
    exchange = FakeExchange(
        {
            "SOL/USDT": [{"id": "k1", "symbol": "SOL/USDT", "status": "closed", "filled": 1}],
            "ETH/USDT": [
                {"id": "x9", "symbol": "ETH/USDT", "side": "buy", "status": "closed", "filled": 0.5}
            ],
        }
    )
    strat, dp = make_orphan_strategy(tmp_path, monkeypatch, exchange, [known])

    strat._check_orphans(now)
    data = json.loads(strat._orphans_file.read_text(encoding="utf-8"))
    assert [o["id"] for o in data["orphans"]] == ["x9"]
    assert sorted(p for p, _ in exchange.calls) == ["BTC/USDT", "ETH/USDT", "SOL/USDT"]
    assert all(since == now - strategy_mod.ORPHAN_LOOKBACK for _, since in exchange.calls)
    assert len(dp.messages) == 1 and "x9" in dp.messages[0]

    # Dalam 5 menit tidak memanggil bursa lagi; setelahnya memeriksa ulang tanpa pesan ganda.
    strat._check_orphans(now + timedelta(seconds=60))
    assert len(exchange.calls) == 3
    strat._check_orphans(now + timedelta(seconds=strategy_mod.ORPHAN_CHECK_INTERVAL_S))
    assert len(exchange.calls) == 6
    assert len(dp.messages) == 1


def test_orphan_check_error_never_blocks_trading(tmp_path, monkeypatch, caplog):
    now = datetime(2026, 12, 30, 2, 0, tzinfo=UTC)
    strat, _ = make_orphan_strategy(
        tmp_path, monkeypatch, FakeExchange({}, error=RuntimeError("bursa putus")), []
    )
    with caplog.at_level(logging.ERROR):
        strat.bot_loop_start(now)
    assert strat.guard.ready is True
    assert "order orphan gagal" in caplog.text
    assert not strat._orphans_file.exists()
