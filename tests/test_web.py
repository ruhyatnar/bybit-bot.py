from __future__ import annotations

import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from bot_core.config import Mode, parse_config
from bot_core.state import BotState, db_path, kill_path, state_path
from bot_web import app as web
from helpers import EXAMPLE

CFG = parse_config(EXAMPLE)


@pytest.fixture
def client(tmp_path):
    (tmp_path / "data").mkdir()
    return TestClient(web.create_app(tmp_path, CFG, Mode.DEMO))


def test_status_before_first_run(client):
    assert client.get("/api/health").json() == {"ok": True}
    s = client.get("/api/status").json()
    assert (s["mode"], s["live_trading"], s["running"], s["kill_switch"]) == (
        "demo", False, False, False,
    )  # fmt: skip
    assert client.get("/api/trades").json() == []
    assert "Bot Bybit" in client.get("/").text


def test_status_shows_kill_switch_and_heartbeat(client, tmp_path):
    BotState(pnl=-3.5, updated_at=time.time()).save(state_path(tmp_path, "demo"))
    kill_path(tmp_path).write_text("x")
    s = client.get("/api/status").json()
    assert s["running"] and s["kill_switch"] and s["pnl_after_tax"] == -3.5


def test_trades_are_after_tax_and_database_is_read_only(client, tmp_path):
    path = db_path(tmp_path, "demo")
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE trades (is_open, pair, open_date, close_date, amount, open_rate, "
        "close_rate, exit_reason, close_profit_abs)"
    )
    con.execute(
        "INSERT INTO trades VALUES (0,'BTC/USDT','2026-01-01','2026-01-02',2,100,110,'x',20)"
    )
    con.commit()
    con.close()
    (trade,) = client.get("/api/trades").json()
    assert trade["profit_after_tax"] == pytest.approx(20 - 2.2)
    assert client.post("/api/status").status_code == 405


@pytest.mark.parametrize("addr", ["0.0.0.0:8080", "192.168.1.5:80", "127.0.0.1:x"])
def test_web_refuses_public_address(monkeypatch, tmp_path, addr, capsys):
    monkeypatch.setattr(web, "load_project", lambda: (tmp_path, CFG, {"WEB_ADDR": addr}))
    monkeypatch.setattr(web.uvicorn, "run", lambda *a, **k: pytest.fail("server tidak boleh jalan"))
    assert web.main() == 2
