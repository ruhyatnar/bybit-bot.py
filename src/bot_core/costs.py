"""Biaya dan pajak di satu tempat, supaya backtest dan laporan memakai rumus yang sama."""

from __future__ import annotations

import math

from .config import RiskConfig


def buy_cost(value: float, risk: RiskConfig) -> float:
    """Uang yang keluar untuk membeli senilai `value`."""
    return value * (1 + risk.fee_rate)


def sell_proceeds(value: float, risk: RiskConfig) -> float:
    """Uang yang diterima dari penjualan senilai `value`, setelah biaya dan pajak penjualan."""
    return value * (1 - risk.fee_rate - risk.sell_tax_rate)


def round_trip_cost(risk: RiskConfig) -> float:
    """Biaya satu kali beli lalu jual di harga yang sama, sebagai fraksi dari nilai beli.

    Dihitung dari `buy_cost` dan `sell_proceeds` supaya tidak ada rumus kedua yang bisa menyimpang:
    hasilnya 2 * biaya + pajak jual.
    """
    return buy_cost(1.0, risk) - sell_proceeds(1.0, risk)


def break_even_return(risk: RiskConfig) -> float:
    """Kenaikan harga (fraksi) yang membuat satu trade bersih nol setelah biaya dan pajak.

    Lebih besar dari `round_trip_cost` karena penjualan terjadi di harga yang sudah naik dan
    biaya jual dihitung dari nilai jual, bukan dari nilai beli.
    """
    kept = sell_proceeds(1.0, risk)
    if not math.isfinite(kept) or kept <= 0:
        raise ValueError("biaya dan pajak jual memakan seluruh nilai jual; impas tidak ada")
    return round_trip_cost(risk) / kept


def freqtrade_fee(risk: RiskConfig) -> float:
    """Biaya per sisi untuk opsi `fee` Freqtrade yang mewakili biaya beli + jual + pajak jual.

    Freqtrade hanya punya satu angka biaya untuk dua sisi: hasil = (1 - f) / (1 + f).
    Kita cari f supaya rasionya sama persis dengan (1 - biaya - pajak) / (1 + biaya).
    """
    ratio = (1 - risk.fee_rate - risk.sell_tax_rate) / (1 + risk.fee_rate)
    return (1 - ratio) / (1 + ratio)
