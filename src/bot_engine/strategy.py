"""Dasar semua strategi bot: ukuran posisi, stop, kill switch, dan keadaan selalu dari TradingGuard.

Strategi turunannya hanya menentukan sinyal. Freqtrade menelan error di callback, jadi semua
callback di sini gagal tertutup.
"""

import logging
from datetime import UTC, datetime
from typing import Any

from freqtrade.enums import RunMode
from freqtrade.exceptions import OperationalException
from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy, stoploss_from_absolute
from pandas import DataFrame

from bot_core.config import TIMEFRAME_SECONDS
from bot_core.env import load_project
from bot_core.signals import add_signals
from bot_core.state import chart_path, kill_path, state_path, write_json

from .guard import TradingGuard, assert_run_allowed, pnl_after_tax

logger = logging.getLogger("bot.strategy")
CHART_CANDLES = 500


class GuardedSpotStrategy(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = False
    minimal_roi = {"0": 100}  # praktis mati; keluar lewat sinyal, stop, atau kill switch
    # Cadangan jika custom_stoploss gagal. Setelah order terisi, custom_stoploss boleh memasang
    # stop yang lebih jauh dari ini; ukuran posisi sudah dihitung dari jarak stop yang sebenarnya.
    stoploss = -0.15
    use_custom_stoploss = True
    use_exit_signal = True
    exit_profit_only = False
    process_only_new_candles = True
    # Dua garis untuk dashboard: (kolom, label).
    chart_lines = (("ema_fast", "EMA cepat"), ("ema_slow", "EMA lambat"))

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        try:
            root, self.bot_cfg, env = load_project()
            self.project_root = root
            # RunMode.LIVE = Freqtrade mengirim order ke bursa (demo maupun live).
            trading = config.get("runmode") in (RunMode.LIVE, RunMode.DRY_RUN)
            if trading:
                assert_run_allowed(
                    self.bot_cfg, config, env.get("LIVE_TRADING_ENABLED"), type(self).__name__
                )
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
        self.startup_candle_count = self.warmup_candles()
        self._stops: dict[int, float] = {}
        self._kill_sent = False

    def add_signal_columns(self, dataframe: DataFrame) -> DataFrame:
        """Kolom cross_up, cross_down, stop_low, dan kolom garis grafik."""
        return add_signals(dataframe, self.bot_cfg.strategy)

    def warmup_candles(self) -> int:
        return self.bot_cfg.strategy.ema_slow * 4

    def populate_indicators(self, dataframe: DataFrame, metadata: dict[str, Any]) -> DataFrame:
        dataframe = self.add_signal_columns(dataframe)
        if self.trading:
            self._publish_chart(dataframe)
        return dataframe

    def _publish_chart(self, df: DataFrame) -> None:
        """Tulis lilin strategi untuk dashboard. Gagal menulis tidak mengubah trading."""
        try:
            lines = [column for column, _ in self.chart_lines]
            columns = ["open", "high", "low", "close", *lines]
            last = df.dropna(subset=lines).tail(CHART_CANDLES)  # NaN bukan JSON yang sah
            times = [int(d.timestamp()) for d in last["date"]]
            rows = last[columns].astype(float).to_numpy().tolist()
            candles = [[t, *row] for t, row in zip(times, rows, strict=True)]
            labels = [label for _, label in self.chart_lines]
            write_json(self._chart_file, {"candles": candles, "lines": labels})
        except Exception:
            logger.exception("Data grafik untuk dashboard gagal ditulis")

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

    def bot_loop_start(self, current_time: datetime, **kwargs: Any) -> None:
        self.guard.ready = False  # tick yang gagal = tidak ada entry di putaran ini
        self._tick(current_time)

    def custom_stake_amount(
        self, pair: str, current_time: datetime, current_rate: float, proposed_stake: float,
        min_stake: float | None, max_stake: float, leverage: float, entry_tag: str | None,
        side: str, **kwargs: Any,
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
        current_time: datetime, entry_tag: str | None, side: str, **kwargs: Any,
    ) -> bool:  # fmt: skip
        return self.guard.ready and not self.guard.killed and side == "long"

    def custom_exit(
        self, pair: str, trade: Trade, current_time: datetime, current_rate: float,
        current_profit: float, **kwargs: Any,
    ) -> str | None:  # fmt: skip
        self._tick(current_time, current_rate)
        return "kill_switch" if self.guard.killed else self.planned_exit(trade, current_time)

    def planned_exit(self, trade: Trade, current_time: datetime) -> str | None:
        """Alasan keluar tambahan milik strategi, di luar sinyal, stop, dan kill switch."""
        return None

    def custom_stoploss(
        self, pair: str, trade: Trade, current_time: datetime, current_rate: float,
        current_profit: float, after_fill: bool, **kwargs: Any,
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
