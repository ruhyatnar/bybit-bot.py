"""Pasar yang boleh ditradingkan: satu pair tetap, atau pair yang sedang naik (hanya demo).

Satu-satunya sumber untuk blok `pairlists` dan daftar pair di konfigurasi Freqtrade. Pengaman di
`bot_engine.guard` menolak jalan jika isinya berbeda. Posisi terbuka tetap satu di kedua mode.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from .config import BotConfig, PairMode

# Urutan penting: daftar dibuat dari volume, disaring, lalu diurutkan dari kenaikan 24 jam terbesar.
_TRENDING: list[dict[str, Any]] = [
    {
        "method": "VolumePairList",
        "number_assets": 30,
        "sort_key": "quoteVolume",
        "min_value": 10_000_000,  # USDT dalam 24 jam
    },
    # Saham bertoken dibuang lewat `symbolType` pasar Bybit, karena namanya (AAPLX, TSLAX) tidak
    # bisa dibedakan dari koin biasa (AVAX, TRX).
    *(
        {
            "method": "PairInformationFilter",
            "selection_mode": "blacklist",
            "info_key": "info.symbolType",
            "info_compare_value": kind,
        }
        for kind in ("xstocks", "mstocks")
    ),
    {"method": "AgeFilter", "min_days_listed": 30},
    {"method": "SpreadFilter", "max_spread_ratio": 0.002},
    {
        "method": "PercentChangePairList",
        "sort_direction": "desc",
        # Tanpa batas bawah: saat pasar turun, "naik saja" tidak menyisakan pair sama sekali.
        "max_value": 25,  # batas atas supaya tidak mengejar lonjakan harga
        "number_assets": 8,
    },
]

_STABLECOINS = (
    "USDC|DAI|FDUSD|TUSD|USDD|USDE|USDP|PYUSD|USD1|RLUSD|USDTB|USDQ|USDR|BUSD|GUSD|FRAX|LUSD|XUSD|"
    "EUR|EURC|EURI|EURR|EURT|GBP|AUD|BRL|TRY"
)
# Akhiran UP/DOWN hanya untuk koin induk ini, supaya JUP dan koin sejenis tidak ikut terbuang.
_LEVERAGED_BASES = "BTC|ETH|BNB|XRP|SOL|ADA|DOGE|DOT|LINK|LTC"
_TRENDING_BLACKLIST = [
    f"({_STABLECOINS})/.*",
    f".*/({_STABLECOINS})",
    r".*[2-5][LS]/.*",  # token leverage: BTC3L, ETH3S, BTC5L, ...
    f"({_LEVERAGED_BASES})(UP|DOWN|BULL|BEAR)/.*",
]

_PAIR = re.compile(r"[A-Z0-9]{1,30}/USDT")


def pairlists(mode: PairMode) -> list[dict[str, Any]]:
    """Blok `pairlists` Freqtrade. Selalu salinan baru."""
    if mode is PairMode.TRENDING:
        return copy.deepcopy(_TRENDING)
    return [{"method": "StaticPairList"}]


def pair_whitelist(cfg: BotConfig) -> list[str]:
    """Kosong di mode trending: daftarnya dibuat Freqtrade dari `pairlists`."""
    return [] if cfg.pair_mode is PairMode.TRENDING else [cfg.pair]


def pair_blacklist(mode: PairMode) -> list[str]:
    """Regex yang dicocokkan dengan seluruh nama pair."""
    return list(_TRENDING_BLACKLIST) if mode is PairMode.TRENDING else []


def require_pair(pair: str) -> str:
    """Kembalikan nama pair spot USDT yang wajar, atau ValueError.

    Panggil sebelum nama pair dari luar dipakai di path file atau untuk order.
    """
    if not _PAIR.fullmatch(pair):
        raise ValueError(f"nama pair tidak sah: {pair!r}")
    return pair
