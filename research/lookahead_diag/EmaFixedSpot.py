"""Varian diagnostik, bukan strategi. Sinyal sama dengan EmaCrossSpot, tanpa protections,
tanpa stake dari guard, dan tanpa keluar karena kill switch. Dipakai hanya untuk menguji
apakah bias lookahead berasal dari sinyal atau dari lapisan pengaman yang berbasis riwayat run.
Pemakaian: --strategy-path research/lookahead_diag -s EmaFixedSpot
"""

from typing import Any, ClassVar

from pandas import DataFrame

from bot_engine.strategy import GuardedSpotStrategy


class EmaFixedSpot(GuardedSpotStrategy):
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

    def custom_exit(self, *args: Any, **kwargs: Any) -> None:
        return None
