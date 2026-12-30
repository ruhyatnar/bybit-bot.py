"""Pengaman entry Freqtrade.

Hanya menahan pembelian baru; posisi terbuka tetap dijaga dan bisa dijual.
"""

from typing import Any

from bot_core.config import ConfigError

# Nilai disetujui pemilik, 30 Des 2026. Jangan dilonggarkan tanpa keputusan baru.
PROTECTIONS: list[dict[str, Any]] = [
    # Jeda 1 candle (1 jam) per pair setelah keluar dari posisi.
    {"method": "CooldownPeriod", "stop_duration_candles": 1},
    # 2 stop dalam 24 candle: kunci entry semua pair selama 12 candle.
    {
        "method": "StoplossGuard",
        "lookback_period_candles": 24,
        "trade_limit": 2,
        "stop_duration_candles": 12,
        "only_per_pair": False,
    },
    # Drawdown 5% dalam 72 candle: kunci entry selama 24 candle.
    {
        "method": "MaxDrawdown",
        "lookback_period_candles": 72,
        "trade_limit": 3,
        "stop_duration_candles": 24,
        "max_allowed_drawdown": 0.05,
    },
]


def assert_protections_pinned(strategy_protections: Any) -> None:
    """Pastikan daftar protections strategi sama persis dengan nilai terkunci."""
    if strategy_protections != PROTECTIONS:
        raise ConfigError(
            "protections strategi tidak sesuai nilai terkunci di bot_engine.protections"
        )
