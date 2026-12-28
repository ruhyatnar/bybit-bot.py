"""Dashboard FastAPI: membaca data/, dan satu-satunya yang ditulis adalah file kill switch.

Tidak memuat kunci Bybit dan tidak bisa mengirim order. Kill switch tidak bisa dimatikan dari sini.
"""

from __future__ import annotations

import json
import math
import sqlite3
import time
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import uvicorn
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from bot_core.config import BotConfig, ConfigError, Mode, load_config
from bot_core.costs import buy_cost, sell_proceeds
from bot_core.env import config_path, one_var, project_root
from bot_core.journal import ClosedTrade, OpenTrade, read_closed_trades, read_open_trades
from bot_core.pairs import require_pair
from bot_core.risk import LossUsage, daily_loss_usage, total_loss_usage
from bot_core.state import (
    BotState,
    StateError,
    activate_kill,
    chart_path,
    db_path,
    kill_path,
    load_state,
    state_path,
)

from .auth import COOKIE, MIN_PASSWORD, SESSION_S, Auth

STATIC = Path(__file__).parent / "static"
TRADES_SHOWN = 500
SECURITY_HEADERS = {
    # Lightweight Charts menulis atribut style, jadi style-src butuh 'unsafe-inline'.
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; connect-src 'self'; "
    "style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data:; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class Position(BaseModel):
    pair: str
    open_date: str
    amount: float
    open_rate: float
    stop_loss: float | None
    result_at_stop: float | None
    """Hasil jika terjual tepat di harga stop, setelah biaya dan pajak."""


class PairTotal(BaseModel):
    pair: str
    open: bool
    trades: int
    """Trade selesai saja; `wins` dan `pnl` juga."""
    wins: int
    pnl: float
    """Setelah biaya dan pajak."""


class Status(BaseModel):
    mode: str
    symbol: str
    pair: str
    """Pair di config. Di pair_mode trending bot bisa memegang pair lain."""
    pair_mode: str
    timeframe: str
    live_trading: bool
    started: bool
    """False jika bot belum pernah berjalan di mode ini."""
    running: bool
    updated_at: float | None
    kill_switch: bool
    kill_reason: str
    capital_usdt: float
    sell_tax_rate: float
    pnl_after_tax: float
    realized: float
    positions: list[Position]
    pairs: list[PairTotal]
    daily_loss: LossUsage
    total_loss: LossUsage


class Login(BaseModel):
    password: str


class KillRequest(BaseModel):
    confirm: bool


def _position(t: OpenTrade, cfg: BotConfig) -> Position:
    result = None
    if t.stop_loss:
        bought = buy_cost(t.amount * t.open_rate, cfg.risk)
        result = sell_proceeds(t.amount * t.stop_loss, cfg.risk) - bought
    return Position(
        pair=t.pair,
        open_date=t.open_date,
        amount=t.amount,
        open_rate=t.open_rate,
        stop_loss=t.stop_loss,
        result_at_stop=result,
    )


def _pair_totals(closed: Sequence[ClosedTrade], opened: Sequence[OpenTrade]) -> list[PairTotal]:
    """Posisi terbuka dulu, lalu dari trade selesai terbaru (`closed` sudah terurut begitu)."""
    held = {t.pair for t in opened}
    names = dict.fromkeys([t.pair for t in opened] + [t.pair for t in closed])
    results: dict[str, list[float]] = {name: [] for name in names}
    for t in closed:
        results[t.pair].append(t.profit_after_tax)
    return [
        PairTotal(
            pair=name,
            open=name in held,
            trades=len(profits),
            wins=sum(p > 0 for p in profits),
            pnl=sum(profits),
        )
        for name, profits in results.items()
    ]


def create_app(root: Path, cfg: BotConfig, mode: Mode, password: str) -> FastAPI:
    app = FastAPI(title="Bot Bybit", docs_url=None, redoc_url=None, openapi_url=None)
    auth = Auth(password)
    # Di dry-run pajak sudah di dalam biaya Freqtrade.
    tax = 0.0 if mode is Mode.DRYRUN else cfg.risk.sell_tax_rate

    def signed_in(request: Request) -> bool:
        return auth.valid(request.cookies.get(COOKIE))

    def require_login(request: Request) -> None:
        if not signed_in(request):
            raise HTTPException(401, "Sesi berakhir. Masuk lagi.")

    @app.middleware("http")
    async def protect(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        origin = request.headers.get("origin")
        if (
            request.method == "POST"
            and origin is not None
            and urlsplit(origin).netloc != request.headers.get("host")
        ):
            return Response("Permintaan dari situs lain ditolak", status_code=403)
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        # Berkas statis pun divalidasi ulang, supaya versi lama tidak dipakai setelah pembaruan.
        api = request.url.path.startswith("/api/")
        response.headers["Cache-Control"] = "no-store" if api else "no-cache"
        return response

    @app.exception_handler(sqlite3.Error)
    async def database_error(request: Request, exc: sqlite3.Error) -> Response:
        return Response(
            json.dumps({"detail": f"Catatan trade tidak terbaca: {exc}"}),
            status_code=503,
            media_type="application/json",
        )

    @app.get("/", response_model=None)
    def index(request: Request) -> Response:
        if not signed_in(request):
            return RedirectResponse("/login", status_code=303)
        return FileResponse(STATIC / "index.html")

    @app.get("/login", response_model=None)
    def login_page(request: Request) -> Response:
        if signed_in(request):
            return RedirectResponse("/", status_code=303)
        return FileResponse(STATIC / "login.html")

    @app.get("/api/health")
    def health() -> dict[str, bool]:
        return {"ok": True}

    @app.post("/api/login")
    def login(body: Login, request: Request, response: Response) -> dict[str, bool]:
        token = auth.login(body.password)
        if token is None:
            if wait := math.ceil(auth.locked_for()):
                raise HTTPException(429, f"Terlalu banyak percobaan. Coba lagi {wait} detik lagi.")
            raise HTTPException(401, "Kata sandi salah.")
        response.set_cookie(
            COOKIE,
            token,
            max_age=SESSION_S,
            httponly=True,
            samesite="strict",
            secure=request.url.scheme == "https",
        )
        return {"ok": True}

    api = APIRouter(prefix="/api", dependencies=[Depends(require_login)])

    @api.post("/logout")
    def logout(request: Request, response: Response) -> dict[str, bool]:
        auth.logout(request.cookies.get(COOKIE))
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @api.get("/status")
    def status() -> Status:
        try:
            state = load_state(state_path(root, mode))
        except StateError as e:
            raise HTTPException(500, str(e)) from e
        known = state or BotState()
        killed = kill_path(root).exists() or known.killed
        closed = read_closed_trades(db_path(root, mode), tax)
        opened = read_open_trades(db_path(root, mode))
        return Status(
            mode=mode,
            symbol=cfg.symbol,
            pair=cfg.pair,
            pair_mode=cfg.pair_mode,
            timeframe=cfg.timeframe,
            live_trading=mode is Mode.LIVE,
            started=state is not None,
            running=known.running(time.time()),
            updated_at=known.updated_at if state else None,
            kill_switch=killed,
            kill_reason=(known.kill_reason or "dinyalakan manual") if killed else "",
            capital_usdt=cfg.capital_usdt,
            sell_tax_rate=cfg.risk.sell_tax_rate,
            pnl_after_tax=known.pnl,
            realized=sum(t.profit_after_tax for t in closed),
            positions=[_position(t, cfg) for t in opened],
            pairs=_pair_totals(closed, opened),
            daily_loss=daily_loss_usage(cfg, known, datetime.now(UTC).date()),
            total_loss=total_loss_usage(cfg, known),
        )

    @api.get("/trades")
    def trades() -> list[ClosedTrade]:
        return read_closed_trades(db_path(root, mode), tax)[:TRADES_SHOWN]

    @api.get("/candles")
    def candles(pair: str | None = None) -> dict[str, Any]:
        """Lilin strategi: [detik UTC, open, high, low, close, garis 1, garis 2] dan label garis.

        Bot hanya menulis grafik satu pair. Jika yang diminta pair lain, lilinnya kosong dan
        `chart_pair` menyebut pair yang ada, supaya lilin tidak pernah diberi nama yang salah.
        `pair` hanya dibandingkan dengan isi file, tidak pernah menjadi path.
        """
        if pair is not None:
            try:
                require_pair(pair)
            except ValueError as e:
                raise HTTPException(400, "Nama pair tidak sah.") from e
        try:
            raw = json.loads(chart_path(root, mode).read_text(encoding="utf-8"))
            # File dari versi lama tidak menyebut pair; versi itu hanya menulis pair di config.
            chart_pair = require_pair(raw.get("pair", cfg.pair))
            data = {key: raw[key] for key in ("candles", "lines") if key in raw or key == "candles"}
        except FileNotFoundError:
            return {"candles": []} if pair is None else {"pair": pair, "candles": []}
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            raise HTTPException(500, "Data grafik rusak; bot menulis ulang di lilin baru.") from e
        if pair is not None and pair != chart_pair:
            return {"pair": pair, "candles": [], "chart_pair": chart_pair}
        return {"pair": chart_pair, **data}

    @api.post("/kill")
    def kill(body: KillRequest) -> dict[str, bool]:
        if not body.confirm:
            raise HTTPException(400, "Kill switch butuh konfirmasi.")
        activate_kill(root)
        return {"kill_switch": True}

    app.include_router(api)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def main() -> int:
    try:
        # Variabel diambil satu per satu supaya kunci Bybit tidak ikut termuat.
        root = project_root()
        cfg = load_config(config_path(root))
        mode = cfg.effective_mode(one_var(root, "LIVE_TRADING_ENABLED"))
        host, _, port = (one_var(root, "WEB_ADDR") or "127.0.0.1:8080").rpartition(":")
        # Untuk ponsel pakai VPN seperti Tailscale, bukan alamat publik.
        if host not in ("127.0.0.1", "localhost") or not port.isdigit():
            raise ConfigError("WEB_ADDR harus 127.0.0.1:<port>")
        password = one_var(root, "WEB_PASSWORD") or ""
        if len(password) < MIN_PASSWORD:
            raise ConfigError(f"isi WEB_PASSWORD di .env, minimal {MIN_PASSWORD} karakter")
    except ConfigError as e:
        print(f"GAGAL: {e}")
        return 2
    app = create_app(root, cfg, mode, password)
    uvicorn.run(app, host=host, port=int(port), log_level="info")
    return 0
