"""Fitur model. Lab riset dan strategi bot memakai fungsi ini, jadi angkanya tidak bisa berbeda."""

from __future__ import annotations

import pandas as pd

from .signals import ema

HORIZON = 4
"""Model menebak arah 4 lilin ke depan, dan strategi menahan posisi selama itu."""
FEATURES = ["ret_1", "ret_4", "ret_24", "vol_24", "ema_ratio", "range_1"]
WARMUP = 200
"""Lilin awal yang diabaikan, sampai EMA 50 tidak lagi bergantung pada titik mulai data."""


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    """Baris ke-i hanya memakai lilin sampai baris ke-i, yang sudah tutup."""
    c = df["close"]
    return df.assign(
        ret_1=c.pct_change(1),
        ret_4=c.pct_change(4),
        ret_24=c.pct_change(24),
        vol_24=c.pct_change(1).rolling(24).std(),
        ema_ratio=ema(c, 20) / ema(c, 50) - 1,
        range_1=(df["high"] - df["low"]) / c,
    )
