"""Thin wrapper around alpaca-py that provides pre-built clients for trading + market data."""

from __future__ import annotations

import os
from functools import cached_property
from typing import Optional

from alpaca.data.historical.crypto import CryptoHistoricalDataClient
from alpaca.data.historical.stock import StockHistoricalDataClient
from alpaca.trading.client import TradingClient


class AlpacaClient:
    """Holds authenticated Alpaca SDK clients and exposes them as properties."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        paper: bool = True,
    ) -> None:
        self.api_key = api_key or os.environ["ALPACA_API_KEY"]
        self.secret_key = secret_key or os.environ["ALPACA_SECRET_KEY"]
        self.paper = paper

    @cached_property
    def trading(self) -> TradingClient:
        return TradingClient(
            api_key=self.api_key,
            secret_key=self.secret_key,
            paper=self.paper,
        )

    @cached_property
    def stock_data(self) -> StockHistoricalDataClient:
        return StockHistoricalDataClient(
            api_key=self.api_key,
            secret_key=self.secret_key,
        )

    @cached_property
    def crypto_data(self) -> CryptoHistoricalDataClient:
        return CryptoHistoricalDataClient(
            api_key=self.api_key,
            secret_key=self.secret_key,
        )
