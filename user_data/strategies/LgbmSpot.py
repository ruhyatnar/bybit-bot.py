"""Strategi RISET dari model LightGBM di models/. Ditolak di mode live, dan bukan jaminan untung.

Beli saat peluang dari model di atas ambang, jual setelah HORIZON lilin atau kena stop. Bot menolak
jalan jika fitur, pasar, atau timeframe model tidak cocok. Lilin yang dipakai melatih tidak pernah
menghasilkan sinyal, supaya backtest tidak menilai model dengan data yang sudah dihafalnya.
"""

from datetime import datetime, timedelta

import pandas as pd
from freqtrade.exceptions import OperationalException
from freqtrade.persistence import Trade
from pandas import DataFrame

from bot_core.config import TIMEFRAME_SECONDS, ConfigError
from bot_core.features import HORIZON, WARMUP
from bot_core.model import SignalModel, model_path
from bot_engine.strategy import GuardedSpotStrategy


class LgbmSpot(GuardedSpotStrategy):
    def __init__(self, config: dict) -> None:
        super().__init__(config)
        try:
            self.model = SignalModel(model_path(self.project_root), self.bot_cfg)
        except ConfigError as e:
            raise OperationalException(str(e)) from e
        if self.model.info.shadow_only:
            raise OperationalException(
                "model ditolak: ditandai shadow_only (hanya untuk skor bayangan karena tidak lulus "
                "uji akhir yang untung); LgbmSpot tidak boleh memakainya untuk trading"
            )
        self.startup_candle_count = max(self.startup_candle_count, WARMUP)

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe = super().populate_indicators(dataframe, metadata)
        dataframe["p_up"] = self.model.probability(dataframe)
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        info = self.model.info
        unseen = dataframe["date"] > pd.Timestamp(info.trained_until, unit="ms", tz="UTC")
        buy = (dataframe["p_up"] > info.threshold) & unseen & (dataframe["volume"] > 0)
        dataframe.loc[buy, "enter_long"] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe

    def planned_exit(self, trade: Trade, current_time: datetime) -> str | None:
        held = current_time - trade.open_date_utc
        limit = timedelta(seconds=HORIZON * TIMEFRAME_SECONDS[self.timeframe])
        return "horizon" if held >= limit else None
