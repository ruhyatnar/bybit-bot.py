"""Ambil daftar pair unik dari jurnal whitelist (`data/pairs.<mode>.jsonl`) untuk backtest.

Tanpa jaringan. Tanggal `--start` dan `--end` memakai hari UTC dan keduanya inklusif. Contoh:
    uv run python research/pairs_from_journal.py --file data/pairs.demo.jsonl \\
        --start 2026-12-28 --end 2027-01-25
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, date, datetime
from pathlib import Path

from bot_core.pairs import require_pair


def unique_pairs(path: Path, start: date | None = None, end: date | None = None) -> list[str]:
    """Kembalikan daftar pair unik terurut yang muncul pada rentang tanggal UTC (inklusif)."""
    if start is not None and end is not None and start > end:
        raise ValueError("tanggal --start tidak boleh melewati --end")
    found: set[str] = set()
    with path.open(encoding="utf-8") as file:
        for lineno, line in enumerate(file, start=1):
            text = line.strip()
            if not text:
                continue
            try:
                row = json.loads(text)
                row_day = datetime.fromtimestamp(row["ts_ms"] / 1000, tz=UTC).date()
                raw_pairs = row["pairs"]
                if not isinstance(raw_pairs, list):
                    raise TypeError("kolom pairs harus berupa list")
            except (ValueError, KeyError, TypeError, OverflowError, OSError) as e:
                raise ValueError(f"{path} baris {lineno} tidak valid: {e}") from e
            if start is not None and row_day < start:
                continue
            if end is not None and row_day > end:
                continue
            found.update(require_pair(pair) for pair in raw_pairs)
    return sorted(found)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, default=Path("data/pairs.demo.jsonl"))
    parser.add_argument("--start", type=date.fromisoformat, help="awal UTC (YYYY-MM-DD)")
    parser.add_argument("--end", type=date.fromisoformat, help="akhir UTC inklusif (YYYY-MM-DD)")
    args = parser.parse_args(argv)
    pairs = unique_pairs(args.file, start=args.start, end=args.end)
    if pairs:
        print(" ".join(pairs))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
