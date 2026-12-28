"""Lingkungan dan rahasia. Nilai kunci tidak pernah dicetak atau dicatat, hanya nama variabelnya."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from pathlib import Path

from dotenv import dotenv_values

from .config import BotConfig, ConfigError, Mode, load_config

KEY_VARS: dict[Mode, tuple[str, str] | None] = {
    Mode.DEMO: ("BYBIT_DEMO_API_KEY", "BYBIT_DEMO_API_SECRET"),
    Mode.LIVE: ("BYBIT_API_KEY", "BYBIT_API_SECRET"),
    Mode.DRYRUN: None,
}


def project_root() -> Path:
    """Folder proyek: BOT_ROOT bila diisi, kalau tidak folder dengan config/bot.example.toml."""
    if root := os.environ.get("BOT_ROOT"):
        return Path(root).resolve()
    for start in (Path.cwd(), Path(__file__).resolve().parent):
        for folder in (start, *start.parents):
            if (folder / "config" / "bot.example.toml").exists():
                return folder
    raise ConfigError("folder proyek tidak ditemukan; jalankan perintah dari dalam folder proyek")


def config_path(root: Path) -> Path:
    path = root / "config" / "bot.toml"
    if not path.exists():
        raise ConfigError(
            "config/bot.toml belum ada; salin dari config/bot.example.toml lebih dulu"
        )
    return path


def merged_env(root: Path, environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """Isi .env digabung lingkungan. Variabel yang sudah ada di lingkungan tidak ditimpa."""
    file_values = {k: v for k, v in dotenv_values(root / ".env").items() if v is not None}
    return {**file_values, **(os.environ if environ is None else environ)}


def one_var(root: Path, name: str) -> str | None:
    """Ambil SATU variabel saja, dipakai agen riset supaya kunci Bybit tidak ikut termuat."""
    value = os.environ.get(name) or dotenv_values(root / ".env").get(name)
    return value.strip() if value and value.strip() else None


def resolve_mode(cfg: BotConfig, lookup: Callable[[str], str | None]) -> Mode:
    """Tentukan mode, lalu pastikan kunci untuk mode itu terisi."""
    mode = cfg.effective_mode(lookup("LIVE_TRADING_ENABLED"))
    names = KEY_VARS[mode] or ()
    if missing := [n for n in names if not (lookup(n) or "").strip()]:
        raise ConfigError(
            f"kunci belum diisi untuk mode {mode}: {', '.join(missing)}. "
            "Isi sendiri di file .env (lihat .env.example)."
        )
    return mode


def load_project(root: Path | None = None) -> tuple[Path, BotConfig, dict[str, str]]:
    root = root or project_root()
    return root, load_config(config_path(root)), merged_env(root)
