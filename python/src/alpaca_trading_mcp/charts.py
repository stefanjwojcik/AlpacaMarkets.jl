"""Chart generation utilities — returns PNG images as bytes for MCP Image responses."""

from __future__ import annotations

import io
from datetime import datetime, timedelta
from typing import Optional

import matplotlib
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import pandas as pd

matplotlib.use("Agg")  # non-interactive backend, safe for server use


def _buf_to_bytes(fig: plt.Figure) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    buf.seek(0)
    return buf.read()


def _dark_fig(nrows: int = 1, ncols: int = 1, **kwargs) -> tuple[plt.Figure, any]:
    fig, axes = plt.subplots(nrows, ncols, facecolor="#0d1117", **kwargs)
    for ax in (axes if hasattr(axes, "__iter__") else [axes]):
        ax.set_facecolor("#0d1117")
        ax.tick_params(colors="#c9d1d9")
        ax.xaxis.label.set_color("#c9d1d9")
        ax.yaxis.label.set_color("#c9d1d9")
        ax.title.set_color("#e6edf3")
        for spine in ax.spines.values():
            spine.set_edgecolor("#30363d")
    return fig, axes


# ---------------------------------------------------------------------------
# Stock candlestick / OHLCV bar chart
# ---------------------------------------------------------------------------

def plot_stock_bars(
    bars_df: pd.DataFrame,
    symbol: str,
    timeframe: str = "1Day",
) -> bytes:
    """Render an OHLCV candlestick-style chart and return PNG bytes.

    Args:
        bars_df: DataFrame with columns: open, high, low, close, volume and a DatetimeIndex.
        symbol: Ticker label for the chart title.
        timeframe: Label shown in the subtitle (e.g. "1Day", "1Hour").
    """
    if bars_df.empty:
        return _empty_chart(f"No data for {symbol}")

    df = bars_df.copy()
    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index)

    fig, (ax_price, ax_vol) = _dark_fig(2, 1, figsize=(12, 7),
                                         gridspec_kw={"height_ratios": [3, 1]})
    fig.subplots_adjust(hspace=0.05)

    # --- candlestick bodies ---
    up = df[df["close"] >= df["open"]]
    dn = df[df["close"] < df["open"]]
    width = _bar_width(df)

    for subset, color in [(up, "#3fb950"), (dn, "#f85149")]:
        if not subset.empty:
            ax_price.bar(subset.index, subset["close"] - subset["open"],
                         width=width, bottom=subset["open"], color=color, zorder=3)
            ax_price.vlines(subset.index,
                            subset["low"], subset["high"],
                            color=color, linewidth=0.8, zorder=3)

    # --- volume bars ---
    colors = ["#3fb950" if c >= o else "#f85149"
              for c, o in zip(df["close"], df["open"])]
    ax_vol.bar(df.index, df["volume"], width=width, color=colors, alpha=0.7)

    # formatting
    ax_price.set_title(f"{symbol}  ·  {timeframe}", color="#e6edf3", fontsize=14, pad=10)
    ax_price.set_ylabel("Price (USD)", color="#c9d1d9")
    ax_vol.set_ylabel("Volume", color="#c9d1d9")
    ax_price.yaxis.set_major_formatter(mticker.FormatStrFormatter("$%.2f"))
    ax_vol.yaxis.set_major_formatter(mticker.FuncFormatter(
        lambda x, _: f"{x/1e6:.1f}M" if x >= 1e6 else f"{x/1e3:.0f}K"
    ))
    ax_price.grid(axis="y", color="#30363d", linewidth=0.5)
    ax_vol.grid(axis="y", color="#30363d", linewidth=0.5)
    ax_price.tick_params(labelbottom=False)
    _format_xaxis(ax_vol, df)

    return _buf_to_bytes(fig)


# ---------------------------------------------------------------------------
# Portfolio equity curve
# ---------------------------------------------------------------------------

def plot_portfolio_history(
    history_df: pd.DataFrame,
    account_info: Optional[dict] = None,
) -> bytes:
    """Plot the portfolio equity curve over time.

    Args:
        history_df: DataFrame with a DatetimeIndex and 'equity' column
                    (optionally also 'profit_loss' and 'profit_loss_pct').
        account_info: Optional dict with 'equity', 'buying_power', etc. for annotation.
    """
    if history_df.empty:
        return _empty_chart("No portfolio history available")

    df = history_df.copy()
    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index, unit="s")

    has_pnl = "profit_loss_pct" in df.columns

    fig, axes = _dark_fig(2 if has_pnl else 1, 1,
                          figsize=(12, 7 if has_pnl else 5),
                          gridspec_kw={"height_ratios": [3, 1]} if has_pnl else None)

    ax_eq = axes[0] if has_pnl else axes

    # equity line with gradient fill
    ax_eq.plot(df.index, df["equity"], color="#58a6ff", linewidth=1.5, zorder=3)
    ax_eq.fill_between(df.index, df["equity"].min(), df["equity"],
                        color="#58a6ff", alpha=0.12)

    ax_eq.set_title("Portfolio Equity", color="#e6edf3", fontsize=14, pad=10)
    ax_eq.set_ylabel("Equity (USD)", color="#c9d1d9")
    ax_eq.yaxis.set_major_formatter(mticker.FormatStrFormatter("$%.0f"))
    ax_eq.grid(axis="y", color="#30363d", linewidth=0.5)

    if account_info:
        eq = float(account_info.get("equity", 0))
        ax_eq.axhline(eq, color="#f0883e", linewidth=0.8, linestyle="--", alpha=0.7,
                      label=f"Current: ${eq:,.2f}")
        ax_eq.legend(loc="upper left", facecolor="#161b22", edgecolor="#30363d",
                     labelcolor="#c9d1d9", fontsize=9)

    if has_pnl:
        ax_pnl = axes[1]
        pnl = df["profit_loss_pct"] * 100
        colors = ["#3fb950" if v >= 0 else "#f85149" for v in pnl]
        ax_pnl.bar(df.index, pnl, color=colors, alpha=0.8,
                   width=_bar_width(df) * 0.8)
        ax_pnl.axhline(0, color="#c9d1d9", linewidth=0.5)
        ax_pnl.set_ylabel("P&L %", color="#c9d1d9")
        ax_pnl.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{x:.1f}%"))
        ax_pnl.grid(axis="y", color="#30363d", linewidth=0.5)
        ax_eq.tick_params(labelbottom=False)
        _format_xaxis(ax_pnl, df)
    else:
        _format_xaxis(ax_eq, df)

    return _buf_to_bytes(fig)


# ---------------------------------------------------------------------------
# Congressional trades activity chart
# ---------------------------------------------------------------------------

def plot_congress_trades(
    trades: list[dict],
    ticker: str,
) -> bytes:
    """Visualise congressional trading activity for a ticker.

    Shows a timeline of purchases vs sales, coloured by chamber, with
    estimated dollar amounts as bubble size.
    """
    if not trades:
        return _empty_chart(f"No congressional trades found for {ticker}")

    df = pd.DataFrame(trades)
    df["transaction_date"] = pd.to_datetime(df["transaction_date"], errors="coerce")
    df = df.dropna(subset=["transaction_date"])
    if df.empty:
        return _empty_chart(f"No dated congressional trades for {ticker}")

    df["is_purchase"] = df["type"].str.lower().str.contains("purchase")
    df["size"] = (df["amount_midpoint"].clip(lower=1000) / 1000).clip(lower=5, upper=300)

    fig, ax = _dark_fig(1, 1, figsize=(13, 6))

    chamber_colors = {"House": "#58a6ff", "Senate": "#f0883e"}
    for chamber, grp in df.groupby("chamber"):
        c = chamber_colors.get(chamber, "#c9d1d9")
        buys = grp[grp["is_purchase"]]
        sells = grp[~grp["is_purchase"]]
        if not buys.empty:
            ax.scatter(buys["transaction_date"], buys["member"],
                       s=buys["size"], color=c, marker="^",
                       alpha=0.85, zorder=3, label=f"{chamber} Purchase")
        if not sells.empty:
            ax.scatter(sells["transaction_date"], sells["member"],
                       s=sells["size"], color=c, marker="v",
                       alpha=0.55, zorder=3, label=f"{chamber} Sale",
                       edgecolors=c, facecolors="none", linewidth=1.5)

    ax.set_title(f"Congressional Trading: {ticker}", color="#e6edf3", fontsize=14, pad=10)
    ax.set_xlabel("Transaction Date", color="#c9d1d9")
    ax.grid(axis="x", color="#30363d", linewidth=0.5)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b '%y"))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    fig.autofmt_xdate(rotation=30, ha="right")

    handles, labels = ax.get_legend_handles_labels()
    seen = {}
    for h, l in zip(handles, labels):
        if l not in seen:
            seen[l] = h
    ax.legend(seen.values(), seen.keys(),
              facecolor="#161b22", edgecolor="#30363d",
              labelcolor="#c9d1d9", fontsize=9, loc="upper left")

    # bubble size legend
    for val, label in [(8_000, "$8K"), (75_000, "$75K"), (375_000, "$375K")]:
        ax.scatter([], [], s=val / 1000, color="#c9d1d9", alpha=0.6, label=label)
    ax.legend(facecolor="#161b22", edgecolor="#30363d",
              labelcolor="#c9d1d9", fontsize=8, loc="upper right",
              title="Est. Amount", title_fontsize=8)

    plt.tight_layout()
    return _buf_to_bytes(fig)


# ---------------------------------------------------------------------------
# Positions bar chart
# ---------------------------------------------------------------------------

def plot_positions(positions: list[dict]) -> bytes:
    """Bar chart of current portfolio positions by unrealised P&L."""
    if not positions:
        return _empty_chart("No open positions")

    df = pd.DataFrame(positions)
    df["unrealized_pl"] = df["unrealized_pl"].astype(float)
    df["symbol"] = df["symbol"].str.upper()
    df = df.sort_values("unrealized_pl")

    colors = ["#3fb950" if v >= 0 else "#f85149" for v in df["unrealized_pl"]]
    fig, ax = _dark_fig(1, 1, figsize=(max(8, len(df) * 0.8), 5))

    bars = ax.bar(df["symbol"], df["unrealized_pl"], color=colors, zorder=3)
    ax.axhline(0, color="#c9d1d9", linewidth=0.6)

    for bar, val in zip(bars, df["unrealized_pl"]):
        ax.text(bar.get_x() + bar.get_width() / 2,
                bar.get_height() + (abs(df["unrealized_pl"]).max() * 0.02),
                f"${val:+,.0f}",
                ha="center", va="bottom", fontsize=8, color="#c9d1d9")

    ax.set_title("Open Positions — Unrealised P&L", color="#e6edf3", fontsize=13, pad=10)
    ax.set_ylabel("Unrealised P&L (USD)", color="#c9d1d9")
    ax.yaxis.set_major_formatter(mticker.FormatStrFormatter("$%.0f"))
    ax.grid(axis="y", color="#30363d", linewidth=0.5)

    return _buf_to_bytes(fig)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _empty_chart(message: str) -> bytes:
    fig, ax = _dark_fig(1, 1, figsize=(8, 4))
    ax.text(0.5, 0.5, message, transform=ax.transAxes,
            ha="center", va="center", color="#8b949e", fontsize=13)
    ax.set_axis_off()
    return _buf_to_bytes(fig)


def _bar_width(df: pd.DataFrame):
    if len(df) < 2:
        return timedelta(hours=12)
    delta = df.index[1] - df.index[0]
    return delta * 0.7


def _format_xaxis(ax: plt.Axes, df: pd.DataFrame) -> None:
    ax.xaxis.set_major_formatter(mdates.AutoDateFormatter(mdates.AutoDateLocator()))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    plt.setp(ax.get_xticklabels(), rotation=30, ha="right", fontsize=8)
