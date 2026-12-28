"""Sinyal ACAK, hanya untuk menguji alur order di demo. Bukan strategi.

Diperkirakan rugi setelah biaya dan pajak. Ditolak di live. Ukuran posisi dan izin entry tetap dari
TradingGuard.
"""

from pandas import DataFrame

from bot_core.signals import add_random_signals
from bot_engine.strategy import GuardedSpotStrategy


class RandomSpot(GuardedSpotStrategy):
    chart_lines = (("window_high", "Batas atas"), ("stop_low", "Stop"))

    def add_signal_columns(self, dataframe: DataFrame) -> DataFrame:
        cfg = self.bot_cfg.strategy
        dataframe = add_random_signals(dataframe, cfg)
        # Hanya untuk grafik dashboard; tidak dipakai sinyal.
        dataframe["window_high"] = dataframe["high"].rolling(cfg.stop_lookback).max()
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[dataframe["cross_up"] & (dataframe["volume"] > 0), "enter_long"] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[dataframe["cross_down"], "exit_long"] = 1
        return dataframe
