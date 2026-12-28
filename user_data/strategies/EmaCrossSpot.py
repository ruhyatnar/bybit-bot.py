"""CONTOH strategi untuk menguji alur. Bukan strategi yang terbukti untung.

Beli saat EMA cepat memotong ke atas EMA lambat, jual saat memotong ke bawah atau kena stop
(harga terendah N lilin). Ukuran posisi dan izin entry selalu dari TradingGuard.
"""

import logging
from datetime import UTC, datetime

from freqtrade.enums import RunMode
from freqtrade.exceptions import OperationalException
from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy, stoploss_from_absolute
from pandas import DataFrame

from bot_core.config import TIMEFRAME_SECONDS
from bot_core.env import load_project
from bot_core.signals import add_signals
from bot_core.state import chart_path, kill_path, state_path, write_json
from bot_engine.guard import TradingGuard, assert_run_allowed, pnl_after_tax

logger = logging.getLogger("bot.strategy")
CHART_CANDLES = 500


class EmaCrossSpot(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = False
    minimal_roi = {"0": 100}  # praktis mati; keluar lewat sinyal, stop, atau kill switch
    stoploss = -0.15  # batas terluar; stop sebenarnya dari custom_stoploss
    use_custom_stoploss = True
    use_exit_signal = True
    exit_profit_only = False
    process_only_new_candles = True

    def __init__(self, config: dict) -> None:
        super().__init__(config)
        try:
            root, self.bot_cfg, env = load_project()
            # RunMode.LIVE = Freqtrade mengirim order ke bursa (demo maupun live).
            trading = config.get("runmode") in (RunMode.LIVE, RunMode.DRY_RUN)
            if trading:
                assert_run_allowed(self.bot_cfg, config, env.get("LIVE_TRADING_ENABLED"))
            self.guard = TradingGuard(
                self.bot_cfg,
                state_path(root, self.bot_cfg.mode) if trading else None,
                kill_path(root) if trading else None,
            )
        except Exception as e:
            raise OperationalException(str(e)) from e
        self._chart_file = chart_path(root, self.bot_cfg.mode)
        self.tax_in_fee = bool(config.get("dry_run", True))
        self.trading = trading
        self.startup_candle_count = self.bot_cfg.strategy.ema_slow * 4
        self._stops: dict[int, float] = {}
        self._kill_sent = False

    # --- Sinyal ---

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe = add_signals(dataframe, self.bot_cfg.strategy)
        if self.trading:
            self._publish_chart(dataframe)
        return dataframe

    def _publish_chart(self, df: DataFrame) -> None:
        """Tulis lilin strategi untuk dashboard. Gagal menulis tidak mengubah trading."""
        try:
            columns = ["open", "high", "low", "close", "ema_fast", "ema_slow"]
            last = df.tail(CHART_CANDLES)
            times = [int(d.timestamp()) for d in last["date"]]
            rows = last[columns].astype(float).to_numpy().tolist()
            candles = [[t, *row] for t, row in zip(times, rows, strict=True)]
            write_json(self._chart_file, {"candles": candles})
        except Exception:
            logger.exception("Data grafik untuk dashboard gagal ditulis")

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[dataframe["cross_up"] & (dataframe["volume"] > 0), "enter_long"] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[dataframe["cross_down"], "exit_long"] = 1
        return dataframe

    # --- Risiko ---

    def _price(self) -> float:
        if self.trading:
            last = self.dp.ticker(self.bot_cfg.pair).get("last")
            if last:
                return float(last)
        df, _ = self.dp.get_analyzed_dataframe(self.bot_cfg.pair, self.timeframe)
        return float(df["close"].iloc[-1])

    def _tick(self, now: datetime, price: float | None = None) -> None:
        trades = Trade.get_trades_proxy()
        pnl = pnl_after_tax(
            trades,
            self._price if price is None else lambda: price,
            self.bot_cfg.risk.sell_tax_rate,
            self.tax_in_fee,
        )
        self.guard.tick(now, pnl, sum(t.is_open for t in trades))
        if self.guard.killed and self.trading and not self._kill_sent:
            self._kill_sent = True
            self.dp.send_msg(f"KILL SWITCH aktif: {self.guard.state.kill_reason}", always_send=True)

    def bot_loop_start(self, current_time: datetime, **kwargs) -> None:
        self.guard.ready = False  # tick yang gagal = tidak ada entry di putaran ini
        self._tick(current_time)

    def custom_stake_amount(
        self, pair: str, current_time: datetime, current_rate: float, proposed_stake: float,
        min_stake: float | None, max_stake: float, leverage: float, entry_tag: str | None,
        side: str, **kwargs,
    ) -> float:  # fmt: skip
        try:
            df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
            last = df.iloc[-1]
            return self.guard.stake(
                now=current_time,
                rate=current_rate,
                stop=float(last["stop_low"]),
                candle_open=last["date"].to_pydatetime(),
                min_stake=min_stake,
                max_stake=max_stake,
            )
        except Exception:
            logger.exception("Pengaman risiko error; entry dibatalkan")
            return 0.0

    def confirm_trade_entry(
        self, pair: str, order_type: str, amount: float, rate: float, time_in_force: str,
        current_time: datetime, entry_tag: str | None, side: str, **kwargs,
    ) -> bool:  # fmt: skip
        return self.guard.ready and not self.guard.killed and side == "long"

    def custom_exit(
        self, pair: str, trade: Trade, current_time: datetime, current_rate: float,
        current_profit: float, **kwargs,
    ) -> str | None:  # fmt: skip
        self._tick(current_time, current_rate)
        return "kill_switch" if self.guard.killed else None

    def custom_stoploss(
        self, pair: str, trade: Trade, current_time: datetime, current_rate: float,
        current_profit: float, after_fill: bool, **kwargs,
    ) -> float | None:  # fmt: skip
        """Stop tetap di harga terendah N lilin sebelum pembelian; Freqtrade ikut menyimpannya."""
        if trade.id not in self._stops:
            df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
            closed = df["date"].map(lambda d: d.timestamp()) + TIMEFRAME_SECONDS[self.timeframe]
            before = df.loc[closed <= trade.open_date_utc.astimezone(UTC).timestamp(), "stop_low"]
            if before.empty:
                return None  # lilin lama sudah tidak ada; stop yang tersimpan tetap berlaku
            self._stops[trade.id] = float(before.iloc[-1])
        return stoploss_from_absolute(self._stops[trade.id], current_rate) or None
