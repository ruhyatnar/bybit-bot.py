"""Keadaan bot yang harus selamat dari restart: batas rugi harian, titik awal, dan kill switch.

Disimpan sebagai laba/rugi (bukan saldo), jadi mengubah `capital_usdt` tidak merusak hitungannya.
`updated_at` sekaligus menjadi detak jantung: jika sudah lama, bot tidak sedang berjalan.
"""

from __future__ import annotations

import json
import math
import os
import time
from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

HEARTBEAT_LIMIT_S = 60


class StateError(Exception):
    """File keadaan rusak."""


@dataclass(slots=True)
class BotState:
    pnl: float = 0.0
    baseline_pnl: float = 0.0
    """Titik nol untuk batas rugi total. Hanya berubah lewat `bot resume`."""
    day: str | None = None
    day_start_pnl: float = 0.0
    killed: bool = False
    kill_reason: str = ""
    updated_at: float = 0.0
    stopped: bool = False

    def running(self, now: float | None = None) -> bool:
        if self.stopped:
            return False
        return (time.time() if now is None else now) - self.updated_at < HEARTBEAT_LIMIT_S

    def save(self, path: Path) -> None:
        write_json(path, asdict(self))


def write_json(path: Path, data: Mapping[str, Any]) -> None:
    """Tulis lewat file sementara, jadi pembaca tidak pernah melihat isi yang setengah jadi."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)


def load_state(path: Path) -> BotState | None:
    """None jika belum pernah ada. File rusak menimbulkan error, bukan diam-diam mulai dari nol."""
    if not path.exists():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise TypeError("isi state bukan objek JSON")
        data = {f.name: raw[f.name] for f in fields(BotState) if f.name != "stopped"}
        data["stopped"] = raw.get("stopped", False)
        state = BotState(**data)
        numbers = (state.pnl, state.baseline_pnl, state.day_start_pnl, state.updated_at)
        if (
            not all(math.isfinite(x) for x in numbers)
            or not isinstance(state.killed, bool)
            or not isinstance(state.stopped, bool)
        ):
            raise ValueError("nilai tidak masuk akal")
    except (ValueError, KeyError, TypeError) as e:
        raise StateError(f"{path.name} rusak ({e}); periksa sebelum menjalankan bot") from e
    return state


def state_path(root: Path, mode: str) -> Path:
    return root / "data" / f"state.{mode}.json"


def db_path(root: Path, mode: str) -> Path:
    return root / "data" / f"trades.{mode}.sqlite"


def kill_path(root: Path) -> Path:
    """Jika file ini ada, bot menutup posisi dan tidak membuka yang baru."""
    return root / "data" / "KILL"


def activate_kill(root: Path) -> None:
    """Nyalakan kill switch. Mematikannya hanya lewat `bot resume`, oleh pemilik."""
    path = kill_path(root)
    path.parent.mkdir(exist_ok=True)
    path.write_text(datetime.now(UTC).isoformat(), encoding="utf-8")


def signals_path(root: Path, mode: str) -> Path:
    """Jurnal keputusan entry, satu JSON per baris."""
    return root / "data" / f"signals.{mode}.jsonl"


def pairs_path(root: Path, mode: str) -> Path:
    """Jurnal whitelist pair aktif harian, satu JSON per baris."""
    return root / "data" / f"pairs.{mode}.jsonl"


def orphans_path(root: Path, mode: str) -> Path:
    """Hasil pemeriksaan terakhir order di bursa yang tidak tercatat di database bot."""
    return root / "data" / f"orphans.{mode}.json"


def chart_path(root: Path, mode: str) -> Path:
    """Lilin terakhir yang dilihat strategi, ditulis bot untuk dashboard."""
    return root / "data" / f"chart.{mode}.json"
