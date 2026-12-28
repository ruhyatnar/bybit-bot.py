from __future__ import annotations

import os
import signal
import sqlite3
import sys
import threading
import zipfile
from datetime import UTC, datetime, timedelta

import pytest

from bot_core.state import BotState, activate_kill, db_path, state_path
from bot_engine import cli, watch
from helpers import add_trades

NOW = 1_800_000_000.0
OPEN = [("2026-01-03 00:00:00", 1, 100, 95)]


@pytest.fixture
def root(tmp_path):
    (tmp_path / "data").mkdir()
    return tmp_path


def heartbeat(root, age: float) -> None:
    BotState(updated_at=NOW - age).save(state_path(root, "demo"))


def test_alert_only_when_heartbeat_stops_with_open_position(root):
    assert watch.find_problem(root, "demo", NOW) is None  # belum pernah berjalan
    heartbeat(root, 600)
    assert watch.find_problem(root, "demo", NOW) is None  # mati, tapi tanpa posisi
    add_trades(db_path(root, "demo"), opened=OPEN)
    assert "Stop TIDAK dijaga" in watch.find_problem(root, "demo", NOW)
    heartbeat(root, 119)
    assert watch.find_problem(root, "demo", NOW) is None


def test_unreadable_files_are_reported(root):
    heartbeat(root, 600)
    db_path(root, "demo").write_text("bukan sqlite, " * 100)
    assert "tidak terbaca" in watch.find_problem(root, "demo", NOW)
    state_path(root, "demo").write_text("{")
    assert "rusak" in watch.find_problem(root, "demo", NOW)


def test_one_message_per_incident_with_reminder_retry_and_recovery(root):
    heartbeat(root, 600)
    add_trades(db_path(root, "demo"), opened=OPEN)
    sent, online = [], [False]

    def send(text: str) -> bool:
        if online[0]:
            sent.append(text)
        return online[0]

    w = watch.Watcher(root, "demo", send)
    w.step(NOW)
    online[0] = True
    w.step(NOW + 30)  # pengiriman pertama gagal, jadi dicoba lagi
    w.step(NOW + 60)
    assert len(sent) == 1
    w.step(NOW + 30 + watch.REMIND_AFTER_S)
    assert len(sent) == 2
    BotState(updated_at=NOW + 4000).save(state_path(root, "demo"))
    w.step(NOW + 4000)
    w.step(NOW + 4030)
    assert len(sent) == 3 and "normal" in sent[-1]


def test_telegram_error_does_not_leak_token(monkeypatch, caplog):
    def fail(request, timeout):
        raise OSError(f"gagal membuka {request.full_url}")

    monkeypatch.setattr(watch.urllib.request, "urlopen", fail)
    assert watch.telegram_sender("TOKENRAHASIA", "1")("halo") is False
    assert "OSError" in caplog.text and "TOKENRAHASIA" not in caplog.text


def test_backup_is_readable_daily_and_old_ones_are_pruned(root):
    add_trades(db_path(root, "demo"), opened=OPEN)
    heartbeat(root, 0)
    activate_kill(root)
    (root / "data" / "BTCUSDT_1h.csv").write_text("lilin")
    day = datetime(2026, 1, 1, tzinfo=UTC)
    assert watch.backup_is_due(root, day)
    newest = [watch.backup(root, day + timedelta(days=i)) for i in range(16)][-1]
    assert not watch.backup_is_due(root, day + timedelta(days=15))
    assert len(list((root / "backups").iterdir())) == watch.KEEP_BACKUPS
    with zipfile.ZipFile(newest) as z:
        assert sorted(z.namelist()) == ["KILL", "state.demo.json", "trades.demo.sqlite"]
        z.extractall(root / "pulih")
    with sqlite3.connect(root / "pulih" / "trades.demo.sqlite") as con:
        assert con.execute("SELECT count(*) FROM trades").fetchone() == (1,)


@pytest.mark.skipif(sys.platform == "win32", reason="SIGTERM hanya di Unix")
def test_sigterm_reaches_freqtrade_process(tmp_path):
    """systemd hanya mengirim SIGTERM ke `bot run`; Freqtrade harus ikut berhenti dengan rapi."""
    code = (
        "import pathlib, signal, sys, time\n"
        "signal.signal(signal.SIGTERM, lambda *_: sys.exit(42))\n"
        "pathlib.Path('siap').touch()\n"
        "time.sleep(30)\n"
    )

    def stop_when_ready():
        for _ in range(200):
            if (tmp_path / "siap").exists():
                break
            threading.Event().wait(0.05)
        os.kill(os.getpid(), signal.SIGTERM)

    before = signal.getsignal(signal.SIGTERM)
    threading.Thread(target=stop_when_ready).start()
    assert cli._run_child([sys.executable, "-c", code], tmp_path, dict(os.environ)) == 42
    assert signal.getsignal(signal.SIGTERM) is before
