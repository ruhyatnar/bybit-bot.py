"""Biaya dan pajak di satu tempat, supaya backtest dan laporan memakai rumus yang sama."""

from __future__ import annotations

from .config import RiskConfig


def buy_cost(value: float, risk: RiskConfig) -> float:
    """Uang yang keluar untuk membeli senilai `value`."""
    return value * (1 + risk.fee_rate)


def sell_proceeds(value: float, risk: RiskConfig) -> float:
    """Uang yang diterima dari penjualan senilai `value`, setelah biaya dan pajak penjualan."""
    return value * (1 - risk.fee_rate - risk.sell_tax_rate)


def freqtrade_fee(risk: RiskConfig) -> float:
    """Biaya per sisi untuk opsi `fee` Freqtrade yang mewakili biaya beli + jual + pajak jual.

    Freqtrade hanya punya satu angka biaya untuk dua sisi: hasil = (1 - f) / (1 + f).
    Kita cari f supaya rasionya sama persis dengan (1 - biaya - pajak) / (1 + biaya).
    """
    ratio = (1 - risk.fee_rate - risk.sell_tax_rate) / (1 + risk.fee_rate)
    return (1 - ratio) / (1 + ratio)
