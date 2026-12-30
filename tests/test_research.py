from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import numpy as np
import pandas as pd
import pytest

import fetch_klines
import train_example as t
from bot_core.backtest import split_holdout
from bot_core.config import ConfigError, parse_config
from bot_core.features import FEATURES, HORIZON
from bot_core.model import ModelInfo, SignalModel, save_model
from bot_engine.strategy import GuardedSpotStrategy
from fake_bybit import FakeBybit
from helpers import EXAMPLE, HOUR, random_walk

CFG = parse_config(EXAMPLE)
COST = t.round_trip_cost(CFG.risk)


def test_cost_includes_sell_tax():
    assert pytest.approx(2 * 0.001 + 0.01) == COST


def test_features_do_not_look_ahead():
    df = t.synthetic(600)
    changed = df.copy()
    changed.loc[550:, ["open", "high", "low", "close"]] *= 3
    a, b = t.add_features(df)[FEATURES][:550], t.add_features(changed)[FEATURES][:550]
    pd.testing.assert_frame_equal(a, b)


def learnable(n: int = 3000) -> pd.DataFrame:
    """Harga dengan pola naik-turun berulang yang memang bisa ditebak, untuk menguji alur."""
    df = t.synthetic(n)
    wave = 100 * np.exp(0.08 * np.sin(np.arange(n) * 2 * np.pi / 40))
    close = wave * np.exp(np.random.default_rng(1).normal(0, 0.001, n))
    open_ = np.concatenate([[close[0]], close[:-1]])
    high, low = np.maximum(open_, close) * 1.001, np.minimum(open_, close) * 0.999
    return df.assign(open=open_, high=high, low=low, close=close)


def small_study(tmp_path, df, name="s"):
    storage = f"sqlite:///{(tmp_path / 'riset.sqlite').as_posix()}"
    return t.open_study(name, storage, t.fingerprint(df, COST))


def test_trials_are_logged_and_capped_across_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(t, "MAX_TRIALS", 3)
    candles = learnable(1500)
    df = t.add_label(t.add_features(candles), COST)
    t.tune(small_study(tmp_path, candles), df, COST, trials=2)
    t.tune(small_study(tmp_path, candles), df, COST, trials=50)
    study = small_study(tmp_path, candles)
    t.tune(study, df, COST, trials=50)
    assert len(study.trials) == 3
    assert all("pnl_per_fold" in trial.user_attrs for trial in study.trials)
    with pytest.raises(t.ResearchError, match="data atau biaya lain"):
        small_study(tmp_path, candles[:-1])


def test_tuning_never_sees_holdout_and_final_test_runs_once(tmp_path):
    candles = learnable(2000)
    visible, holdout = split_holdout(candles)
    df = t.add_label(t.add_features(visible), COST)
    assert df["ts"].max() < holdout["ts"].min()
    study = small_study(tmp_path, candles)
    with pytest.raises(t.ResearchError, match="belum ada percobaan"):
        t.final_test(study, candles, COST)
    t.tune(study, df, COST, trials=1)
    _, score, last_seen = t.final_test(study, candles, COST)
    assert last_seen == visible["ts"].iloc[-1]
    assert score.trades > 5 and score.auc > 0.8  # polanya memang bisa ditebak
    with pytest.raises(t.ResearchError, match="sudah pernah"):
        t.final_test(small_study(tmp_path, candles), candles, COST)
    with pytest.raises(t.ResearchError, match="mengintip"):
        t.tune(study, df, COST, trials=1)


def test_random_walk_is_not_reported_as_profitable():
    df = t.add_label(t.add_features(t.synthetic(4000)), COST)
    assert sum(s.pnl for s in t.walk_forward(df, COST)) < 0


def test_strategy_sees_the_same_features_as_the_lab():
    """Bot hanya menerima potongan lilin terakhir, sedangkan lab memakai seluruh riwayat."""
    df = random_walk(3000)
    lab = t.add_features(df)[FEATURES].iloc[-50:]
    bot = t.add_features(df.iloc[-600:])[FEATURES].iloc[-50:]
    pd.testing.assert_frame_equal(lab, bot, rtol=1e-6, atol=1e-8)


# --- Model tersimpan ---


@pytest.fixture
def model_file(tmp_path):
    df = t.add_label(t.add_features(learnable()), COST)
    path = tmp_path / "models" / "lgbm.txt"
    info = ModelInfo(FEATURES, HORIZON, "BTCUSDT", "1h", 0.55, 123)
    save_model(t.fit(df, t.DEFAULTS).booster_, info, path)
    return path


def test_saved_model_gives_the_same_probability(model_file):
    candles = learnable()
    df = t.add_label(t.add_features(candles), COST)
    expected = t.fit(df, t.DEFAULTS).predict_proba(df[FEATURES])[:, 1]
    p = SignalModel(model_file, CFG).probability(candles)
    assert p.iloc[0] != p.iloc[0]  # fitur belum lengkap = NaN, bukan angka
    by_ts = dict(zip(candles["ts"], p, strict=True))
    np.testing.assert_allclose([by_ts[x] for x in df["ts"]], expected)


@pytest.mark.parametrize(
    "change",
    [
        {"features": [*FEATURES[1:], FEATURES[0]]},
        {"features": FEATURES[:-1]},
        {"horizon": 8},
        {"symbol": "ETHUSDT"},
        {"timeframe": "4h"},
        {"threshold": 0},
        {"threshold": float("nan")},
        {"shadow_only": "ya"},
        {"shadow_only": 1},
    ],
)
def test_mismatched_model_is_refused(model_file, change):
    meta = model_file.with_suffix(".json")
    meta.write_text(json.dumps(json.loads(meta.read_text()) | change))
    with pytest.raises(ConfigError, match="ditolak"):
        SignalModel(model_file, CFG)


def test_shadow_only_flag_roundtrips_and_old_models_default_to_false(model_file):
    meta = model_file.with_suffix(".json")
    data = json.loads(meta.read_text())
    assert data["shadow_only"] is False
    assert SignalModel(model_file, CFG).info.shadow_only is False
    meta.write_text(json.dumps(data | {"shadow_only": True}))
    assert SignalModel(model_file, CFG).info.shadow_only is True
    del data["shadow_only"]  # model lama, dibuat sebelum bidang ini ada
    meta.write_text(json.dumps(data))
    assert SignalModel(model_file, CFG).info.shadow_only is False


def test_shadow_score_follows_symbol_and_timeframe_and_accepts_shadow_only_model(model_file):
    meta = model_file.with_suffix(".json")
    meta.write_text(json.dumps(json.loads(meta.read_text()) | {"shadow_only": True}))
    candles = learnable()
    model = SignalModel(model_file, CFG)
    stub: Any = SimpleNamespace(_shadow_model=model, timeframe="1h")
    score = GuardedSpotStrategy._shadow_score(stub, "BTC/USDT", candles)
    assert score == pytest.approx(float(model.probability(candles).iloc[-1]))
    assert GuardedSpotStrategy._shadow_score(stub, "ETH/USDT", candles) is None
    stub.timeframe = "4h"
    assert GuardedSpotStrategy._shadow_score(stub, "BTC/USDT", candles) is None


def test_shadow_training_never_sees_candles_from_the_cutoff():
    cutoff = datetime(2025, 11, 23, tzinfo=UTC)
    cut_ms = int(cutoff.timestamp() * 1000)
    n, cut_at = 3000, 2000
    df = t.synthetic(n).assign(ts=cut_ms + (np.arange(n) - cut_at) * HOUR)
    changed = df.copy()
    changed.loc[cut_at:, ["open", "high", "low", "close"]] *= 5
    a, last_a, train = t.train_shadow(df, COST, cutoff)
    b, last_b, _ = t.train_shadow(changed, COST, cutoff)
    assert last_a == last_b == cut_ms - HOUR
    assert len(train) == cut_at - t.WARMUP - HORIZON
    x = t.add_features(df.iloc[:cut_at])[FEATURES].dropna()
    np.testing.assert_allclose(a.predict_proba(x)[:, 1], b.predict_proba(x)[:, 1])
    with pytest.raises(t.ResearchError, match="baris latih"):
        t.train_shadow(df.iloc[:300], COST, cutoff)


def test_missing_or_broken_model_is_refused(model_file):
    with pytest.raises(ConfigError, match="tidak bisa dimuat"):
        SignalModel(model_file.with_name("lain.txt"), CFG)
    model_file.write_text("rusak")
    with pytest.raises(ConfigError, match="tidak bisa dimuat"):
        SignalModel(model_file, CFG)


def test_fetch_klines_pages_and_drops_open_candle():
    df = random_walk(2500)
    rows = list(df.itertuples(index=False, name=None))
    with FakeBybit(rows) as fake:
        got = fetch_klines.fetch_range(
            "BTCUSDT", "60", rows[0][0], rows[-1][0] + HOUR // 2, base=fake.url, pause=0
        )
    assert [int(r[0]) for r in got] == df["ts"].tolist()[:-1]
    assert float(got[0][4]) == rows[0][4]
