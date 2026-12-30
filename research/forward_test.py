"""Uji maju: menilai hipotesis yang sudah didaftarkan dengan data SESUDAH pendaftaran.

    uv run python research/fetch_klines.py --interval 240 --days 2000 --out data/BTCUSDT_4h.csv
    uv run python research/fetch_klines.py --interval D --days 2000 --out data/BTCUSDT_1d.csv
    .venv/bin/python research/forward_test.py \
        --prereg research/prereg/fase3-uji-maju.json \
        --csv data/BTCUSDT_4h.csv data/BTCUSDT_1d.csv

Berkas pendaftaran beku: SHA-256-nya harus sama dengan yang tertulis di bagian "Daftar hipotesis
(uji maju)" docs/RISET.md. Hanya entry pada atau sesudah `eval_start_utc` yang dihitung; lilin
sebelumnya hanya pemanasan indikator. Jika data belum mencapai `eval_end_utc` atau belum semua
hipotesis final, hasilnya sementara, hanya dicetak di layar bertanda "BELUM FINAL", dan tidak
ditulis ke log. Uji ini dinilai sekali; hasil final kedua untuk pendaftaran yang sama ditolak.
Hanya jalan final yang menambahkan satu baris ke data/forward_log.jsonl (hanya ditambah).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from bot_core.backtest import Report, read_csv, simulate, with_ema
from bot_core.config import BotConfig, load_config
from bot_core.env import project_root
from bot_core.signals import add_breakout_signals, add_signals

SECTION = "Daftar hipotesis (uji maju)"
TIMEFRAMES_MS = {"1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}
DEFAULT_LOG = Path("data") / "forward_log.jsonl"


def _utcnow() -> datetime:
    return datetime.now(UTC)


class NoCandlesYet(ValueError):
    """Data belum mencapai eval_start."""


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_utc(text: str) -> datetime:
    when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if when.tzinfo is None:
        raise ValueError(f"waktu harus punya zona UTC: {text}")
    return when.astimezone(UTC)


def ms(when: datetime) -> int:
    return int(when.timestamp() * 1000)


def registered_hashes(riset: Path) -> set[str]:
    """Semua SHA-256 (64 heksadesimal) di bagian Daftar hipotesis docs/RISET.md."""
    text = riset.read_text(encoding="utf-8")
    start = text.find(SECTION)
    if start < 0:
        raise ValueError(f"bagian '{SECTION}' tidak ada di {riset}")
    nxt = re.search(r"^## ", text[start + len(SECTION) :], re.MULTILINE)
    body = text[start : start + len(SECTION) + nxt.start()] if nxt else text[start:]
    return set(re.findall(r"\b[0-9a-f]{64}\b", body))


def load_prereg(prereg: Path, riset: Path) -> tuple[dict[str, Any], str]:
    digest = sha256_file(prereg)
    if digest not in registered_hashes(riset):
        raise ValueError(f"SHA-256 pendaftaran {digest} tidak ada di {riset.name}; ditolak")
    spec = json.loads(prereg.read_text(encoding="utf-8"))
    if parse_utc(spec["eval_start_utc"]) < parse_utc(spec["registered_utc"]):
        raise ValueError("eval_start_utc lebih awal dari registered_utc; ditolak")
    return spec, digest


def infer_timeframe(df: pd.DataFrame) -> str:
    step = int(df["ts"].diff().median())
    for name, size in TIMEFRAMES_MS.items():
        if step == size:
            return name
    raise ValueError(f"ukuran lilin CSV tidak dikenal: {step} ms")


def check_costs(spec: dict[str, Any], cfg: BotConfig) -> BotConfig:
    """Biaya, pajak, dan ukuran risiko harus sama dengan pendaftaran; tidak diam-diam diganti."""
    want = spec["cost_model"]
    have = {
        "capital_usdt": cfg.capital_usdt,
        "risk_per_trade": cfg.risk.risk_per_trade,
        "fee_rate": cfg.risk.fee_rate,
        "sell_tax_rate": cfg.risk.sell_tax_rate,
        "stop_lookback": cfg.strategy.stop_lookback,
    }
    diff = [k for k, v in have.items() if v != want[k]]
    if diff:
        raise ValueError(f"konfigurasi beda dari pendaftaran: {', '.join(diff)}")
    return cfg


def with_signals(df: pd.DataFrame, hyp: dict[str, Any], cfg: BotConfig) -> pd.DataFrame:
    p = hyp["params"]
    if hyp["type"] == "ema_cross":
        return add_signals(df, with_ema(cfg.strategy, p["ema_fast"], p["ema_slow"]))
    if hyp["type"] == "breakout":
        return add_breakout_signals(df, p["entry"], p["exit"])
    raise ValueError(f"tipe hipotesis tidak dikenal: {hyp['type']}")


def evaluate(
    candles: pd.DataFrame, hyp: dict[str, Any], spec: dict[str, Any], cfg: BotConfig
) -> tuple[Report, bool]:
    """Kembalikan (laporan, final). Sinyal dihitung dari seluruh lilin yang ada; entry dieksekusi
    di open lilin berikutnya, jadi sinyal ditolak jika lilin eksekusinya buka sebelum eval_start.
    """
    start, end = ms(parse_utc(spec["eval_start_utc"])), ms(parse_utc(spec["eval_end_utc"]))
    size = TIMEFRAMES_MS[hyp["timeframe"]]
    df = candles[candles["ts"] <= end].reset_index(drop=True)
    if df.empty or int(df["ts"].iloc[-1]) < start:
        raise NoCandlesYet(f"{hyp['id']}: belum ada lilin sesudah eval_start")
    df = with_signals(df, hyp, cfg)
    df["cross_up"] = df["cross_up"] & (df["ts"] + size >= start)
    first = int((df["ts"] >= start).to_numpy().argmax())
    df = df.iloc[max(first - 1, 0) :].reset_index(drop=True)
    final = int(df["ts"].iloc[-1]) + size > end
    return simulate(df, cfg.risk, cfg.capital_usdt), final


def summary(report: Report) -> dict[str, Any]:
    return {
        "trade": report.trades,
        "hasil_bersih_pct": round(report.return_pct, 4),
        "drawdown_pct": round(report.max_drawdown_pct, 4),
        "menang_pct": round(report.win_rate * 100, 2),
        "batas_rugi_total_terlewati": report.total_loss_reached,
    }


def final_done(log: Path, digest: str) -> bool:
    if not log.exists():
        return False
    rows = (json.loads(r) for r in log.read_text(encoding="utf-8").splitlines() if r.strip())
    return any(r.get("prereg_sha256") == digest and r.get("final") for r in rows)


def run(
    prereg: Path,
    csvs: list[Path],
    riset: Path,
    log: Path,
    cfg: BotConfig,
    now: datetime | None = None,
) -> dict[str, Any]:
    spec, digest = load_prereg(prereg, riset)
    cfg = check_costs(spec, cfg)
    by_tf: dict[str, pd.DataFrame] = {}
    for path in csvs:
        df = read_csv(path)
        by_tf[infer_timeframe(df)] = df
    results: dict[str, Any] = {}
    finals: list[bool] = []
    for hyp in spec["hypotheses"]:
        candles = by_tf.get(hyp["timeframe"])
        if candles is None:
            results[hyp["id"]] = {"status": "tanpa data"}
            finals.append(False)
            continue
        try:
            report, final = evaluate(candles, hyp, spec, cfg)
        except NoCandlesYet:
            results[hyp["id"]] = {"status": "belum ada data"}
            finals.append(False)
            continue
        results[hyp["id"]] = summary(report)
        finals.append(final)
    now = now or _utcnow()
    final_all = bool(finals) and all(finals)
    if final_all and now < parse_utc(spec["earliest_assessment_utc"]):
        final_all = False  # data lengkap tetapi belum boleh dinilai
    if final_all and final_done(log, digest):
        raise ValueError("hasil final untuk pendaftaran ini sudah ada; uji dinilai sekali")
    row: dict[str, Any] = {
        "ts_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "prereg_id": spec["id"],
        "prereg_sha256": digest,
        "final": final_all,
        "status": "final" if final_all else "belum final",
        "hasil" if final_all else "sementara": results,
    }
    if final_all:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def show(row: dict[str, Any]) -> None:
    print(f"{row['prereg_id']} ({row['status']}), sha256 {row['prereg_sha256'][:12]}")
    items = row["hasil"] if row["final"] else row["sementara"]
    for hid, r in items.items():
        if "trade" not in r:
            print(f" {hid}: {r['status']}")
            continue
        print(
            f" {hid}: {r['hasil_bersih_pct']:+.2f}%, drawdown {r['drawdown_pct']:.2f}%, "
            f"{r['trade']} trade, menang {r['menang_pct']:.0f}%"
        )
    if not row["final"]:
        print(
            "BELUM FINAL: angka di atas sementara, tidak ditulis ke log, "
            "dan tidak dihitung sebagai hasil."
        )


def main() -> int:
    root = project_root()
    ap = argparse.ArgumentParser()
    ap.add_argument("--prereg", required=True, type=Path)
    ap.add_argument("--csv", required=True, nargs="+", type=Path)
    ap.add_argument("--riset", type=Path, default=root / "docs" / "RISET.md")
    default_log = DEFAULT_LOG if DEFAULT_LOG.is_absolute() else root / DEFAULT_LOG
    ap.add_argument("--log", type=Path, default=default_log)
    a = ap.parse_args()
    own = root / "config" / "bot.toml"
    cfg = load_config(own if own.exists() else root / "config" / "bot.example.toml")
    try:
        show(run(a.prereg, a.csv, a.riset, a.log, cfg))
    except (KeyError, ValueError, OSError) as e:
        print(f"GAGAL: {e}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
