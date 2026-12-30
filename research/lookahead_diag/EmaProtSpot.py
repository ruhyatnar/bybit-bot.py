"""Varian diagnostik, bukan strategi. Sama dengan EmaFixedSpot, tetapi protections aktif
(PROTECTIONS dari strategi). Stake tetap 100 USDT dan tanpa keluar karena kill switch.
Pemakaian: --strategy-path research/lookahead_diag -s EmaProtSpot
"""

from typing import Any

from pandas import DataFrame

from bot_engine.strategy import GuardedSpotStrategy


class EmaProtSpot(GuardedSpotStrategy):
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

    def custom_exit(self, *args: Any, **kwargs: Any) -> None:
        return None
