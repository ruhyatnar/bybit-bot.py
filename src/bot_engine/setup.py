"""`bot setup`: isi .env lewat pertanyaan di terminal, supaya kunci tidak perlu lewat chat.

Kunci live sengaja tidak ditanyakan; pemilik mengisinya sendiri di Fase 4.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from pathlib import Path

from dotenv import dotenv_values

from bot_core.config import ConfigError

MIN_WEB_PASSWORD = 12
QUESTIONS = (
    ("WEB_PASSWORD", f"Kata sandi dashboard, buat sendiri, minimal {MIN_WEB_PASSWORD} karakter"),
    ("BYBIT_DEMO_API_KEY", "Kunci API demo Bybit (tidak perlu untuk mode dryrun)"),
    ("BYBIT_DEMO_API_SECRET", "Rahasia API demo Bybit"),
    ("TELEGRAM_BOT_TOKEN", "Token bot Telegram (opsional)"),
    ("TELEGRAM_CHAT_ID", "Chat ID Telegram (opsional)"),
)


def problem(name: str, value: str) -> str | None:
    if not value.isprintable() or "'" in value or "\\" in value:
        return (
            "tidak boleh berisi tanda kutip tunggal, garis miring terbalik, atau karakter kontrol"
        )
    if name == "WEB_PASSWORD" and len(value) < MIN_WEB_PASSWORD:
        return f"minimal {MIN_WEB_PASSWORD} karakter"
    return None


def set_values(text: str, values: dict[str, str]) -> str:
    """Ganti nilai di teks .env; baris lain dan komentar tetap."""
    for name, value in values.items():
        line = f"{name}='{value}'"
        if old := re.search(rf"(?m)^{name}=.*$", text):
            text = text[: old.start()] + line + text[old.end() :]
        else:
            text = f"{text.rstrip()}\n{line}\n"
    return text


def write_private(path: Path, text: str) -> None:
    """Hanya pemilik file yang boleh membaca, sejak file dibuat."""
    tmp = path.with_name(".env.setup")
    tmp.unlink(missing_ok=True)
    with os.fdopen(
        os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8"
    ) as f:
        f.write(text)
    os.replace(tmp, path)


def run_setup(root: Path, ask: Callable[[str], str]) -> None:
    path = root / ".env"
    source = path if path.exists() else root / ".env.example"
    if not source.exists():
        raise ConfigError(".env.example tidak ditemukan")
    filled = {k for k, v in dotenv_values(source).items() if v}
    print("Ketikan tidak ditampilkan. Tekan Enter untuk melewati atau membiarkan nilai lama.")
    answers: dict[str, str] = {}
    for name, label in QUESTIONS:
        note = " [sudah terisi]" if name in filled else ""
        while value := ask(f"{label}{note}: ").strip():
            if error := problem(name, value):
                print(f"  Belum bisa dipakai: {error}.")
                continue
            answers[name] = value
            break
    write_private(path, set_values(source.read_text(encoding="utf-8"), answers))
    print(f"Tersimpan di .env: {', '.join(answers) or 'tidak ada yang berubah'}")
