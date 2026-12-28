from __future__ import annotations

import sqlite3
import time
from datetime import UTC, datetime
from html.parser import HTMLParser

import pytest
from fastapi.testclient import TestClient

from bot_core.config import Mode, parse_config
from bot_core.state import (
    BotState,
    activate_kill,
    chart_path,
    db_path,
    kill_path,
    state_path,
    write_json,
)
from bot_web import app as web
from bot_web.auth import LOCK_S, MAX_FAILURES, SESSION_S, Auth
from helpers import EXAMPLE, add_trades

CFG = parse_config(EXAMPLE)
PASSWORD = "kata-sandi-untuk-tes"


@pytest.fixture
def guest(tmp_path):
    (tmp_path / "data").mkdir()
    return TestClient(web.create_app(tmp_path, CFG, Mode.DEMO, PASSWORD))


@pytest.fixture
def client(guest):
    assert guest.post("/api/login", json={"password": PASSWORD}).status_code == 200
    return guest


# --- Login ---


def test_everything_needs_login_except_health(guest, tmp_path):
    assert guest.get("/api/health").json() == {"ok": True}
    assert guest.get("/", follow_redirects=False).headers["location"] == "/login"
    assert "Kata sandi" in guest.get("/login").text
    for path in ("status", "trades", "candles"):
        assert guest.get(f"/api/{path}").status_code == 401
    assert guest.post("/api/kill", json={"confirm": True}).status_code == 401
    assert not kill_path(tmp_path).exists()


def test_login_cookie_and_logout(guest):
    assert guest.post("/api/login", json={"password": "salah"}).status_code == 401
    cookie = guest.post("/api/login", json={"password": PASSWORD}).headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert "Bot Bybit" in guest.get("/").text
    token = guest.cookies["bot_session"]
    guest.post("/api/logout")
    # Token lama tidak berlaku lagi walau cookie-nya disimpan orang lain.
    guest.cookies.set("bot_session", token)
    assert guest.get("/api/status").status_code == 401


def test_repeated_failures_lock_login_and_sessions_expire():
    now = [1000.0]
    auth = Auth(PASSWORD, clock=lambda: now[0])
    for _ in range(MAX_FAILURES):
        assert auth.login("salah") is None
    assert auth.login(PASSWORD) is None and auth.locked_for() == LOCK_S
    now[0] += LOCK_S
    token = auth.login(PASSWORD)
    assert auth.valid(token)
    now[0] += SESSION_S
    assert not auth.valid(token)
    with pytest.raises(ValueError, match="minimal"):
        Auth("pendek")


def test_security_headers_and_cross_site_post(client, tmp_path):
    headers = client.get("/api/status").headers
    assert "script-src 'self'" in headers["content-security-policy"]
    assert headers["cache-control"] == "no-store"
    evil = {"Origin": "https://jahat.example"}
    assert client.post("/api/kill", json={"confirm": True}, headers=evil).status_code == 403
    assert not kill_path(tmp_path).exists()


# --- Data ---


def test_status_before_first_run(client):
    s = client.get("/api/status").json()
    assert (s["mode"], s["live_trading"], s["started"], s["running"], s["kill_switch"]) == (
        "demo", False, False, False, False,
    )  # fmt: skip
    assert s["positions"] == [] and s["updated_at"] is None
    assert client.get("/api/trades").json() == []
    assert client.get("/api/candles").json() == {"candles": []}


def test_status_shows_kill_switch_heartbeat_and_loss_limits(client, tmp_path):
    BotState(
        pnl=-30.0,
        baseline_pnl=0.0,
        day=datetime.now(UTC).date().isoformat(),
        day_start_pnl=-20.0,
        updated_at=time.time(),
    ).save(state_path(tmp_path, "demo"))
    activate_kill(tmp_path)
    s = client.get("/api/status").json()
    assert s["running"] and s["kill_switch"] and s["pnl_after_tax"] == -30
    assert s["kill_reason"] == "dinyalakan manual"
    assert s["daily_loss"] == {"used": pytest.approx(10 / 980), "limit": 0.02}
    assert s["total_loss"] == {"used": pytest.approx(0.03), "limit": 0.1}


def test_trades_are_after_tax_and_open_position_is_shown(client, tmp_path):
    db = db_path(tmp_path, "demo")
    add_trades(
        db,
        closed=[("2026-01-01 00:00:00", "2026-01-02 00:00:00", 2, 100, 110, "exit_signal", 20)],
        opened=[("2026-01-03 00:00:00", 1, 100, 95), ("2026-01-04 00:00:00", 0, 100, 0)],
    )
    (trade,) = client.get("/api/trades").json()
    assert trade["profit_after_tax"] == pytest.approx(20 - 2.2)
    s = client.get("/api/status").json()
    assert s["realized"] == pytest.approx(17.8)
    (position,) = s["positions"]  # order beli yang belum terisi (jumlah 0) tidak ikut
    # Jual di 95 dipotong biaya 0,1% dan pajak 1%; beli di 100 kena biaya 0,1%.
    assert position["result_at_stop"] == pytest.approx(95 * 0.989 - 100.1)


def test_dryrun_tax_is_not_subtracted_twice(tmp_path):
    client = TestClient(web.create_app(tmp_path, CFG, Mode.DRYRUN, PASSWORD))
    client.post("/api/login", json={"password": PASSWORD})
    (tmp_path / "data").mkdir()
    add_trades(
        db_path(tmp_path, "dryrun"),
        closed=[("2026-01-01 00:00:00", "2026-01-02 00:00:00", 2, 100, 110, "x", 20)],
    )
    assert client.get("/api/trades").json()[0]["profit_after_tax"] == 20


def test_broken_files_become_errors_not_empty_data(client, tmp_path):
    state_path(tmp_path, "demo").write_text("{")
    assert client.get("/api/status").status_code == 500
    chart_path(tmp_path, "demo").write_text("{}")
    assert client.get("/api/candles").status_code == 500
    db_path(tmp_path, "demo").write_text("bukan sqlite, " * 100)
    assert client.get("/api/trades").status_code == 503
    sqlite3.connect(db_path(tmp_path, "dryrun")).close()


def test_candles_come_from_bot_file(client, tmp_path):
    rows = [[1_700_000_000, 1, 2, 0.5, 1.5, 1.2, 1.1]]
    write_json(chart_path(tmp_path, "demo"), {"candles": rows})
    assert client.get("/api/candles").json() == {"candles": rows}


def test_candle_line_labels_follow_the_strategy(client, tmp_path):
    rows = [[1_700_000_000, 1, 2, 0.5, 1.5, 1.8, 0.7]]
    data = {"candles": rows, "lines": ["Batas beli", "Batas jual"]}
    write_json(chart_path(tmp_path, "demo"), data)
    assert client.get("/api/candles").json() == data


# --- Kill switch ---


def test_kill_needs_confirmation_and_cannot_be_undone_from_web(client, tmp_path):
    assert client.post("/api/kill", json={"confirm": False}).status_code == 400
    assert client.post("/api/kill").status_code == 422
    assert not kill_path(tmp_path).exists()
    assert client.post("/api/kill", json={"confirm": True}).json() == {"kill_switch": True}
    assert kill_path(tmp_path).exists()
    assert client.delete("/api/kill").status_code == 405
    assert client.post("/api/resume").status_code == 404


# --- Tampilan (struktur berkas statis) ---


class Tags(HTMLParser):
    """Atribut setiap elemen ber-id."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.by_id: dict[str, dict[str, str | None]] = {}
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if key := attributes.get("id"):
            self.by_id[key] = {**attributes, "tag": tag}


def test_screen_reader_hears_state_and_that_kill_is_permanent(client):
    html = client.get("/").text
    tags = Tags(html).by_id
    # Hanya judul yang diumumkan: rincian berisi "N detik lalu" yang berubah tiap 10 detik.
    assert tags["headline"]["aria-live"] == "polite"
    assert html.count("aria-live") == 1
    assert tags["headline"]["tabindex"] == "-1"  # tujuan fokus setelah kill switch menyala
    assert tags["kill-note"]["role"] == "status"
    described = tags["kill-dialog"]["aria-describedby"].split()
    assert described == ["kill-effect", "kill-permanent"]
    assert "uv run bot resume" in html.split('id="kill-permanent"')[1].split("</p>")[0]


def test_chart_range_buttons_wait_for_candles(client):
    assert "hidden" in Tags(client.get("/").text).by_id["ranges"]


# --- Menjalankan server ---


@pytest.mark.parametrize(
    ("addr", "password"),
    [
        ("0.0.0.0:8080", PASSWORD),
        ("192.168.1.5:80", PASSWORD),
        ("127.0.0.1:x", PASSWORD),
        ("127.0.0.1:8080", ""),
        ("127.0.0.1:8080", "pendek"),
    ],
)
def test_web_refuses_public_address_and_weak_password(
    monkeypatch, tmp_path, addr, password, capsys
):
    use_project(monkeypatch, tmp_path, WEB_ADDR=addr, WEB_PASSWORD=password)
    monkeypatch.setattr(web.uvicorn, "run", lambda *a, **k: pytest.fail("server tidak boleh jalan"))
    assert web.main() == 2
    assert PASSWORD not in capsys.readouterr().out


def test_web_starts_on_localhost(monkeypatch, tmp_path):
    use_project(monkeypatch, tmp_path, WEB_PASSWORD=PASSWORD)
    calls = []
    monkeypatch.setattr(web.uvicorn, "run", lambda app, **k: calls.append(k))
    assert web.main() == 0
    assert (calls[0]["host"], calls[0]["port"]) == ("127.0.0.1", 8080)


def use_project(monkeypatch, root, **values):
    (root / "config").mkdir()
    (root / "config" / "bot.toml").write_text(EXAMPLE, encoding="utf-8")
    (root / ".env").write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    monkeypatch.setenv("BOT_ROOT", str(root))
    for name in ("WEB_ADDR", "WEB_PASSWORD", "LIVE_TRADING_ENABLED"):
        monkeypatch.delenv(name, raising=False)
