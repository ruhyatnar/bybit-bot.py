"""Cek kausalitas sinyal: nilai kolom pada baris yang sama tidak boleh berubah saat data
setelahnya dipotong.

Jalankan dari akar repo: .venv/bin/python -I research/lookahead_diag/causal_check.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from bot_core.config import load_config  # noqa: E402
from bot_core.env import config_path  # noqa: E402
from bot_core.signals import add_signals  # noqa: E402

cfg = load_config(config_path(ROOT))
print("strategi:", cfg.strategy.ema_fast, cfg.strategy.ema_slow, cfg.strategy.stop_lookback)
COLS = ["ema_fast", "ema_slow", "stop_low", "cross_up", "cross_down"]
LIMIT = pd.Timestamp("2025-11-22", tz="UTC")

for pair in ["BTC", "ETH", "SOL", "XRP"]:
    raw = pd.read_feather(ROOT / f"user_data/data/bybit/{pair}_USDT-1h.feather")
    raw = raw[raw["date"] < LIMIT].reset_index(drop=True)
    full = add_signals(raw.copy(), cfg.strategy)
    cuts = bad = 0
    first = None
    for k in range(250, len(raw), 6):
        cut = add_signals(raw.iloc[:k].copy(), cfg.strategy)
        cuts += 1
        for c in COLS:
            a = full[c].iloc[:k].to_numpy(dtype=float)
            b = cut[c].to_numpy(dtype=float)
            same = (a == b) | (np.isnan(a) & np.isnan(b))
            if not same.all():
                bad += 1
                if first is None:
                    i = int(np.argmin(same))
                    first = (k, c, str(raw["date"].iloc[i]), a[i], b[i])
                break
    print(pair, "potongan dicek:", cuts, "potongan berbeda:", bad, "pertama:", first)
