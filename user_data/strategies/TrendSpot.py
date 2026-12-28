"""Strategi longgar: beli selama tren naik di lilin 1 jam. DIPERKIRAKAN RUGI. Bukan jaminan apa pun.

Beli saat tutup > EMA cepat > EMA lambat (keadaan, bukan perpotongan, jadi jauh lebih sering masuk
daripada EmaCrossSpot). Jual saat tutup di bawah EMA lambat, atau kena stop (harga terendah N
lilin).

Perilaku yang diharapkan: sering keluar-masuk, sehingga biaya 0,1% per order dan pajak penjualan 1%
menghabiskan gerak harga yang tertangkap; hasil bersihnya diperkirakan negatif. Gunanya untuk
melihat alur order, pengaman, dan pair dinamis bekerja di demo. Ditolak di live. Ukuran posisi dan
izin entry tetap dari TradingGuard.
"""

from pandas import DataFrame

from bot_core.signals import add_trend_signals
from bot_engine.strategy import GuardedSpotStrategy


class TrendSpot(GuardedSpotStrategy):
    timeframe = "1h"  # tetap; konfigurasi lain ditolak bot_core.config dan pengaman
    # Sinyalnya keadaan, jadi tanpa batas ini bot bisa membeli di tengah lilin.
    ignore_buying_expired_candle_after = 900

    def add_signal_columns(self, dataframe: DataFrame) -> DataFrame:
        return add_trend_signals(dataframe, self.bot_cfg.strategy)

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[dataframe["cross_up"], "enter_long"] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[dataframe["cross_down"], "exit_long"] = 1
        return dataframe
