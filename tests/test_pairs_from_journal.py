from __future__ import annotations

import json
from datetime import UTC, date, datetime

import pytest

import pairs_from_journal as pj


def write_journal(path, rows: list[dict]) -> None:
    lines = [json.dumps(r) for r in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def ts(day: str, hour: int = 0) -> int:
    dt = datetime.fromisoformat(f"{day}T{hour:02d}:00:00+00:00").astimezone(UTC)
    return int(dt.timestamp() * 1000)


def test_unique_pairs_filters_by_utc_date_range_inclusively(tmp_path):
    path = tmp_path / "pairs.demo.jsonl"
    write_journal(
        path,
        [
            {
                "ts_ms": ts("2026-12-27", 23),
                "mode": "demo",
                "timeframe": "1h",
                "pairs": ["OLD/USDT"],
            },
            {
                "ts_ms": ts("2026-12-28", 0),
                "mode": "demo",
                "timeframe": "1h",
                "pairs": ["SOL/USDT", "BTC/USDT"],
            },
            {
                "ts_ms": ts("2026-12-29", 23),
                "mode": "demo",
                "timeframe": "1h",
                "pairs": ["ETH/USDT", "BTC/USDT"],
            },
            {
                "ts_ms": ts("2026-12-30", 0),
                "mode": "demo",
                "timeframe": "1h",
                "pairs": ["NEW/USDT"],
            },
        ],
    )
    assert pj.unique_pairs(path) == ["BTC/USDT", "ETH/USDT", "NEW/USDT", "OLD/USDT", "SOL/USDT"]
    got = pj.unique_pairs(path, start=date(2026, 12, 28), end=date(2026, 12, 29))
    assert got == ["BTC/USDT", "ETH/USDT", "SOL/USDT"]
    assert pj.unique_pairs(path, start=date(2027, 1, 1), end=date(2027, 1, 2)) == []


def test_unique_pairs_rejects_bad_pair_or_date_order(tmp_path):
    path = tmp_path / "pairs.demo.jsonl"
    write_journal(
        path, [{"ts_ms": ts("2026-12-28"), "mode": "demo", "timeframe": "1h", "pairs": ["../x"]}]
    )
    with pytest.raises(ValueError, match="pair"):
        pj.unique_pairs(path)
    with pytest.raises(ValueError, match="start"):
        pj.unique_pairs(path, start=date(2026, 12, 30), end=date(2026, 12, 28))


def test_main_prints_space_separated_pairs(tmp_path, capsys):
    path = tmp_path / "pairs.demo.jsonl"
    write_journal(
        path,
        [
            {
                "ts_ms": ts("2026-12-28", 10),
                "mode": "demo",
                "timeframe": "1h",
                "pairs": ["XRP/USDT", "BTC/USDT"],
            },
            {
                "ts_ms": ts("2026-12-29", 10),
                "mode": "demo",
                "timeframe": "1h",
                "pairs": ["ETH/USDT", "BTC/USDT"],
            },
        ],
    )
    assert pj.main(["--file", str(path), "--start", "2026-12-28", "--end", "2026-12-29"]) == 0
    assert capsys.readouterr().out == "BTC/USDT ETH/USDT XRP/USDT\n"


def test_main_prints_nothing_when_range_empty(tmp_path, capsys):
    path = tmp_path / "pairs.demo.jsonl"
    write_journal(
        path,
        [{"ts_ms": ts("2026-12-28"), "mode": "demo", "timeframe": "1h", "pairs": ["BTC/USDT"]}],
    )
    assert pj.main(["--file", str(path), "--start", "2027-01-01"]) == 0
    assert capsys.readouterr().out == ""


def test_unique_pairs_reports_invalid_json_line(tmp_path):
    path = tmp_path / "pairs.demo.jsonl"
    path.write_text('{"ts_ms": 0, "pairs": ["BTC/USDT"]}\nrusak\n', encoding="utf-8")
    with pytest.raises(ValueError, match="baris 2"):
        pj.unique_pairs(path)
