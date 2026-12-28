"""Jurnal sinyal: satu baris JSON per keputusan entry pengaman risiko, diterima maupun ditolak.

Isinya bahan belajar untuk lab riset dan agen. Hanya pengamatan: tidak ada keputusan yang
membacanya. Tidak berisi kunci atau saldo.
"""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from .features import FEATURES
from .pairs import require_pair

logger = logging.getLogger("bot.journal")


def _number(value: Any) -> float | None:
    """NaN dan tak hingga bukan JSON yang sah, jadi ditulis null."""
    number = float(value)
    return number if math.isfinite(number) else None


def signal_record(
    *, now: datetime, pair: str, timeframe: str, mode: str, reason: str, allowed: bool,
    stake_usdt: float, rate: float, stop: float, candle_open: datetime, candle: Mapping[Any, Any],
    shadow_p_up: float | None = None,
) -> dict[str, Any]:  # fmt: skip
    """`candle` = lilin tutup yang dipakai keputusan; hanya kolom FEATURES yang ada yang disalin."""
    return {
        "ts_ms": int(now.timestamp() * 1000),
        "pair": require_pair(pair),
        "timeframe": timeframe,
        "candle_open_ms": int(candle_open.timestamp() * 1000),
        "mode": mode,
        "allowed": allowed,
        "reason": reason,
        "stake_usdt": _number(stake_usdt),
        "rate": _number(rate),
        "stop": _number(stop),
        "features": {name: _number(candle[name]) for name in FEATURES if name in candle},
        "shadow_p_up": None if shadow_p_up is None else _number(shadow_p_up),
    }


def pairs_record(
    *, now: datetime, mode: str, timeframe: str, pairs: Iterable[str]
) -> dict[str, Any]:
    """Baris jurnal whitelist pair aktif; daftar diurutkan dan dideduplikasi."""
    return {
        "ts_ms": int(now.timestamp() * 1000),
        "mode": mode,
        "timeframe": timeframe,
        "pairs": sorted({require_pair(pair) for pair in pairs}),
    }


def append(path: Path, record: Mapping[str, Any]) -> bool:
    """Tambahkan satu baris. False (bukan error) kalau file tidak bisa ditulis."""
    line = json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as file:
            file.write(line)
            file.flush()
    except OSError:
        logger.exception("Jurnal %s gagal ditulis", path.name)
        return False
    return True
