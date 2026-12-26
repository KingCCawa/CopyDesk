"""Binance Futures API integration."""

import hashlib
import hmac
import logging
import math
import re
import time
from decimal import Decimal, DecimalException
from typing import Optional, List, Dict, Any
from urllib.parse import urlencode

logger = logging.getLogger(__name__)

_LIVE_FAPI = "https://fapi.binance.com"
_DEMO_FAPI = "https://demo-fapi.binance.com"
_ALGO = "/fapi/v1/algoOrder"
# Only explicit validation/rejection errors are safe to distinguish from an
# ambiguous write. In particular, timeouts and duplicate IDs need a lookup.
_STOP_REJECTIONS = frozenset({
    -1013, -1021, -1022, -1100, -1102, -1111, -1116, -1121, -2015, -2019,
    -2021, -2022, -4003, -4004, -4014, -4023, -4061, -4120, -4164,
})


def _stop_ref(symbol, client_id):
    if (not isinstance(symbol, str) or not symbol or symbol.strip() != symbol
            or not isinstance(client_id, str)
            or not re.fullmatch(r"stop_[A-Za-z0-9_-]{1,31}", client_id)):
        raise ValueError("止损合约或客户订单号无效")


def _decimal(value):
    try:
        number = Decimal(str(value))
    except DecimalException as exc:
        raise ValueError("无法确认止损数值") from exc
    if not number.is_finite() or number <= 0:
        raise ValueError("止损数值必须为有限正数")
    return number


def _stop_filters(info, symbol, quantity, trigger):
    """Validate the exact confirmed values. Never round up or silently reprice."""
    try:
        contract, = [row for row in info["symbols"] if row["symbol"] == symbol]
        if contract["status"] != "TRADING":
            raise ValueError
        for name, value, low, high, step in (
                ("PRICE_FILTER", trigger, "minPrice", "maxPrice", "tickSize"),
                ("LOT_SIZE", quantity, "minQty", "maxQty", "stepSize"),
                ("MARKET_LOT_SIZE", quantity, "minQty", "maxQty", "stepSize")):
            rule, = [r for r in contract["filters"] if r["filterType"] == name]
            start, end = Decimal(str(rule[low])), Decimal(str(rule[high]))
            increment = _decimal(rule[step])
            if (not start.is_finite() or not end.is_finite()
                    or start < 0 or end < 0 or value < start or (end and value > end)
                    or (value - start) % increment):
                raise ValueError
    except (DecimalException, KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"{symbol} 止损价格或数量超限、步进不符或交易规则无法核实") from exc


def _stop_receipt(row, symbol, client_id):
    """Only accept the same side-bounded, mark-price stop we know how to manage."""
    if (not isinstance(row, dict) or row.get("symbol") != symbol
            or row.get("clientAlgoId") != client_id or not row.get("algoStatus")
            or row.get("algoType") != "CONDITIONAL" or row.get("orderType") != "STOP_MARKET"
            or row.get("workingType") != "MARK_PRICE" or row.get("closePosition") is not False):
        return None
    side = row.get("side")
    position = row.get("positionSide")
    if not ((position == "BOTH" and side in ("BUY", "SELL") and row.get("reduceOnly") is True)
            or (position, side) in (("LONG", "SELL"), ("SHORT", "BUY"))):
        return None
    try:
        _decimal(row.get("quantity"))
        _decimal(row.get("triggerPrice"))
    except ValueError:
        return None
    return row

try:
    from net import BinanceHttp
except ImportError:                      # 直接从 vendor 目录单跑时补上项目根
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from net import BinanceHttp


class BinanceService:
    """Binance Futures API client."""

    def __init__(self, api_key: str, api_secret: str, testnet: bool = True):
        """Initialize Binance client."""
        self.api_key = api_key
        self.api_secret = api_secret

        self.base_url = _DEMO_FAPI if testnet else _LIVE_FAPI

        # Import requests
        try:
            import requests
            self.requests = requests
        except ImportError:
            raise ImportError("requests library required. Install with: pip install requests")

        # 直连优先 / 系统代理兜底，网络抖动时自动换通道重试；不需要开 TUN。
        self.http = BinanceHttp()

        # Exchange info cache
        self._exchange_info: Optional[Dict] = None
        # 账户是否双向持仓（hedge）模式，None = 还没查过
        self._dual_side: Optional[bool] = None
        self._server_time_offset = 0
        # 改动：原版从不校准时钟，签名请求在本机时间偏差大时会直接 -1021
        self._sync_server_time()

    def _sync_server_time(self) -> None:
        """采样 3 次取 RTT 最小值估算时钟差，避开首次 TLS 握手延迟。"""
        best = None
        for _ in range(3):
            try:
                t0 = int(time.time() * 1000)
                server = self._get_server_time()
                t1 = int(time.time() * 1000)
                rtt = t1 - t0
                offset = server - (t0 + t1) // 2
                if best is None or rtt < best[0]:
                    best = (rtt, offset)
            except Exception:
                continue
        if best is not None:
            self._server_time_offset = best[1]
            logger.info("Server time offset: %d ms (rtt %d ms)", best[1], best[0])
        else:
            logger.warning("Failed to sync server time")

    def _get_server_time(self) -> int:
        """Get Binance server time."""
        try:
            response = self.http.request(
                "GET", f"{self.base_url}/fapi/v1/time",
                timeout=(3.05, 5), attempts=2)
            response.raise_for_status()
            return response.json()["serverTime"]
        except Exception as e:
            logger.warning(f"Failed to get server time: {e}")
            return int(time.time() * 1000)

    def _sign_request(self, params: Dict[str, Any]) -> str:
        """Generate HMAC SHA256 signature."""
        query_string = urlencode(params)
        signature = hmac.new(
            self.api_secret.encode("utf-8"),
            query_string.encode("utf-8"),
            hashlib.sha256
        ).hexdigest()
        return signature

    @staticmethod
    def _retry_attempts(method: str, endpoint: str,
                        params: Optional[Dict]) -> int:
        """只读/幂等请求可重试；下单 POST 一律不重试（避免重复成交）。

        下单成功但响应丢失的情况不靠重试解决：CopyEngine 每轮都会拿
        clientOrderId 从 openOrders 把孤儿单认回来，见 rebuild_from_exchange()。
        """
        if endpoint == _ALGO and method != "GET":
            return 1
        if method in ("GET", "DELETE"):
            return 3
        if endpoint in ("/fapi/v1/leverage", "/fapi/v1/marginType"):
            return 3
        return 1

    def _request(self, method: str, endpoint: str, params: Optional[Dict] = None,
                 signed: bool = False) -> Optional[Dict]:
        """Make API request."""
        if params is None:
            params = {}

        url = f"{self.base_url}{endpoint}"
        headers = {"X-MBX-APIKEY": self.api_key}

        # Add timestamp for signed requests
        if signed:
            params["timestamp"] = int(time.time() * 1000) + self._server_time_offset
            params["recvWindow"] = 5000
            params["signature"] = self._sign_request(params)

        self.last_error = None
        attempts = self._retry_attempts(method, endpoint, params)
        try:
            # 超时拆成 (连接, 读)：连不上 3 秒就换通道，不卡满 10 秒。
            response = self.http.request(
                method, url, params=params, headers=headers,
                timeout=(3.05, 10), attempts=attempts, allow_redirects=False)
            response.raise_for_status()
            return response.json()

        except self.requests.exceptions.HTTPError as e:
            resp = e.response
            if (resp is not None and resp.status_code == 401
                    and self.base_url == _DEMO_FAPI):
                logger.error("测试网返回 401：实盘 API Key 不能用于 testnet。"
                             "请在测试网另建 Key，或把执行模式切回 dry-run / live")
            else:
                logger.error("Binance %s HTTP %s", endpoint, getattr(resp, "status_code", "?"))
            # 把错误码留给调用方判断：保证金模式/杠杆这类接口，「已经是这个值」
            # 也返回 4xx（-4046 / -4028 的部分场景），不能一律当失败。
            self.last_error = None
            try:
                body = resp.json() if resp is not None else None
                if isinstance(body, dict):
                    self.last_error = {
                        "code": body.get("code"),
                        "msg": str(body.get("msg") or "")[:160],
                    }
                    if (endpoint == _ALGO and method == "GET" and resp.status_code == 400
                            and body.get("code") == -2013):
                        return body
                    if (endpoint == _ALGO and method == "POST"
                            and resp.status_code in (400, 401, 403)
                            and body.get("code") in _STOP_REJECTIONS):
                        return body
            except Exception:
                pass
            return None
        except Exception as e:
            logger.error("Binance %s request failed: %s", endpoint, type(e).__name__)
            # 必须清空：留着上一次的 -4046 会让 set_margin_mode 把
            # 「超时没切成」误判成「已经是逐仓」。
            self.last_error = None
            return None

    def get_api_restrictions(self) -> Optional[Dict]:
        """查询这个 API Key 的权限（现货 sapi 域，不是 fapi）。

        返回字段含 enableReading / enableFutures / enableWithdrawals / ipRestrict。
        Key 没开 USER_DATA 权限或 testnet 不支持时返回 None，属于可降级的自检项。
        """
        # Futures demo keys do not belong to a production or spot API.
        if self.base_url != _LIVE_FAPI:
            return None
        host = "https://api.binance.com"
        params = {
            "timestamp": int(time.time() * 1000) + self._server_time_offset,
            "recvWindow": 5000,
        }
        params["signature"] = self._sign_request(params)
        try:
            response = self.http.request(
                "GET", host + "/sapi/v1/account/apiRestrictions",
                params=params, headers={"X-MBX-APIKEY": self.api_key},
                timeout=(3.05, 10), attempts=3, allow_redirects=False)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.warning("apiRestrictions unavailable: %s", type(e).__name__)
            return None

    def get_account_info(self) -> Optional[Dict]:
        """Get futures account information."""
        return self._request("GET", "/fapi/v2/account", signed=True)

    def get_balance(self) -> Optional[Dict]:
        """Get account balance."""
        account = self.get_account_info()
        if not account:
            return None

        return {
            "total_balance": float(account.get("totalWalletBalance", 0)),
            "available_balance": float(account.get("availableBalance", 0)),
        }

    def account_fills(self, symbol, from_id=None):
        """Read overlapping pages, never commit a cursor from a partial scan."""
        collected = []
        for _ in range(4):
            params = {"symbol": symbol, "limit": 1000}
            if from_id is not None:
                params["fromId"] = from_id
            page = self._request("GET", "/fapi/v1/userTrades", params, signed=True)
            if not isinstance(page, list) or len(page) > 1000:
                raise ConnectionError("账户成交明细不可用")
            if from_id is not None and not any(r.get("id") == from_id for r in page):
                raise ValueError("成交分页缺少衔接记录")
            collected.extend(page)
            if len(page) < 1000:
                return collected
            if from_id is None:
                # The default query is the most recent page. Entry quantities
                # must still match all of the registered order IDs on this page.
                return collected
            cursor = max(r["id"] for r in page)
            if cursor <= from_id:
                break
            from_id = cursor
        raise ValueError("成交分页未取完")

    def get_positions(self) -> List[Dict]:
        """Get all open positions."""
        data = self._request("GET", "/fapi/v2/positionRisk", signed=True)
        if not isinstance(data, list):
            raise ConnectionError("持仓查询失败，禁止将未知仓位视为空仓")
        if not data:
            return []

        # Filter only positions with non-zero quantity
        positions = []
        for pos in data:
            qty = float(pos["positionAmt"])
            if qty != 0:
                positions.append({
                    "symbol": pos["symbol"],
                    "side": "LONG" if qty > 0 else "SHORT",
                    "quantity": abs(qty),
                    "update_time": int(pos.get("updateTime") or 0),
                    "entry_price": float(pos.get("entryPrice", 0)),
                    "unrealized_pnl": float(pos.get("unRealizedProfit", 0)),
                    "leverage": int(pos.get("leverage") or 0),
                    # 逐仓相关：爆仓价直接用交易所给的，比本地公式准
                    "mark_price": float(pos.get("markPrice", 0) or 0),
                    "liq_price": float(pos.get("liquidationPrice", 0) or 0),
                    "margin": float(pos.get("isolatedMargin", 0) or 0),
                    "margin_type": str(pos.get("marginType", "") or ""),
                })
        return positions

    def get_open_orders(self, symbol: Optional[str] = None,
                        strict: bool = False) -> Optional[List[Dict]]:
        """Get open orders.

        strict=True 时区分「查询失败」(None) 与「确实没有挂单」([])：
        网络抖动/限流时 _request 返回 None，绝不能当成空列表 —— 调用方
        （尤其 reconcile）会把还挂在交易所的单误判成已消失而销账。
        默认 strict=False 保持旧行为，避免影响其他调用点。
        """
        params = {}
        if symbol:
            params["symbol"] = symbol

        data = self._request("GET", "/fapi/v1/openOrders", params, signed=True)
        if not isinstance(data, list):
            return None if strict else []
        if not data:
            return []

        return [{
            "order_id": order["orderId"],
            "symbol": order["symbol"],
            "side": order["side"],
            "type": order["type"],
            "price": float(order.get("price", 0)),
            "quantity": float(order["origQty"]),
            "executed": float(order["executedQty"]),
            "stop_price": float(order.get("stopPrice", 0)),
            "client_order_id": order.get("clientOrderId", ""),
        } for order in data]

    def leverage_cap(self, symbol: str, notional: float) -> int:
        """Use signed, account-specific USD-M brackets. Boundaries use the next tier."""
        data = self._request("GET", "/fapi/v1/leverageBracket", {"symbol": symbol}, signed=True)
        if isinstance(data, list) and len(data) == 1:
            data = data[0]
        if (not isinstance(data, dict) or data.get("symbol") != symbol
                or not isinstance(data.get("brackets"), list)
                or not math.isfinite(notional) or notional <= 0):
            raise ValueError("无法确认杠杆")
        previous, ceiling, result = 0, math.inf, None
        for tier in data["brackets"]:
            floor, cap = float(tier["notionalFloor"]), float(tier["notionalCap"])
            limit = tier["initialLeverage"]
            if (not math.isfinite(cap) or floor != previous or cap <= floor
                    or type(limit) is not int or not 1 <= limit <= ceiling):
                raise ValueError("无法确认杠杆")
            if floor <= notional < cap:
                result = limit
            previous, ceiling = cap, limit
        if result is None:
            raise ValueError("无法确认杠杆")
        return result

    def set_leverage(self, symbol: str, leverage: int) -> bool:
        """Set leverage for a symbol."""
        params = {"symbol": symbol, "leverage": leverage}
        result = self._request("POST", "/fapi/v1/leverage", params, signed=True)
        return (isinstance(result, dict) and result.get("symbol") == symbol
                and str(result.get("leverage")) == str(leverage))

    def set_margin_mode(self, symbol: str, margin_type: str) -> bool:
        """切换逐仓/全仓。**返回值可信**：切换失败时不能再假装成功。

        -4046 = 已经是该模式（无需切换），算成功；其余失败一律 False。
        这条以前无条件 `return True`，于是「切逐仓失败」被当成成功，
        程序照旧下单 —— 实际还在全仓里，一个仓位爆掉就吃掉整个账户。
        """
        params = {"symbol": symbol, "marginType": margin_type}
        result = self._request("POST", "/fapi/v1/marginType", params, signed=True)
        if result is not None:
            return True
        err = getattr(self, "last_error", None) or {}
        # 只认 -4046（已经是该模式）。**-4047 是「有挂单无法切换」**，
        # 意思是「没切成功」，当前可能还是全仓 —— 当成成功就等于在全仓上开仓。
        if err.get("code") == -4046:
            return True
        logger.error(f"set_margin_mode({symbol}, {margin_type}) 失败：{err}")
        return False

    def get_symbol_precision(self, symbol: str) -> tuple[int, int]:
        """Get price and quantity precision for a symbol."""
        if not self._exchange_info:
            data = self._request("GET", "/fapi/v1/exchangeInfo")
            if data:
                self._exchange_info = data

        if not self._exchange_info:
            return 2, 3  # Defaults

        for s in self._exchange_info.get("symbols", []):
            if s["symbol"] == symbol:
                price_precision = s.get("pricePrecision", 2)
                qty_precision = s.get("quantityPrecision", 3)
                return price_precision, qty_precision

        return 2, 3

    def entry_filters(self, symbol, market=False):
        """Use exchange steps, never infer lot sizes from display precision."""
        if not self._exchange_info:
            self.get_symbol_precision(symbol)
        contract, = [row for row in (self._exchange_info or {}).get("symbols", [])
                     if row.get("symbol") == symbol]
        if contract.get("status") != "TRADING":
            raise ValueError("合约不可交易")
        filters = {r["filterType"]: r for r in contract["filters"]}
        lot = filters["LOT_SIZE"]
        step, minimum, maximum = [_decimal(lot[k]) for k in ("stepSize", "minQty", "maxQty")]
        if market:
            other = filters["MARKET_LOT_SIZE"]
            extra = Decimal(str(other["stepSize"]))
            if extra > 0:
                if max(extra, step) % min(extra, step):
                    raise ValueError("无法确认市价数量步进")
                step = max(extra, step)
            minimum = max(minimum, Decimal(str(other["minQty"])))
            maximum = min(maximum, _decimal(other["maxQty"]))
        notional = _decimal(filters["MIN_NOTIONAL"]["notional"])
        return tuple(float(n) for n in (step, minimum, maximum, notional))

    def get_symbol_tick(self, symbol: str) -> float:
        """真实最小价格变动单位（PRICE_FILTER.tickSize）。

        不能拿 pricePrecision 代替：代币化股票合约（NVDAUSDT / SOXLUSDT）
        pricePrecision=5 但 tickSize=0.01，按 1e-5 算出来的挂单价会被
        交易所以 -4014「Price not increased by tick size」直接拒掉。
        查不到时返回 0，由调用方回落到 pricePrecision。
        """
        if not self._exchange_info:
            data = self._request("GET", "/fapi/v1/exchangeInfo")
            if data:
                self._exchange_info = data
        for s in (self._exchange_info or {}).get("symbols", []):
            if s.get("symbol") != symbol:
                continue
            for f in s.get("filters", []):
                if f.get("filterType") == "PRICE_FILTER":
                    try:
                        return float(f.get("tickSize") or 0)
                    except (TypeError, ValueError):
                        return 0.0
            return 0.0
        return 0.0

    def is_dual_side(self) -> bool:
        """账户是否「双向持仓」（hedge）模式。

        双向模式下每笔订单必须带 positionSide，不带就 -4061
        「Order's position side does not match user's setting」；
        单向模式下反过来，带了也是同样的报错。所以只能按账户实际模式决定，
        不能写死。查询结果缓存一次；查询失败时保持未知（下次再查）。
        """
        if self._dual_side is None:
            data = self._request("GET", "/fapi/v1/positionSide/dual",
                                 signed=True)
            if isinstance(data, dict) and "dualSidePosition" in data:
                self._dual_side = bool(data["dualSidePosition"])
        return bool(self._dual_side)

    def _apply_position_side(self, params: Dict[str, Any], side: str,
                             reduce_only: bool) -> None:
        """按持仓模式补 positionSide / reduceOnly。

        双向持仓：
          开仓 positionSide = 订单方向（BUY→LONG / SELL→SHORT）
          平仓 positionSide = 持仓方向（SELL 平多→LONG / BUY 平空→SHORT）
          两者都由 (side, reduceOnly) 唯一确定，调用方不用另传参数。
          另外双向模式下**不能**发 reduceOnly，会被 -1106 拒；平仓方向由
          positionSide 表达，数量由调用方夹到持仓量以内，不会反手开新仓。
        单向持仓：不发 positionSide，平仓靠 reduceOnly 兜住数量算错的情况。
        """
        side = side.upper()
        if self.is_dual_side():
            if reduce_only:
                params["positionSide"] = "LONG" if side == "SELL" else "SHORT"
            else:
                params["positionSide"] = "LONG" if side == "BUY" else "SHORT"
        elif reduce_only:
            params["reduceOnly"] = "true"

    def format_quantity(self, symbol: str, quantity: float) -> float:
        """Format quantity to symbol precision."""
        _, qty_precision = self.get_symbol_precision(symbol)
        return round(quantity, qty_precision)

    def format_price(self, symbol: str, price: float) -> float:
        """Format price to symbol precision."""
        price_precision, _ = self.get_symbol_precision(symbol)
        return round(price, price_precision)

    def place_market_order(self, symbol: str, side: str, quantity: float,
                           reduce_only: bool = False,
                           ref_price: float = 0.0, client_order_id=None) -> Optional[Dict]:
        """Place a market order. ref_price 仅模拟盘用，实盘忽略（真实市价成交）。"""
        quantity = self.format_quantity(symbol, quantity)

        params = {
            "symbol": symbol,
            "side": side.upper(),  # BUY or SELL
            "type": "MARKET",
            "quantity": quantity,
            "newOrderRespType": "RESULT",
        }
        if client_order_id:
            params["newClientOrderId"] = client_order_id
        self._apply_position_side(params, side, reduce_only)

        logger.info(f"Placing market order: {side} {quantity} {symbol}")
        result = self._request("POST", "/fapi/v1/order", params, signed=True)

        if result:
            return {
                "order_id": result["orderId"],
                "symbol": result["symbol"],
                "side": result["side"],
                "quantity": float(result.get("executedQty", result["origQty"])),
                "status": result["status"],
            }
        return None

    def place_reduction(self, symbol: str, position_side: str, quantity: float,
                        client_id: str) -> Optional[Dict]:
        """Submit one bounded exit and keep the exchange's raw execution receipt."""
        side = "SELL" if position_side == "LONG" else "BUY"
        params = {"symbol": symbol, "side": side, "type": "MARKET",
                  "quantity": self.format_quantity(symbol, quantity),
                  "newOrderRespType": "RESULT", "newClientOrderId": client_id}
        self._apply_position_side(params, side, True)
        return self._request("POST", "/fapi/v1/order", params, signed=True)

    def place_limit_order(self, symbol: str, side: str, quantity: float,
                         price: float, reduce_only: bool = False,
                         client_order_id: Optional[str] = None) -> Optional[Dict]:
        """Place a limit order (for TP/SL).

        client_order_id 用于重启后把这笔单认回来；只给跟单入场单传，
        账户里手动挂的单不带这个标记，对账时不会被接管。
        """
        quantity = self.format_quantity(symbol, quantity)
        price = self.format_price(symbol, price)

        params = {
            "symbol": symbol,
            "side": side.upper(),
            "type": "LIMIT",
            "quantity": quantity,
            "price": price,
            "timeInForce": "GTC",
        }

        self._apply_position_side(params, side, reduce_only)
        if client_order_id:
            params["newClientOrderId"] = client_order_id

        logger.info(f"Placing limit order: {side} {quantity} {symbol} @ {price}")
        result = self._request("POST", "/fapi/v1/order", params, signed=True)

        if result:
            return {
                "order_id": result["orderId"],
                "symbol": result["symbol"],
                "side": result["side"],
                "quantity": float(result["origQty"]),
                "price": float(result["price"]),
                "status": result["status"],
            }
        return None

    def get_mark_price(self, symbol: str) -> float:
        """Use the same futures environment as the order, never the GUI price cache."""
        try:
            row = self._request("GET", "/fapi/v1/premiumIndex", {"symbol": symbol})
            if not isinstance(row, dict) or row.get("symbol") != symbol:
                raise ValueError
            price = float(_decimal(row.get("markPrice")))
            if not math.isfinite(price) or price <= 0:
                raise ValueError
            return price
        except Exception as exc:
            raise ValueError("无法核实当前标记价") from exc

    def place_protective_stop(self, symbol: str, position_side: str, quantity: float,
                              stop_price: float, client_id: str) -> Optional[Dict]:
        submit = self.prepare_protective_stop(symbol, position_side, quantity, stop_price, client_id)
        return submit()

    def prepare_protective_stop(self, symbol, position_side, quantity, stop_price, client_id):
        """Run read-only checks before recording any possibly transmitted intent."""
        _stop_ref(symbol, client_id)
        if position_side not in ("LONG", "SHORT"):
            raise ValueError("无法核实持仓方向")
        qty, trigger = _decimal(quantity), _decimal(stop_price)
        try:
            mode = self._request("GET", "/fapi/v1/positionSide/dual", signed=True)
            if not isinstance(mode, dict) or type(mode.get("dualSidePosition")) is not bool:
                raise ValueError("无法确认交易所持仓模式")
            dual = mode["dualSidePosition"]
            info = self._request("GET", "/fapi/v1/exchangeInfo")
            _stop_filters(info, symbol, qty, trigger)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("无法查询持仓模式或合约交易规则") from exc
        side = "SELL" if position_side == "LONG" else "BUY"
        params = dict(algoType="CONDITIONAL", type="STOP_MARKET", workingType="MARK_PRICE",
                      symbol=symbol, side=side, quantity=format(qty, "f"),
                      triggerPrice=format(trigger, "f"), clientAlgoId=client_id)
        if dual:
            params["positionSide"] = position_side
        else:
            params["reduceOnly"] = "true"
        def submit():
            try:
                row = self._request("POST", _ALGO, params, signed=True)
                if isinstance(row, dict) and row.get("code") in _STOP_REJECTIONS:
                    return row
                order = _stop_receipt(row, symbol, client_id)
                if (order and order["side"] == side
                        and order["positionSide"] == (position_side if dual else "BOTH")
                        and _decimal(order["quantity"]) == qty
                        and _decimal(order["triggerPrice"]) == trigger):
                    return order
            except Exception as exc:
                logger.warning("止损回执未知 %s %s", symbol, type(exc).__name__)
            return None

        return submit

    def confirm_stop_absent(self, symbol, client_id):
        """For explicit recovery only. Never infer absence from a failed GET."""
        _stop_ref(symbol, client_id)
        def missing():
            row = self._request("GET", _ALGO, {"clientAlgoId": client_id}, signed=True)
            return isinstance(row, dict) and row.get("code") == -2013 and "algoId" not in row

        if not missing():
            return False
        orders = self._request("GET", "/fapi/v1/openAlgoOrders", {"symbol": symbol}, signed=True)
        return orders == [] and missing()

    def query_protective_stop(self, symbol: str, client_id: str) -> Optional[Dict]:
        _stop_ref(symbol, client_id)
        try:
            row = self._request("GET", _ALGO, {"clientAlgoId": client_id}, signed=True)
            return _stop_receipt(row, symbol, client_id)
        except Exception as exc:
            logger.warning("止损查询失败 %s %s", symbol, type(exc).__name__)
            return None

    def cancel_protective_stop(self, symbol: str, client_id: str) -> Optional[Dict]:
        """Only cancel a matching active stop. Re-query to settle a trigger race."""
        order = self.query_protective_stop(symbol, client_id)
        if (not order or order["algoStatus"] != "NEW"
                or order.get("actualOrderId") not in (None, "", 0, "0")):
            return None
        try:
            row = self._request("DELETE", _ALGO, {"clientAlgoId": client_id}, signed=True)
            if (isinstance(row, dict) and row.get("clientAlgoId") == client_id
                    and str(row.get("code")) == "200"
                    and str(row.get("algoId")) == str(order.get("algoId"))):
                return row
        except Exception as exc:
            logger.warning("止损撤单回执未知 %s %s", symbol, type(exc).__name__)
        return None

    def place_stop_market_order(self, symbol: str, side: str, quantity: float,
                                stop_price: float, reduce_only: bool = True) -> Optional[Dict]:
        """Place a stop-market order (for SL)."""
        quantity = self.format_quantity(symbol, quantity)
        stop_price = self.format_price(symbol, stop_price)

        params = {
            "symbol": symbol,
            "side": side.upper(),
            "type": "STOP_MARKET",
            "quantity": quantity,
            "stopPrice": stop_price,
        }

        self._apply_position_side(params, side, reduce_only)

        logger.info(f"Placing stop-market order: {side} {quantity} {symbol} @ stop {stop_price}")
        result = self._request("POST", "/fapi/v1/order", params, signed=True)

        if result:
            return {
                "order_id": result["orderId"],
                "symbol": result["symbol"],
                "side": result["side"],
                "quantity": float(result["origQty"]),
                "stop_price": float(result["stopPrice"]),
                "status": result["status"],
            }
        return None

    def query_order(self, symbol, *, order_id=None, client_id=None):
        params = {"symbol": symbol}
        if client_id:
            params["origClientOrderId"] = client_id
        else:
            params["orderId"] = order_id
        return self._request("GET", "/fapi/v1/order", params, signed=True)

    def cancel_order(self, symbol: str, order_id: int) -> bool:
        """Cancel an order."""
        params = {"symbol": symbol, "orderId": order_id}
        result = self._request("DELETE", "/fapi/v1/order", params, signed=True)
        return result is not None

    def cancel_all_orders(self, symbol: str) -> bool:
        """Cancel all open orders for a symbol."""
        params = {"symbol": symbol}
        result = self._request("DELETE", "/fapi/v1/allOpenOrders", params, signed=True)
        return result is not None

    def close_position(self, symbol: str,
                       quantity: Optional[float] = None) -> bool:
        """平仓；quantity=None 整仓平，否则按指定数量减仓。

        部分平仓必须带 reduceOnly，否则数量算错时会反向开出一个新仓位。
        """
        positions = self.get_positions()
        if sum(pos["symbol"] == symbol for pos in positions) > 1:
            logger.error("同品种双向持仓，无法唯一确认平仓方向 %s", symbol)
            return False
        for pos in positions:
            if pos["symbol"] == symbol:
                side = "SELL" if pos["side"] == "LONG" else "BUY"
                qty = abs(float(pos["quantity"]))
                if quantity is not None:
                    qty = min(qty, abs(float(quantity)))
                if qty <= 0:
                    return True
                result = self.place_market_order(symbol, side, qty,
                                                 reduce_only=True)
                return result is not None

        logger.warning(f"No position found for {symbol}")
        return False
