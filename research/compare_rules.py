"""Uji 12 aturan tren yang daftarnya sudah tetap, di lilin 4 jam dan harian.

    uv run python research/fetch_klines.py --interval 240 --days 2000 --out data/BTCUSDT_4h.csv
    uv run python research/fetch_klines.py --interval D --days 2000 --out data/BTCUSDT_1d.csv
    uv run python research/compare_rules.py
    uv run python research/compare_rules.py --final 4h breakout 55 20   # uji akhir, sekali

80% data awal dibagi empat blok waktu, dan tiap blok mulai dengan modal baru supaya kill switch di
satu blok tidak menutupi blok berikutnya. Syarat lolos ditulis sebelum data dilihat: total positif,
paling sedikit 3 dari 4 blok positif, dan jumlah trade mencapai MIN_TRADES, setelah biaya dan pajak.
20% data terakhir hanya bisa diuji sekali, untuk satu aturan yang lolos.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

import pandas as pd

from bot_core.backtest import Report, buy_and_hold, read_csv, simulate, split_holdout, with_ema
from bot_core.config import BotConfig, RiskConfig, load_config
from bot_core.env import project_root
from bot_core.signals import add_breakout_signals, add_signals

BLOCKS = 4
MIN_TRADES = {"4h": 30, "1d": 15}
RULES = [
    ("ema", 20, 50), ("ema", 20, 100), ("ema", 50, 200),
    ("breakout", 20, 10), ("breakout", 55, 20), ("breakout", 100, 50),
]  # fmt: skip
Rule = tuple[str, int, int]


def signals(df: pd.DataFrame, rule: Rule, cfg: BotConfig) -> pd.DataFrame:
    kind, a, b = rule
    if kind == "ema":
        return add_signals(df, with_ema(cfg.strategy, a, b))
    return add_breakout_signals(df, a, b)


def blocks(df: pd.DataFrame) -> list[pd.DataFrame]:
    step = len(df) // BLOCKS
    return [df.iloc[k * step : (k + 1) * step if k < BLOCKS - 1 else None] for k in range(BLOCKS)]


def run_blocks(visible: pd.DataFrame, rule: Rule, cfg: BotConfig, risk: RiskConfig) -> list[Report]:
    return [simulate(b, risk, cfg.capital_usdt) for b in blocks(signals(visible, rule, cfg))]


def passes(reports: list[Report], timeframe: str) -> bool:
    returns = [r.return_pct for r in reports]
    return (
        sum(returns) > 0
        and sum(r > 0 for r in returns) >= BLOCKS - 1
        and sum(r.trades for r in reports) >= MIN_TRADES[timeframe]
    )


def final_test(
    candles: pd.DataFrame, timeframe: str, rule: Rule, cfg: BotConfig, record: Path
) -> dict[str, object]:
    if record.exists():
        raise ValueError(f"uji akhir sudah dipakai: {record.read_text(encoding='utf-8')}")
    visible, holdout = split_holdout(candles)
    if rule not in RULES or not passes(run_blocks(visible, rule, cfg, cfg.risk), timeframe):
        raise ValueError("aturan ini tidak lolos di data awal, jadi data uji akhir tetap terkunci")
    # Sinyal dihitung dari seluruh data supaya awal data uji tidak kekurangan lilin sebelumnya.
    test = signals(candles, rule, cfg).iloc[len(visible) :]
    result = simulate(test, cfg.risk, cfg.capital_usdt)
    hold = buy_and_hold(holdout, cfg.risk, cfg.capital_usdt)
    out: dict[str, object] = {
        "aturan": [timeframe, *rule],
        "dari": day(holdout["ts"].iloc[0]),
        "sampai": day(holdout["ts"].iloc[-1]),
        "strategi": describe(result),
        "beli_lalu_simpan": describe(hold),
    }
    record.write_text(json.dumps(out), encoding="utf-8")
    return out


def day(ts: int) -> str:
    return f"{pd.Timestamp(ts, unit='ms'):%Y-%m-%d}"


def describe(r: Report) -> str:
    return (
        f"{r.return_pct:+.2f}%, drawdown {r.max_drawdown_pct:.2f}%, "
        f"{r.trades} trade, menang {r.win_rate:.0%}"
    )


def show(candles: pd.DataFrame, timeframe: str, cfg: BotConfig) -> None:
    visible, holdout = split_holdout(candles)
    starts = ", ".join(day(b["ts"].iloc[0]) for b in blocks(visible))
    print(f"\n{timeframe}: {len(visible)} lilin, blok mulai {starts}; {len(holdout)} terkunci")
    for tax in (cfg.risk.sell_tax_rate, 0.0021):
        risk = replace(cfg.risk, sell_tax_rate=tax)
        hold = [buy_and_hold(b, risk, cfg.capital_usdt) for b in blocks(visible)]
        print(f" Pajak {tax:.2%}. Beli lalu simpan:", *[f"{r.return_pct:+.1f}%" for r in hold])
        for rule in RULES:
            reports = run_blocks(visible, rule, cfg, risk)
            n = sum(r.trades for r in reports)
            print(
                f"  {rule[0]} {rule[1]}/{rule[2]}:",
                *[f"{r.return_pct:+.2f}%" for r in reports],
                f"| drawdown terbesar {max(r.max_drawdown_pct for r in reports):.1f}%, {n} trade",
                "| LOLOS" if passes(reports, timeframe) else "",
            )


def main() -> int:
    root = project_root()
    ap = argparse.ArgumentParser()
    ap.add_argument("--final", nargs=4, metavar=("TIMEFRAME", "JENIS", "A", "B"))
    a = ap.parse_args()
    own = root / "config" / "bot.toml"
    cfg = load_config(own if own.exists() else root / "config" / "bot.example.toml")
    try:
        data = {t: read_csv(root / "data" / f"{cfg.symbol}_{t}.csv") for t in MIN_TRADES}
        if a.final:
            timeframe, kind, x, y = a.final
            record = root / "data" / "uji-akhir-aturan.json"
            out = final_test(data[timeframe], timeframe, (kind, int(x), int(y)), cfg, record)
            print(json.dumps(out, indent=2))
        else:
            for timeframe, candles in data.items():
                show(candles, timeframe, cfg)
    except (KeyError, ValueError, OSError) as e:
        print(f"GAGAL: {e}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
