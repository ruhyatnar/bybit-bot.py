"""Perintah `bot`: check, download, backtest, run, status, kill, resume, watch, backup, setup."""

from __future__ import annotations

import argparse
import getpass
import json
import logging
import signal
import subprocess
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd

from bot_core import backtest
from bot_core.config import (
    TIMEFRAME_SECONDS,
    BotConfig,
    ConfigError,
    Mode,
    PairMode,
    load_config,
)
from bot_core.costs import break_even_return, round_trip_cost
from bot_core.env import (
    KEY_VARS,
    config_path,
    load_project,
    one_var,
    project_root,
    resolve_mode,
)
from bot_core.state import StateError, activate_kill, kill_path, load_state, state_path

from .ftconfig import build_config, child_env
from .setup import run_setup
from .watch import Watcher, backup, telegram_sender
from .watch import run as run_watch


def _run_freqtrade(
    root: Path, cfg: BotConfig, mode: Mode, env: dict[str, str], args: list[str]
) -> int:
    config = build_config(cfg, mode, root, env)
    path = root / "data" / f"freqtrade.{mode}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    command = [sys.executable, "-m", "bot_engine.ft", args[0], "--config", str(path), *args[1:]]
    return _run_child(command, root, child_env(mode, root, env))


def _run_child(command: list[str], cwd: Path, env: dict[str, str]) -> int:
    """Tunggu proses anak dan teruskan SIGTERM, supaya systemd mematikan Freqtrade dengan rapi."""
    child = subprocess.Popen(command, cwd=cwd, env=env)
    previous = signal.signal(signal.SIGTERM, lambda *_: child.terminate())
    try:
        while True:
            try:
                return child.wait()
            except KeyboardInterrupt:
                continue  # Ctrl+C juga sampai ke Freqtrade; tunggu sampai ia selesai menutup diri
    finally:
        signal.signal(signal.SIGTERM, previous)


def _market(cfg: BotConfig) -> str:
    if cfg.pair_mode is PairMode.TRENDING:
        return "dinamis (trending, hanya demo)"
    return cfg.pair


def _timerange(days: int) -> str:
    return f"{datetime.now(UTC) - timedelta(days=days):%Y%m%d}-"


def cmd_check(args: argparse.Namespace) -> int:
    _, cfg, env = load_project()
    print(f"mode di konfigurasi : {cfg.mode}")
    market = f"{_market(cfg)} {cfg.timeframe}"
    print(f"pasar               : {market}, modal {cfg.capital_usdt:g} USDT")
    print(f"biaya / pajak jual  : {cfg.risk.fee_rate:.2%} / {cfg.risk.sell_tax_rate:.2%}")
    for mode, names in KEY_VARS.items():
        for name in names or ():
            print(f"{name:<22}: {'terisi' if env.get(name, '').strip() else 'kosong'} ({mode})")
    print(f"siap jalan          : ya, mode {resolve_mode(cfg, env.get)}")
    return 0


def cmd_download(args: argparse.Namespace) -> int:
    root, cfg, env = load_project()
    if cfg.pair_mode is PairMode.TRENDING:
        # Daftar trending berganti terus dan tidak bisa di-backtest; unduh pair cadangan saja.
        cfg = replace(cfg, pair_mode=PairMode.STATIC)
    extra = ["--timeframes", cfg.timeframe, "--timerange", _timerange(args.days)]
    return _run_freqtrade(root, cfg, Mode.DRYRUN, env, ["download-data", *extra, *args.extra])


def cmd_backtest(args: argparse.Namespace) -> int:
    root, cfg, env = load_project()
    extra = [
        "--strategy",
        cfg.strategy_name,
        "--timerange",
        _timerange(args.days),
        "--cache",
        "none",
    ]
    return _run_freqtrade(root, cfg, Mode.DRYRUN, env, ["backtesting", *extra, *args.extra])


def cmd_compare(args: argparse.Namespace) -> int:
    """Strategi di bot.toml dibanding beli lalu simpan, dengan dua tarif pajak."""
    root = project_root()
    cfg = load_config(config_path(root))
    if cfg.strategy_name in ("LgbmSpot", "RandomSpot", "TrendSpot"):
        raise ConfigError(
            f"{cfg.strategy_name} tidak punya backtest sederhana; pakai `bot backtest`"
        )
    csv = args.csv or str(root / "data" / f"{cfg.symbol}_{cfg.timeframe}.csv")
    try:
        visible, holdout = backtest.split_holdout(backtest.read_csv(csv))
    except (OSError, ValueError) as e:
        raise ConfigError(f"gagal membaca {csv}: {e}") from e
    s = cfg.strategy
    breakout = cfg.strategy_name == "BreakoutSpot"
    if len(visible) <= (s.breakout_entry if breakout else s.ema_slow):
        raise ConfigError("data terlalu sedikit untuk periode strategi di config/bot.toml")
    if visible["ts"].diff().mode().iloc[0] != TIMEFRAME_SECONDS[cfg.timeframe] * 1000:
        raise ConfigError(f"jarak lilin di {csv} bukan {cfg.timeframe}")
    if breakout:
        name = f"breakout {s.breakout_entry}/{s.breakout_exit}"
    else:
        name = f"EMA {s.ema_fast}/{s.ema_slow}"
    first, last = (f"{pd.Timestamp(t, unit='ms'):%d-%m-%Y}" for t in visible["ts"].iloc[[0, -1]])
    print(f"{cfg.symbol} {cfg.timeframe}, {first} sampai {last}. {len(holdout)} lilin terakhir")
    print("(20%) tidak dipakai, supaya masih ada data yang jujur untuk uji akhir.\n")
    print(f"{'':<38}{'hasil':>10}{'drawdown':>11}{'trade':>7}{'menang':>8}")
    taxes = (cfg.risk.sell_tax_rate, 0.0021)
    for tax in taxes:
        risk = replace(cfg.risk, sell_tax_rate=tax)
        if breakout:
            own = backtest.run_breakout(
                visible, s.breakout_entry, s.breakout_exit, risk, cfg.capital_usdt
            )
        else:
            own = backtest.run_ema_cross(visible, s, risk, cfg.capital_usdt)
        hold = backtest.buy_and_hold(visible, risk, cfg.capital_usdt)
        for label, r in ((name, own), ("beli lalu simpan", hold)):
            print(
                f"{label + f', pajak {tax:.2%}':<38}{r.return_pct:>+9.2f}%"
                f"{r.max_drawdown_pct:>10.2f}%{r.trades:>7}{r.win_rate:>8.0%}"
            )
    costs = (replace(cfg.risk, sell_tax_rate=tax) for tax in taxes)
    print(
        "\nBiaya bolak-balik / harga naik impas per trade: "
        + "; ".join(
            f"pajak {r.sell_tax_rate:.2%} {round_trip_cost(r):.2%} / {break_even_return(r):.2%}"
            for r in costs
        )
    )
    print("Ukuran posisi strategi dibatasi aturan risiko, sedangkan beli lalu simpan memakai")
    print("seluruh modal. Bandingkan juga drawdown-nya. Hasil masa lalu tidak menjamin hasil")
    print("berikutnya.")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    root, cfg, env = load_project()
    mode = resolve_mode(cfg, env.get)
    path = state_path(root, mode)
    state = load_state(path)
    if state and state.running():
        raise ConfigError(f"bot mode {mode} sepertinya sudah berjalan")
    if kill_path(root).exists() or (state and state.killed):
        print("PERHATIAN: kill switch masih aktif; bot tidak akan membuka posisi baru.")
    if state:
        # Sebelum proses anak memuat state. Heartbeat baru menahan start kedua sejak detik ini.
        state.stopped, state.updated_at = False, time.time()
        state.save(path)
    print(f"bot: mode {mode}, pasar {_market(cfg)}")
    try:
        return _run_freqtrade(root, cfg, mode, env, ["trade", "--strategy", cfg.strategy_name])
    finally:
        _mark_stopped(path)


def _mark_stopped(path: Path) -> None:
    """Tandai berhenti setelah Freqtrade selesai, supaya start berikutnya tidak menunggu."""
    try:
        state = load_state(path)
    except StateError:
        return
    if state is not None:
        state.stopped = True
        state.save(path)


def cmd_status(args: argparse.Namespace) -> int:
    root, cfg, _ = load_project()
    state = load_state(state_path(root, cfg.mode))
    print(f"mode        : {cfg.mode}")
    if state is None:
        print("bot belum pernah berjalan di mode ini")
        return 0
    print(f"berjalan    : {'ya' if state.running() else 'tidak'}")
    print(f"laba/rugi   : {state.pnl:+.2f} USDT setelah biaya dan pajak penjualan")
    killed = state.killed or kill_path(root).exists()
    print(f"kill switch : {'AKTIF, ' + (state.kill_reason or 'manual') if killed else 'mati'}")
    return 0


def cmd_kill(args: argparse.Namespace) -> int:
    root, _, _ = load_project()
    activate_kill(root)
    print("Kill switch dinyalakan. Bot yang sedang berjalan menutup posisi dalam beberapa detik.")
    return 0


def cmd_resume(args: argparse.Namespace) -> int:
    """Hanya untuk pemilik: matikan kill switch dan mulai hitung batas rugi dari posisi sekarang."""
    root, cfg, _ = load_project()
    path = state_path(root, cfg.mode)
    state = load_state(path)
    if state and state.running():
        raise ConfigError("hentikan bot dulu (Ctrl+C), tunggu satu menit, lalu ulangi")
    if not args.yes and input("Matikan kill switch? Ketik YA: ").strip() != "YA":
        print("Dibatalkan.")
        return 1
    if state:
        state.killed, state.kill_reason = False, ""
        state.baseline_pnl = state.day_start_pnl = state.pnl
        state.save(path)
    kill_path(root).unlink(missing_ok=True)
    print("Kill switch dimatikan. Batas rugi dihitung ulang dari keadaan sekarang.")
    return 0


def cmd_watch(args: argparse.Namespace) -> int:
    """Hanya memuat token Telegram, bukan kunci Bybit."""
    root = project_root()
    mode = load_config(config_path(root)).effective_mode(one_var(root, "LIVE_TRADING_ENABLED"))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    token, chat = one_var(root, "TELEGRAM_BOT_TOKEN"), one_var(root, "TELEGRAM_CHAT_ID")
    if not (token and chat):
        print("PERHATIAN: Telegram belum diisi di .env; peringatan hanya masuk ke log.")
    watcher = Watcher(root, mode, telegram_sender(token, chat))
    if args.once:
        problem = watcher.step(time.time())
        print(problem or "tidak ada masalah")
        return 1 if problem else 0
    try:
        run_watch(watcher)
    except KeyboardInterrupt:
        return 130
    return 0


def cmd_backup(args: argparse.Namespace) -> int:
    print(f"Cadangan disimpan: {backup(project_root(), datetime.now(UTC))}")
    return 0


def cmd_setup(args: argparse.Namespace) -> int:
    if not sys.stdin.isatty():
        raise ConfigError("jalankan `uv run bot setup` sendiri di terminal")
    try:
        run_setup(project_root(), getpass.getpass)
    except (KeyboardInterrupt, EOFError):
        print("\nDibatalkan; .env tidak berubah.")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bot", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="cek konfigurasi dan kunci tanpa menampilkan nilainya")
    for name, text in (
        ("download", "unduh lilin historis"),
        ("backtest", "backtest Freqtrade dengan biaya dan pajak"),
    ):
        p = sub.add_parser(name, help=text)
        p.add_argument("--days", type=int, default=730)
        p.add_argument("extra", nargs="*", help="opsi tambahan Freqtrade, tulis setelah --")
    p = sub.add_parser("compare", help="strategi di bot.toml dibanding beli lalu simpan")
    p.add_argument("csv", nargs="?", help="bawaan: data/<symbol>_<timeframe>.csv")
    sub.add_parser("run", help="jalankan bot sesuai mode di config/bot.toml")
    sub.add_parser("status", help="ringkasan keadaan bot")
    sub.add_parser("kill", help="tutup posisi dan berhenti membuka posisi baru")
    p = sub.add_parser("resume", help="matikan kill switch (hanya pemilik)")
    p.add_argument("--yes", action="store_true", help="tanpa pertanyaan")
    p = sub.add_parser("watch", help="peringatan detak jantung dan cadangan harian")
    p.add_argument("--once", action="store_true", help="periksa sekali lalu selesai")
    sub.add_parser("backup", help="cadangkan catatan trade dan keadaan bot sekarang")
    sub.add_parser("setup", help="isi .env lewat pertanyaan di terminal")
    args = parser.parse_args(argv)
    commands = {
        "check": cmd_check, "download": cmd_download, "backtest": cmd_backtest, "run": cmd_run,
        "status": cmd_status, "kill": cmd_kill, "resume": cmd_resume,
        "watch": cmd_watch, "backup": cmd_backup, "setup": cmd_setup, "compare": cmd_compare,
    }  # fmt: skip
    try:
        return commands[args.command](args)
    except (ConfigError, StateError) as e:
        print(f"GAGAL: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
