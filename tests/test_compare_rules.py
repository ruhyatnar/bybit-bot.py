import numpy as np
import pytest

import compare_rules as c
from bot_core.backtest import split_holdout
from bot_core.config import parse_config
from helpers import EXAMPLE, random_walk

CFG = parse_config(EXAMPLE)


def trending(n: int = 6000):
    """Gelombang panjang yang memang menguntungkan pengikut tren, untuk menguji alur."""
    df = random_walk(n)
    close = 100 * np.exp(0.4 * np.sin(np.arange(n) * 2 * np.pi / 100))
    open_ = np.concatenate([[close[0]], close[:-1]])
    high, low = np.maximum(open_, close) * 1.001, np.minimum(open_, close) * 0.999
    return df.assign(open=open_, high=high, low=low, close=close)


def test_blocks_cover_everything_once():
    df = random_walk(1003)
    assert sum(len(b) for b in c.blocks(df)) == 1003


def test_random_walk_rule_stays_locked(tmp_path):
    record = tmp_path / "final.json"
    with pytest.raises(ValueError, match="tetap terkunci"):
        c.final_test(random_walk(6000), "4h", ("ema", 20, 50), CFG, record)
    with pytest.raises(ValueError, match="tetap terkunci"):
        c.final_test(trending(), "4h", ("breakout", 21, 10), CFG, record)  # di luar daftar
    assert not record.exists()


def test_final_test_uses_only_holdout_and_runs_once(tmp_path):
    record, df = tmp_path / "final.json", trending()
    out = c.final_test(df, "4h", ("breakout", 20, 10), CFG, record)
    assert out["dari"] == c.day(split_holdout(df)[1]["ts"].iloc[0])
    with pytest.raises(ValueError, match="sudah dipakai"):
        c.final_test(df, "4h", ("breakout", 20, 10), CFG, record)
