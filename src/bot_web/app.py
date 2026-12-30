"""Dashboard FastAPI: membaca data/, dan satu-satunya yang ditulis adalah file kill switch.

Tidak memuat kunci Bybit dan tidak bisa mengirim order. Kill switch tidak bisa dimatikan dari sini.
"""

from __future__ import annotations

import asyncio
import json
import math
import sqlite3
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import uvicorn
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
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
    orphans_path,
    pairs_path,
    signals_path,
    state_path,
)

from .auth import COOKIE, MIN_PASSWORD, SESSION_S, Auth

STATIC = Path(__file__).parent / "static"
TRADES_SHOWN = 500
JOURNAL_SHOWN = 200
SSE_POLL_S = 1.0
SSE_KEEPALIVE_S = 15.0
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


class PairSnapshot(BaseModel):
    ts_ms: int
    timeframe: str
    pairs: list[str]


class PairsResponse(BaseModel):
    current: list[str]
    history: list[PairSnapshot]
    totals: list[PairTotal]


class SignalItem(BaseModel):
    ts_ms: int
    pair: str
    timeframe: str
    candle_open_ms: int
    allowed: bool
    reason: str
    stake_usdt: float | None
    rate: float | None
    stop: float | None
    shadow_p_up: float | None


class SignalsResponse(BaseModel):
    items: list[SignalItem]
    total: int


class RiskInfo(BaseModel):
    risk_per_trade: float
    max_daily_loss: float
    max_total_drawdown: float
    max_open_positions: int
    fee_rate: float
    sell_tax_rate: float


class BackupInfo(BaseModel):
    name: str
    size_bytes: int
    modified_at: float


class OrphanOrder(BaseModel):
    id: str
    pair: str
    side: str
    status: str
    filled: float


class OrphanInfo(BaseModel):
    checked_at: float
    orphans: list[OrphanOrder]


class SystemInfo(BaseModel):
    mode: str
    strategy_name: str
    timeframe: str
    pair_mode: str
    pair: str
    capital_usdt: float
    risk: RiskInfo
    started: bool
    running: bool
    updated_at: float | None
    kill_switch: bool
    kill_reason: str
    last_backup: BackupInfo | None
    orphans: OrphanInfo | None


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


def _finite_float(value: Any) -> float | None:
    """Kembalikan float berhingga, atau None untuk bool, bukan angka, NaN, dan Inf."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _finite_int(value: Any) -> int | None:
    """Kembalikan int (bukan bool), atau None."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Baca objek JSON per baris; file hilang atau baris rusak dilewati."""
    try:
        lines = path.read_bytes().splitlines()
    except FileNotFoundError:
        return []
    records: list[dict[str, Any]] = []
    for raw_line in lines:
        text = raw_line.strip()
        if not text:
            continue
        try:
            item = json.loads(text.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            continue
        if isinstance(item, dict):
            records.append(item)
    return records


def _read_pairs_history(path: Path) -> list[PairSnapshot]:
    """Riwayat whitelist pair terbaru lebih dulu, dibatasi `JOURNAL_SHOWN`."""
    history: list[PairSnapshot] = []
    for raw in reversed(_read_jsonl(path)):
        ts_ms = _finite_int(raw.get("ts_ms"))
        timeframe = raw.get("timeframe")
        raw_pairs = raw.get("pairs")
        if (
            ts_ms is None
            or not isinstance(timeframe, str)
            or not isinstance(raw_pairs, list)
            or not all(isinstance(p, str) for p in raw_pairs)
        ):
            continue
        history.append(PairSnapshot(ts_ms=ts_ms, timeframe=timeframe, pairs=list(raw_pairs)))
        if len(history) >= JOURNAL_SHOWN:
            break
    return history


def _read_signals(path: Path) -> SignalsResponse:
    """Sinyal terbaru lebih dulu, dibatasi `JOURNAL_SHOWN`; `total` menghitung semua baris sah."""
    items: list[SignalItem] = []
    total = 0
    for raw in reversed(_read_jsonl(path)):
        ts_ms = _finite_int(raw.get("ts_ms"))
        pair = raw.get("pair")
        timeframe = raw.get("timeframe")
        candle_open_ms = _finite_int(raw.get("candle_open_ms"))
        allowed = raw.get("allowed")
        reason = raw.get("reason")
        if (
            ts_ms is None
            or not isinstance(pair, str)
            or not isinstance(timeframe, str)
            or candle_open_ms is None
            or not isinstance(allowed, bool)
            or not isinstance(reason, str)
        ):
            continue
        total += 1
        if len(items) < JOURNAL_SHOWN:
            items.append(
                SignalItem(
                    ts_ms=ts_ms,
                    pair=pair,
                    timeframe=timeframe,
                    candle_open_ms=candle_open_ms,
                    allowed=allowed,
                    reason=reason,
                    stake_usdt=_finite_float(raw.get("stake_usdt")),
                    rate=_finite_float(raw.get("rate")),
                    stop=_finite_float(raw.get("stop")),
                    shadow_p_up=_finite_float(raw.get("shadow_p_up")),
                )
            )
    return SignalsResponse(items=items, total=total)


def _last_backup(root: Path) -> BackupInfo | None:
    """Cari file cadangan `.zip` terbaru di `backups/` berdasarkan `st_mtime`; abaikan symlink."""
    folder = root / "backups"
    if not folder.is_dir():
        return None
    newest: tuple[float, BackupInfo] | None = None
    for path in folder.glob("*.zip"):
        try:
            if path.is_symlink() or not path.is_file():
                continue
            st = path.stat(follow_symlinks=False)
        except OSError:
            continue
        info = BackupInfo(name=path.name, size_bytes=st.st_size, modified_at=st.st_mtime)
        if newest is None or st.st_mtime > newest[0]:
            newest = (st.st_mtime, info)
    return newest[1] if newest is not None else None


def _read_orphans(path: Path) -> OrphanInfo | None:
    """Hasil pemeriksaan order orphan terakhir dari bot; None jika belum ada atau rusak."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        checked_at = _finite_float(raw.get("checked_at"))
        if checked_at is None:
            return None
        orders = [
            OrphanOrder(
                id=str(o.get("id", "")),
                pair=str(o.get("pair", "")),
                side=str(o.get("side", "")),
                status=str(o.get("status", "")),
                filled=_finite_float(o.get("filled")) or 0.0,
            )
            for o in raw.get("orphans", [])
            if isinstance(o, dict)
        ]
    except (OSError, ValueError, AttributeError, TypeError):
        return None
    return OrphanInfo(checked_at=checked_at, orphans=orders)


def _file_fingerprint(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
    except FileNotFoundError:
        return None
    return (st.st_mtime_ns, st.st_size)


def _watch_fingerprint(
    root: Path, mode: str
) -> tuple[tuple[int, int] | None, tuple[int, int] | None, bool]:
    """Sidik jari `state`, `chart`, dan keberadaan kill switch untuk aliran SSE."""
    return (
        _file_fingerprint(state_path(root, mode)),
        _file_fingerprint(chart_path(root, mode)),
        kill_path(root).exists(),
    )


async def _event_stream(
    request: Request,
    root: Path,
    mode: str,
    *,
    poll_s: float = SSE_POLL_S,
    keepalive_s: float = SSE_KEEPALIVE_S,
    sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    clock: Callable[[], float] = time.monotonic,
    now: Callable[[], float] = time.time,
) -> AsyncIterator[str]:
    """Kirim event SSE saat `state`, `chart`, atau kill switch berubah."""
    last_fp = _watch_fingerprint(root, mode)
    last_sent = clock()
    while not await request.is_disconnected():
        await sleep(poll_s)
        if await request.is_disconnected():
            break
        current_fp = _watch_fingerprint(root, mode)
        if current_fp != last_fp:
            last_fp = current_fp
            last_sent = clock()
            yield f"event: update\ndata: {json.dumps({'ts': now()})}\n\n"
        elif clock() - last_sent >= keepalive_s:
            last_sent = clock()
            yield ": keepalive\n\n"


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
        if "cache-control" not in response.headers:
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

    @api.get("/events")
    async def events(request: Request) -> StreamingResponse:
        return StreamingResponse(
            _event_stream(request, root, mode),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @api.get("/pairs")
    def pairs() -> PairsResponse:
        history = _read_pairs_history(pairs_path(root, mode))
        closed = read_closed_trades(db_path(root, mode), tax)
        opened = read_open_trades(db_path(root, mode))
        return PairsResponse(
            current=list(history[0].pairs) if history else [],
            history=history,
            totals=_pair_totals(closed, opened),
        )

    @api.get("/signals")
    def signals() -> SignalsResponse:
        return _read_signals(signals_path(root, mode))

    @api.get("/system")
    def system() -> SystemInfo:
        try:
            state = load_state(state_path(root, mode))
        except StateError as e:
            raise HTTPException(500, str(e)) from e
        known = state or BotState()
        killed = kill_path(root).exists() or known.killed
        r = cfg.risk
        return SystemInfo(
            mode=mode,
            strategy_name=cfg.strategy_name,
            timeframe=cfg.timeframe,
            pair_mode=cfg.pair_mode,
            pair=cfg.pair,
            capital_usdt=cfg.capital_usdt,
            risk=RiskInfo(
                risk_per_trade=r.risk_per_trade,
                max_daily_loss=r.max_daily_loss,
                max_total_drawdown=r.max_total_drawdown,
                max_open_positions=r.max_open_positions,
                fee_rate=r.fee_rate,
                sell_tax_rate=r.sell_tax_rate,
            ),
            started=state is not None,
            running=known.running(time.time()),
            updated_at=known.updated_at if state else None,
            kill_switch=killed,
            kill_reason=(known.kill_reason or "dinyalakan manual") if killed else "",
            last_backup=_last_backup(root),
            orphans=_read_orphans(orphans_path(root, mode)),
        )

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
