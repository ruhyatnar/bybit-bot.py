"""Indikator dan sinyal. Dipakai bersama oleh strategi Freqtrade dan backtest sederhana."""

from __future__ import annotations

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
