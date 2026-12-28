"""Indikator dan sinyal. Dipakai bersama oleh strategi Freqtrade dan backtest sederhana."""

from __future__ import annotations

from collections.abc import Iterable

import numpy as np
import pandas as pd

from .config import StrategyConfig


def ema(values: pd.Series, period: int) -> pd.Series:
    """Exponential moving average; nilai pertama sama dengan harga pertama."""
    return values.ewm(span=period, adjust=False).mean()


def add_signals(df: pd.DataFrame, cfg: StrategyConfig) -> pd.DataFrame:
    """Tambahkan ema_fast, ema_slow, stop_low, cross_up, cross_down.

    Semua kolom di baris ke-i hanya memakai lilin sampai baris ke-i (yang sudah tutup).
    """
    df = df.copy()
    df["ema_fast"] = ema(df["close"], cfg.ema_fast)
    df["ema_slow"] = ema(df["close"], cfg.ema_slow)
    df["stop_low"] = df["low"].rolling(cfg.stop_lookback).min()
    above = df["ema_fast"] > df["ema_slow"]
    below = df["ema_fast"] < df["ema_slow"]
    prev_not_above = df["ema_fast"].shift(1) <= df["ema_slow"].shift(1)
    prev_not_below = df["ema_fast"].shift(1) >= df["ema_slow"].shift(1)
    warm = pd.Series(range(len(df)), index=df.index) >= cfg.ema_slow + 1
    df["cross_up"] = above & prev_not_above & warm
    df["cross_down"] = below & prev_not_below & warm
    return df


def add_trend_signals(df: pd.DataFrame, cfg: StrategyConfig) -> pd.DataFrame:
    """TrendSpot: beli SELAMA tutup > EMA cepat > EMA lambat, jual saat tutup di bawah EMA lambat.

    Kolomnya sama dengan add_signals, tetapi cross_up dan cross_down di sini berarti keadaan, bukan
    perpotongan. Stop = stop_low (harga terendah `stop_lookback` lilin).
    """
    df = add_signals(df, cfg)
    warm = pd.Series(range(len(df)), index=df.index) >= cfg.ema_slow + 1
    up = (df["close"] > df["ema_fast"]) & (df["ema_fast"] > df["ema_slow"])
    df["cross_up"] = up & (df["volume"] > 0) & warm
    df["cross_down"] = df["close"] < df["ema_slow"]
    return df


def add_breakout_signals(df: pd.DataFrame, entry: int, exit_: int) -> pd.DataFrame:
    """Beli saat tutup di atas harga tertinggi `entry` lilin sebelumnya; jual saat tutup di bawah
    harga terendah `exit_` lilin sebelumnya. Dipakai BreakoutSpot, backtest sederhana, dan riset.

    Stop = harga terendah `exit_` lilin sampai lilin sinyal.
    """
    df = df.copy()
    df["channel_high"] = df["high"].rolling(entry).max().shift(1)
    df["channel_low"] = df["low"].rolling(exit_).min().shift(1)
    above = df["close"] > df["channel_high"]
    below = df["close"] < df["channel_low"]
    df["cross_up"] = above & ~above.shift(1, fill_value=False)
    df["cross_down"] = below
    df["stop_low"] = df["low"].rolling(exit_).min()
    return df


def candle_draws(open_ms: Iterable[int]) -> np.ndarray:
    """Satu angka acak [0, 1) per lilin, hanya ditentukan oleh waktu bukanya (milidetik UTC)."""
    return np.array([np.random.default_rng(int(ms)).random() for ms in open_ms], dtype=float)


def add_random_signals(
    df: pd.DataFrame, cfg: StrategyConfig, p_entry: float = 0.1, p_exit: float = 0.1
) -> pd.DataFrame:
    """Sinyal ACAK untuk menguji alur order (RandomSpot). Bukan strategi.

    Menambahkan cross_up, cross_down, dan stop_low (sama seperti add_signals). Waktu lilin diambil
    dari kolom `ts` (backtest) atau `date` (Freqtrade), jadi lilin yang sama memberi sinyal yang
    sama sesudah restart. Satu undian dipakai untuk keduanya: ujung bawah = beli, ujung atas = jual,
    sehingga satu lilin tidak pernah membawa keduanya selama p_entry + p_exit <= 1.
    """
    df = df.copy()
    ms = df["ts"] if "ts" in df else df["date"].astype("datetime64[ms, UTC]").astype("int64")
    draws = candle_draws(ms)
    df["cross_up"] = draws < p_entry
    df["cross_down"] = draws >= 1 - p_exit
    df["stop_low"] = df["low"].rolling(cfg.stop_lookback).min()
    return df
