"""Agen riset strategi dengan Pydantic AI. Agen HANYA bisa menjalankan backtest di data lokal.

Tidak punya kunci Bybit, tidak bisa mengubah aturan risiko, dan tidak bisa menyalakan strategi.
Jumlah percobaan dibatasi di kode, dan 20% data terakhir tidak pernah dilihatnya.

Jalankan: uv run bot-agent data/BTCUSDT_1h.csv   (memakai API berbayar)
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass, field

import pandas as pd
from pydantic_ai import Agent, RunContext, UsageLimits
from pydantic_ai.models import Model

from bot_core import backtest
from bot_core.config import BotConfig, ConfigError, load_config
from bot_core.env import config_path, one_var, project_root

DEFAULT_MODEL = "claude-sonnet-5-5"
MAX_TRIALS = 8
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
    """Potong 20% data terakhir sebelum agen dibuat."""
    visible, _ = backtest.split_holdout(candles)
    return Lab(visible, cfg)


def anthropic_model(name: str, api_key: str) -> Model:
    from pydantic_ai.models.anthropic import AnthropicModel
    from pydantic_ai.providers.anthropic import AnthropicProvider

    return AnthropicModel(name, provider=AnthropicProvider(api_key=api_key))


def main() -> int:
    parser = argparse.ArgumentParser(prog="bot-agent", description="Agen riset (API berbayar)")
    parser.add_argument("csv", nargs="?", default="data/BTCUSDT_1h.csv")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    args = parser.parse_args()
    try:
        root = project_root()
        cfg = load_config(config_path(root))
        lab = make_lab(backtest.read_csv(args.csv), cfg)
        # Hanya kunci ini yang dibaca dari .env; kunci Bybit tidak dimuat.
        if not (key := one_var(root, "ANTHROPIC_API_KEY")):
            raise ConfigError("ANTHROPIC_API_KEY belum diisi di .env")
    except (ConfigError, ValueError, OSError) as e:
        print(f"GAGAL: {e}", file=sys.stderr)
        return 2
    os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
    os.environ.setdefault("PYDANTIC_AI_NO_VERSION_CHECK", "1")
    result = agent.run_sync(
        "Cari strategi yang layak diuji lebih lanjut untuk data ini.",
        deps=lab,
        model=anthropic_model(args.model, key),
        usage_limits=LIMITS,
    )
    print(result.output)
    print("\nCatatan percobaan (dari program, bukan dari model):", *lab.trials, sep="\n- ")
    return 0
