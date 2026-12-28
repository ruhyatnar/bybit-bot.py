"""Server FastAPI yang hanya membaca: status bot dan hasil trade setelah biaya dan pajak.

Tidak memegang kunci API dan tidak bisa mengirim order.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from bot_core.config import BotConfig, ConfigError, Mode
from bot_core.env import load_project
from bot_core.state import StateError, db_path, kill_path, load_state, state_path

INDEX = (Path(__file__).parent / "static" / "index.html").read_text(encoding="utf-8")


class Status(BaseModel):
    mode: str
    symbol: str
    timeframe: str
    live_trading: bool
    running: bool
    kill_switch: bool
    pnl_after_tax: float


class ClosedTrade(BaseModel):
    pair: str
    open_date: str
    close_date: str
    amount: float
    open_rate: float
    close_rate: float
    exit_reason: str | None
    profit_after_tax: float


def read_closed_trades(db: Path, sell_tax: float, limit: int = 100) -> list[ClosedTrade]:
    """Baca database Freqtrade tanpa izin menulis. `sell_tax` 0 jika pajak sudah di dalam biaya."""
    if not db.exists():
        return []
    query = (
        "SELECT pair, open_date, close_date, amount, open_rate, close_rate, exit_reason, "
        "close_profit_abs FROM trades WHERE is_open = 0 ORDER BY close_date DESC LIMIT ?"
    )
    with closing(sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True, timeout=5)) as con:
        con.row_factory = sqlite3.Row
        rows = con.execute(query, (limit,)).fetchall()
    return [
        ClosedTrade(
            **{k: r[k] for k in r.keys() if k != "close_profit_abs"},  # noqa: SIM118
            profit_after_tax=r["close_profit_abs"] - r["amount"] * r["close_rate"] * sell_tax,
        )
        for r in rows
    ]


def create_app(root: Path, cfg: BotConfig, mode: Mode) -> FastAPI:
    app = FastAPI(title="Bot Bybit", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return INDEX

    @app.get("/api/health")
    def health() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/api/status")
    def status() -> Status:
        try:
            state = load_state(state_path(root, mode))
        except StateError as e:
            raise HTTPException(500, str(e)) from e
        return Status(
            mode=mode,
            symbol=cfg.symbol,
            timeframe=cfg.timeframe,
            live_trading=mode is Mode.LIVE,
            running=state is not None and state.running(),
            kill_switch=kill_path(root).exists() or (state is not None and state.killed),
            pnl_after_tax=state.pnl if state else 0.0,
        )

    @app.get("/api/trades")
    def trades() -> list[ClosedTrade]:
        tax = 0.0 if mode is Mode.DRYRUN else cfg.risk.sell_tax_rate
        return read_closed_trades(db_path(root, mode), tax)

    return app


def main() -> int:
    try:
        root, cfg, env = load_project()
        mode = cfg.effective_mode(env.get("LIVE_TRADING_ENABLED"))
        host, _, port = (env.get("WEB_ADDR") or "127.0.0.1:8080").rpartition(":")
        # Belum ada login (Fase 2), jadi hanya localhost. Untuk ponsel pakai VPN seperti Tailscale.
        if host not in ("127.0.0.1", "localhost") or not port.isdigit():
            raise ConfigError("WEB_ADDR harus 127.0.0.1:<port> selama dashboard belum punya login")
    except ConfigError as e:
        print(f"GAGAL: {e}")
        return 2
    uvicorn.run(create_app(root, cfg, mode), host=host, port=int(port), log_level="info")
    return 0
