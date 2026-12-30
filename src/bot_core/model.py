"""Simpan dan muat model LightGBM beserta keterangannya. Ketidakcocokan apa pun = model ditolak."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from .config import BotConfig, ConfigError
from .features import FEATURES, HORIZON, add_features

if TYPE_CHECKING:
    import lightgbm as lgb


@dataclass(frozen=True, slots=True)
class ModelInfo:
    features: list[str]
    horizon: int
    symbol: str
    timeframe: str
    threshold: float
    """Beli hanya jika peluang dari model di atas angka ini."""
    trained_until: int
    """Waktu buka lilin terakhir yang dipakai melatih, termasuk labelnya (milidetik UTC)."""
    shadow_only: bool = False
    """True = hanya untuk skor bayangan, bukan untuk trading, jadi `LgbmSpot` menolaknya."""


def model_path(root: Path) -> Path:
    return root / "models" / "lgbm.txt"


def save_model(booster: lgb.Booster, info: ModelInfo, path: Path) -> None:
    """Format teks LightGBM, bukan pickle: memuatnya tidak bisa menjalankan kode."""
    path.parent.mkdir(parents=True, exist_ok=True)
    booster.save_model(path)
    path.with_suffix(".json").write_text(json.dumps(asdict(info), indent=2), encoding="utf-8")


class SignalModel:
    def __init__(self, path: Path, cfg: BotConfig) -> None:
        try:
            import lightgbm as lgb
        except ImportError as e:
            raise ConfigError("LightGBM belum terpasang; jalankan `uv sync --group lab`") from e
        try:
            raw = {"shadow_only": False} | json.loads(
                path.with_suffix(".json").read_text(encoding="utf-8")
            )
            self.info = ModelInfo(**{f.name: raw[f.name] for f in fields(ModelInfo)})
            self._booster = lgb.Booster(model_file=path)
            names = self._booster.feature_name()
        except (OSError, ValueError, KeyError, TypeError, lgb.basic.LightGBMError) as e:
            raise ConfigError(f"model {path.name} tidak bisa dimuat: {e}") from e
        info = self.info
        if not info.features == names == FEATURES or info.horizon != HORIZON:
            raise ConfigError("model ditolak: daftar fitur atau horizonnya berbeda; latih ulang")
        if (info.symbol, info.timeframe) != (cfg.symbol, cfg.timeframe):
            raise ConfigError(
                f"model ditolak: dilatih untuk {info.symbol} {info.timeframe}, "
                f"bukan {cfg.symbol} {cfg.timeframe}"
            )
        if not (math.isfinite(info.threshold) and 0 < info.threshold < 1):
            raise ConfigError("model ditolak: ambang harus di antara 0 dan 1")
        if not isinstance(info.shadow_only, bool):
            raise ConfigError("model ditolak: shadow_only harus true atau false")

    def probability(self, df: pd.DataFrame) -> pd.Series:
        """Peluang naik per lilin; kosong (NaN) jika fiturnya belum lengkap."""
        x = add_features(df)[FEATURES]
        ready = x.notna().all(axis=1)
        out = pd.Series(float("nan"), index=df.index)
        if ready.any():
            out[ready] = np.asarray(self._booster.predict(x[ready]), dtype=float)
        return out
