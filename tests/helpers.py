"""Data dan proyek sementara untuk tes."""

from __future__ import annotations

import shutil
import sqlite3
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = (ROOT / "config" / "bot.example.toml").read_text(encoding="utf-8")
HOUR = 3_600_000


def random_walk(n: int = 3000, seed: int = 7, end_ms: int | None = None) -> pd.DataFrame:
    """Lilin acak. `end_ms` = waktu buka lilin terakhir."""
    rng = np.random.default_rng(seed)
    close = 50_000 * np.exp(np.cumsum(rng.normal(0, 0.006, n)))
    open_ = np.concatenate([[close[0]], close[:-1]])
    high = np.maximum(open_, close) * (1 + rng.uniform(0, 0.002, n))
    low = np.minimum(open_, close) * (1 - rng.uniform(0, 0.002, n))
    start = 1_700_000_000_000 // HOUR * HOUR if end_ms is None else end_ms - (n - 1) * HOUR
    data = {"open": open_, "high": high, "low": low, "close": close}
    df = pd.DataFrame(
        {"ts": start + np.arange(n) * HOUR, **{k: v.round(1) for k, v in data.items()}}
    )
    df["volume"] = rng.uniform(1, 10, n).round(3)
    return df


def make_project(path: Path, config: str = EXAMPLE, env: str = "") -> Path:
    """Salinan proyek minimal dengan konfigurasi dan .env sendiri."""
    (path / "config").mkdir(parents=True)
    (path / "data").mkdir()
    shutil.copy(ROOT / "config" / "bot.example.toml", path / "config")
    (path / "config" / "bot.toml").write_text(config, encoding="utf-8")
    (path / ".env").write_text(env, encoding="utf-8")
    shutil.copytree(ROOT / "user_data" / "strategies", path / "user_data" / "strategies")
    return path


def add_trades(db: Path, closed: Sequence[tuple] = (), opened: Sequence[tuple] = ()) -> None:
    """Tabel `trades` seperti milik Freqtrade, hanya kolom yang dibaca dashboard dan pengawas.

    closed: (buka, tutup, jumlah, harga beli, harga jual, alasan, laba); opened: (buka, jumlah,
    harga beli, stop).
    """
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE IF NOT EXISTS trades (is_open, pair, open_date, close_date, amount, "
        "open_rate, close_rate, exit_reason, close_profit_abs, stop_loss)"
    )
    con.executemany(
        "INSERT INTO trades VALUES (0, 'BTC/USDT', ?, ?, ?, ?, ?, ?, ?, NULL)", list(closed)
    )
    con.executemany(
        "INSERT INTO trades VALUES (1, 'BTC/USDT', ?, NULL, ?, ?, NULL, NULL, NULL, ?)",
        list(opened),
    )
    con.commit()
    con.close()


def candles_ending_in_buy_signal(now_ms: int) -> list[tuple]:
    """Turun lama, naik tajam, dan berhenti tepat saat EMA memotong ke atas.

    Baris terakhir adalah lilin yang masih berjalan; sinyal ada di lilin tutup sebelumnya.
    """
    from bot_core.config import parse_config
    from bot_core.signals import add_signals

    down = 60_000 - np.arange(500) * 20.0
    close = np.concatenate([down, down[-1] + np.arange(1, 60) * 150.0])
    open_ = np.concatenate([[close[0]], close[:-1]])
    df = pd.DataFrame({"open": open_, "close": close})
    df["high"] = df[["open", "close"]].max(axis=1) + 5
    df["low"] = df[["open", "close"]].min(axis=1) - 5
    cross = add_signals(df, parse_config(EXAMPLE).strategy)["cross_up"]
    df = df.iloc[: int(cross.to_numpy().argmax()) + 2]
    first = now_ms // HOUR * HOUR - (len(df) - 1) * HOUR
    return [
        (first + i * HOUR, r.open, r.high, r.low, r.close, 3.0)
        for i, r in enumerate(df.itertuples())
    ]


BREAKOUT = EXAMPLE.replace(
    'strategy_name = "EmaCrossSpot"', 'strategy_name = "BreakoutSpot"'
).replace('timeframe = "1h"', 'timeframe = "4h"')


def candles_ending_in_breakout(now_ms: int, low: float = 40_000.0) -> list[tuple]:
    """Datar 150 lilin 4 jam dengan satu jatuhan ke `low`, lalu tutup di atas harga tertinggi.

    `low` 40.000 menaruh stop lebih dari 15% di bawah harga beli. Baris terakhir adalah lilin yang
    masih berjalan; sinyal ada di lilin tutup sebelumnya.
    """
    bar = 4 * HOUR
    rows = [(50_000.0, 50_005.0, 49_995.0, 50_000.0)] * 150
    rows[-20] = (50_000.0, 50_005.0, low, 50_000.0)
    rows += [(50_000.0, 51_005.0, 49_995.0, 51_000.0), (51_000.0, 51_005.0, 50_995.0, 51_000.0)]
    first = now_ms // bar * bar - (len(rows) - 1) * bar
    return [(first + i * bar, *r, 3.0) for i, r in enumerate(rows)]


RANDOM = EXAMPLE.replace('strategy_name = "EmaCrossSpot"', 'strategy_name = "RandomSpot"')


def candles_in_uptrend(now_ms: int) -> list[tuple]:
    """Naik terus 500 lilin 1 jam: tren masih berlangsung, perpotongan EMA sudah lama lewat."""
    first = now_ms // HOUR * HOUR - 499 * HOUR
    close = [50_000.0 + i * 20 for i in range(500)]
    return [(first + i * HOUR, c - 20, c + 5, c - 25, c, 3.0) for i, c in enumerate(close)]


def scaled(candles: list[tuple], factor: float) -> list[tuple]:
    """Bentuk grafik yang sama di tingkat harga lain."""
    return [
        (t, *(round(x * factor, 1) for x in (o, h, low, c)), v) for t, o, h, low, c, v in candles
    ]


TREND = EXAMPLE.replace('strategy_name = "EmaCrossSpot"', 'strategy_name = "TrendSpot"')
TRENDING = TREND.replace('pair_mode = "static"', 'pair_mode = "trending"')


def candles_flat_with_dip(now_ms: int, low: float = 49_000.0) -> list[tuple]:
    """Datar 500 lilin 1 jam dengan satu jatuhan ke `low` di dalam 10 lilin tutup terakhir.

    Baris terakhir adalah lilin yang masih berjalan; sinyal RandomSpot dibaca dari lilin sebelumnya.
    """
    rows = [(50_000.0, 50_005.0, 49_995.0, 50_000.0)] * 500
    rows[-5] = (50_000.0, 50_005.0, low, 50_000.0)
    first = now_ms // HOUR * HOUR - (len(rows) - 1) * HOUR
    return [(first + i * HOUR, *r, 3.0) for i, r in enumerate(rows)]
