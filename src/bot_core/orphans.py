"""Order orphan: order di bursa yang tidak tercatat di database bot. Tanpa jaringan dan Freqtrade.

Contohnya order yang terkirim tepat sebelum bot crash, atau order manual di akun yang sama.
Freqtrade hanya mencocokkan order yang sudah ada di database, jadi order seperti ini tidak
pernah ia lihat.
"""

from collections.abc import Iterable, Mapping
from typing import Any


def find_orphans(orders: Iterable[Mapping[str, Any]], known_ids: set[str]) -> list[dict[str, Any]]:
    """Order yang masih terbuka atau sudah terisi sebagian/penuh, tetapi id-nya tidak dikenal bot.

    Order batal tanpa isi diabaikan karena tidak mengubah saldo maupun posisi.
    """
    found: dict[str, dict[str, Any]] = {}
    for o in orders:
        oid = str(o.get("id") or "")
        status = str(o.get("status") or "")
        filled = float(o.get("filled") or 0)
        if not oid or oid in known_ids or (status != "open" and filled <= 0):
            continue
        found[oid] = {
            "id": oid,
            "pair": str(o.get("symbol") or ""),
            "side": str(o.get("side") or ""),
            "status": status,
            "amount": float(o.get("amount") or 0),
            "filled": filled,
            "price": float(o.get("average") or o.get("price") or 0),
            "ts_ms": int(o.get("timestamp") or 0),
        }
    return sorted(found.values(), key=lambda r: (r["ts_ms"], r["id"]))
