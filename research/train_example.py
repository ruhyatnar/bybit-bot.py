"""CONTOH pipeline riset ML: fitur -> label -> walk-forward -> biaya dan pajak -> simpan model.

Ini kerangka untuk diperluas, bukan strategi yang terbukti untung.
    uv run python research/train_example.py --csv data/BTCUSDT_1h.csv
Tanpa --csv, skrip memakai data acak buatan (hanya untuk menguji alur).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from bot_core.backtest import read_csv, split_holdout
from bot_core.config import RiskConfig, load_config
from bot_core.env import project_root

HORIZON = 4  # prediksi arah 4 lilin ke depan
EMBARGO = HORIZON  # jeda antara data latih dan uji supaya label tidak bocor
FEATURES = ["ret_1", "ret_4", "ret_24", "vol_24", "ema_ratio", "range_1"]


def round_trip_cost(risk: RiskConfig) -> float:
    """Biaya beli + jual + pajak jual, sebagai bagian dari nilai posisi."""
    return 2 * risk.fee_rate + risk.sell_tax_rate


def synthetic(n: int = 5000, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    open_ = np.concatenate([[close[0]], close[:-1]])
    return pd.DataFrame({
        "ts": np.arange(n) * 3_600_000, "open": open_,
        "high": np.maximum(open_, close) * (1 + rng.uniform(0, 0.003, n)),
        "low": np.minimum(open_, close) * (1 - rng.uniform(0, 0.003, n)),
        "close": close, "volume": rng.uniform(1, 10, n),
    })  # fmt: skip


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    """Hanya memakai lilin yang sudah tutup. Fase 3 memindahkannya ke bot_core."""
    c = df["close"]
    return df.assign(
        ret_1=c.pct_change(1),
        ret_4=c.pct_change(4),
        ret_24=c.pct_change(24),
        vol_24=c.pct_change(1).rolling(24).std(),
        ema_ratio=c.ewm(span=20, adjust=False).mean() / c.ewm(span=50, adjust=False).mean() - 1,
        range_1=(df["high"] - df["low"]) / c,
    )


def add_label(df: pd.DataFrame, cost: float) -> pd.DataFrame:
    fwd = df["close"].shift(-HORIZON) / df["close"] - 1
    labelled = df.assign(fwd_ret=fwd, label=(fwd > cost).astype(int))
    return labelled.dropna().reset_index(drop=True)


def walk_forward(df: pd.DataFrame, cost: float, folds: int = 5) -> list[dict]:
    first_train = len(df) // 2
    step = (len(df) - first_train) // folds
    results = []
    for k in range(folds):
        train_end = first_train + k * step
        train, test = df[: train_end - EMBARGO], df[train_end : train_end + step]
        model = lgb.LGBMClassifier(
            n_estimators=200, learning_rate=0.03, num_leaves=15, min_child_samples=50,
            random_state=1, verbose=-1,
        )  # fmt: skip
        model.fit(train[FEATURES], train["label"])
        p = model.predict_proba(test[FEATURES])[:, 1]
        auc = roc_auc_score(test["label"], p) if test["label"].nunique() > 1 else float("nan")
        # Uji kasar: beli jika p > 0.55 dan sedang tidak punya posisi, tahan HORIZON lilin.
        fwd, pnl, trades, free_at = test["fwd_ret"].to_numpy(), 0.0, 0, 0
        for i in np.flatnonzero(p > 0.55):
            if i >= free_at:
                pnl, trades, free_at = pnl + fwd[i] - cost, trades + 1, i + HORIZON
        results.append({"fold": k, "auc": auc, "trades": trades, "pnl": pnl, "model": model})
    return results


def save_model(model: lgb.LGBMClassifier, path: Path) -> None:
    """Format teks LightGBM (bukan pickle), plus daftar fitur supaya urutannya tidak tertukar."""
    path.parent.mkdir(parents=True, exist_ok=True)
    model.booster_.save_model(path)
    path.with_suffix(".json").write_text(json.dumps({"features": FEATURES, "horizon": HORIZON}))


def main() -> None:
    root = project_root()
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv")
    ap.add_argument("--out", type=Path, default=root / "models" / "lgbm.txt")
    a = ap.parse_args()
    own = root / "config" / "bot.toml"
    risk = load_config(own if own.exists() else root / "config" / "bot.example.toml").risk
    cost = round_trip_cost(risk)

    candles = read_csv(a.csv) if a.csv else synthetic()
    # 20% data terakhir = data uji akhir; jangan dipakai sampai pilihan akhir.
    visible, holdout = split_holdout(candles)
    results = walk_forward(add_label(add_features(visible), cost), cost)
    for r in results:
        print(
            f"fold {r['fold']}: AUC {r['auc']:.3f}, {r['trades']} trade, "
            f"hasil setelah biaya dan pajak {r['pnl']:+.4f}"
        )
    save_model(results[-1]["model"], a.out)
    print(f"{len(holdout)} lilin terakhir disimpan untuk uji akhir. Model: {a.out}")


if __name__ == "__main__":
    main()
