"""Dasar semua strategi bot: ukuran posisi, stop, kill switch, dan keadaan selalu dari TradingGuard.

Strategi turunannya hanya menentukan sinyal. Freqtrade menelan error di callback, jadi semua
callback di sini gagal tertutup.
"""

import logging
import math
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from freqtrade.enums import RunMode
from freqtrade.exceptions import OperationalException
from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy, stoploss_from_absolute
from pandas import DataFrame

from bot_core.config import TIMEFRAME_SECONDS, ConfigError
from bot_core.env import load_project
from bot_core.features import add_features
from bot_core.model import SignalModel, model_path
from bot_core.orphans import find_orphans
from bot_core.pairs import require_pair
from bot_core.signal_journal import append, pairs_record, signal_record
from bot_core.signals import add_signals
from bot_core.state import (
    chart_path,
    kill_path,
    orphans_path,
    pairs_path,
    signals_path,
    state_path,
    write_json,
)

from .guard import TradingGuard, assert_run_allowed, pnl_after_tax
from .protections import PROTECTIONS, assert_protections_pinned

logger = logging.getLogger("bot.strategy")
CHART_CANDLES = 500
CHART_WRITE_INTERVAL_S = 5.0
ORPHAN_CHECK_INTERVAL_S = 300.0
ORPHAN_LOOKBACK = timedelta(hours=24)


class GuardedSpotStrategy(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = False
    minimal_roi = {"0": 100}  # praktis mati; keluar lewat sinyal, stop, atau kill switch
    # Cadangan jika custom_stoploss gagal. Setelah order terisi, custom_stoploss boleh memasang
    # stop yang lebih jauh dari ini; ukuran posisi sudah dihitung dari jarak stop yang sebenarnya.
    stoploss = -0.15
    use_custom_stoploss = True
    protections = PROTECTIONS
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
                enforce_total_loss=trading,
            )
        except Exception as e:
            raise OperationalException(str(e)) from e
        self._chart_file = chart_path(root, self.bot_cfg.mode)
        self._signal_file = signals_path(root, self.bot_cfg.mode)
        self._pairs_file = pairs_path(root, self.bot_cfg.mode)
        self._orphans_file = orphans_path(root, self.bot_cfg.mode)
        self._orphan_checked_at: float | None = None
        self._orphans_reported: set[str] = set()
        self._journaled: dict[str, tuple[Any, ...]] = {}
        self._pairs_journaled: tuple[str, list[str]] | None = None
        self.tax_in_fee = bool(config.get("dry_run", True))
        self.trading = trading
        # Demo dan live: order sungguhan ada di bursa dan bisa tertinggal di luar database bot.
        self.exchange_orders = trading and not config.get("dry_run", True)
        self._shadow_model = self._load_shadow_model() if trading else None
        self.startup_candle_count = self.warmup_candles()
        self._stops: dict[int, float] = {}
        self._kill_sent = False
        self._charts: dict[str, dict[str, Any]] = {}
        self._chart_written: tuple[str, tuple[str, ...], tuple[tuple[Any, ...], ...]] | None = None
        self._chart_written_at: float | None = None

    def add_signal_columns(self, dataframe: DataFrame) -> DataFrame:
        """Kolom cross_up, cross_down, stop_low, dan kolom garis grafik."""
        return add_signals(dataframe, self.bot_cfg.strategy)

    def warmup_candles(self) -> int:
        return self.bot_cfg.strategy.ema_slow * 4

    def populate_indicators(self, dataframe: DataFrame, metadata: dict[str, Any]) -> DataFrame:
        dataframe = self.add_signal_columns(dataframe)
        if self.trading:
            self._publish_chart(metadata["pair"], dataframe)
        return dataframe

    def _publish_chart(self, pair: str, df: DataFrame) -> None:
        """Simpan lilin per pair untuk dashboard. Gagal di sini tidak mengubah trading."""
        try:
            lines = [column for column, _ in self.chart_lines]
            columns = ["open", "high", "low", "close", *lines]
            last = df.dropna(subset=lines).tail(CHART_CANDLES)  # NaN bukan JSON yang sah
            times = [int(d.timestamp()) for d in last["date"]]
            rows = last[columns].astype(float).to_numpy().tolist()
            candles = [[t, *row] for t, row in zip(times, rows, strict=True)]
            prev = self._charts.get(pair)
            prev_candles = prev.get("candles") if prev else None
            if candles and prev_candles and prev_candles[-1][0] > candles[-1][0]:
                # Pertahankan lilin berjalan yang lebih baru dan selaraskan indikator sementara.
                candles.append([*prev_candles[-1][:5], *candles[-1][5:]])
                if len(candles) > CHART_CANDLES:
                    del candles[:-CHART_CANDLES]
            labels = [label for _, label in self.chart_lines]
            self._charts[pair] = {"pair": pair, "candles": candles, "lines": labels}
            self._write_chart(force_pair=pair)
        except Exception:
            logger.exception("Data grafik untuk dashboard gagal dibuat")

    def _display_pair(self, held: list[str] | None = None) -> str | None:
        """Pilih satu pair grafik: posisi terbuka, lalu pair di config, lalu urutan whitelist."""
        if held is None:
            held = [t.pair for t in Trade.get_trades_proxy(is_open=True)]
        listed = sorted(self.dp.current_whitelist(), key=lambda p: p != self.bot_cfg.pair)
        return next((p for p in [*held, *listed] if p in self._charts), None)

    def _update_live_chart(self, now: datetime, known: dict[str, float], held: list[str]) -> None:
        """Perbarui lilin berjalan dengan harga live lalu tulis grafik (dibatasi interval)."""
        try:
            pair = self._display_pair(held)
            if pair is None:
                return
            candles = self._charts[pair].get("candles")
            if candles:
                try:
                    price = float(known[pair]) if pair in known else self._price(pair)
                except Exception:
                    logger.exception("Harga live untuk lilin berjalan gagal diambil")
                else:
                    if math.isfinite(price) and price > 0:
                        interval = TIMEFRAME_SECONDS[self.timeframe]
                        bucket = (int(now.astimezone(UTC).timestamp()) // interval) * interval
                        last_candle = candles[-1]
                        if bucket == last_candle[0]:
                            last_candle[2] = max(float(last_candle[2]), price)
                            last_candle[3] = min(float(last_candle[3]), price)
                            last_candle[4] = price
                        elif bucket > last_candle[0]:
                            # Indikator dibawa maju sementara hingga analisis lilin tertutup
                            # berikutnya berjalan.
                            candles.append([bucket, price, price, price, price, *last_candle[5:]])
                            if len(candles) > CHART_CANDLES:
                                del candles[:-CHART_CANDLES]
            self._write_chart(now=now, pair=pair)
        except Exception:
            logger.exception("Lilin berjalan untuk dashboard gagal diperbarui")

    def _write_chart(
        self,
        *,
        now: datetime | None = None,
        held: list[str] | None = None,
        pair: str | None = None,
        force_pair: str | None = None,
    ) -> None:
        """Satu grafik saja: pair yang posisinya terbuka, lalu pair di config, lalu urutan daftar.

        Dipanggil juga tiap putaran, karena pair yang baru dibeli tidak dianalisis ulang sampai
        lilin berikutnya. Penulisan dibatasi `CHART_WRITE_INTERVAL_S` detik kecuali pair berubah
        atau ada lilin tertutup baru dari `_publish_chart`.
        """
        try:
            if pair is None:
                pair = self._display_pair(held)
            if pair is None:
                return
            chart = self._charts[pair]
            snapshot = (
                pair,
                tuple(chart["lines"]),
                tuple(tuple(row) for row in chart["candles"]),
            )
            now_ts = (now or datetime.now(UTC)).astimezone(UTC).timestamp()
            forced = force_pair is not None and pair == force_pair
            pair_changed = self._chart_written is None or self._chart_written[0] != pair
            if not forced and not pair_changed:
                if snapshot == self._chart_written:
                    return
                elapsed = (
                    float("inf")
                    if self._chart_written_at is None
                    else now_ts - self._chart_written_at
                )
                if 0 <= elapsed < CHART_WRITE_INTERVAL_S:
                    return
            payload = {**chart, "updated_at": now_ts}
            write_json(self._chart_file, payload)
            self._chart_written = snapshot
            self._chart_written_at = now_ts
        except Exception:
            logger.exception("Data grafik untuk dashboard gagal ditulis")

    # --- Risiko ---

    def _price(self, pair: str) -> float:
        if self.trading:
            last = self.dp.ticker(pair).get("last")
            if last:
                return float(last)
        df, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
        return float(df["close"].iloc[-1])

    def _tick(self, now: datetime, rates: dict[str, float] | None = None) -> None:
        """`rates` = harga yang sudah diketahui, hanya berlaku untuk pair yang disebut."""
        known = dict(rates) if rates else {}
        trades = Trade.get_trades_proxy()

        def price_for(pair: str) -> float:
            if pair not in known:
                known[pair] = self._price(pair)
            return known[pair]

        pnl = pnl_after_tax(
            trades,
            price_for,
            self.bot_cfg.risk.sell_tax_rate,
            self.tax_in_fee,
        )
        self.guard.tick(now, pnl, sum(t.is_open for t in trades))
        if self.guard.killed and self.trading and not self._kill_sent:
            self._kill_sent = True
            self.dp.send_msg(f"KILL SWITCH aktif: {self.guard.state.kill_reason}", always_send=True)
        if self.trading:
            self._update_live_chart(now, known, [t.pair for t in trades if t.is_open])

    def bot_start(self, **kwargs: Any) -> None:
        assert_protections_pinned(self.protections)
        super().bot_start(**kwargs)

    def bot_loop_start(self, current_time: datetime, **kwargs: Any) -> None:
        self.guard.ready = False  # tick yang gagal = tidak ada entry di putaran ini
        self._tick(current_time)
        if self.trading:
            self._journal_pairs(current_time)
        if self.exchange_orders:
            self._check_orphans(current_time)

    def _check_orphans(self, now: datetime) -> None:
        """Cari order di bursa yang tidak ada di database bot, paling sering tiap 5 menit.

        Hanya mengamati dan memperingatkan: tidak membatalkan atau menjual apa pun, karena order itu
        bisa milik pemilik. Gagal di sini hanya masuk log dan tidak memengaruhi trading.
        """
        ts = now.timestamp()
        if self._orphan_checked_at is not None and ts - self._orphan_checked_at < (
            ORPHAN_CHECK_INTERVAL_S
        ):
            return
        self._orphan_checked_at = ts
        try:
            exchange = self.dp._exchange
            if exchange is None:
                return
            since = now - ORPHAN_LOOKBACK
            trades = Trade.get_trades_proxy()
            known = {str(o.order_id) for t in trades for o in t.orders}
            pairs = set(self.dp.current_whitelist())
            pairs.update(
                t.pair
                for t in trades
                if t.is_open or (t.close_date_utc is not None and t.close_date_utc >= since)
            )
            orders = [o for pair in sorted(pairs) for o in exchange.fetch_orders(pair, since)]
            orphans = find_orphans(orders, known)
            write_json(
                self._orphans_file,
                {"checked_at": ts, "lookback_hours": 24, "pairs": len(pairs), "orphans": orphans},
            )
            for o in orphans:
                if o["id"] in self._orphans_reported:
                    continue
                self._orphans_reported.add(o["id"])
                msg = (
                    f"Order orphan di bursa: {o['pair']} {o['side']} {o['status']} "
                    f"(terisi {o['filled']:g}, id {o['id']}). Tidak tercatat di bot; "
                    "periksa manual."
                )
                logger.warning(msg)
                self.dp.send_msg(msg, always_send=True)
        except Exception:
            logger.exception("Pemeriksaan order orphan gagal; trading tidak berubah")

    def _journal_pairs(self, now: datetime) -> None:
        """Catat whitelist pair aktif saat berubah atau minimal sekali sehari (UTC).

        Hanya pengamatan: gagal di sini hanya masuk log dan tidak memengaruhi trading.
        """
        try:
            record = pairs_record(
                now=now,
                mode=self.bot_cfg.mode,
                timeframe=self.timeframe,
                pairs=self.dp.current_whitelist(),
            )
            key = (now.astimezone(UTC).date().isoformat(), record["pairs"])
            if self._pairs_journaled == key:
                return
            if append(self._pairs_file, record):
                self._pairs_journaled = key
        except Exception:
            logger.exception("Jurnal whitelist pair gagal; trading tidak berubah")

    def _load_shadow_model(self) -> SignalModel | None:
        """Muat model LightGBM bayangan sekali saat start. Gagal memuat hanya masuk log."""
        try:
            path = model_path(self.project_root)
            if not path.exists():
                logger.info("Model bayangan %s tidak ada; shadow_p_up diisi null", path.name)
                return None
            return SignalModel(path, self.bot_cfg)
        except ConfigError as e:
            logger.warning("Model bayangan tidak dimuat (%s); shadow_p_up diisi null", e)
        except Exception:
            logger.exception("Model bayangan gagal dimuat; shadow_p_up diisi null")
        return None

    def _shadow_score(self, pair: str, df: DataFrame) -> float | None:
        """Peluang naik bayangan pada lilin terakhir. Gagal di sini hanya menghasilkan None."""
        model = self._shadow_model
        if model is None:
            return None
        if pair.replace("/", "") != model.info.symbol or self.timeframe != model.info.timeframe:
            return None
        try:
            value = float(model.probability(df).iloc[-1])
        except Exception:
            logger.exception("Skor bayangan gagal dihitung; shadow_p_up diisi null")
            return None
        return value if math.isfinite(value) else None

    def custom_stake_amount(
        self, pair: str, current_time: datetime, current_rate: float, proposed_stake: float,
        min_stake: float | None, max_stake: float, leverage: float, entry_tag: str | None,
        side: str, **kwargs: Any,
    ) -> float:  # fmt: skip
        try:
            df, _ = self.dp.get_analyzed_dataframe(require_pair(pair), self.timeframe)
            last = df.iloc[-1]
            stop = float(last["stop_low"])
            stake = self.guard.stake(
                now=current_time,
                rate=current_rate,
                stop=stop,
                candle_open=last["date"].to_pydatetime(),
                timeframe=self.timeframe,
                min_stake=min_stake,
                max_stake=max_stake,
                open_positions=Trade.get_open_trade_count(),
            )
        except Exception:
            logger.exception("Pengaman risiko error; entry dibatalkan")
            return 0.0
        self._journal_signal(pair, current_time, current_rate, stop, stake, df)
        return stake

    def _journal_signal(
        self, pair: str, now: datetime, rate: float, stop: float, stake: float, df: DataFrame
    ) -> None:
        """Catat keputusan pengaman. Hanya pengamatan: gagal di sini tidak mengubah apa pun.

        Freqtrade mencoba entry lagi tiap putaran selama sinyalnya masih ada, jadi keputusan yang
        sama untuk lilin yang sama hanya ditulis sekali. Backtest tidak dicatat.
        """
        try:
            if not self.trading:
                return
            candle_open = df.iloc[-1]["date"].to_pydatetime()
            reason = self.guard.reason
            # Angka di alasan (ukuran order) berubah mengikuti harga, jadi tidak ikut dibandingkan.
            key = (candle_open, stake > 0, re.sub(r"[\d.]+", "", reason))
            if self._journaled.get(pair) == key:
                return
            record = signal_record(
                now=now,
                pair=pair,
                timeframe=self.timeframe,
                mode=self.bot_cfg.mode,
                allowed=stake > 0,
                reason=reason,
                stake_usdt=stake,
                rate=rate,
                stop=stop,
                candle_open=candle_open,
                candle=add_features(df).iloc[-1].to_dict(),
                shadow_p_up=self._shadow_score(pair, df),
            )
            if append(self._signal_file, record):
                self._journaled[pair] = key
        except Exception:
            logger.exception("Jurnal sinyal gagal; keputusan entry tidak berubah")

    def confirm_trade_entry(
        self, pair: str, order_type: str, amount: float, rate: float, time_in_force: str,
        current_time: datetime, entry_tag: str | None, side: str, **kwargs: Any,
    ) -> bool:  # fmt: skip
        return self.guard.ready and not self.guard.killed and side == "long"

    def custom_exit(
        self, pair: str, trade: Trade, current_time: datetime, current_rate: float,
        current_profit: float, **kwargs: Any,
    ) -> str | None:  # fmt: skip
        self._tick(current_time, {pair: current_rate})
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
