"""Baca catatan trade Freqtrade (SQLite) tanpa izin menulis. Tidak mengimpor Freqtrade."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class ClosedTrade:
    pair: str
    open_date: str
    close_date: str
    amount: float
    open_rate: float
    close_rate: float
    exit_reason: str | None
    profit_after_tax: float


@dataclass(frozen=True, slots=True)
class OpenTrade:
    pair: str
    open_date: str
    amount: float
    open_rate: float
    stop_loss: float | None


def connect_readonly(db: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    return con


def _rows(db: Path, query: str) -> list[sqlite3.Row]:
    if not db.exists():
        return []
    with closing(connect_readonly(db)) as con:
        # Database baru bisa sudah ada sebelum Freqtrade selesai membuat tabelnya.
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'trades'").fetchone():
            return []
        return con.execute(query).fetchall()


def read_closed_trades(db: Path, sell_tax: float) -> list[ClosedTrade]:
    """Terbaru dulu. `sell_tax` 0 jika pajak sudah di dalam biaya (dry-run)."""
    rows = _rows(
        db,
        "SELECT pair, open_date, close_date, amount, open_rate, close_rate, exit_reason, "
        "close_profit_abs FROM trades WHERE is_open = 0 AND close_date IS NOT NULL "
        "ORDER BY close_date DESC",
    )
    return [
        ClosedTrade(
            pair=r["pair"],
            open_date=r["open_date"],
            close_date=r["close_date"],
            amount=r["amount"],
            open_rate=r["open_rate"],
            close_rate=r["close_rate"] or 0.0,
            exit_reason=r["exit_reason"],
            profit_after_tax=(r["close_profit_abs"] or 0.0)
            - r["amount"] * (r["close_rate"] or 0.0) * sell_tax,
        )
        for r in rows
    ]


def read_open_trades(db: Path) -> list[OpenTrade]:
    """Posisi yang benar-benar terisi; order beli yang belum terisi tidak ikut."""
    rows = _rows(
        db,
        "SELECT pair, open_date, amount, open_rate, stop_loss FROM trades "
        "WHERE is_open = 1 AND amount > 0 ORDER BY open_date",
    )
    return [OpenTrade(r[0], r[1], r[2], r[3], r[4] or None) for r in rows]
