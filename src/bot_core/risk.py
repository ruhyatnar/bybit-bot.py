"""Pengaman risiko. Semua entry harus lewat sini sebelum order dikirim ke bursa."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, date, datetime

from .config import BotConfig, RiskConfig
from .state import BotState


@dataclass(frozen=True, slots=True)
class Decision:
    qty: float = 0.0
    reason: str = ""

    @property
    def allowed(self) -> bool:
        return self.qty > 0


class RiskGuard:
    def __init__(self, cfg: RiskConfig, equity: float) -> None:
        if not (math.isfinite(equity) and equity > 0):
            raise ValueError("ekuitas awal harus lebih dari 0")
        self.cfg = cfg
        self.start_equity = equity
        self.day_start_equity = equity
        self.day: date | None = None
        self.open_positions = 0
        self.killed = False
        self.enforce_total_loss = True
        """False hanya untuk backtest: batas rugi total dicatat, tidak mematikan bot."""
        self.total_loss_reached = False
        """True sejak batas rugi total terlewati tanpa diberlakukan; tidak kembali ke False."""

    def on_time(self, now: datetime, equity: float) -> None:
        """Catat ekuitas awal hari saat tanggal UTC berganti, lalu cek batas rugi total."""
        today = now.astimezone(UTC).date()
        if self.day != today:
            self.day = today
            self.day_start_equity = equity
        self.update_equity(equity)

    def kill(self) -> None:
        """Kill switch manual."""
        self.killed = True

    def update_equity(self, equity: float) -> None:
        """Nyalakan kill switch jika rugi total melewati batas atau ekuitas tidak masuk akal.

        Ekuitas yang tidak masuk akal selalu mematikan, juga saat `enforce_total_loss` False.
        """
        if not math.isfinite(equity):
            self.killed = True
        elif (self.start_equity - equity) / self.start_equity >= self.cfg.max_total_drawdown:
            if self.enforce_total_loss:
                self.killed = True
            else:
                self.total_loss_reached = True

    def position_size(self, equity: float, entry: float, stop: float) -> float:
        """Jumlah koin supaya rugi sampai stop = risk_per_trade x ekuitas.

        Sudah termasuk biaya beli dan jual serta pajak penjualan (dihitung di harga entry,
        sedikit lebih hati-hati daripada di harga stop).
        """
        if not all(math.isfinite(x) and x > 0 for x in (equity, entry, stop)) or stop >= entry:
            return 0.0
        per_unit = (entry - stop) + entry * (self.cfg.fee_rate * 2 + self.cfg.sell_tax_rate)
        qty = equity * self.cfg.risk_per_trade / per_unit
        return min(qty, equity * 0.95 / entry)  # jangan pernah lebih dari saldo

    def check_entry(
        self, equity: float, entry: float, stop: float, data_age_s: float, max_age_s: float
    ) -> Decision:
        self.update_equity(equity)
        if self.killed:
            return Decision(reason="kill switch aktif")
        if not 0 <= data_age_s <= max_age_s:
            return Decision(reason="data basi")
        if (self.day_start_equity - equity) / self.day_start_equity >= self.cfg.max_daily_loss:
            return Decision(reason="batas rugi harian tercapai")
        if self.open_positions >= self.cfg.max_open_positions:
            return Decision(reason="jumlah posisi maksimum")
        qty = self.position_size(equity, entry, stop)
        if qty <= 0:
            return Decision(reason="stop tidak valid")
        return Decision(qty=qty)


@dataclass(frozen=True, slots=True)
class LossUsage:
    """Rugi yang sudah terpakai dibanding batasnya, sebagai bagian dari modal (0.02 = 2%)."""

    used: float
    limit: float


def daily_loss_usage(cfg: BotConfig, state: BotState, today: date) -> LossUsage:
    """Rumus yang sama dengan `check_entry`. Hari UTC yang sudah berganti mulai lagi dari nol."""
    start = cfg.capital_usdt + state.day_start_pnl
    same_day = state.day == today.isoformat() and start > 0
    used = max(0.0, (state.day_start_pnl - state.pnl) / start) if same_day else 0.0
    return LossUsage(used, cfg.risk.max_daily_loss)


def total_loss_usage(cfg: BotConfig, state: BotState) -> LossUsage:
    """Rumus yang sama dengan `update_equity`, dihitung dari titik nol terakhir (`bot resume`)."""
    start = cfg.capital_usdt + state.baseline_pnl
    used = max(0.0, (state.baseline_pnl - state.pnl) / start) if start > 0 else 1.0
    return LossUsage(used, cfg.risk.max_total_drawdown)
