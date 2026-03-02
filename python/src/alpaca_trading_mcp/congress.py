"""Congressional trade disclosure fetcher.

Data sources:
- House: House Stock Watcher (STOCK Act filings by Representatives)
  https://house-stock-watcher-data.s3-us-west-2.amazonaws.com/data/all_transactions.json
- Senate: Senate Stock Watcher (STOCK Act filings by Senators)
  https://senate-stock-watcher-data.s3-us-west-2.amazonaws.com/aggregate/all_transactions.json

Both are updated daily from public STOCK Act disclosures. Trades over $1,000 must be
filed within 45 days of the transaction date.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Optional

import httpx

HOUSE_URL = "https://house-stock-watcher-data.s3-us-west-2.amazonaws.com/data/all_transactions.json"
SENATE_URL = "https://senate-stock-watcher-data.s3-us-west-2.amazonaws.com/aggregate/all_transactions.json"

# Amount ranges mapped to midpoint dollar values for sorting/analysis
AMOUNT_MIDPOINTS = {
    "$1,001 - $15,000": 8_000,
    "$15,001 - $50,000": 32_500,
    "$50,001 - $100,000": 75_000,
    "$100,001 - $250,000": 175_000,
    "$250,001 - $500,000": 375_000,
    "$500,001 - $1,000,000": 750_000,
    "$1,000,001 - $5,000,000": 3_000_000,
    "$5,000,001 - $25,000,000": 15_000_000,
    "$25,000,001 - $50,000,000": 37_500_000,
    "Over $50,000,000": 50_000_000,
}


class CongressClient:
    """Fetches and filters congressional STOCK Act disclosures."""

    def __init__(self, timeout: float = 30.0) -> None:
        self._timeout = timeout
        self._house_cache: Optional[list[dict]] = None
        self._senate_cache: Optional[list[dict]] = None

    def _fetch(self, url: str) -> list[dict]:
        with httpx.Client(timeout=self._timeout) as client:
            resp = client.get(url)
            resp.raise_for_status()
            return resp.json()

    def _normalize_house(self, raw: dict) -> dict:
        return {
            "chamber": "House",
            "member": raw.get("representative", ""),
            "party": raw.get("party", ""),
            "state": raw.get("state", ""),
            "district": raw.get("district", ""),
            "ticker": (raw.get("ticker") or "").strip().upper() or None,
            "asset_description": raw.get("asset_description", ""),
            "transaction_date": raw.get("transaction_date", ""),
            "disclosure_date": raw.get("disclosure_date", ""),
            "type": raw.get("type", ""),
            "amount": raw.get("amount", ""),
            "amount_midpoint": AMOUNT_MIDPOINTS.get(raw.get("amount", ""), 0),
            "owner": raw.get("owner", ""),
            "link": raw.get("link", ""),
        }

    def _normalize_senate(self, raw: dict) -> dict:
        # Senate data nests transactions under each senator's disclosure
        ticker = (raw.get("ticker") or "").strip().upper() or None
        return {
            "chamber": "Senate",
            "member": f"{raw.get('first_name', '')} {raw.get('last_name', '')}".strip(),
            "party": "",
            "state": "",
            "district": "",
            "ticker": ticker,
            "asset_description": raw.get("asset_description", ""),
            "transaction_date": raw.get("transaction_date", ""),
            "disclosure_date": raw.get("date_recieved", ""),  # typo in source data
            "type": raw.get("type", ""),
            "amount": raw.get("amount", ""),
            "amount_midpoint": AMOUNT_MIDPOINTS.get(raw.get("amount", ""), 0),
            "owner": raw.get("owner", ""),
            "link": raw.get("ptr_link", ""),
        }

    def get_house_trades(self, limit: int = 100) -> list[dict]:
        """Return the most recent House STOCK Act disclosures."""
        if self._house_cache is None:
            raw = self._fetch(HOUSE_URL)
            self._house_cache = [self._normalize_house(r) for r in raw]
        trades = sorted(
            self._house_cache,
            key=lambda t: t["disclosure_date"] or "",
            reverse=True,
        )
        return trades[:limit]

    def get_senate_trades(self, limit: int = 100) -> list[dict]:
        """Return the most recent Senate STOCK Act disclosures.

        The Senate JSON is a list of senator disclosure objects, each with
        a nested 'transactions' array. We flatten that here.
        """
        if self._senate_cache is None:
            try:
                raw = self._fetch(SENATE_URL)
            except (httpx.HTTPError, json.JSONDecodeError):
                # Fallback: return empty if Senate source is unavailable
                return []

            flat: list[dict] = []
            for senator in raw:
                base = {
                    "first_name": senator.get("first_name", ""),
                    "last_name": senator.get("last_name", ""),
                    "date_recieved": senator.get("date_recieved", ""),
                    "ptr_link": senator.get("ptr_link", ""),
                }
                for txn in senator.get("transactions", []):
                    flat.append({**base, **txn})

            self._senate_cache = [self._normalize_senate(r) for r in flat]

        trades = sorted(
            self._senate_cache,
            key=lambda t: t["disclosure_date"] or "",
            reverse=True,
        )
        return trades[:limit]

    def get_trades_by_ticker(
        self,
        ticker: str,
        chamber: str = "both",
        limit: int = 50,
    ) -> list[dict]:
        """Return all congressional trades matching a ticker symbol.

        Args:
            ticker: Stock ticker (e.g. "NVDA", "AAPL").
            chamber: "house", "senate", or "both".
            limit: Max records to return.
        """
        ticker = ticker.upper().strip()
        results: list[dict] = []

        if chamber in ("house", "both"):
            results += [t for t in self.get_house_trades(9999) if t["ticker"] == ticker]
        if chamber in ("senate", "both"):
            results += [t for t in self.get_senate_trades(9999) if t["ticker"] == ticker]

        results.sort(key=lambda t: t["transaction_date"] or "", reverse=True)
        return results[:limit]

    def get_member_trades(
        self,
        name: str,
        chamber: str = "both",
        limit: int = 50,
    ) -> list[dict]:
        """Return all trades filed by a specific congress member (partial name match).

        Args:
            name: Partial or full name of the congress member.
            chamber: "house", "senate", or "both".
            limit: Max records to return.
        """
        name_lower = name.lower()
        results: list[dict] = []

        if chamber in ("house", "both"):
            results += [
                t for t in self.get_house_trades(9999)
                if name_lower in t["member"].lower()
            ]
        if chamber in ("senate", "both"):
            results += [
                t for t in self.get_senate_trades(9999)
                if name_lower in t["member"].lower()
            ]

        results.sort(key=lambda t: t["transaction_date"] or "", reverse=True)
        return results[:limit]

    def get_ticker_summary(self, ticker: str) -> dict:
        """Return buy/sell/exchange counts and estimated dollar ranges for a ticker."""
        trades = self.get_trades_by_ticker(ticker, chamber="both", limit=9999)
        if not trades:
            return {"ticker": ticker, "total_trades": 0, "trades": []}

        buys = [t for t in trades if "purchase" in t["type"].lower()]
        sells = [t for t in trades if "sale" in t["type"].lower()]
        members = sorted({t["member"] for t in trades})

        return {
            "ticker": ticker,
            "total_trades": len(trades),
            "purchases": len(buys),
            "sales": len(sells),
            "unique_members": len(members),
            "members": members,
            "estimated_purchase_value": sum(t["amount_midpoint"] for t in buys),
            "estimated_sale_value": sum(t["amount_midpoint"] for t in sells),
            "most_recent_trade": trades[0]["transaction_date"] if trades else None,
            "trades": trades[:20],  # include first 20 for context
        }
