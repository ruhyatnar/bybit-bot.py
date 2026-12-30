"""Pipeline riset ML: fitur -> label -> walk-forward -> Optuna -> uji akhir -> model untuk LgbmSpot.

    uv run python research/train_example.py --csv data/BTCUSDT_1h.csv           # cari parameter
    uv run python research/train_example.py --csv data/BTCUSDT_1h.csv --final   # uji akhir, sekali
    uv run python research/train_example.py --csv data/BTCUSDT_1h.csv --shadow  # model bayangan

Semua percobaan dicatat di data/riset.sqlite, paling banyak 50 per studi, juga jika dijalankan
berkali-kali. 20% data terakhir terkunci sampai `--final`, dan `--final` hanya bisa sekali.
`--shadow` melatih model hanya untuk skor bayangan (shadow_only): parameter bawaan, tanpa Optuna dan
tanpa studi, dari lilin sebelum awal uji akhir proyek. Data itu sudah terpakai riset, jadi bukti
yang sah hanya log bayangan ke depan.
Tanpa --csv, skrip memakai data acak buatan untuk menguji alur, dan tidak menyimpan apa pun.
Hasil bagus di sini bukan bukti strategi untung; lanjutkan ke `bot backtest` dan demo.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import lightgbm as lgb
import numpy as np
import optuna
import pandas as pd
from sklearn.metrics import roc_auc_score

from bot_core.backtest import read_csv, split_by_date, split_holdout
from bot_core.config import TIMEFRAME_SECONDS, BotConfig, RiskConfig, load_config
from bot_core.env import project_root
from bot_core.features import FEATURES, HORIZON, WARMUP, add_features
from bot_core.model import ModelInfo, model_path, save_model

EMBARGO = HORIZON  # jeda antara data latih dan uji supaya label tidak bocor
MAX_TRIALS = 50
MIN_TRADES = 30  # di bawah ini hasilnya terlalu bergantung pada kebetulan
MIN_SHADOW_ROWS = 1000
DEFAULTS: dict[str, Any] = {
    "n_estimators": 200, "learning_rate": 0.03, "num_leaves": 15, "min_child_samples": 50,
    "threshold": 0.55,
}  # fmt: skip


class ResearchError(Exception):
    """Langkah riset yang ditolak supaya hasilnya tetap jujur."""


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


def add_label(df: pd.DataFrame, cost: float) -> pd.DataFrame:
    fwd = df["close"].shift(-HORIZON) / df["close"] - 1
    labelled = df.assign(fwd_ret=fwd, label=(fwd > cost).astype(int))
    return labelled.iloc[WARMUP:].dropna().reset_index(drop=True)


def fit(train: pd.DataFrame, params: dict[str, Any]) -> lgb.LGBMClassifier:
    model = lgb.LGBMClassifier(
        **{k: v for k, v in params.items() if k != "threshold"},
        random_state=1, deterministic=True, force_row_wise=True, verbose=-1,
    )  # fmt: skip
    return model.fit(train[FEATURES], train["label"])


@dataclass(frozen=True)
class Score:
    auc: float
    trades: int
    pnl: float


def evaluate(p: np.ndarray, test: pd.DataFrame, cost: float, threshold: float) -> Score:
    """Uji kasar: beli jika p > ambang dan sedang tanpa posisi, tahan HORIZON lilin, tanpa stop."""
    auc = roc_auc_score(test["label"], p) if test["label"].nunique() > 1 else float("nan")
    fwd, pnl, trades, free_at = test["fwd_ret"].to_numpy(), 0.0, 0, 0
    for i in np.flatnonzero(p > threshold):
        if i >= free_at:
            pnl, trades, free_at = pnl + fwd[i] - cost, trades + 1, i + HORIZON
    return Score(float(auc), trades, float(pnl))


def walk_forward(
    df: pd.DataFrame, cost: float, folds: int = 5, params: dict[str, Any] = DEFAULTS
) -> list[Score]:
    first_train = len(df) // 2
    step = (len(df) - first_train) // folds
    results = []
    for k in range(folds):
        train_end = first_train + k * step
        train, test = df[: train_end - EMBARGO], df[train_end : train_end + step]
        p = fit(train, params).predict_proba(test[FEATURES])[:, 1]
        results.append(evaluate(p, test, cost, params["threshold"]))
    return results


# --- Optuna ---


def fingerprint(df: pd.DataFrame, cost: float) -> str:
    return f"{int(df['ts'].iloc[0])}-{int(df['ts'].iloc[-1])}-{len(df)}-{cost:.6f}"


def open_study(name: str, storage: str | None, data: str) -> optuna.Study:
    study = optuna.create_study(
        study_name=name,
        storage=storage,
        load_if_exists=True,
        direction="maximize",
        sampler=optuna.samplers.TPESampler(seed=1),
    )
    if study.user_attrs.setdefault("data", data) != data:
        raise ResearchError(
            f"studi {name} dibuat dari data atau biaya lain, jadi hasilnya tidak bisa "
            "dibandingkan; pakai CSV yang sama atau nama baru lewat --study"
        )
    study.set_user_attr("data", data)
    return study


def tune(study: optuna.Study, df: pd.DataFrame, cost: float, trials: int = MAX_TRIALS) -> None:
    """Cari parameter di data yang terlihat. Jatah 50 percobaan berlaku untuk seluruh studi."""
    if "final" in study.user_attrs:
        raise ResearchError("uji akhir studi ini sudah dipakai; mencari lagi berarti mengintip")

    def objective(trial: optuna.Trial) -> float:
        params = {
            "n_estimators": trial.suggest_int("n_estimators", 50, 400, step=50),
            "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.2, log=True),
            "num_leaves": trial.suggest_int("num_leaves", 4, 63),
            "min_child_samples": trial.suggest_int("min_child_samples", 20, 300),
            "threshold": trial.suggest_float("threshold", 0.3, 0.8),
        }
        scores = walk_forward(df, cost, params=params)
        trades = sum(s.trades for s in scores)
        trial.set_user_attr("trades", trades)
        trial.set_user_attr("pnl_per_fold", [round(s.pnl, 6) for s in scores])
        trial.set_user_attr("auc_per_fold", [round(s.auc, 4) for s in scores])
        # Rata-rata dikurangi sebaran: satu fold yang kebetulan bagus tidak cukup.
        pnl = np.array([s.pnl for s in scores])
        return float(pnl.mean() - pnl.std()) if trades >= MIN_TRADES else -1.0

    if not study.trials:
        study.enqueue_trial(DEFAULTS)
    used = sum(t.state != optuna.trial.TrialState.WAITING for t in study.trials)
    left = min(trials, MAX_TRIALS - used)
    if left > 0:
        study.optimize(objective, n_trials=left)


def final_test(
    study: optuna.Study, candles: pd.DataFrame, cost: float
) -> tuple[lgb.LGBMClassifier, Score, int]:
    """Latih parameter terbaik di data yang terlihat, lalu nilai SEKALI di 20% data terakhir."""
    if "final" in study.user_attrs:
        raise ResearchError(f"uji akhir sudah pernah dijalankan: {study.user_attrs['final']}")
    if not any(t.state.is_finished() for t in study.trials):
        raise ResearchError("belum ada percobaan; jalankan tanpa --final dulu")
    params = study.best_params
    visible, _ = split_holdout(candles)
    train = add_label(add_features(visible), cost)
    model = fit(train, params)
    # Fitur dihitung dari seluruh data supaya awal data uji tidak kekurangan lilin sebelumnya.
    rows = add_label(add_features(candles), cost)
    last_seen = int(visible["ts"].iloc[-1])
    test = rows[rows["ts"] > last_seen].reset_index(drop=True)
    p = model.predict_proba(test[FEATURES])[:, 1]
    score = evaluate(p, test, cost, params["threshold"])
    study.set_user_attr("final", {"auc": score.auc, "trades": score.trades, "pnl": score.pnl})
    return model, score, last_seen


def train_shadow(
    candles: pd.DataFrame, cost: float, cutoff: datetime
) -> tuple[lgb.LGBMClassifier, int, pd.DataFrame]:
    """Latih model bayangan dari lilin sebelum `cutoff`, memakai parameter bawaan tanpa Optuna.

    Tidak ada parameter yang dipilih dari data. Hasil: model, waktu buka lilin terakhir yang
    terlihat (untuk `trained_until`), dan baris latih berlabel.
    """
    visible, _ = split_by_date(candles, cutoff)
    train = add_label(add_features(visible), cost)
    if len(train) < MIN_SHADOW_ROWS:
        raise ResearchError(
            f"hanya {len(train)} baris latih sebelum {cutoff:%Y-%m-%d}; butuh {MIN_SHADOW_ROWS}"
        )
    return fit(train, DEFAULTS), int(visible["ts"].iloc[-1]), train


def check_timeframe(candles: pd.DataFrame, cfg: BotConfig) -> None:
    step = int(candles["ts"].diff().mode().iloc[0]) // 1000
    if step != TIMEFRAME_SECONDS[cfg.timeframe]:
        raise ResearchError(f"jarak lilin di CSV {step} detik, bukan {cfg.timeframe}")


def describe(s: Score) -> str:
    return f"AUC {s.auc:.3f}, {s.trades} trade, hasil setelah biaya dan pajak {s.pnl:+.4f}"


def main() -> int:
    root = project_root()
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv")
    ap.add_argument("--trials", type=int, default=MAX_TRIALS, help=f"paling banyak {MAX_TRIALS}")
    ap.add_argument("--study", help="nama studi; bawaan dari pasar dan timeframe")
    ap.add_argument("--final", action="store_true", help="uji akhir sekali, lalu simpan model")
    ap.add_argument(
        "--shadow", action="store_true", help="model bayangan (shadow_only), tanpa studi"
    )
    a = ap.parse_args()
    own = root / "config" / "bot.toml"
    cfg = load_config(own if own.exists() else root / "config" / "bot.example.toml")
    cost = round_trip_cost(cfg.risk)
    optuna.logging.set_verbosity(optuna.logging.WARNING)

    try:
        if (a.final or a.shadow) and not a.csv:
            raise ResearchError("--final dan --shadow butuh --csv")
        if a.final and a.shadow:
            raise ResearchError("--final dan --shadow tidak bisa digabung")
        candles = read_csv(a.csv) if a.csv else synthetic()
        if a.csv:
            check_timeframe(candles, cfg)
        if a.shadow:
            from bot_agent.agent import HOLDOUT_START  # ditunda: agen menarik pydantic_ai

            model, last_seen, train = train_shadow(candles, cost, HOLDOUT_START)
            until = pd.Timestamp(last_seen, unit="ms", tz="UTC")
            print(f"Model bayangan: {len(train)} baris latih, sampai {until:%Y-%m-%d %H:%M} UTC.")
            for s in walk_forward(train, cost):
                print(f"  fold: {describe(s)}")
            threshold = DEFAULTS["threshold"]
            info = ModelInfo(
                FEATURES, HORIZON, cfg.symbol, cfg.timeframe, threshold, last_seen, shadow_only=True
            )
            save_model(model.booster_, info, model_path(root))
            print(f"Model: {model_path(root)} (shadow_only: LgbmSpot menolaknya).")
            return 0
        visible, holdout = split_holdout(candles)
        name = a.study or f"lgbm-{cfg.symbol}-{cfg.timeframe}"
        storage = f"sqlite:///{(root / 'data' / 'riset.sqlite').as_posix()}" if a.csv else None
        study = open_study(name, storage, fingerprint(candles, cost))
        if a.final:
            model, score, last_seen = final_test(study, candles, cost)
            print(f"Uji akhir di {len(holdout)} lilin terakhir: {describe(score)}")
            if score.pnl <= 0 or score.trades == 0:
                print("Tidak layak: tidak untung di data uji akhir. Model TIDAK disimpan.")
                return 1
            info = ModelInfo(
                FEATURES,
                HORIZON,
                cfg.symbol,
                cfg.timeframe,
                study.best_params["threshold"],
                last_seen,
            )
            save_model(model.booster_, info, model_path(root))
            print(f"Model: {model_path(root)}. Langkah berikutnya: `bot backtest` dengan LgbmSpot.")
            return 0
        df = add_label(add_features(visible), cost)
        tune(study, df, cost, a.trials if a.csv else min(a.trials, 5))
        print(f"{len(study.trials)} dari {MAX_TRIALS} percobaan terpakai di studi {name}.")
        for s in walk_forward(df, cost, params=study.best_params):
            print(f"  fold: {describe(s)}")
        print(f"Parameter terbaik: {study.best_params}")
        if study.best_value <= 0:
            print("Belum ada percobaan yang untung secara konsisten setelah biaya dan pajak.")
        print(f"{len(holdout)} lilin terakhir masih terkunci untuk --final.")
    except (ResearchError, ValueError, OSError) as e:
        print(f"GAGAL: {e}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
