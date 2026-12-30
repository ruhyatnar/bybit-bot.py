from __future__ import annotations

import asyncio
import json
import os
import re
import sqlite3
import time
from contextlib import closing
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
    pairs_path,
    signals_path,
    state_path,
    write_json,
)
from bot_web import app as web
from bot_web.auth import LOCK_S, MAX_FAILURES, SESSION_S, Auth
from helpers import EXAMPLE, TRENDING, add_trades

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
    for path in ("status", "trades", "candles", "events", "pairs", "signals", "system"):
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
    # File lama tanpa nama pair selalu berisi pair di config.
    assert client.get("/api/candles").json() == {"pair": "BTC/USDT", "candles": rows}


def test_candle_line_labels_follow_the_strategy(client, tmp_path):
    rows = [[1_700_000_000, 1, 2, 0.5, 1.5, 1.8, 0.7]]
    data = {"candles": rows, "lines": ["Batas beli", "Batas jual"]}
    write_json(chart_path(tmp_path, "demo"), data)
    assert client.get("/api/candles").json() == {"pair": "BTC/USDT", **data}


# --- Banyak pasar ---

ROWS = [[1_700_000_000, 1, 2, 0.5, 1.5, 1.2, 1.1]]


def add_pair_trades(db, pair, closed=(), opened=()):
    """`add_trades` untuk pair selain BTC: baris yang baru ditambahkan diganti nama pairnya."""
    add_trades(db)
    with closing(sqlite3.connect(db)) as con:
        (last,) = con.execute("SELECT coalesce(max(rowid), 0) FROM trades").fetchone()
    add_trades(db, closed=closed, opened=opened)
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("UPDATE trades SET pair = ? WHERE rowid > ?", (pair, last))


def test_eth_chart_is_labelled_eth(client, tmp_path):
    # Konfigurasi menyebut BTCUSDT, tapi lilin di file milik ETH.
    write_json(chart_path(tmp_path, "demo"), {"pair": "ETH/USDT", "candles": ROWS})
    assert client.get("/api/candles").json() == {"pair": "ETH/USDT", "candles": ROWS}


def test_candles_of_another_pair_are_never_relabelled(client, tmp_path):
    write_json(chart_path(tmp_path, "demo"), {"pair": "ETH/USDT", "candles": ROWS})
    assert client.get("/api/candles", params={"pair": "ETH/USDT"}).json()["candles"] == ROWS
    assert client.get("/api/candles", params={"pair": "SOL/USDT"}).json() == {
        "pair": "SOL/USDT",
        "candles": [],
        "chart_pair": "ETH/USDT",
    }


def test_requested_pair_without_chart_file(client):
    assert client.get("/api/candles", params={"pair": "SOL/USDT"}).json() == {
        "pair": "SOL/USDT",
        "candles": [],
    }


@pytest.mark.parametrize(
    "pair", ["", "BTCUSDT", "btc/usdt", "BTC/USDC", "../../etc/passwd", "ETH/USDT\n"]
)
def test_bad_pair_name_is_rejected(client, tmp_path, pair):
    write_json(chart_path(tmp_path, "demo"), {"pair": "ETH/USDT", "candles": ROWS})
    assert client.get("/api/candles", params={"pair": pair}).status_code == 400


def test_chart_file_with_bad_pair_is_broken(client, tmp_path):
    write_json(chart_path(tmp_path, "demo"), {"pair": "<b>ETH</b>", "candles": ROWS})
    assert client.get("/api/candles").status_code == 500


def test_pairs_list_open_position_first_with_totals_per_pair(client, tmp_path):
    db = db_path(tmp_path, "demo")
    # SOL: trade terbaru. ETH: posisi terbuka, trade lamanya paling tua.
    add_pair_trades(
        db,
        "ETH/USDT",
        closed=[("2026-01-01 00:00:00", "2026-01-02 00:00:00", 2, 100, 110, "exit_signal", 20)],
        opened=[("2026-01-03 00:00:00", 1, 100, 95)],
    )
    add_pair_trades(
        db,
        "SOL/USDT",
        closed=[
            ("2026-01-05 00:00:00", "2026-01-06 00:00:00", 1, 100, 90, "stop_loss", -10),
            # Laba kotor 0,5 habis dipotong pajak 1,005: bukan kemenangan.
            ("2026-01-07 00:00:00", "2026-01-08 00:00:00", 1, 100, 100.5, "exit_signal", 0.5),
        ],
    )
    add_pair_trades(
        db,
        "BTC/USDT",
        closed=[("2026-01-03 00:00:00", "2026-01-04 00:00:00", 1, 100, 110, "exit_signal", 10)],
    )
    pairs = client.get("/api/status").json()["pairs"]
    assert pairs == [
        {"pair": "ETH/USDT", "open": True, "trades": 1, "wins": 1, "pnl": pytest.approx(17.8)},
        {"pair": "SOL/USDT", "open": False, "trades": 2, "wins": 0, "pnl": pytest.approx(-11.405)},
        {"pair": "BTC/USDT", "open": False, "trades": 1, "wins": 1, "pnl": pytest.approx(8.9)},
    ]


def test_pair_with_only_an_unfilled_order_is_not_listed(client, tmp_path):
    add_pair_trades(
        db_path(tmp_path, "demo"), "ETH/USDT", opened=[("2026-01-03 00:00:00", 0, 100, 0)]
    )
    assert client.get("/api/status").json()["pairs"] == []


def test_status_tells_which_market_the_bot_watches(client, tmp_path):
    s = client.get("/api/status").json()
    assert (s["pair"], s["pair_mode"]) == ("BTC/USDT", "static")
    trending = TestClient(web.create_app(tmp_path, parse_config(TRENDING), Mode.DEMO, PASSWORD))
    trending.post("/api/login", json={"password": PASSWORD})
    assert trending.get("/api/status").json()["pair_mode"] == "trending"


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


def test_chart_zoom_controls_wait_for_candles(client):
    html = client.get("/").text
    tags = Tags(html).by_id
    zoom = tags["zoom"]
    assert zoom["role"] == "group"
    assert zoom["aria-label"] == "Zoom grafik"
    assert "hidden" in zoom
    zoom_block = html.split('id="zoom"')[1].split("</div>")[0]
    for button_id, label in (
        ("zoom-in", "Perbesar"),
        ("zoom-out", "Perkecil"),
        ("zoom-reset", "Reset"),
    ):
        button = tags[button_id]
        assert button["tag"] == "button"
        assert button["type"] == "button"
        assert f'id="{button_id}">{label}</button>' in zoom_block


def test_overview_uses_status_band_progressbars_and_position_grid(client):
    html = client.get("/").text
    tags = Tags(html).by_id
    overview = html.split('id="view-overview"')[1].split('id="view-trade"')[0]
    assert "kpi-grid" not in overview
    assert {
        "status-mode",
        "status-running",
        "status-kill",
        "heartbeat-ago",
        "pnl",
        "pnl-card",
    } <= tags.keys()
    for name in ("daily-progress", "total-progress"):
        bar = tags[name]
        assert bar["role"] == "progressbar"
        assert bar["aria-valuemin"] == "0"
        assert bar["aria-valuemax"] == "100"
        assert "aria-valuenow" in bar and "aria-valuetext" in bar
    assert "position-grid" in (tags["position"].get("class") or "")


def test_page_lists_markets_and_can_leave_an_unavailable_chart(client):
    html = client.get("/").text
    tags = Tags(html).by_id
    assert tags["pairs"]["tag"] == "table" and "hidden" in tags["pairs"]
    assert {"pair-rows", "pairs-empty", "more-pairs"} <= tags.keys()
    assert "hidden" in tags["show-chart-pair"]
    assert tags["price-title"]["tabindex"] == "-1"  # tujuan fokus setelah tombol itu hilang
    trades_head = html.split('id="trades"')[1].split("</thead>")[0]
    assert ">Pasar<" in trades_head


def test_trade_table_has_sort_buttons_aria_sort_and_mobile_select(client):
    html = client.get("/").text
    assert re.findall(r"<script(?![^>]*\bsrc=)[^>]*>", html) == []

    trades_head = html.split('id="trades"')[1].split("</thead>")[0]
    ths = re.findall(r"<th\b([^>]*)>(.*?)</th>", trades_head, re.S)
    expected = [
        ("close_date", "descending", "Ditutup"),
        ("pair", "none", "Pasar"),
        ("profit_after_tax", "none", "Hasil (USDT)"),
        ("exit_reason", "none", "Alasan"),
        ("open_rate", "none", "Beli"),
        ("close_rate", "none", "Jual"),
    ]
    assert len(ths) == len(expected)
    for (attrs, body), (key, aria_sort, label) in zip(ths, expected, strict=True):
        assert f'aria-sort="{aria_sort}"' in attrs
        assert '<button type="button"' in body
        assert f'data-sort="{key}"' in body
        assert f">{label}<" in body

    tags = Tags(html).by_id
    assert tags["trades-sort"]["tag"] == "select"
    assert "hidden" in tags["trades-sort-wrap"]
    assert '<label for="trades-sort">Urut menurut</label>' in html
    select_block = html.split('id="trades-sort"')[1].split("</select>")[0]
    for key, _, _ in expected:
        assert f'value="{key}:asc"' in select_block
        assert f'value="{key}:desc"' in select_block


def test_markets_filter_markup_has_label_count_and_no_inline_scripts(client):
    html = client.get("/").text
    assert re.findall(r"<script(?![^>]*\bsrc=)[^>]*>", html) == []

    markets = html.split('id="view-markets"')[1].split('id="view-signals"')[0]
    assert '<label for="markets-filter">Cari pasar</label>' in markets
    assert 'id="markets-filter"' in markets
    assert 'id="markets-filter-reset"' in markets
    assert 'id="markets-filter-count"' in markets
    assert markets.index('id="markets-filter"') < markets.index('id="pairs"')

    tags = Tags(html).by_id
    field = tags["markets-filter"]
    assert field["tag"] == "input"
    assert field["type"] in {"search", "text"}
    assert field["aria-describedby"] == "markets-filter-count"

    reset = tags["markets-filter-reset"]
    assert reset["tag"] == "button"
    assert reset["type"] == "button"
    assert "hidden" in reset

    count = tags["markets-filter-count"]
    assert "role" not in count
    assert "aria-live" not in count


def test_signal_reasons_markup_has_heading_and_no_inline_scripts(client):
    html = client.get("/").text
    assert re.findall(r"<script(?![^>]*\bsrc=)[^>]*>", html) == []

    signals = html.split('id="view-signals"')[1].split('id="view-system"')[0]
    assert 'id="signal-reasons"' in signals
    assert '<h2 id="signal-reasons-title">Alasan penolakan</h2>' in signals
    assert signals.index('id="signal-reasons"') < signals.index('id="signals-table"')

    reasons_block = signals.split('id="signal-reasons"')[1].split("</section>")[0]
    assert "<button" not in reasons_block
    assert "aria-live" not in reasons_block

    tags = Tags(html).by_id
    panel = tags["signal-reasons"]
    assert panel["tag"] == "section"
    assert panel["aria-labelledby"] == "signal-reasons-title"
    assert tags["signal-reasons-title"]["tag"] == "h2"
    assert tags["signal-reasons-scope"]["tag"] == "p"
    assert tags["signal-reasons-list"]["tag"] == "ol"
    assert "hidden" in tags["signal-reasons-more"]
    assert "hidden" in tags["signal-reasons-empty"]


def test_system_view_groups_sections_with_headings_and_no_inline_scripts(client):
    html = client.get("/").text
    assert re.findall(r"<script(?![^>]*\bsrc=)[^>]*>", html) == []

    system = html.split('id="view-system"')[1].split("</main>")[0]
    headings = [
        ("sys-h-mode", "Mode dan strategi"),
        ("sys-h-pasar", "Pasar"),
        ("sys-h-risiko", "Aturan risiko"),
        ("sys-h-status", "Status bot"),
        ("sys-h-cadangan", "Cadangan dan order orphan"),
    ]
    positions = []
    for heading_id, title in headings:
        assert f'<section class="panel" aria-labelledby="{heading_id}">' in system
        heading_markup = f'<h2 id="{heading_id}">{title}</h2>'
        assert heading_markup in system
        positions.append(system.index(heading_markup))
    assert positions == sorted(positions)

    tags = Tags(html).by_id
    for heading_id, _ in headings:
        assert tags[heading_id]["tag"] == "h2"
    for facts_id in (
        "sys-config-facts",
        "sys-market-facts",
        "sys-risk-facts",
        "sys-status-facts",
        "sys-backup-facts",
        "sys-orphan-facts",
    ):
        assert tags[facts_id]["tag"] == "dl"
    assert tags["sys-backup-empty"]["tag"] == "p"

    body = system.split('id="system-body"')[1]
    assert "<button" not in body
    assert "<article" not in body


def stylesheets(html: str) -> list[str]:
    return re.findall(r'<link rel="stylesheet" href="([^"]+)"', html)


def test_colours_are_only_css_variables(client):
    css = "".join(client.get(href).text for href in stylesheets(client.get("/").text))
    assert css
    rules = re.sub(r"--[a-z-]+:[^;}]*;", "", css)
    assert re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", rules) == []


def test_dashboard_text_mentions_no_other_web_ui():
    files = [*web.STATIC.glob("*.*"), *web.STATIC.glob("js/**/*.js"), *web.STATIC.glob("css/*.css")]
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert "frequi" not in text.lower() and "\u2014" not in text, path.name


def test_pages_have_no_inline_scripts_and_all_styles_load(client):
    for page in ("/", "/login"):
        html = client.get(page).text
        assert re.findall(r"<script(?![^>]*\bsrc=)[^>]*>", html) == [], page
        assert all(client.get(href).status_code == 200 for href in stylesheets(html)), page


def test_modules_are_served_as_javascript_and_imports_exist(client):
    assert '<script type="module" src="/static/js/main.js"></script>' in client.get("/").text
    for path in sorted((web.STATIC / "js").rglob("*.js")):
        rel = path.relative_to(web.STATIC).as_posix()
        resp = client.get(f"/static/{rel}")
        assert resp.status_code == 200, rel
        assert "javascript" in resp.headers["content-type"], rel
        source = path.read_text(encoding="utf-8")
        for spec in re.findall(r"^import[^'\"]*from\s*'(\.[^']+)';", source, re.M):
            assert (path.parent / spec).resolve().is_file(), f"{rel} mengimpor {spec}"


# --- Endpoint jurnal, sistem, dan SSE ---


def test_pairs_endpoint_missing_file_returns_empty_and_totals(client, tmp_path):
    empty = client.get("/api/pairs").json()
    assert empty == {"current": [], "history": [], "totals": []}

    add_pair_trades(
        db_path(tmp_path, "demo"),
        "ETH/USDT",
        closed=[("2026-01-01 00:00:00", "2026-01-02 00:00:00", 1, 100, 110, "exit_signal", 10)],
        opened=[("2026-01-03 00:00:00", 1, 100, 95)],
    )
    data = client.get("/api/pairs").json()
    assert data["current"] == [] and data["history"] == []
    assert data["totals"] == [
        {"pair": "ETH/USDT", "open": True, "trades": 1, "wins": 1, "pnl": pytest.approx(8.9)}
    ]


def test_pairs_endpoint_newest_first_caps_and_skips_corrupt(client, tmp_path):
    path = pairs_path(tmp_path, "demo")
    raw_lines = [
        b"bukan json",
        b"\xff\xfe",
        b'["array"]',
        b'{"ts_ms": true, "timeframe": "1h", "pairs": ["BTC/USDT"]}',
        b'{"ts_ms": 1, "timeframe": "1h", "pairs": [123]}',
        b"",
    ]
    for i in range(web.JOURNAL_SHOWN + 5):
        rec = {
            "ts_ms": 1_000 + i,
            "mode": "demo",
            "timeframe": "1h",
            "pairs": [f"COIN{i}/USDT", "BTC/USDT"],
        }
        raw_lines.append(json.dumps(rec).encode("utf-8"))
    path.write_bytes(b"\n".join(raw_lines) + b"\n")

    data = client.get("/api/pairs").json()
    last = web.JOURNAL_SHOWN + 4
    assert len(data["history"]) == web.JOURNAL_SHOWN
    assert data["current"] == [f"COIN{last}/USDT", "BTC/USDT"]
    assert data["history"][0] == {
        "ts_ms": 1_000 + last,
        "timeframe": "1h",
        "pairs": [f"COIN{last}/USDT", "BTC/USDT"],
    }
    assert data["history"][-1]["ts_ms"] == 1_005


def test_signals_endpoint_missing_file(client):
    assert client.get("/api/signals").json() == {"items": [], "total": 0}


def test_signals_endpoint_skips_corrupt_caps_and_sanitizes_numbers(client, tmp_path):
    path = signals_path(tmp_path, "demo")
    lines = [
        b"{rusak",
        b"\xff",
        b"42",
        b'{"ts_ms": 1, "pair": "BTC/USDT", "timeframe": "1h", "candle_open_ms": 1, '
        b'"allowed": "ya", "reason": ""}',
        (
            b'{"ts_ms": 100, "pair": "PUMP/USDT", "timeframe": "1h", "candle_open_ms": 90, '
            b'"mode": "demo", "allowed": false, "reason": "stop", "stake_usdt": Infinity, '
            b'"rate": 0.00349, "stop": 0.00315, "features": {}, "shadow_p_up": NaN}'
        ),
        json.dumps(
            {
                "ts_ms": 200,
                "pair": "ETH/USDT",
                "timeframe": "1h",
                "candle_open_ms": 180,
                "mode": "demo",
                "allowed": True,
                "reason": "",
                "stake_usdt": 45.8,
                "rate": 2500.0,
                "stop": 2400.0,
                "features": {"rsi": 60.0},
                "shadow_p_up": "bukan-angka",
            }
        ).encode("utf-8"),
        json.dumps(
            {
                "ts_ms": 300,
                "pair": "SOL/USDT",
                "timeframe": "1h",
                "candle_open_ms": 270,
                "mode": "demo",
                "allowed": True,
                "reason": "",
                "stake_usdt": 50.0,
                "rate": 150.0,
                "stop": 140.0,
                "features": {},
                "shadow_p_up": 0.72,
            }
        ).encode("utf-8"),
    ]
    path.write_bytes(b"\n".join(lines) + b"\n")

    data = client.get("/api/signals").json()
    assert data["total"] == 3
    assert [item["ts_ms"] for item in data["items"]] == [300, 200, 100]
    assert data["items"][0]["shadow_p_up"] == pytest.approx(0.72)
    assert data["items"][1]["shadow_p_up"] is None
    assert data["items"][2]["shadow_p_up"] is None
    assert data["items"][2]["stake_usdt"] is None

    many = [
        json.dumps(
            {
                "ts_ms": i,
                "pair": "BTC/USDT",
                "timeframe": "1h",
                "candle_open_ms": i,
                "allowed": True,
                "reason": "",
                "stake_usdt": 10.0,
                "rate": 100.0,
                "stop": 95.0,
                "shadow_p_up": None,
            }
        )
        for i in range(web.JOURNAL_SHOWN + 7)
    ]
    path.write_text("\n".join(many) + "\n", encoding="utf-8")
    capped = client.get("/api/signals").json()
    assert capped["total"] == web.JOURNAL_SHOWN + 7
    assert len(capped["items"]) == web.JOURNAL_SHOWN
    assert capped["items"][0]["ts_ms"] == web.JOURNAL_SHOWN + 6


def test_system_endpoint_before_run_and_without_backup(client, tmp_path):
    (tmp_path / ".env").write_text("RAHASIA_UJI=jangan-keluar\n", encoding="utf-8")
    resp = client.get("/api/system")
    assert resp.status_code == 200
    assert "jangan-keluar" not in resp.text
    assert resp.json() == {
        "mode": "demo",
        "strategy_name": CFG.strategy_name,
        "timeframe": CFG.timeframe,
        "pair_mode": CFG.pair_mode,
        "pair": CFG.pair,
        "capital_usdt": CFG.capital_usdt,
        "risk": {
            "risk_per_trade": CFG.risk.risk_per_trade,
            "max_daily_loss": CFG.risk.max_daily_loss,
            "max_total_drawdown": CFG.risk.max_total_drawdown,
            "max_open_positions": CFG.risk.max_open_positions,
            "fee_rate": CFG.risk.fee_rate,
            "sell_tax_rate": CFG.risk.sell_tax_rate,
        },
        "started": False,
        "running": False,
        "updated_at": None,
        "kill_switch": False,
        "kill_reason": "",
        "last_backup": None,
        "orphans": None,
    }


def test_system_endpoint_reports_orphan_orders(client, tmp_path):
    path = tmp_path / "data" / "orphans.demo.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{rusak", encoding="utf-8")
    assert client.get("/api/system").json()["orphans"] is None
    path.write_text(
        json.dumps(
            {
                "checked_at": 1798600000.0,
                "orphans": [
                    {"id": "x9", "pair": "ETH/USDT", "side": "buy", "status": "closed",
                     "filled": 0.5, "price": 3000.0},
                    "bukan-objek",
                ],
            }
        ),
        encoding="utf-8",
    )  # fmt: skip
    assert client.get("/api/system").json()["orphans"] == {
        "checked_at": 1798600000.0,
        "orphans": [
            {"id": "x9", "pair": "ETH/USDT", "side": "buy", "status": "closed", "filled": 0.5}
        ],
    }


def test_system_endpoint_picks_newest_backup_and_reports_state_error(client, tmp_path):
    backups = tmp_path / "backups"
    backups.mkdir()
    assert client.get("/api/system").json()["last_backup"] is None

    (backups / "catatan.txt").write_text("bukan zip", encoding="utf-8")
    (backups / "folder.zip").mkdir()
    old = backups / "data-20261227-000000.zip"
    new = backups / "data-20261228-104910.zip"
    old.write_bytes(b"lama")
    new.write_bytes(b"baru-123")
    os.utime(old, (1_700_000_000, 1_700_000_000))
    os.utime(new, (1_700_000_100, 1_700_000_100))

    now = time.time()
    BotState(updated_at=now).save(state_path(tmp_path, "demo"))
    activate_kill(tmp_path)
    data = client.get("/api/system").json()
    assert data["started"] and data["running"] and data["kill_switch"]
    assert data["kill_reason"] == "dinyalakan manual"
    assert data["updated_at"] == pytest.approx(now)
    assert data["last_backup"] == {
        "name": "data-20261228-104910.zip",
        "size_bytes": 8,
        "modified_at": pytest.approx(1_700_000_100),
    }

    state_path(tmp_path, "demo").write_text("{", encoding="utf-8")
    assert client.get("/api/system").status_code == 500


def test_last_backup_ignores_symlinks(client, tmp_path):
    """Symlink `.zip` di `backups/` ke file luar tidak boleh diikuti atau dilaporkan."""
    backups = tmp_path / "backups"
    backups.mkdir()
    outside = tmp_path / "outside.zip"
    outside.write_bytes(b"bukan-cadangan-12345")
    os.utime(outside, (1_700_000_500, 1_700_000_500))

    link = backups / "data-20261229-999999.zip"
    link.symlink_to(outside)
    assert client.get("/api/system").json()["last_backup"] is None

    regular = backups / "data-20261228-104910.zip"
    regular.write_bytes(b"asli")
    os.utime(regular, (1_700_000_100, 1_700_000_100))

    assert client.get("/api/system").json()["last_backup"] == {
        "name": "data-20261228-104910.zip",
        "size_bytes": 4,
        "modified_at": pytest.approx(1_700_000_100),
    }


def test_watch_fingerprint_tracks_state_chart_and_kill(tmp_path):
    (tmp_path / "data").mkdir()
    fp0 = web._watch_fingerprint(tmp_path, "demo")
    assert fp0 == (None, None, False)

    state_path(tmp_path, "demo").write_text("{}", encoding="utf-8")
    fp1 = web._watch_fingerprint(tmp_path, "demo")
    assert fp1 != fp0 and fp1[0] is not None and fp1[1] is None and fp1[2] is False

    chart_path(tmp_path, "demo").write_text("{}", encoding="utf-8")
    fp2 = web._watch_fingerprint(tmp_path, "demo")
    assert fp2 != fp1 and fp2[1] is not None and fp2[2] is False

    activate_kill(tmp_path)
    fp3 = web._watch_fingerprint(tmp_path, "demo")
    assert fp3 != fp2 and fp3[2] is True


def test_event_stream_emits_update_keepalive_and_exits_on_disconnect(tmp_path):
    (tmp_path / "data").mkdir()
    now_clock = [0.0]
    step = [0]

    class FakeRequest:
        async def is_disconnected(self) -> bool:
            return step[0] >= 4

    async def fake_sleep(seconds: float) -> None:
        assert seconds == 1.0
        step[0] += 1
        now_clock[0] += 10.0
        if step[0] == 3:
            chart_path(tmp_path, "demo").write_text('{"candles": []}', encoding="utf-8")

    async def collect() -> list[str]:
        return [
            chunk
            async for chunk in web._event_stream(
                FakeRequest(),  # type: ignore[arg-type]
                tmp_path,
                "demo",
                poll_s=1.0,
                keepalive_s=15.0,
                sleep=fake_sleep,
                clock=lambda: now_clock[0],
                now=lambda: 1234.5,
            )
        ]

    chunks = asyncio.run(collect())
    assert chunks == [": keepalive\n\n", 'event: update\ndata: {"ts": 1234.5}\n\n']


def test_events_endpoint_sets_sse_and_security_headers(client, monkeypatch):
    async def fake_stream(request, root, mode):
        yield 'event: update\ndata: {"ts": 1.0}\n\n'

    monkeypatch.setattr(web, "_event_stream", fake_stream)
    resp = client.get("/api/events")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert resp.headers["cache-control"] == "no-cache"
    assert resp.headers["x-accel-buffering"] == "no"
    assert "script-src 'self'" in resp.headers["content-security-policy"]
    assert resp.text == 'event: update\ndata: {"ts": 1.0}\n\n'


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
