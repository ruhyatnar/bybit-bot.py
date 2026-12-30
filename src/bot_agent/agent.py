"""Agen riset strategi dengan Pydantic AI. Agen HANYA bisa menjalankan backtest di data lokal.

Tidak punya kunci Bybit, tidak bisa mengubah aturan risiko, dan tidak bisa menyalakan strategi.
Jumlah percobaan dibatasi di kode, dan data sejak 23 Nov 2025 (uji akhir) tidak pernah dilihatnya.

Jalankan: uv run bot-agent data/BTCUSDT_1h.csv   (memakai login Claude Pro lewat claude-agent;
`--provider anthropic` memakai API berbayar).
Catatan: langganan Claude hanya untuk pemakaian pribadi dan manual, jangan dijadwalkan atau
dibagikan ke orang lain (ketentuan Anthropic).
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from pydantic_ai import Agent, RunContext, UsageLimits
from pydantic_ai.exceptions import ModelAPIError
from pydantic_ai.models import Model

from bot_core import backtest
from bot_core.config import BotConfig, ConfigError, load_config
from bot_core.env import config_path, one_var, project_root

PROVIDERS = ("claude-agent", "anthropic")
DEFAULT_PROVIDER = "claude-agent"
SECRET_PREFIXES = ("BYBIT_", "TELEGRAM_", "WEB_", "FREQUI_")
DEFAULT_MODEL = "claude-sonnet-5-5"
MAX_TRIALS = 8
# Awal uji akhir proyek (docs/RISET.md: 23 Nov 2025 sampai 28 Des 2026). Agen hanya melihat
# lilin dengan waktu buka sebelum batas ini.
HOLDOUT_START = datetime(2025, 11, 23, tzinfo=UTC)
LIMITS = UsageLimits(request_limit=MAX_TRIALS + 4)

INSTRUCTIONS = f"""\
Kamu asisten riset strategi trading. Uji dua keluarga strategi: EMA cross dengan run_backtest dan
breakout dengan run_breakout_backtest. Lalu laporkan dalam bahasa Indonesia: hasil setelah biaya
dan pajak penjualan, drawdown, jumlah trade, dan risiko overfitting. Maksimal {MAX_TRIALS} percobaan
untuk kedua alat, jadi pilih dengan alasan. Laporkan semua percobaan, juga yang buruk. Jika tidak
ada yang layak, katakan begitu. Jangan menyarankan live trading dan jangan menjanjikan
keuntungan."""


@dataclass
class Lab:
    """Semua yang bisa disentuh agen."""

    candles: pd.DataFrame
    cfg: BotConfig
    trials: list[str] = field(default_factory=list)

    def record(self, name: str, r: backtest.Report) -> str:
        line = (
            f"{name}: hasil {r.return_pct:+.2f}%, drawdown maksimum {r.max_drawdown_pct:.2f}%, "
            f"{r.trades} trade, menang {r.win_rate:.0%}"
        )
        self.trials.append(line)
        return line


agent = Agent(
    deps_type=Lab,
    instructions=INSTRUCTIONS,
    name="riset",
    model_settings={"max_tokens": 16_000},
)


@agent.tool(sequential=True)
def run_backtest(ctx: RunContext[Lab], fast: int, slow: int) -> str:
    """Backtest EMA cross di data historis lokal, sudah termasuk biaya order dan pajak penjualan.

    Args:
        fast: Periode EMA cepat, lebih dari 0 dan kurang dari slow.
        slow: Periode EMA lambat, paling besar 400.
    """
    lab = ctx.deps
    if not 0 < fast < slow <= 400:
        return "parameter ditolak: butuh 0 < fast < slow <= 400"
    if len(lab.trials) >= MAX_TRIALS:
        return "jatah percobaan habis; tulis laporan dari hasil yang sudah ada"
    strategy = backtest.with_ema(lab.cfg.strategy, fast, slow)
    r = backtest.run_ema_cross(lab.candles, strategy, lab.cfg.risk, lab.cfg.capital_usdt)
    return lab.record(f"EMA {fast}/{slow}", r)


@agent.tool(sequential=True)
def run_breakout_backtest(ctx: RunContext[Lab], entry: int, exit_: int) -> str:
    """Backtest breakout: beli saat tutup di atas harga tertinggi `entry` lilin sebelumnya, jual
    saat tutup di bawah harga terendah `exit_` lilin. Biaya dan pajak sudah termasuk.

    Args:
        entry: Jumlah lilin untuk harga tertinggi, 2 sampai 400.
        exit_: Jumlah lilin untuk harga terendah, 2 sampai 200.
    """
    lab = ctx.deps
    if not (2 <= entry <= 400 and 2 <= exit_ <= 200):
        return "parameter ditolak: butuh 2 <= entry <= 400 dan 2 <= exit_ <= 200"
    if len(lab.trials) >= MAX_TRIALS:
        return "jatah percobaan habis; tulis laporan dari hasil yang sudah ada"
    r = backtest.run_breakout(lab.candles, entry, exit_, lab.cfg.risk, lab.cfg.capital_usdt)
    return lab.record(f"Breakout {entry}/{exit_}", r)


def make_lab(candles: pd.DataFrame, cfg: BotConfig) -> Lab:
    """Buang lilin sejak HOLDOUT_START sebelum agen dibuat."""
    visible, _ = backtest.split_by_date(candles, HOLDOUT_START)
    if visible.empty:
        raise ValueError(
            f"tidak ada lilin sebelum {HOLDOUT_START:%Y-%m-%d %H:%M} UTC; data tidak dipakai"
        )
    return Lab(visible, cfg)


def scrub_env() -> None:
    """Hapus variabel rahasia dari os.environ sebelum menjalankan agen."""
    # SDK Claude Code mewarisi seluruh os.environ ke proses anak.
    for name in [k for k in os.environ if k.startswith(SECRET_PREFIXES)]:
        del os.environ[name]


def anthropic_model(name: str, api_key: str) -> Model:
    from pydantic_ai.models.anthropic import AnthropicModel
    from pydantic_ai.providers.anthropic import AnthropicProvider

    return AnthropicModel(name, provider=AnthropicProvider(api_key=api_key))


def build_model(provider: str, name: str, root: Path, empty_dir: Path) -> Model:
    """Buat objek model sesuai penyedia tanpa menjalankan proses claude saat konstruksi."""
    if provider == "anthropic":
        # Hanya kunci ini yang dibaca dari .env; kunci Bybit tidak dimuat.
        key = one_var(root, "ANTHROPIC_API_KEY")
        if not key:
            raise ConfigError("ANTHROPIC_API_KEY belum diisi di .env")
        return anthropic_model(name, key)
    if provider == "claude-agent":
        from pydantic_ai.models.claude_agent import ClaudeAgentModel
        from pydantic_ai.providers.claude_agent import ClaudeAgentProvider

        return ClaudeAgentModel(name, provider=ClaudeAgentProvider(cwd=empty_dir))
    raise ConfigError(f"Penyedia tidak dikenal: {provider}")


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="bot-agent", description="Agen riset (login Claude Pro, atau API berbayar)"
    )
    parser.add_argument("csv", nargs="?", default="data/BTCUSDT_1h.csv")
    parser.add_argument("--provider", choices=PROVIDERS, default=DEFAULT_PROVIDER)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    args = parser.parse_args()
    scrub_env()
    try:
        root = project_root()
        cfg = load_config(config_path(root))
        lab = make_lab(backtest.read_csv(args.csv), cfg)
    except (ConfigError, ValueError, OSError) as e:
        print(f"GAGAL: {e}", file=sys.stderr)
        return 2
    os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
    os.environ.setdefault("PYDANTIC_AI_NO_VERSION_CHECK", "1")
    with tempfile.TemporaryDirectory(prefix="bot-agent-") as empty:
        try:
            model = build_model(args.provider, args.model, root, Path(empty))
        except ConfigError as e:
            print(f"GAGAL: {e}", file=sys.stderr)
            return 2
        try:
            result = agent.run_sync(
                "Cari strategi yang layak diuji lebih lanjut untuk data ini.",
                deps=lab,
                model=model,
                usage_limits=LIMITS,
            )
        except ModelAPIError as e:
            hint = (
                "; pastikan sudah menjalankan `claude auth login`"
                if args.provider == "claude-agent"
                else ""
            )
            print(f"GAGAL: model ({args.provider}): {e}{hint}", file=sys.stderr)
            return 1
    print(result.output)
    print("\nCatatan percobaan (dari program, bukan dari model):", *lab.trials, sep="\n- ")
    return 0
