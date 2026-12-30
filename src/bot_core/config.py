"""Konfigurasi bot. Bawaannya demo; live harus dinyalakan dengan sengaja dua kali."""

from __future__ import annotations

import math
import tomllib
from dataclasses import MISSING, dataclass, fields
from enum import StrEnum
from pathlib import Path
from typing import Any


class ConfigError(Exception):
    """Konfigurasi tidak valid."""


class LiveNotEnabledError(ConfigError):
    """Mode live diminta tanpa kedua saklar."""

    def __init__(self) -> None:
        super().__init__(
            "mode live ditolak: butuh LIVE_TRADING_ENABLED=true (di .env atau lingkungan) "
            'dan mode = "live" di konfigurasi'
        )


class Mode(StrEnum):
    DEMO = "demo"
    DRYRUN = "dryrun"
    LIVE = "live"


class PairMode(StrEnum):
    STATIC = "static"
    """Hanya `symbol`."""
    TRENDING = "trending"
    """Pair yang sedang naik (`bot_core.pairs`). Hanya demo, posisi terbuka tetap satu."""


STRATEGIES = ("EmaCrossSpot", "BreakoutSpot", "LgbmSpot", "RandomSpot", "TrendSpot")
RESEARCH_STRATEGIES = ("BreakoutSpot", "LgbmSpot", "RandomSpot", "TrendSpot")
"""Ditolak di mode live sampai lulus backtest dan 4 minggu demo (docs/BUILD_PLAN.md, Fase 3)."""
BREAKOUT_TIMEFRAME = "4h"
TREND_TIMEFRAME = "1h"
MAX_TEST_POSITIONS = 3
"""Posisi terbuka maksimal di demo dan dryrun, untuk mempercepat uji alur order. Live tetap 1."""
TRENDING_STRATEGIES = ("TrendSpot", "EmaCrossSpot")
"""Strategi yang boleh memakai pair_mode "trending". LgbmSpot dilatih untuk satu pasar, BreakoutSpot
hanya diuji di 4h, dan RandomSpot hanya untuk menguji alur order."""


@dataclass(frozen=True, slots=True)
class RiskConfig:
    risk_per_trade: float
    """Bagian saldo yang boleh hilang per trade, misalnya 0.005 = 0,5%."""
    max_daily_loss: float
    max_total_drawdown: float
    max_open_positions: int
    fee_rate: float
    """Biaya per order (Bybit spot non-VIP 0,1% = 0.001)."""
    sell_tax_rate: float
    """Pajak final atas nilai penjualan (PMK 50/2025): 0.01 di platform luar negeri."""


@dataclass(frozen=True, slots=True)
class StrategyConfig:
    ema_fast: int
    ema_slow: int
    stop_lookback: int
    breakout_entry: int = 100
    """BreakoutSpot: beli saat tutup di atas harga tertinggi sekian lilin sebelumnya."""
    breakout_exit: int = 50
    """BreakoutSpot: jual dan stop di harga terendah sekian lilin."""


@dataclass(frozen=True, slots=True)
class BotConfig:
    symbol: str
    timeframe: str
    capital_usdt: float
    strategy: StrategyConfig
    risk: RiskConfig
    mode: Mode = Mode.DEMO
    strategy_name: str = "EmaCrossSpot"
    pair_mode: PairMode = PairMode.STATIC

    @property
    def pair(self) -> str:
        """BTCUSDT -> BTC/USDT (format Freqtrade)."""
        return f"{self.symbol.removesuffix('USDT')}/USDT"

    def effective_mode(self, live_flag: str | None) -> Mode:
        """Mode yang benar-benar dipakai.

        Live hanya lolos jika LIVE_TRADING_ENABLED persis "true"; selain itu ditolak,
        bukan diam-diam turun ke demo.
        """
        if self.mode is Mode.LIVE and live_flag != "true":
            raise LiveNotEnabledError
        if self.mode is Mode.LIVE and self.strategy_name in RESEARCH_STRATEGIES:
            raise ConfigError(f"{self.strategy_name} masih strategi riset; belum boleh live")
        if self.pair_mode is PairMode.TRENDING and self.mode is not Mode.DEMO:
            raise ConfigError('pair_mode "trending" hanya untuk mode demo')
        return self.mode


def _section[T](cls: type[T], data: Any, name: str) -> T:
    if not isinstance(data, dict):
        raise ConfigError(f"bagian [{name}] tidak ada di konfigurasi")
    known = {f.name: f.type for f in fields(cls)}  # type: ignore[arg-type]
    required = {f.name for f in fields(cls) if f.default is MISSING}  # type: ignore[arg-type]
    if missing := sorted(required - data.keys()):
        raise ConfigError(f"[{name}] kurang: {', '.join(missing)}")
    if unknown := sorted(data.keys() - known.keys()):
        raise ConfigError(f"[{name}] tidak dikenal: {', '.join(unknown)}")
    values: dict[str, Any] = {}
    for key, kind in known.items():
        if key not in data:
            continue
        raw = data[key]
        is_int = isinstance(raw, int) and not isinstance(raw, bool)
        if kind == "int":
            if not is_int:
                raise ConfigError(f"[{name}] {key} harus bilangan bulat")
            values[key] = raw
        else:
            if not (is_int or isinstance(raw, float)) or not math.isfinite(raw):
                raise ConfigError(f"[{name}] {key} harus angka")
            values[key] = float(raw)
    return cls(**values)


def parse_config(text: str) -> BotConfig:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"konfigurasi tidak valid: {e}") from e
    known = {
        "mode", "symbol", "pair_mode", "timeframe", "capital_usdt", "strategy_name", "strategy",
        "risk",
    }  # fmt: skip
    if unknown := sorted(data.keys() - known):
        raise ConfigError(f"tidak dikenal: {', '.join(unknown)}")
    try:
        mode = Mode(data.get("mode", "demo"))
    except ValueError as e:
        raise ConfigError('mode harus "demo", "dryrun", atau "live"') from e
    try:
        pair_mode = PairMode(data.get("pair_mode", "static"))
    except ValueError as e:
        raise ConfigError('pair_mode harus "static" atau "trending"') from e
    symbol, timeframe = data.get("symbol"), data.get("timeframe")
    if not (isinstance(symbol, str) and symbol.isalnum() and symbol.isupper()) or not (
        symbol.endswith("USDT") and len(symbol) > 4
    ):
        raise ConfigError('symbol harus pasangan spot USDT, misalnya "BTCUSDT"')
    if timeframe not in TIMEFRAME_SECONDS:
        raise ConfigError(f"timeframe harus salah satu dari {', '.join(TIMEFRAME_SECONDS)}")
    strategy_name = data.get("strategy_name", "EmaCrossSpot")
    if strategy_name not in STRATEGIES:
        raise ConfigError(f"strategy_name harus salah satu dari {', '.join(STRATEGIES)}")
    capital = data.get("capital_usdt")
    if isinstance(capital, bool) or not isinstance(capital, int | float) or not 0 < capital < 1e9:
        raise ConfigError("capital_usdt harus lebih dari 0")
    cfg = BotConfig(
        mode=mode,
        strategy_name=strategy_name,
        pair_mode=pair_mode,
        symbol=symbol,
        timeframe=timeframe,
        capital_usdt=float(capital),
        strategy=_section(StrategyConfig, data.get("strategy"), "strategy"),
        risk=_section(RiskConfig, data.get("risk"), "risk"),
    )
    _validate(cfg)
    return cfg


def load_config(path: str | Path) -> BotConfig:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as e:
        raise ConfigError(f"gagal membaca {path}: {e.strerror}") from e
    return parse_config(text)


TIMEFRAME_SECONDS = {"5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400, "1d": 86400}


def _validate(cfg: BotConfig) -> None:
    r, s = cfg.risk, cfg.strategy
    checks = [
        (0 < r.risk_per_trade <= 0.02, "risk_per_trade harus di antara 0 dan 0.02"),
        (0 < r.max_daily_loss <= 0.10, "max_daily_loss harus di antara 0 dan 0.10"),
        (0 < r.max_total_drawdown <= 0.5, "max_total_drawdown harus di antara 0 dan 0.5"),
        (1 <= r.max_open_positions <= MAX_TEST_POSITIONS, "max_open_positions harus 1 sampai 3"),
        (
            r.max_open_positions == 1 or cfg.mode is not Mode.LIVE,
            "max_open_positions lebih dari 1 hanya untuk demo atau dryrun",
        ),
        (0 <= r.fee_rate < 0.01, "fee_rate harus di antara 0 dan 0.01"),
        (0 <= r.sell_tax_rate < 0.05, "sell_tax_rate harus di antara 0 dan 0.05"),
        (0 < s.ema_fast < s.ema_slow <= 400, "butuh 0 < ema_fast < ema_slow <= 400"),
        (1 < s.stop_lookback <= 200, "stop_lookback harus di antara 2 dan 200"),
        (
            1 < s.breakout_exit <= s.breakout_entry <= 400,
            "butuh 1 < breakout_exit <= breakout_entry <= 400",
        ),
        (
            cfg.strategy_name != "BreakoutSpot" or cfg.timeframe == BREAKOUT_TIMEFRAME,
            f"BreakoutSpot hanya diuji di timeframe {BREAKOUT_TIMEFRAME}",
        ),
        (
            cfg.strategy_name != "TrendSpot" or cfg.timeframe == TREND_TIMEFRAME,
            f"TrendSpot hanya berjalan di timeframe {TREND_TIMEFRAME}",
        ),
        (
            cfg.pair_mode is PairMode.STATIC or cfg.mode is Mode.DEMO,
            'pair_mode "trending" hanya untuk mode demo',
        ),
        (
            cfg.pair_mode is PairMode.STATIC or cfg.strategy_name in TRENDING_STRATEGIES,
            f'pair_mode "trending" hanya untuk {" atau ".join(TRENDING_STRATEGIES)}',
        ),
    ]
    for ok, message in checks:
        if not ok:
            raise ConfigError(f"nilai tidak masuk akal: {message}")
