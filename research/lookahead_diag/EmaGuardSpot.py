"""Varian diagnostik, bukan strategi. Sama dengan EmaFixedSpot, tetapi stake dari TradingGuard
dipakai (tanpa protections, tanpa keluar karena kill switch). Guard tetap di-tick.
Pemakaian: --strategy-path research/lookahead_diag -s EmaGuardSpot
"""

from datetime import datetime
from typing import Any, ClassVar

from pandas import DataFrame

from bot_engine.strategy import GuardedSpotStrategy


class EmaGuardSpot(GuardedSpotStrategy):
    protections: ClassVar[list[Any]] = []

    def bot_start(self, **kwargs: Any) -> None:
        return None

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[dataframe["cross_up"] & (dataframe["volume"] > 0), "enter_long"] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[dataframe["cross_down"], "exit_long"] = 1
        return dataframe

    def custom_exit(
        self,
        pair: str,
        trade: Any,
        current_time: datetime,
        current_rate: float,
        current_profit: float,
        **kwargs: Any,
    ) -> None:
        self._tick(current_time, {pair: current_rate})
        return None
