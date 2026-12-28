"""Server Bybit V5 tiruan (hanya untuk tes, hanya di 127.0.0.1).

Cukup untuk menjalankan Freqtrade + CCXT yang asli tanpa internet: pasar spot BTCUSDT, lilin,
harga, saldo, dan order market yang langsung terisi. Tanda tangan permintaan tidak diperiksa.
"""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qsl, urlsplit

SYMBOL = {
    "symbol": "BTCUSDT", "baseCoin": "BTC", "quoteCoin": "USDT", "innovation": "0",
    "status": "Trading", "marginTrading": "none", "stTag": "0",
    "lotSizeFilter": {
        "basePrecision": "0.000001", "quotePrecision": "0.0000001", "minOrderQty": "0.000001",
        "maxOrderQty": "100", "minOrderAmt": "5", "maxOrderAmt": "4000000",
        "maxLimitOrderQty": "100", "maxMarketOrderQty": "50",
    },
    "priceFilter": {"tickSize": "0.1"},
    "riskParameters": {"priceLimitRatioX": "0.03", "priceLimitRatioY": "0.03"},
}  # fmt: skip


class FakeBybit:
    """`candles` = daftar (ts_ms, open, high, low, close, volume), urut naik."""

    def __init__(self, candles: list[tuple], usdt: float = 100_000.0) -> None:
        self.candles = candles
        self.price = candles[-1][4]
        self.balance = {"USDT": usdt, "BTC": 0.0}
        self.orders: list[dict[str, Any]] = []
        self.unknown: list[str] = []
        self.auth_seen: set[str] = set()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def _reply(self, params: dict[str, Any]) -> None:
                if key := self.headers.get("X-BAPI-API-KEY"):
                    fake.auth_seen.add(key)
                path = urlsplit(self.path).path
                result = fake.handle(path, params)
                body = {"retCode": 0, "retMsg": "OK", "result": result, "time": now_ms()}
                if result is None:
                    fake.unknown.append(path)
                    body |= {"retCode": 10001, "retMsg": f"tidak ditiru: {path}", "result": {}}
                raw = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:
                self._reply(dict(parse_qsl(urlsplit(self.path).query)))

            def do_POST(self) -> None:
                size = int(self.headers.get("Content-Length") or 0)
                self._reply(json.loads(self.rfile.read(size) or b"{}"))

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def __enter__(self) -> FakeBybit:
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()

    def ccxt_config(self) -> dict[str, Any]:
        """Arahkan semua alamat CCXT (biasa dan demo) ke server ini."""
        urls = dict.fromkeys(("spot", "futures", "v2", "public", "private"), self.url)
        return {"urls": {"api": urls, "demotrading": urls}}

    def handle(self, path: str, p: dict[str, Any]) -> dict[str, Any] | None:
        match path:
            case "/v5/market/time":
                return {"timeSecond": str(now_ms() // 1000), "timeNano": str(now_ms() * 10**6)}
            case "/v5/market/instruments-info":
                rows = [SYMBOL] if p.get("category") == "spot" else []
                return {"category": p.get("category"), "list": rows, "nextPageCursor": ""}
            case "/v5/user/query-api":
                return {"unified": 0, "uta": 1, "readOnly": 0}
            case "/v5/account/info":
                return {"unifiedMarginStatus": 6}
            case "/v5/asset/coin/query-info":
                return {"rows": []}
            case "/v5/market/tickers":
                x = str(self.price)
                row = {
                    "symbol": "BTCUSDT", "lastPrice": x, "bid1Price": x, "ask1Price": x,
                    "bid1Size": "5", "ask1Size": "5", "prevPrice24h": x, "price24hPcnt": "0",
                    "highPrice24h": x, "lowPrice24h": x, "turnover24h": "1e9", "volume24h": "1e4",
                }  # fmt: skip
                return {"category": "spot", "list": [row]}
            case "/v5/market/orderbook":
                level = [[str(self.price), "5"]]
                return {"s": "BTCUSDT", "b": level, "a": level, "ts": now_ms(), "u": 1, "seq": 1}
            case "/v5/market/kline":
                start, end = int(p.get("start", 0)), int(p.get("end", 2**62))
                rows = [c for c in self.candles if start <= c[0] <= end]
                rows = rows[-int(p.get("limit", 200)) :] if "start" not in p else rows[:1000]
                out = [[str(v) for v in c] + ["0"] for c in reversed(rows)]
                return {"category": "spot", "symbol": "BTCUSDT", "list": out}
            case "/v5/account/wallet-balance":
                coins = [
                    {"coin": c, "walletBalance": str(v), "equity": str(v), "locked": "0",
                     "borrowAmount": "0", "totalOrderIM": "0", "totalPositionIM": "0"}
                    for c, v in self.balance.items()
                ]  # fmt: skip
                return {"list": [{"accountType": "UNIFIED", "coin": coins}]}
            case "/v5/order/create":
                return self._create(p)
            case "/v5/order/realtime" | "/v5/order/history":
                rows = [o for o in self.orders if p.get("orderId") in (None, o["orderId"])]
                if p.get("openOnly") in ("0", 0):
                    rows = []
                return {"category": "spot", "list": rows, "nextPageCursor": ""}
            case "/v5/execution/list":
                rows = [o for o in self.orders if p.get("orderId") in (None, o["orderId"])]
                return {"category": "spot", "list": [self._fill(o) for o in rows]}
        return None

    def _create(self, p: dict[str, Any]) -> dict[str, Any]:
        side, qty = p["side"], float(p["qty"])
        if p.get("marketUnit") == "quoteCoin":
            qty = round(qty / self.price, 6)
        fee = qty * 0.001 if side == "Buy" else qty * self.price * 0.001
        if side == "Buy":
            self.balance["USDT"] -= qty * self.price
            self.balance["BTC"] += qty - fee
        else:
            self.balance["BTC"] -= qty
            self.balance["USDT"] += qty * self.price - fee
        t = str(now_ms())
        order = {
            "orderId": f"fake-{len(self.orders) + 1}", "orderLinkId": p.get("orderLinkId", ""),
            "symbol": p["symbol"], "side": side, "orderType": p["orderType"], "price": "0",
            "qty": f"{qty:.6f}", "orderStatus": "Filled", "avgPrice": str(self.price),
            "leavesQty": "0", "cumExecQty": f"{qty:.6f}", "timeInForce": "IOC",
            "cumExecValue": f"{qty * self.price:.8f}", "cumExecFee": f"{fee:.8f}",
            "createdTime": t, "updatedTime": t, "isLeverage": p.get("isLeverage", ""),
            "_request": p,
        }  # fmt: skip
        self.orders.append(order)
        return {"orderId": order["orderId"], "orderLinkId": order["orderLinkId"]}

    @staticmethod
    def _fill(o: dict[str, Any]) -> dict[str, Any]:
        return {
            "symbol": o["symbol"], "orderId": o["orderId"], "side": o["side"],
            "orderPrice": "0", "orderQty": o["qty"], "orderType": o["orderType"],
            "execFee": o["cumExecFee"], "execId": f"x-{o['orderId']}", "execPrice": o["avgPrice"],
            "execQty": o["cumExecQty"], "execType": "Trade", "execValue": o["cumExecValue"],
            "execTime": o["createdTime"], "isMaker": False, "feeRate": "0.001",
            "feeCurrency": "BTC" if o["side"] == "Buy" else "USDT",
        }  # fmt: skip


def now_ms() -> int:
    return int(time.time() * 1000)
