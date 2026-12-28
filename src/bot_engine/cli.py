"""Perintah `bot`: check, download, backtest, run, status, kill, resume."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from bot_core.config import BotConfig, ConfigError, Mode
from bot_core.env import KEY_VARS, load_project, resolve_mode
from bot_core.state import StateError, kill_path, load_state, state_path

from .ftconfig import STRATEGY, build_config, child_env


def _run_freqtrade(
    root: Path, cfg: BotConfig, mode: Mode, env: dict[str, str], args: list[str]
) -> int:
    config = build_config(cfg, mode, root, env)
    path = root / "data" / f"freqtrade.{mode}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    command = [sys.executable, "-m", "bot_engine.ft", args[0], "--config", str(path), *args[1:]]
    try:
        return subprocess.run(command, cwd=root, env=child_env(mode, root, env)).returncode
    except KeyboardInterrupt:
        return 130


def _timerange(days: int) -> str:
    return f"{datetime.now(UTC) - timedelta(days=days):%Y%m%d}-"


def cmd_check(args: argparse.Namespace) -> int:
    _, cfg, env = load_project()
    print(f"mode di konfigurasi : {cfg.mode}")
    print(f"pasar               : {cfg.pair} {cfg.timeframe}, modal {cfg.capital_usdt:g} USDT")
    print(f"biaya / pajak jual  : {cfg.risk.fee_rate:.2%} / {cfg.risk.sell_tax_rate:.2%}")
    for mode, names in KEY_VARS.items():
        for name in names or ():
            print(f"{name:<22}: {'terisi' if env.get(name, '').strip() else 'kosong'} ({mode})")
    print(f"siap jalan          : ya, mode {resolve_mode(cfg, env.get)}")
    return 0


def cmd_download(args: argparse.Namespace) -> int:
    root, cfg, env = load_project()
    extra = ["--timeframes", cfg.timeframe, "--timerange", _timerange(args.days)]
    return _run_freqtrade(root, cfg, Mode.DRYRUN, env, ["download-data", *extra, *args.extra])


def cmd_backtest(args: argparse.Namespace) -> int:
    root, cfg, env = load_project()
    extra = ["--strategy", STRATEGY, "--timerange", _timerange(args.days), "--cache", "none"]
    return _run_freqtrade(root, cfg, Mode.DRYRUN, env, ["backtesting", *extra, *args.extra])


def cmd_run(args: argparse.Namespace) -> int:
    root, cfg, env = load_project()
    mode = resolve_mode(cfg, env.get)
    state = load_state(state_path(root, mode))
    if state and state.running():
        raise ConfigError(f"bot mode {mode} sepertinya sudah berjalan")
    if kill_path(root).exists() or (state and state.killed):
        print("PERHATIAN: kill switch masih aktif; bot tidak akan membuka posisi baru.")
    print(f"bot: mode {mode}, pasar {cfg.pair}")
    return _run_freqtrade(root, cfg, mode, env, ["trade", "--strategy", STRATEGY])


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
    kill_path(root).parent.mkdir(exist_ok=True)
    kill_path(root).write_text(datetime.now(UTC).isoformat(), encoding="utf-8")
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
    sub.add_parser("run", help="jalankan bot sesuai mode di config/bot.toml")
    sub.add_parser("status", help="ringkasan keadaan bot")
    sub.add_parser("kill", help="tutup posisi dan berhenti membuka posisi baru")
    p = sub.add_parser("resume", help="matikan kill switch (hanya pemilik)")
    p.add_argument("--yes", action="store_true", help="tanpa pertanyaan")
    args = parser.parse_args(argv)
    commands = {
        "check": cmd_check, "download": cmd_download, "backtest": cmd_backtest, "run": cmd_run,
        "status": cmd_status, "kill": cmd_kill, "resume": cmd_resume,
    }  # fmt: skip
    try:
        return commands[args.command](args)
    except (ConfigError, StateError) as e:
        print(f"GAGAL: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
