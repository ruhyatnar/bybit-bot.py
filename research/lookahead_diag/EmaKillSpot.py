"""Varian diagnostik, bukan strategi. Hanya jalur kill switch di exit yang aktif: protections
dimatikan, stake tetap 100 USDT, dan entry tidak diblokir oleh guard. Hasil 30 Des 2026:
11 sinyal exit bias dari 147 trade (lihat docs/FASE1.md).
Pemakaian: --strategy-path research/lookahead_diag -s EmaKillSpot
"""

from typing import Any, ClassVar

from pandas import DataFrame

from bot_engine.strategy import GuardedSpotStrategy


class EmaKillSpot(GuardedSpotStrategy):
    protections: ClassVar[list[Any]] = []

    def bot_start(self, **kwargs: Any) -> None:
        return None

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[dataframe["cross_up"] & (dataframe["volume"] > 0), "enter_long"] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[dataframe["cross_down"], "exit_long"] = 1
        return dataframe

    def custom_stake_amount(self, *args: Any, **kwargs: Any) -> float:
        return 100.0

    def confirm_trade_entry(self, *args: Any, **kwargs: Any) -> bool:
        return True
