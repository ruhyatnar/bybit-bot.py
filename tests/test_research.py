from __future__ import annotations

import json

import lightgbm as lgb
import numpy as np
import pandas as pd
import pytest

import fetch_klines
import train_example as t
from bot_core.config import parse_config
from fake_bybit import FakeBybit
from helpers import EXAMPLE, HOUR, random_walk

COST = t.round_trip_cost(parse_config(EXAMPLE).risk)


def test_cost_includes_sell_tax():
    assert pytest.approx(2 * 0.001 + 0.01) == COST


def test_features_do_not_look_ahead():
    df = t.synthetic(600)
    changed = df.copy()
    changed.loc[550:, ["open", "high", "low", "close"]] *= 3
    a, b = t.add_features(df)[t.FEATURES][:550], t.add_features(changed)[t.FEATURES][:550]
    pd.testing.assert_frame_equal(a, b)


def test_pipeline_and_saved_model_match(tmp_path):
    df = t.add_label(t.add_features(t.synthetic(3000)), COST)
    results = t.walk_forward(df, COST, folds=3)
    assert len(results) == 3
    path = tmp_path / "m.txt"
    t.save_model(results[-1]["model"], path)
    features = json.loads(path.with_suffix(".json").read_text())["features"]
    x = df[features][:200]
    loaded = lgb.Booster(model_file=path).predict(x)
    np.testing.assert_allclose(loaded, results[-1]["model"].predict_proba(x)[:, 1])


def test_fetch_klines_pages_and_drops_open_candle():
    df = random_walk(2500)
    rows = list(df.itertuples(index=False, name=None))
    with FakeBybit(rows) as fake:
        got = fetch_klines.fetch_range(
            "BTCUSDT", "60", rows[0][0], rows[-1][0] + HOUR // 2, base=fake.url, pause=0
        )
    assert [int(r[0]) for r in got] == df["ts"].tolist()[:-1]
    assert float(got[0][4]) == rows[0][4]
