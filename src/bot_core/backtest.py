"""Backtest sederhana dan cepat untuk alat agen riset dan tes.

Bukan pengganti backtest Freqtrade: satu pasar, tanpa slippage, tanpa batas minimum order bursa.
Setiap penjualan dipotong biaya dan pajak penjualan (`sell_tax_rate`).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd

from .config import RiskConfig, StrategyConfig
from .costs import buy_cost, sell_proceeds
from .risk import RiskGuard
from .signals import add_breakout_signals, add_signals

COLUMNS = ["ts", "open", "high", "low", "close", "volume"]


@dataclass(frozen=True, slots=True)
class Report:
    return_pct: float
    max_drawdown_pct: float
    trades: int
    win_rate: float
    total_loss_reached: bool = False
    """True jika rugi total melewati batas risiko; di backtest hanya dicatat, tidak menghentikan."""


def read_csv(path: str | Path) -> pd.DataFrame:
    """Baca CSV `ts,open,high,low,close,volume` (ts = milidetik UTC)."""
    df = pd.read_csv(path)
    if missing := [c for c in COLUMNS if c not in df.columns]:
        raise ValueError(f"kolom CSV kurang: {', '.join(missing)}")
    df = df[COLUMNS]
    if df.isna().any().any():
        raise ValueError("CSV berisi nilai kosong")
    if not df["ts"].is_monotonic_increasing or df["ts"].duplicated().any():
        raise ValueError("ts harus urut naik tanpa duplikat")
    return df.reset_index(drop=True)


def split_holdout(df: pd.DataFrame, holdout: float = 0.2) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Pisahkan data terakhir sebagai data uji akhir. Agen dan tuning tidak boleh melihatnya."""
    cut = int(len(df) * (1 - holdout))
    return df.iloc[:cut].reset_index(drop=True), df.iloc[cut:].reset_index(drop=True)


def split_by_date(df: pd.DataFrame, cutoff: datetime) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Pisahkan menurut waktu buka lilin: sebelum `cutoff` ke kiri, sisanya ke kanan.

    `cutoff` harus timezone-aware UTC. Kolom `ts` berisi milidetik UTC.
    """
    if cutoff.tzinfo is None or cutoff.utcoffset() != timedelta(0):
        raise ValueError("cutoff harus timezone-aware UTC")
    cutoff_ms = int(cutoff.timestamp() * 1000)
    mask = df["ts"] < cutoff_ms
    return df[mask].reset_index(drop=True), df[~mask].reset_index(drop=True)


def run_ema_cross(
    candles: pd.DataFrame, strategy: StrategyConfig, risk: RiskConfig, start_equity: float
) -> Report:
    return simulate(add_signals(candles, strategy), risk, start_equity)


def run_breakout(
    candles: pd.DataFrame, entry: int, exit_: int, risk: RiskConfig, start_equity: float
) -> Report:
    return simulate(add_breakout_signals(candles, entry, exit_), risk, start_equity)


def buy_and_hold(candles: pd.DataFrame, risk: RiskConfig, start_equity: float) -> Report:
    """Pembanding: seluruh modal dibelikan di open pertama dan dijual di close terakhir."""
    qty = start_equity / buy_cost(float(candles["open"].iloc[0]), risk)
    equity = candles["close"].map(lambda c: sell_proceeds(qty * c, risk))
    peak = equity.cummax().clip(lower=start_equity)
    final = float(equity.iloc[-1])
    return Report(
        return_pct=(final / start_equity - 1) * 100,
        max_drawdown_pct=float(((peak - equity) / peak).max()) * 100,
        trades=1,
        win_rate=float(final > start_equity),
    )


def simulate(
    df: pd.DataFrame, risk: RiskConfig, start_equity: float, *, enforce_total_loss: bool = False
) -> Report:
    """`df` butuh kolom cross_up, cross_down, dan stop_low selain lilin.

    Sinyal dihitung di lilin tutup ke-i, order dieksekusi di harga open lilin ke-i+1.

    Stop aktif sejak lilin pembelian. Jika harga dibuka di bawah stop, dipakai harga open.

    Batas rugi total dihitung dari modal di lilin pertama, jadi kapan ia menyala bergantung pada
    tanggal mulai. Karena itu bawaannya hanya dicatat (`Report.total_loss_reached`), sama dengan
    backtest Freqtrade; `enforce_total_loss=True` memberlakukannya seperti di bot yang berjalan.
    """
    ts = df["ts"].tolist()
    opens, lows, closes = df["open"].tolist(), df["low"].tolist(), df["close"].tolist()
    up, down, stops = df["cross_up"].tolist(), df["cross_down"].tolist(), df["stop_low"].tolist()

    guard = RiskGuard(risk, start_equity)
    guard.enforce_total_loss = enforce_total_loss
    cash, qty, stop, entry_cost = start_equity, 0.0, 0.0, 0.0
    trades = wins = 0
    peak, max_dd = start_equity, 0.0

    def sell(price: float) -> None:
        nonlocal cash, qty, trades, wins
        proceeds = sell_proceeds(qty * price, risk)
        wins += proceeds > entry_cost
        trades += 1
        cash += proceeds
        qty = 0.0
        guard.open_positions = 0

    for i in range(1, len(df)):
        # 1. Di open lilin i: jalankan keputusan dari lilin i-1 yang sudah tutup.
        equity = cash + sell_proceeds(qty * opens[i], risk)
        guard.on_time(datetime.fromtimestamp(ts[i] / 1000, UTC), equity)
        if qty > 0 and (down[i - 1] or guard.killed):
            sell(opens[i])
        elif qty == 0 and up[i - 1]:
            decision = guard.check_entry(equity, opens[i], stops[i - 1], 0, 1)
            cost = buy_cost(decision.qty * opens[i], risk)
            if decision.allowed and cost <= cash:
                cash -= cost
                qty, stop, entry_cost = decision.qty, stops[i - 1], cost
                guard.open_positions = 1
        # 2. Selama lilin i: stop.
        if qty > 0 and lows[i] <= stop:
            sell(min(stop, opens[i]))
        # 3. Di tutup lilin i: catat ekuitas.
        equity = cash + sell_proceeds(qty * closes[i], risk)
        peak = max(peak, equity)
        max_dd = max(max_dd, (peak - equity) / peak)

    final = cash + (sell_proceeds(qty * closes[-1], risk) if qty > 0 else 0.0)
    return Report(
        return_pct=(final / start_equity - 1) * 100,
        max_drawdown_pct=max_dd * 100,
        trades=trades,
        win_rate=wins / trades if trades else 0.0,
        total_loss_reached=guard.total_loss_reached or guard.killed,
    )


def with_ema(base: StrategyConfig, fast: int, slow: int) -> StrategyConfig:
    return replace(base, ema_fast=fast, ema_slow=slow)
