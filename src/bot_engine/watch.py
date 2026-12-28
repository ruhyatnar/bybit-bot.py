"""Pengawas terpisah dari proses bot: peringatan detak jantung dan cadangan harian.

Berjalan di komputer yang sama, jadi tidak bisa memberi tahu jika komputernya sendiri mati.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import time
import urllib.request
import zipfile
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from bot_core.journal import connect_readonly, read_open_trades
from bot_core.state import StateError, db_path, load_state, state_path

logger = logging.getLogger("bot.watch")

STALE_AFTER_S = 120
REMIND_AFTER_S = 1800
KEEP_BACKUPS = 14


def find_problem(root: Path, mode: str, now: float) -> str | None:
    """Kalimat peringatan, atau None jika tidak ada yang perlu dilakukan."""
    try:
        state = load_state(state_path(root, mode))
    except StateError as e:
        return f"Bot {mode}: {e}"
    age = now - state.updated_at if state else float("inf")
    if age <= STALE_AFTER_S:
        return None
    try:
        positions = read_open_trades(db_path(root, mode))
    except sqlite3.Error as e:
        return f"Bot {mode} tidak berdetak dan catatan trade tidak terbaca ({e})."
    if not positions:
        return None
    last = f"{age / 60:.0f} menit" if state else "waktu yang tidak diketahui"
    pairs = ", ".join(p.pair for p in positions)
    return (
        f"Bot {mode} tidak berdetak selama {last}, padahal ada posisi terbuka: {pairs}. "
        "Stop TIDAK dijaga selama bot mati. Nyalakan bot lagi atau tutup posisi di Bybit."
    )


class Watcher:
    """Kirim satu pesan per kejadian, ulangi tiap 30 menit, dan kabari saat sudah pulih."""

    def __init__(self, root: Path, mode: str, send: Callable[[str], bool]) -> None:
        self.root, self.mode, self.send = root, mode, send
        self.alerted_at: float | None = None

    def step(self, now: float) -> str | None:
        problem = find_problem(self.root, self.mode, now)
        if problem:
            due = self.alerted_at is None or now - self.alerted_at >= REMIND_AFTER_S
            if due and self.send(problem):
                self.alerted_at = now
        elif self.alerted_at is not None and self.send(f"Bot {self.mode} sudah normal lagi."):
            self.alerted_at = None
        return problem


def telegram_sender(token: str | None, chat_id: str | None) -> Callable[[str], bool]:
    """Pengirim pesan. Tanpa token, peringatan hanya masuk ke log."""

    def send(text: str) -> bool:
        logger.warning(text)
        if not (token and chat_id):
            return True
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=json.dumps({"chat_id": chat_id, "text": text}).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as r:  # noqa: S310
                return bool(json.load(r).get("ok"))
        except (OSError, ValueError) as e:
            # Hanya jenis errornya: alamat permintaan berisi token.
            logger.error("Telegram gagal dikirim: %s", type(e).__name__)
            return False

    return send


def backup(root: Path, now: datetime) -> Path:
    """Simpan catatan trade dan keadaan bot ke backups/. Lilin tidak ikut; bisa diunduh lagi."""
    folder = root / "backups"
    folder.mkdir(mode=0o700, exist_ok=True)
    target = folder / f"data-{now.astimezone(UTC):%Y%m%d-%H%M%S}.zip"
    partial = target.with_suffix(".tmp")
    data = root / "data"
    with TemporaryDirectory() as tmp, zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as z:
        for db in sorted(data.glob("trades.*.sqlite")):
            # API cadangan SQLite memberi salinan utuh walau bot sedang menulis.
            copy = Path(tmp) / db.name
            with closing(connect_readonly(db)) as src, closing(sqlite3.connect(copy)) as dst:
                src.backup(dst)
            z.write(copy, db.name)
        for file in [*sorted(data.glob("state.*.json")), data / "KILL"]:
            if file.exists():
                z.write(file, file.name)
    os.replace(partial, target)
    for old in sorted(folder.glob("data-*.zip"))[:-KEEP_BACKUPS]:
        old.unlink()
    return target


def backup_is_due(root: Path, now: datetime) -> bool:
    return not any((root / "backups").glob(f"data-{now.astimezone(UTC):%Y%m%d}-*.zip"))


def run(watcher: Watcher, interval_s: float = 30) -> None:
    """Berjalan terus. Satu putaran yang gagal tidak menghentikan pengawasan."""
    while True:
        now = datetime.now(UTC)
        try:
            watcher.step(now.timestamp())
        except Exception:
            logger.exception("Pemeriksaan detak jantung gagal")
        try:
            if backup_is_due(watcher.root, now):
                logger.info("Cadangan harian: %s", backup(watcher.root, now))
        except Exception:
            logger.exception("Cadangan harian gagal")
        time.sleep(interval_s)
