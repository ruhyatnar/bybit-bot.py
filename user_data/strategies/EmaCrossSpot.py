"""CONTOH strategi untuk menguji alur. Bukan strategi yang terbukti untung.

Beli saat EMA cepat memotong ke atas EMA lambat, jual saat memotong ke bawah atau kena stop
(harga terendah N lilin). Ukuran posisi dan izin entry selalu dari TradingGuard.
"""

from pandas import DataFrame

from bot_engine.strategy import GuardedSpotStrategy


class EmaCrossSpot(GuardedSpotStrategy):
    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[dataframe["cross_up"] & (dataframe["volume"] > 0), "enter_long"] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[dataframe["cross_down"], "exit_long"] = 1
        return dataframe
