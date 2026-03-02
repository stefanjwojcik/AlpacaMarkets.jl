"""Alpaca Trading MCP Server.

Exposes trading, market data, and congressional disclosure tools to Claude
Desktop (or any MCP-compatible client) via the FastMCP framework.

Environment variables required:
    ALPACA_API_KEY    — Alpaca API key
    ALPACA_SECRET_KEY — Alpaca secret key
    ALPACA_PAPER      — "true" (default) for paper trading, "false" for live

Run via:
    uvx alpaca-mcp-server serve          # installed package
    uv run alpaca-mcp-server serve       # from source
    python -m alpaca_trading_mcp.server  # direct
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Literal, Optional

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP, Image

load_dotenv()

# ---------------------------------------------------------------------------
# Server setup
# ---------------------------------------------------------------------------

mcp = FastMCP(
    name="Alpaca Trading MCP",
    version="0.1.0",
    instructions=(
        "Trade stocks and crypto via Alpaca Markets and track what members of Congress "
        "are buying and selling. Use chart tools to visualise price history and "
        "portfolio performance. Always confirm orders with the user before placing them."
    ),
)


# ---------------------------------------------------------------------------
# Lazy singletons (initialised on first tool call)
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _alpaca():
    from .alpaca_client import AlpacaClient
    return AlpacaClient(
        api_key=os.environ["ALPACA_API_KEY"],
        secret_key=os.environ["ALPACA_SECRET_KEY"],
        paper=os.getenv("ALPACA_PAPER", "true").lower() != "false",
    )


@lru_cache(maxsize=1)
def _congress():
    from .congress import CongressClient
    return CongressClient()


def _is_paper() -> bool:
    return os.getenv("ALPACA_PAPER", "true").lower() != "false"


# ---------------------------------------------------------------------------
# ── ACCOUNT & PORTFOLIO ─────────────────────────────────────────────────────
# ---------------------------------------------------------------------------

@mcp.tool()
def get_account_info() -> dict:
    """Get current Alpaca account info: balances, buying power, equity, day-trade count.

    Returns a dict with: id, status, currency, buying_power, cash, portfolio_value,
    equity, last_equity, multiplier, daytrading_buying_power, daytrade_count,
    pattern_day_trader, trading_blocked, is_paper.
    """
    acct = _alpaca().trading.get_account()
    return {
        "id": str(acct.id),
        "status": str(acct.status),
        "currency": acct.currency,
        "buying_power": str(acct.buying_power),
        "regt_buying_power": str(acct.regt_buying_power),
        "daytrading_buying_power": str(acct.daytrading_buying_power),
        "cash": str(acct.cash),
        "portfolio_value": str(acct.portfolio_value),
        "equity": str(acct.equity),
        "last_equity": str(acct.last_equity),
        "multiplier": str(acct.multiplier),
        "daytrade_count": int(acct.daytrade_count),
        "pattern_day_trader": acct.pattern_day_trader,
        "trading_blocked": acct.trading_blocked,
        "shorting_enabled": acct.shorting_enabled,
        "is_paper": _is_paper(),
    }


@mcp.tool()
def get_portfolio_history(
    period: str = "1M",
    timeframe: Literal["1Min", "5Min", "15Min", "1H", "1D"] = "1D",
    extended_hours: bool = False,
) -> dict:
    """Get historical portfolio equity and P&L over a time period.

    Args:
        period: Time period — e.g. "1D", "1W", "1M", "3M", "6M", "1A".
        timeframe: Bar resolution for the equity curve.
        extended_hours: Include pre/post market data points.

    Returns a dict with: equity (list), profit_loss (list), profit_loss_pct (list),
    timestamps (list of ISO strings), base_value.
    """
    from alpaca.trading.requests import GetPortfolioHistoryRequest

    req = GetPortfolioHistoryRequest(
        period=period,
        timeframe=timeframe,
        extended_hours=extended_hours,
    )
    hist = _alpaca().trading.get_portfolio_history(filter=req)
    timestamps = [
        datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
        for ts in (hist.timestamp or [])
    ]
    return {
        "equity": [float(v) if v is not None else None for v in (hist.equity or [])],
        "profit_loss": [float(v) if v is not None else None for v in (hist.profit_loss or [])],
        "profit_loss_pct": [float(v) if v is not None else None for v in (hist.profit_loss_pct or [])],
        "timestamps": timestamps,
        "base_value": float(hist.base_value) if hist.base_value else None,
        "timeframe": timeframe,
        "period": period,
    }


@mcp.tool()
def get_all_positions() -> list[dict]:
    """Get all currently open portfolio positions with quantity, market value, and P&L."""
    positions = _alpaca().trading.get_all_positions()
    return [
        {
            "symbol": p.symbol,
            "qty": str(p.qty),
            "qty_available": str(p.qty_available),
            "side": str(p.side),
            "avg_entry_price": str(p.avg_entry_price),
            "current_price": str(p.current_price),
            "market_value": str(p.market_value),
            "cost_basis": str(p.cost_basis),
            "unrealized_pl": str(p.unrealized_pl),
            "unrealized_plpc": str(p.unrealized_plpc),
            "unrealized_intraday_pl": str(p.unrealized_intraday_pl),
            "change_today": str(p.change_today),
            "asset_class": str(p.asset_class),
        }
        for p in positions
    ]


@mcp.tool()
def get_open_position(symbol: str) -> dict:
    """Get details for a specific open position.

    Args:
        symbol: Ticker or asset ID (e.g. "AAPL", "BTC/USD").
    """
    p = _alpaca().trading.get_open_position(symbol.upper())
    return {
        "symbol": p.symbol,
        "qty": str(p.qty),
        "qty_available": str(p.qty_available),
        "side": str(p.side),
        "avg_entry_price": str(p.avg_entry_price),
        "current_price": str(p.current_price),
        "market_value": str(p.market_value),
        "cost_basis": str(p.cost_basis),
        "unrealized_pl": str(p.unrealized_pl),
        "unrealized_plpc": str(p.unrealized_plpc),
    }


@mcp.tool()
def close_position(symbol: str, qty: Optional[str] = None, percentage: Optional[str] = None) -> dict:
    """Close (sell/cover) an open position.

    Args:
        symbol: Ticker symbol of the position to close.
        qty: Optional — number of shares to close (partial close).
        percentage: Optional — percentage of the position to close (e.g. "50" for 50%).
                    Omit both to close the entire position.
    """
    from alpaca.trading.requests import ClosePositionRequest

    kwargs: dict = {}
    if qty:
        kwargs["qty"] = qty
    elif percentage:
        kwargs["percentage"] = percentage

    req = ClosePositionRequest(**kwargs) if kwargs else None
    order = _alpaca().trading.close_position(symbol.upper(), close_position_of=req)
    return {
        "order_id": str(order.id),
        "symbol": order.symbol,
        "qty": str(order.qty),
        "side": str(order.side),
        "type": str(order.type),
        "status": str(order.status),
    }


@mcp.tool()
def close_all_positions(cancel_orders: bool = True) -> list[dict]:
    """Close all open positions.

    Args:
        cancel_orders: Also cancel all open orders before closing positions.
    """
    responses = _alpaca().trading.close_all_positions(cancel_orders=cancel_orders)
    results = []
    for r in responses:
        order = getattr(r, "order", None)
        results.append({
            "symbol": order.symbol if order else getattr(r, "symbol", ""),
            "order_id": str(order.id) if order else None,
            "status": str(getattr(r, "status", "")),
        })
    return results


# ---------------------------------------------------------------------------
# ── ORDERS ──────────────────────────────────────────────────────────────────
# ---------------------------------------------------------------------------

@mcp.tool()
def get_orders(
    status: Literal["open", "closed", "all"] = "open",
    limit: int = 50,
    side: Optional[Literal["buy", "sell"]] = None,
) -> list[dict]:
    """Retrieve orders from the account.

    Args:
        status: Filter by order status — "open", "closed", or "all".
        limit: Maximum number of orders to return (max 500).
        side: Optional — filter by "buy" or "sell".
    """
    from alpaca.trading.enums import QueryOrderStatus
    from alpaca.trading.requests import GetOrdersRequest

    query_status = QueryOrderStatus(status)
    req = GetOrdersRequest(status=query_status, limit=min(limit, 500), side=side)
    orders = _alpaca().trading.get_orders(filter=req)

    return [
        {
            "id": str(o.id),
            "client_order_id": str(o.client_order_id),
            "symbol": o.symbol,
            "asset_class": str(o.asset_class),
            "qty": str(o.qty),
            "filled_qty": str(o.filled_qty),
            "type": str(o.type),
            "side": str(o.side),
            "time_in_force": str(o.time_in_force),
            "limit_price": str(o.limit_price) if o.limit_price else None,
            "stop_price": str(o.stop_price) if o.stop_price else None,
            "filled_avg_price": str(o.filled_avg_price) if o.filled_avg_price else None,
            "status": str(o.status),
            "created_at": o.created_at.isoformat() if o.created_at else None,
            "filled_at": o.filled_at.isoformat() if o.filled_at else None,
        }
        for o in orders
    ]


@mcp.tool()
def place_stock_order(
    symbol: str,
    qty: str,
    side: Literal["buy", "sell"],
    order_type: Literal["market", "limit", "stop", "stop_limit", "trailing_stop"] = "market",
    limit_price: Optional[str] = None,
    stop_price: Optional[str] = None,
    trail_price: Optional[str] = None,
    trail_percent: Optional[str] = None,
    time_in_force: Literal["day", "gtc", "opg", "cls", "ioc", "fok"] = "day",
    extended_hours: bool = False,
    notional: Optional[str] = None,
) -> dict:
    """Place a stock or ETF order.

    Args:
        symbol: Ticker symbol (e.g. "AAPL", "SPY").
        qty: Number of shares (use notional instead for dollar-amount orders).
        side: "buy" or "sell".
        order_type: Order type — market, limit, stop, stop_limit, or trailing_stop.
        limit_price: Required for limit and stop_limit orders.
        stop_price: Required for stop and stop_limit orders.
        trail_price: Dollar trail amount for trailing_stop orders.
        trail_percent: Percent trail amount for trailing_stop orders.
        time_in_force: "day" (default), "gtc", "opg", "cls", "ioc", or "fok".
        extended_hours: Allow execution during pre/post-market (limit day orders only).
        notional: Dollar amount to buy/sell instead of specifying shares (market orders).

    Returns order details including id, status, and filled_avg_price.
    """
    from alpaca.trading.enums import OrderSide, OrderType, TimeInForce
    from alpaca.trading.requests import (
        LimitOrderRequest,
        MarketOrderRequest,
        StopLimitOrderRequest,
        StopOrderRequest,
        TrailingStopOrderRequest,
    )

    common = dict(
        symbol=symbol.upper(),
        side=OrderSide(side),
        time_in_force=TimeInForce(time_in_force),
    )
    if notional:
        common["notional"] = notional
    else:
        common["qty"] = qty

    ot = OrderType(order_type)
    if ot == OrderType.MARKET:
        req = MarketOrderRequest(**common, extended_hours=extended_hours)
    elif ot == OrderType.LIMIT:
        req = LimitOrderRequest(**common, limit_price=limit_price,
                                extended_hours=extended_hours)
    elif ot == OrderType.STOP:
        req = StopOrderRequest(**common, stop_price=stop_price)
    elif ot == OrderType.STOP_LIMIT:
        req = StopLimitOrderRequest(**common, limit_price=limit_price,
                                    stop_price=stop_price)
    elif ot == OrderType.TRAILING_STOP:
        req = TrailingStopOrderRequest(**common, trail_price=trail_price,
                                       trail_percent=trail_percent)
    else:
        raise ValueError(f"Unsupported order type: {order_type}")

    o = _alpaca().trading.submit_order(req)
    return {
        "id": str(o.id),
        "client_order_id": str(o.client_order_id),
        "symbol": o.symbol,
        "qty": str(o.qty),
        "notional": str(o.notional) if o.notional else None,
        "type": str(o.type),
        "side": str(o.side),
        "time_in_force": str(o.time_in_force),
        "limit_price": str(o.limit_price) if o.limit_price else None,
        "stop_price": str(o.stop_price) if o.stop_price else None,
        "status": str(o.status),
        "created_at": o.created_at.isoformat() if o.created_at else None,
        "is_paper": _is_paper(),
    }


@mcp.tool()
def place_crypto_order(
    symbol: str,
    qty: str,
    side: Literal["buy", "sell"],
    order_type: Literal["market", "limit"] = "market",
    limit_price: Optional[str] = None,
    time_in_force: Literal["gtc", "ioc", "fok"] = "gtc",
) -> dict:
    """Place a cryptocurrency order.

    Args:
        symbol: Crypto pair (e.g. "BTC/USD", "ETH/USD").
        qty: Quantity of the base asset (e.g. "0.01" for 0.01 BTC).
        side: "buy" or "sell".
        order_type: "market" or "limit".
        limit_price: Required for limit orders.
        time_in_force: Crypto supports "gtc", "ioc", or "fok".
    """
    from alpaca.trading.enums import OrderSide, OrderType, TimeInForce
    from alpaca.trading.requests import LimitOrderRequest, MarketOrderRequest

    common = dict(
        symbol=symbol.upper(),
        qty=qty,
        side=OrderSide(side),
        time_in_force=TimeInForce(time_in_force),
    )

    if OrderType(order_type) == OrderType.LIMIT:
        req = LimitOrderRequest(**common, limit_price=limit_price)
    else:
        req = MarketOrderRequest(**common)

    o = _alpaca().trading.submit_order(req)
    return {
        "id": str(o.id),
        "symbol": o.symbol,
        "qty": str(o.qty),
        "type": str(o.type),
        "side": str(o.side),
        "status": str(o.status),
        "limit_price": str(o.limit_price) if o.limit_price else None,
        "created_at": o.created_at.isoformat() if o.created_at else None,
        "is_paper": _is_paper(),
    }


@mcp.tool()
def cancel_order(order_id: str) -> dict:
    """Cancel a specific open order by its order ID.

    Args:
        order_id: UUID of the order to cancel.
    """
    from uuid import UUID
    _alpaca().trading.cancel_order_by_id(UUID(order_id))
    return {"order_id": order_id, "cancelled": True}


@mcp.tool()
def cancel_all_orders() -> dict:
    """Cancel all open orders on the account."""
    responses = _alpaca().trading.cancel_orders()
    return {"cancelled_count": len(responses)}


# ---------------------------------------------------------------------------
# ── ASSETS ──────────────────────────────────────────────────────────────────
# ---------------------------------------------------------------------------

@mcp.tool()
def get_asset(symbol: str) -> dict:
    """Get asset details: tradability, fractionability, exchange, asset class.

    Args:
        symbol: Ticker symbol (e.g. "AAPL") or asset UUID.
    """
    a = _alpaca().trading.get_asset(symbol.upper())
    return {
        "id": str(a.id),
        "symbol": a.symbol,
        "name": a.name,
        "exchange": str(a.exchange),
        "asset_class": str(a.asset_class),
        "status": str(a.status),
        "tradable": a.tradable,
        "marginable": a.marginable,
        "shortable": a.shortable,
        "easy_to_borrow": a.easy_to_borrow,
        "fractionable": a.fractionable,
    }


@mcp.tool()
def search_assets(
    query: Optional[str] = None,
    asset_class: Literal["us_equity", "crypto"] = "us_equity",
    tradable_only: bool = True,
    limit: int = 20,
) -> list[dict]:
    """Search for tradeable assets by name or symbol prefix.

    Args:
        query: Optional partial symbol or name to filter results.
        asset_class: "us_equity" (default) or "crypto".
        tradable_only: Only return tradeable assets.
        limit: Max results to return.
    """
    from alpaca.trading.enums import AssetClass
    from alpaca.trading.requests import GetAssetsRequest

    req = GetAssetsRequest(
        asset_class=AssetClass(asset_class),
        status="active",
    )
    assets = _alpaca().trading.get_all_assets(filter=req)

    if tradable_only:
        assets = [a for a in assets if a.tradable]

    if query:
        q = query.upper()
        assets = [a for a in assets if q in a.symbol.upper() or (a.name and q in a.name.upper())]

    return [
        {
            "symbol": a.symbol,
            "name": a.name,
            "exchange": str(a.exchange),
            "asset_class": str(a.asset_class),
            "fractionable": a.fractionable,
            "shortable": a.shortable,
        }
        for a in assets[:limit]
    ]


# ---------------------------------------------------------------------------
# ── MARKET DATA — STOCKS ────────────────────────────────────────────────────
# ---------------------------------------------------------------------------

@mcp.tool()
def get_stock_bars(
    symbol: str,
    timeframe: Literal["1Min", "5Min", "15Min", "1H", "4H", "1D", "1W"] = "1D",
    start: Optional[str] = None,
    end: Optional[str] = None,
    limit: int = 100,
) -> list[dict]:
    """Fetch historical OHLCV bars for a stock.

    Args:
        symbol: Ticker (e.g. "AAPL").
        timeframe: Bar width — "1Min", "5Min", "15Min", "1H", "4H", "1D", or "1W".
        start: ISO 8601 start datetime (defaults to 30 days ago for daily).
        end: ISO 8601 end datetime (defaults to now).
        limit: Maximum number of bars.
    """
    from alpaca.data.enums import Adjustment
    from alpaca.data.requests import StockBarsRequest
    from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

    tf_map = {
        "1Min": TimeFrame.Minute,
        "5Min": TimeFrame(5, TimeFrameUnit.Minute),
        "15Min": TimeFrame(15, TimeFrameUnit.Minute),
        "1H": TimeFrame.Hour,
        "4H": TimeFrame(4, TimeFrameUnit.Hour),
        "1D": TimeFrame.Day,
        "1W": TimeFrame.Week,
    }
    tf = tf_map[timeframe]

    if start is None:
        start = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    if end is None:
        end = datetime.now(timezone.utc).isoformat()

    req = StockBarsRequest(
        symbol_or_symbols=symbol.upper(),
        timeframe=tf,
        start=start,
        end=end,
        limit=limit,
        adjustment=Adjustment.ALL,
    )
    bars = _alpaca().stock_data.get_stock_bars(req)
    bar_list = bars.get(symbol.upper(), bars.get(symbol, []))

    return [
        {
            "timestamp": b.timestamp.isoformat(),
            "open": float(b.open),
            "high": float(b.high),
            "low": float(b.low),
            "close": float(b.close),
            "volume": float(b.volume),
            "vwap": float(b.vwap) if b.vwap else None,
        }
        for b in bar_list
    ]


@mcp.tool()
def get_stock_quote(symbol: str) -> dict:
    """Get the latest bid/ask quote for a stock.

    Args:
        symbol: Ticker (e.g. "TSLA").
    """
    from alpaca.data.requests import StockLatestQuoteRequest

    req = StockLatestQuoteRequest(symbol_or_symbols=symbol.upper())
    quotes = _alpaca().stock_data.get_stock_latest_quote(req)
    q = quotes[symbol.upper()]
    return {
        "symbol": symbol.upper(),
        "timestamp": q.timestamp.isoformat(),
        "bid_price": float(q.bid_price),
        "bid_size": float(q.bid_size),
        "ask_price": float(q.ask_price),
        "ask_size": float(q.ask_size),
        "spread": float(q.ask_price - q.bid_price),
    }


@mcp.tool()
def get_stock_snapshot(symbol: str) -> dict:
    """Get a full market snapshot for a stock: latest trade, quote, minute bar, day bar.

    Args:
        symbol: Ticker (e.g. "MSFT").
    """
    from alpaca.data.requests import StockSnapshotRequest

    req = StockSnapshotRequest(symbol_or_symbols=symbol.upper())
    snapshots = _alpaca().stock_data.get_stock_snapshot(req)
    s = snapshots[symbol.upper()]

    result: dict = {"symbol": symbol.upper()}

    if s.latest_trade:
        result["latest_trade"] = {
            "price": float(s.latest_trade.price),
            "size": float(s.latest_trade.size),
            "timestamp": s.latest_trade.timestamp.isoformat(),
        }
    if s.latest_quote:
        result["latest_quote"] = {
            "bid": float(s.latest_quote.bid_price),
            "ask": float(s.latest_quote.ask_price),
            "timestamp": s.latest_quote.timestamp.isoformat(),
        }
    if s.daily_bar:
        result["daily_bar"] = {
            "open": float(s.daily_bar.open),
            "high": float(s.daily_bar.high),
            "low": float(s.daily_bar.low),
            "close": float(s.daily_bar.close),
            "volume": float(s.daily_bar.volume),
            "vwap": float(s.daily_bar.vwap) if s.daily_bar.vwap else None,
        }
    if s.prev_daily_bar:
        result["prev_daily_bar"] = {
            "open": float(s.prev_daily_bar.open),
            "close": float(s.prev_daily_bar.close),
            "volume": float(s.prev_daily_bar.volume),
        }
        if s.daily_bar:
            prev_close = float(s.prev_daily_bar.close)
            curr_close = float(s.daily_bar.close)
            result["change_pct"] = round((curr_close - prev_close) / prev_close * 100, 2)

    return result


# ---------------------------------------------------------------------------
# ── MARKET DATA — CRYPTO ────────────────────────────────────────────────────
# ---------------------------------------------------------------------------

@mcp.tool()
def get_crypto_bars(
    symbol: str,
    timeframe: Literal["1Min", "5Min", "15Min", "1H", "4H", "1D", "1W"] = "1D",
    start: Optional[str] = None,
    end: Optional[str] = None,
    limit: int = 100,
) -> list[dict]:
    """Fetch historical OHLCV bars for a cryptocurrency pair.

    Args:
        symbol: Crypto pair (e.g. "BTC/USD", "ETH/USD").
        timeframe: Bar width — same options as get_stock_bars.
        start: ISO 8601 start datetime.
        end: ISO 8601 end datetime.
        limit: Maximum number of bars.
    """
    from alpaca.data.requests import CryptoBarsRequest
    from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

    tf_map = {
        "1Min": TimeFrame.Minute,
        "5Min": TimeFrame(5, TimeFrameUnit.Minute),
        "15Min": TimeFrame(15, TimeFrameUnit.Minute),
        "1H": TimeFrame.Hour,
        "4H": TimeFrame(4, TimeFrameUnit.Hour),
        "1D": TimeFrame.Day,
        "1W": TimeFrame.Week,
    }
    tf = tf_map[timeframe]

    if start is None:
        start = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    if end is None:
        end = datetime.now(timezone.utc).isoformat()

    req = CryptoBarsRequest(
        symbol_or_symbols=symbol.upper(),
        timeframe=tf,
        start=start,
        end=end,
        limit=limit,
    )
    bars = _alpaca().crypto_data.get_crypto_bars(req)
    sym = symbol.upper()
    bar_list = bars.get(sym, bars.get(sym.replace("/", ""), []))

    return [
        {
            "timestamp": b.timestamp.isoformat(),
            "open": float(b.open),
            "high": float(b.high),
            "low": float(b.low),
            "close": float(b.close),
            "volume": float(b.volume),
            "vwap": float(b.vwap) if b.vwap else None,
        }
        for b in bar_list
    ]


@mcp.tool()
def get_crypto_quote(symbol: str) -> dict:
    """Get the latest bid/ask quote for a crypto pair.

    Args:
        symbol: Crypto pair (e.g. "BTC/USD").
    """
    from alpaca.data.requests import CryptoLatestQuoteRequest

    req = CryptoLatestQuoteRequest(symbol_or_symbols=symbol.upper())
    quotes = _alpaca().crypto_data.get_crypto_latest_quote(req)
    sym = symbol.upper()
    q = quotes.get(sym, quotes.get(sym.replace("/", ""), None))
    if q is None:
        return {"error": f"No quote found for {symbol}"}
    return {
        "symbol": sym,
        "timestamp": q.timestamp.isoformat(),
        "bid_price": float(q.bid_price),
        "bid_size": float(q.bid_size),
        "ask_price": float(q.ask_price),
        "ask_size": float(q.ask_size),
    }


# ---------------------------------------------------------------------------
# ── MARKET STATUS ───────────────────────────────────────────────────────────
# ---------------------------------------------------------------------------

@mcp.tool()
def get_market_clock() -> dict:
    """Get the current market clock: is the market open, next open/close times."""
    clock = _alpaca().trading.get_clock()
    return {
        "timestamp": clock.timestamp.isoformat(),
        "is_open": clock.is_open,
        "next_open": clock.next_open.isoformat(),
        "next_close": clock.next_close.isoformat(),
    }


@mcp.tool()
def get_market_calendar(start: Optional[str] = None, end: Optional[str] = None) -> list[dict]:
    """Get the market trading calendar (open/close times per day).

    Args:
        start: Start date in YYYY-MM-DD format (defaults to today).
        end: End date in YYYY-MM-DD format (defaults to 2 weeks from today).
    """
    from alpaca.trading.requests import GetCalendarRequest

    if start is None:
        start = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if end is None:
        end = (datetime.now(timezone.utc) + timedelta(days=14)).strftime("%Y-%m-%d")

    req = GetCalendarRequest(start=start, end=end)
    calendar = _alpaca().trading.get_calendar(filters=req)

    return [
        {
            "date": str(c.date),
            "open": str(c.open),
            "close": str(c.close),
        }
        for c in calendar
    ]


# ---------------------------------------------------------------------------
# ── WATCHLISTS ──────────────────────────────────────────────────────────────
# ---------------------------------------------------------------------------

@mcp.tool()
def get_watchlists() -> list[dict]:
    """Get all watchlists on the account."""
    wls = _alpaca().trading.get_all_watchlists()
    return [
        {"id": str(w.id), "name": w.name, "account_id": str(w.account_id)}
        for w in wls
    ]


@mcp.tool()
def create_watchlist(name: str, symbols: list[str]) -> dict:
    """Create a new watchlist.

    Args:
        name: Name of the watchlist.
        symbols: List of ticker symbols to include.
    """
    from alpaca.trading.requests import CreateWatchlistRequest

    req = CreateWatchlistRequest(name=name, symbols=[s.upper() for s in symbols])
    wl = _alpaca().trading.create_watchlist(req)
    return {"id": str(wl.id), "name": wl.name, "symbols": symbols}


@mcp.tool()
def add_to_watchlist(watchlist_id: str, symbol: str) -> dict:
    """Add a symbol to an existing watchlist.

    Args:
        watchlist_id: UUID of the watchlist.
        symbol: Ticker to add.
    """
    from uuid import UUID
    from alpaca.trading.requests import UpdateWatchlistRequest

    wl = _alpaca().trading.add_asset_to_watchlist_by_id(
        UUID(watchlist_id), symbol.upper()
    )
    return {"id": str(wl.id), "name": wl.name}


# ---------------------------------------------------------------------------
# ── CONGRESSIONAL DISCLOSURES ───────────────────────────────────────────────
# ---------------------------------------------------------------------------

@mcp.tool()
def get_house_trades(limit: int = 50) -> list[dict]:
    """Get the most recent stock trade disclosures filed by US House members.

    Data source: House Stock Watcher (STOCK Act filings). Trades > $1,000 must
    be filed within 45 days of the transaction.

    Args:
        limit: Maximum number of trades to return (default 50).
    """
    return _congress().get_house_trades(limit=limit)


@mcp.tool()
def get_senate_trades(limit: int = 50) -> list[dict]:
    """Get the most recent stock trade disclosures filed by US Senators.

    Data source: Senate Stock Watcher (STOCK Act filings).

    Args:
        limit: Maximum number of trades to return (default 50).
    """
    return _congress().get_senate_trades(limit=limit)


@mcp.tool()
def get_congress_trades_by_ticker(
    ticker: str,
    chamber: Literal["house", "senate", "both"] = "both",
    limit: int = 50,
) -> list[dict]:
    """Find all congressional STOCK Act disclosures for a specific stock ticker.

    Useful for seeing which representatives and senators have recently bought or
    sold a particular stock.

    Args:
        ticker: Stock ticker (e.g. "NVDA", "MSFT").
        chamber: Filter to "house", "senate", or "both" (default).
        limit: Maximum records to return.
    """
    return _congress().get_trades_by_ticker(ticker=ticker, chamber=chamber, limit=limit)


@mcp.tool()
def get_congress_member_trades(
    name: str,
    chamber: Literal["house", "senate", "both"] = "both",
    limit: int = 50,
) -> list[dict]:
    """Find all STOCK Act disclosures filed by a specific congress member.

    Args:
        name: Full or partial name of the congress member (case-insensitive).
              e.g. "Pelosi", "Nancy Pelosi".
        chamber: Filter to "house", "senate", or "both" (default).
        limit: Maximum records to return.
    """
    return _congress().get_member_trades(name=name, chamber=chamber, limit=limit)


@mcp.tool()
def get_congress_ticker_summary(ticker: str) -> dict:
    """Get a statistical summary of all congressional trading in a specific stock.

    Returns purchase/sale counts, unique member count, list of members who traded,
    and estimated total dollar amounts.

    Args:
        ticker: Stock ticker (e.g. "AAPL").
    """
    return _congress().get_ticker_summary(ticker=ticker)


# ---------------------------------------------------------------------------
# ── CHARTS ──────────────────────────────────────────────────────────────────
# ---------------------------------------------------------------------------

@mcp.tool()
def plot_stock_chart(
    symbol: str,
    timeframe: Literal["1Min", "5Min", "15Min", "1H", "4H", "1D", "1W"] = "1D",
    start: Optional[str] = None,
    end: Optional[str] = None,
    limit: int = 120,
) -> Image:
    """Generate a dark-mode candlestick chart with volume for a stock or crypto symbol.

    Args:
        symbol: Ticker (e.g. "AAPL", "BTC/USD").
        timeframe: Candle width — "1Min", "5Min", "15Min", "1H", "4H", "1D", "1W".
        start: ISO 8601 start datetime.
        end: ISO 8601 end datetime.
        limit: Number of bars to fetch (default 120).
    """
    import pandas as pd
    from .charts import plot_stock_bars

    # Detect crypto vs stock by presence of "/"
    if "/" in symbol:
        bars = get_crypto_bars(symbol=symbol, timeframe=timeframe, start=start, end=end, limit=limit)
    else:
        bars = get_stock_bars(symbol=symbol, timeframe=timeframe, start=start, end=end, limit=limit)

    df = pd.DataFrame(bars).set_index("timestamp")
    df.index = pd.to_datetime(df.index)

    png = plot_stock_bars(df, symbol=symbol, timeframe=timeframe)
    return Image(data=png, format="png")


@mcp.tool()
def plot_portfolio_chart(
    period: str = "1M",
    timeframe: Literal["1Min", "5Min", "15Min", "1H", "1D"] = "1D",
) -> Image:
    """Generate a dark-mode equity curve chart for the portfolio.

    Args:
        period: History period — "1D", "1W", "1M", "3M", "6M", "1A".
        timeframe: Resolution of the equity curve bars.
    """
    import pandas as pd
    from .charts import plot_portfolio_history

    hist = get_portfolio_history(period=period, timeframe=timeframe)
    acct = get_account_info()

    df = pd.DataFrame({
        "equity": hist["equity"],
        "profit_loss": hist["profit_loss"],
        "profit_loss_pct": hist["profit_loss_pct"],
    }, index=pd.to_datetime(hist["timestamps"]))

    png = plot_portfolio_history(df, account_info=acct)
    return Image(data=png, format="png")


@mcp.tool()
def plot_congress_trades_chart(ticker: str) -> Image:
    """Plot a timeline of congressional trades (buys/sells) for a stock.

    Shows which congress members traded the stock, when, and the estimated size
    of the transaction. Useful for spotting clusters of insider activity.

    Args:
        ticker: Stock ticker (e.g. "NVDA", "TSLA").
    """
    from .charts import plot_congress_trades

    trades = get_congress_trades_by_ticker(ticker=ticker, chamber="both", limit=200)
    png = plot_congress_trades(trades, ticker=ticker.upper())
    return Image(data=png, format="png")


@mcp.tool()
def plot_positions_chart() -> Image:
    """Generate a bar chart of all open positions sorted by unrealised P&L."""
    from .charts import plot_positions

    positions = get_all_positions()
    png = plot_positions(positions)
    return Image(data=png, format="png")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
