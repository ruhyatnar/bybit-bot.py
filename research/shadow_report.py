"""Laporan offline skor bayangan: `shadow_p_up` di jurnal sinyal dibandingkan dengan hasil trade.

    uv run python research/shadow_report.py --mode demo

Hanya membaca `data/signals.<mode>.jsonl` dan `data/trades.<mode>.sqlite`; tidak menulis apa pun dan
tidak memengaruhi bot. Model dilatih dari data yang sudah terpakai riset, jadi satu-satunya bukti
yang sah adalah skor yang dicatat sebelum hasilnya diketahui, yaitu laporan ini. Hasil trade di sini
termasuk aturan keluar strategi, bukan hanya arah harga, jadi ini perbandingan kasar.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from bot_core.config import load_config
from bot_core.env import config_path, project_root
from bot_core.journal import ClosedTrade, read_closed_trades
from bot_core.model import model_path
from bot_core.state import db_path, signals_path

MIN_SAMPLE = 30
"""Di bawah ini jumlah trade terlalu kecil untuk menyimpulkan apa pun."""
MATCH_WINDOW_S = 900
"""Trade dianggap berasal dari sinyal jika dibuka paling lama 15 menit sesudahnya."""


@dataclass(frozen=True, slots=True)
class Scored:
    pair: str
    ts_ms: int
    p_up: float


def read_scores(path: Path) -> tuple[int, list[Scored]]:
    """(jumlah entry yang diterima, daftar yang punya skor). Baris rusak dilewati."""
    accepted, scored = 0, []
    if not path.exists():
        return accepted, scored
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
            if not row.get("allowed"):
                continue
            accepted += 1
            p = row.get("shadow_p_up")
            if p is not None:
                scored.append(Scored(str(row["pair"]), int(row["ts_ms"]), float(p)))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return accepted, scored


def match(scores: Iterable[Scored], trades: Sequence[ClosedTrade]) -> list[tuple[float, bool]]:
    """Pasangkan tiap skor dengan trade tertutup di pair yang sama yang dibuka tepat sesudahnya.

    Satu trade hanya dipakai sekali. Hasil: (skor, untung setelah biaya dan pajak).
    """
    opened = [(t, pd.Timestamp(t.open_date, tz="UTC").timestamp() * 1000) for t in trades]
    used: set[int] = set()
    pairs: list[tuple[float, bool]] = []
    for s in sorted(scores, key=lambda x: x.ts_ms):
        for i, (t, at_ms) in enumerate(opened):
            if i not in used and t.pair == s.pair and 0 <= at_ms - s.ts_ms <= MATCH_WINDOW_S * 1000:
                used.add(i)
                pairs.append((s.p_up, t.profit_after_tax > 0))
                break
    return pairs


def auc(pairs: Sequence[tuple[float, bool]]) -> float | None:
    """Peluang skor trade untung lebih tinggi daripada skor trade rugi (0,5 = kebetulan)."""
    wins = [p for p, won in pairs if won]
    losses = [p for p, won in pairs if not won]
    if not wins or not losses:
        return None
    better = sum((w > x) + 0.5 * (w == x) for w in wins for x in losses)
    return better / (len(wins) * len(losses))


def format_report(
    accepted: int, scored: int, pairs: Sequence[tuple[float, bool]], threshold: float | None
) -> str:
    lines = [
        f"Entry diterima di jurnal : {accepted}",
        f"  dengan skor bayangan   : {scored}",
        f"  cocok trade tertutup   : {len(pairs)}",
    ]
    if not pairs:
        lines.append("Belum ada pasangan skor dan hasil trade; tunggu entry BTC/USDT 1h.")
        return "\n".join(lines)
    wins = [p for p, won in pairs if won]
    losses = [p for p, won in pairs if not won]
    lines.append(f"  untung / rugi          : {len(wins)} / {len(losses)}")
    for label, group in (("untung", wins), ("rugi", losses)):
        if group:
            lines.append(f"Rata-rata skor trade {label:<6}: {sum(group) / len(group):.3f}")
    value = auc(pairs)
    lines.append(
        "AUC skor vs untung       : "
        + ("tidak ada (satu kelas)" if value is None else f"{value:.3f}")
    )
    if threshold is not None:
        above = [won for p, won in pairs if p >= threshold]
        below = [won for p, won in pairs if p < threshold]
        for label, group in (
            (f"skor >= {threshold:.2f}", above),
            (f"skor <  {threshold:.2f}", below),
        ):
            rate = f"{sum(group) / len(group):.0%}" if group else "-"
            lines.append(f"Menang {label}   : {rate} dari {len(group)}")
    if len(pairs) < MIN_SAMPLE:
        lines.append(
            f"Sampel {len(pairs)} di bawah {MIN_SAMPLE}: terlalu sedikit untuk menyimpulkan."
        )
    return "\n".join(lines)


def threshold_of(root: Path) -> float | None:
    meta = model_path(root).with_suffix(".json")
    try:
        return float(json.loads(meta.read_text(encoding="utf-8"))["threshold"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def main() -> int:
    root = project_root()
    ap = argparse.ArgumentParser(description="Laporan offline skor bayangan LightGBM")
    ap.add_argument("--mode", default=load_config(config_path(root)).mode)
    mode = ap.parse_args().mode
    cfg = load_config(config_path(root))
    accepted, scored = read_scores(signals_path(root, mode))
    trades = read_closed_trades(db_path(root, mode), cfg.risk.sell_tax_rate)
    print(format_report(accepted, len(scored), match(scored, trades), threshold_of(root)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
