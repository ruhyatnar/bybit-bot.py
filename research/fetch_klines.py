"""Unduh lilin spot dari endpoint publik Bybit V5 ke CSV (ts,open,high,low,close,volume).

Tidak butuh kunci API. Contoh:
    uv run python research/fetch_klines.py --symbol BTCUSDT --interval 60 --days 730

Dokumentasi: https://bybit-exchange.github.io/docs/v5/market/kline
(maksimal 1000 lilin per permintaan, urutan terbaru dulu)
"""

import argparse
import csv
import json
import time
import urllib.parse
import urllib.request

BASE = "https://api.bybit.com"


def fetch_page(base: str, symbol: str, interval: str, end_ms: int) -> list[list[str]]:
    params = {"category": "spot", "symbol": symbol, "interval": interval}
    query = urllib.parse.urlencode(params | {"end": end_ms, "limit": 1000})
    with urllib.request.urlopen(f"{base}/v5/market/kline?{query}", timeout=20) as r:  # noqa: S310
        data = json.load(r)
    if data.get("retCode") != 0:
        raise RuntimeError(f"Bybit error {data.get('retCode')}: {data.get('retMsg')}")
    return data["result"]["list"]


def fetch_range(
    symbol: str, interval: str, start_ms: int, end_ms: int, base: str = BASE, pause: float = 0.2
) -> list[list[str]]:
    """Semua lilin dari start sampai end, urut naik, tanpa lilin terakhir yang belum tutup."""
    rows: dict[int, list[str]] = {}
    end = end_ms
    while end > start_ms:
        page = fetch_page(base, symbol, interval, end)
        if not page:
            break
        rows.update((int(k[0]), k) for k in page)
        end = min(int(k[0]) for k in page) - 1
        time.sleep(pause)  # jauh di bawah batas 600 permintaan per 5 detik
    ordered = sorted(t for t in rows if t >= start_ms)[:-1]
    return [rows[t][:6] for t in ordered]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--interval", default="60", help="1,3,5,15,30,60,120,240,360,720,D,W,M")
    ap.add_argument("--days", type=int, default=730)
    ap.add_argument("--out", default="data/BTCUSDT_1h.csv")
    a = ap.parse_args()

    now = int(time.time() * 1000)
    rows = fetch_range(a.symbol, a.interval, now - a.days * 86_400_000, now)
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ts", "open", "high", "low", "close", "volume"])
        w.writerows(rows)
    print(f"{len(rows)} lilin disimpan ke {a.out}")


if __name__ == "__main__":
    main()
