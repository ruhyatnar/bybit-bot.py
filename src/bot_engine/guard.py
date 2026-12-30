"""Menghubungkan RiskGuard ke Freqtrade.

Freqtrade menelan error di callback strategi dan memakai nilai bawaan ("lanjutkan order").
Karena itu semua fungsi di sini gagal tertutup: ada error apa pun = tidak ada posisi baru.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from bot_core.config import (
    RESEARCH_STRATEGIES,
    TIMEFRAME_SECONDS,
    TREND_TIMEFRAME,
    TRENDING_STRATEGIES,
    BotConfig,
    ConfigError,
    Mode,
    PairMode,
)
from bot_core.pairs import pair_blacklist, pair_whitelist, pairlists
from bot_core.risk import RiskGuard
from bot_core.state import BotState, load_state

logger = logging.getLogger("bot.guard")


def assert_run_allowed(
    cfg: BotConfig, ft: dict[str, Any], live_flag: str | None, strategy: str
) -> None:
    """Tolak jalan jika konfigurasi Freqtrade tidak cocok dengan mode di config/bot.toml.

    `strategy` adalah strategi yang benar-benar dimuat Freqtrade. Ia bisa berbeda dari
    `strategy_name` di bot.toml kalau `freqtrade trade --strategy` dipakai langsung, jadi
    penolakan strategi riset dicek di sini juga.
    """
    mode = cfg.effective_mode(live_flag)
    if mode is Mode.LIVE and strategy in RESEARCH_STRATEGIES:
        raise ConfigError(f"ditolak: {strategy} masih strategi riset; belum boleh live")
    exchange = ft.get("exchange", {})
    demo = exchange.get("demo_trading") is True
    actual = Mode.DRYRUN if ft.get("dry_run", True) else Mode.DEMO if demo else Mode.LIVE
    if actual is not mode:
        raise ConfigError(f"ditolak: Freqtrade diatur ke {actual}, tapi mode bot adalah {mode}")
    if exchange.get("name") != "bybit":
        raise ConfigError("ditolak: bursa harus bybit")
    if ft.get("trading_mode", "spot") != "spot":
        raise ConfigError("ditolak: bot ini hanya untuk spot")
    expected = pair_whitelist(cfg)
    if exchange.get("pair_whitelist", []) != expected:
        raise ConfigError(f"ditolak: pasar harus persis [{', '.join(expected)}]")
    # Live selalu StaticPairList: effective_mode sudah menolak trending di luar demo.
    if ft.get("pairlists") != pairlists(cfg.pair_mode):
        raise ConfigError("ditolak: pairlists tidak sama dengan yang dibuat dari config/bot.toml")
    if cfg.pair_mode is PairMode.TRENDING:
        if exchange.get("pair_blacklist") != pair_blacklist(cfg.pair_mode):
            raise ConfigError("ditolak: pair_blacklist untuk mode trending diubah")
        if strategy not in TRENDING_STRATEGIES:
            raise ConfigError(f"ditolak: {strategy} tidak boleh memakai pair_mode trending")
    if strategy == "TrendSpot" and ft.get("timeframe") != TREND_TIMEFRAME:
        raise ConfigError(f"ditolak: TrendSpot hanya berjalan di timeframe {TREND_TIMEFRAME}")
    if ft.get("max_open_trades") != cfg.risk.max_open_positions:
        raise ConfigError("ditolak: max_open_trades tidak sama dengan max_open_positions")
    if ft.get("position_adjustment_enable") or ft.get("force_entry_enable"):
        raise ConfigError("ditolak: tambah posisi dan entry paksa tidak lewat pengaman risiko")


def pnl_after_tax(
    trades: Iterable[Any], price: Callable[[str], float], sell_tax: float, tax_in_fee: bool
) -> float:
    """Laba/rugi semua trade setelah biaya dan pajak penjualan, dalam USDT.

    Di dry-run dan backtest pajak sudah masuk ke biaya (`tax_in_fee`). Di demo dan live bursa tidak
    memotong pajak, jadi dikurangkan di sini. Posisi terbuka dihitung seolah dijual sekarang,
    di harga pasar `price(pair)` milik trade itu sendiri.
    """
    tax = 0.0 if tax_in_fee else sell_tax
    total = 0.0
    for t in trades:
        if t.is_open:
            if t.amount and t.open_rate:
                now = price(t.pair)
                total += t.calc_profit(now) - t.amount * now * tax
        else:
            total += (t.close_profit_abs or 0.0) - t.amount * (t.close_rate or 0.0) * tax
    return total


class TradingGuard:
    """RiskGuard + keadaan tersimpan + file KILL. Tidak mengimpor Freqtrade."""

    def __init__(
        self,
        cfg: BotConfig,
        state_file: Path | None = None,
        kill_file: Path | None = None,
        enforce_total_loss: bool = True,
    ) -> None:
        """`enforce_total_loss=False` hanya untuk backtest (tanpa state_file dan kill_file).

        Di backtest ekuitas awal guard adalah modal pada lilin pertama run, jadi kapan kill switch
        menyala bergantung pada tanggal mulai. Batas rugi total lalu hanya dicatat; batas harian,
        batas posisi, data basi, dan ekuitas tidak masuk akal tetap berlaku.
        """
        if not enforce_total_loss and (state_file or kill_file):
            raise ConfigError(
                "batas rugi total tidak boleh dilonggarkan di jalur trading (demo, dryrun, live)"
            )
        self.cfg = cfg
        self.state_file, self.kill_file = state_file, kill_file
        self.enforce_total_loss = enforce_total_loss
        self.would_kill_at: datetime | None = None
        """Waktu pertama batas rugi total terlewati saat tidak diberlakukan; None jika belum."""
        self.state = (load_state(state_file) if state_file else None) or BotState()
        self.risk = RiskGuard(cfg.risk, cfg.capital_usdt)
        self.risk.start_equity = cfg.capital_usdt + self.state.baseline_pnl
        if self.risk.start_equity <= 0:
            raise ConfigError("capital_usdt lebih kecil dari rugi yang sudah tercatat")
        self.risk.day_start_equity = cfg.capital_usdt + self.state.day_start_pnl
        self.risk.day = date.fromisoformat(self.state.day) if self.state.day else None
        self.risk.killed = self.state.killed
        self.risk.enforce_total_loss = enforce_total_loss
        self.ready = False
        """True hanya jika tick() terakhir berhasil."""
        self.reason = ""
        """Alasan stake() terakhir menolak; kosong jika diterima. Hanya untuk catatan."""

    @property
    def killed(self) -> bool:
        return self.risk.killed

    def tick(self, now: datetime, pnl: float, open_positions: int) -> None:
        """Perbarui ekuitas, hari, kill switch; simpan keadaan. Panggil tiap putaran bot."""
        self.ready = False
        was_killed = self.risk.killed
        if self.kill_file and self.kill_file.exists():
            self.risk.kill()
            self.state.kill_reason = self.state.kill_reason or "dinyalakan manual"
        self.risk.open_positions = open_positions
        self.risk.on_time(now, self.cfg.capital_usdt + pnl)
        if self.risk.killed and not was_killed:
            self.state.kill_reason = self.state.kill_reason or "batas rugi total tercapai"
            logger.critical("KILL SWITCH aktif: %s", self.state.kill_reason)
        if self.risk.total_loss_reached and self.would_kill_at is None:
            self.would_kill_at = now
            logger.warning(
                "Melewati batas rugi total pada %s; tidak diberlakukan karena bukan run trading",
                now.isoformat(),
            )
        s = self.state
        s.pnl, s.killed = pnl, self.risk.killed
        s.day = self.risk.day.isoformat() if self.risk.day else None
        s.day_start_pnl = self.risk.day_start_equity - self.cfg.capital_usdt
        s.updated_at = now.timestamp()
        if self.state_file:
            s.save(self.state_file)
        self.ready = True

    def stake(
        self,
        *,
        now: datetime,
        rate: float,
        stop: float,
        candle_open: datetime,
        timeframe: str,
        min_stake: float | None,
        max_stake: float,
        open_positions: int = 0,
    ) -> float:
        """Nilai order dalam USDT, atau 0 untuk menolak entry."""
        self.reason = ""
        if not self.ready:
            return self._reject("pengaman risiko belum siap")
        if self.kill_file and self.kill_file.exists():
            return self._reject("kill switch aktif")
        # Hitungan dari tick bisa sudah basi (misalnya dua sinyal dalam satu putaran). Yang lebih
        # besar yang dipakai, jadi argumen ini hanya bisa memperketat.
        self.risk.open_positions = max(self.risk.open_positions, open_positions)
        equity = self.cfg.capital_usdt + self.state.pnl
        # Pakai timeframe strategi; bot.toml belum tentu sama (BreakoutSpot 4 jam).
        seconds = TIMEFRAME_SECONDS[timeframe]
        candle_close = candle_open.timestamp() + seconds
        age = now.astimezone(UTC).timestamp() - candle_close
        decision = self.risk.check_entry(equity, rate, stop, age, 2 * seconds)
        if not decision.allowed:
            return self._reject(decision.reason)
        value = min(decision.qty * rate, max_stake)
        if min_stake and value < min_stake:
            # Freqtrade akan membulatkan ke atas sampai 30%; itu melanggar risk_per_trade.
            return self._reject(f"ukuran {value:.2f} di bawah minimum bursa {min_stake:.2f}")
        return value

    def _reject(self, reason: str) -> float:
        self.reason = reason
        logger.info("Entry ditolak: %s", reason)
        return 0.0
