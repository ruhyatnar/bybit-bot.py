"""Strategi sendiri: penembusan 100/50 di lilin 4 jam. Belum terbukti untung.

Beli saat tutup di atas harga tertinggi 100 lilin sebelumnya, jual saat tutup di bawah harga
terendah 50 lilin sebelumnya atau kena stop. Aturan ini satu dari 12 yang diuji
research/compare_rules.py, dan GUGUR di uji akhir (docs/RISET.md).
Lihat docs/FASE1.md. Ditolak di live.
"""

from pandas import DataFrame

from bot_core.signals import add_breakout_signals
from bot_engine.strategy import GuardedSpotStrategy


class BreakoutSpot(GuardedSpotStrategy):
    timeframe = "4h"
    chart_lines = (("channel_high", "Batas beli"), ("channel_low", "Batas jual"))
    # Setelah restart, jangan membeli dari sinyal yang sudah lama; harganya sudah lain.
    ignore_buying_expired_candle_after = 900

    def add_signal_columns(self, dataframe: DataFrame) -> DataFrame:
        cfg = self.bot_cfg.strategy
        return add_breakout_signals(dataframe, cfg.breakout_entry, cfg.breakout_exit)

    def warmup_candles(self) -> int:
        cfg = self.bot_cfg.strategy
        return max(cfg.breakout_entry, cfg.breakout_exit) + 2  # tepi sinyal butuh satu lilin lagi

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[dataframe["cross_up"] & (dataframe["volume"] > 0), "enter_long"] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[dataframe["cross_down"], "exit_long"] = 1
        return dataframe
