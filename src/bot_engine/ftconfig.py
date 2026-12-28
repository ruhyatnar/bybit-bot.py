"""Bangun konfigurasi Freqtrade dari config/bot.toml. Rahasia tidak pernah ditulis ke file."""

from __future__ import annotations

import secrets
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from bot_core.config import BotConfig, Mode
from bot_core.costs import freqtrade_fee
from bot_core.env import KEY_VARS
from bot_core.state import db_path

STRATEGY = "EmaCrossSpot"

# Hanya variabel sistem ini yang diteruskan ke Freqtrade, ditambah kunci untuk mode yang dipakai.
SYSTEM_VARS = {
    "PATH", "HOME", "LANG", "LC_ALL", "TZ", "TMPDIR", "TEMP", "TMP", "SYSTEMROOT", "WINDIR",
    "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PATHEXT", "COMSPEC", "VIRTUAL_ENV",
    "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy",
    "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE",
}  # fmt: skip


def build_config(cfg: BotConfig, mode: Mode, root: Path, env: Mapping[str, str]) -> dict[str, Any]:
    """Konfigurasi tanpa rahasia, untuk `freqtrade trade` maupun backtest (mode dry-run)."""
    simulated = mode is Mode.DRYRUN
    pricing = {"price_side": "other", "use_order_book": True, "order_book_top": 1}
    config: dict[str, Any] = {
        "bot_name": f"bybit-bot-{mode}",
        "strategy": STRATEGY,
        "timeframe": cfg.timeframe,
        "trading_mode": "spot",
        "margin_mode": "",
        "dry_run": simulated,
        "dry_run_wallet": cfg.capital_usdt,
        "max_open_trades": cfg.risk.max_open_positions,
        "stake_currency": "USDT",
        # Ukuran sebenarnya dari RiskGuard. Angka kecil ini hanya cadangan jika callback dilewati.
        "stake_amount": 10,
        "force_entry_enable": False,
        "position_adjustment_enable": False,
        "entry_pricing": pricing,
        "exit_pricing": pricing,
        "order_types": {
            "entry": "market",
            "exit": "market",
            "emergency_exit": "market",
            "force_exit": "market",
            "stoploss": "market",
            "stoploss_on_exchange": False,  # Freqtrade belum mendukungnya untuk spot Bybit
        },
        "exchange": {
            "name": "bybit",
            "demo_trading": mode is Mode.DEMO,
            "pair_whitelist": [cfg.pair],
            "pair_blacklist": [],
        },
        "pairlists": [{"method": "StaticPairList"}],
        "internals": {"process_throttle_secs": 5},
        "initial_state": "running",
        "db_url": f"sqlite:///{db_path(root, mode).as_posix()}",
        "user_data_dir": (root / "user_data").as_posix(),
    }
    if simulated:
        config["fee"] = freqtrade_fee(cfg.risk)
    else:
        # Batasi modal walau saldo akun lebih besar. Di simulasi, dry_run_wallet sudah cukup.
        config["available_capital"] = cfg.capital_usdt
    # Password dan token diisi lewat lingkungan proses (child_env), bukan di file ini.
    if env.get("FREQUI_PASSWORD"):
        config["api_server"] = {
            "enabled": True,
            "listen_ip_address": "127.0.0.1",
            "listen_port": 8081,
            "username": env.get("FREQUI_USERNAME") or "bot",
        }
    if env.get("TELEGRAM_BOT_TOKEN") and env.get("TELEGRAM_CHAT_ID"):
        config["telegram"] = {"enabled": True}
    return config


def child_env(mode: Mode, root: Path, env: Mapping[str, str]) -> dict[str, str]:
    """Lingkungan untuk proses Freqtrade: hanya kunci mode ini, tanpa kunci lain di .env."""
    out = {k: v for k, v in env.items() if k in SYSTEM_VARS}
    out["BOT_ROOT"] = str(root)
    out["LIVE_TRADING_ENABLED"] = env.get("LIVE_TRADING_ENABLED", "false")
    if names := KEY_VARS[mode]:
        out["FREQTRADE__EXCHANGE__KEY"] = env[names[0]].strip()
        out["FREQTRADE__EXCHANGE__SECRET"] = env[names[1]].strip()
    if env.get("FREQUI_PASSWORD"):
        out["FREQTRADE__API_SERVER__PASSWORD"] = env["FREQUI_PASSWORD"]
        out["FREQTRADE__API_SERVER__JWT_SECRET_KEY"] = secrets.token_hex(32)
    if env.get("TELEGRAM_BOT_TOKEN") and env.get("TELEGRAM_CHAT_ID"):
        out["FREQTRADE__TELEGRAM__TOKEN"] = env["TELEGRAM_BOT_TOKEN"]
        out["FREQTRADE__TELEGRAM__CHAT_ID"] = env["TELEGRAM_CHAT_ID"]
    return out
