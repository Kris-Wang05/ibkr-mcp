"""MCP server entry point.

Exposes the trading session as a set of Model Context Protocol tools over stdio,
so any MCP client (Claude Desktop, Claude Code, the MCP Inspector) can drive an
IBKR account through an LLM. The tool docstrings ARE the contract the model sees
-- they're written for the agent, spelling out the mandatory preview -> place
flow and what each tool returns.

Run:  python -m ibkr_mcp.server
Deps: pip install "mcp[cli]"   (and ib_async if you set IBKR_BACKEND=ib)
"""

from __future__ import annotations

from typing import Optional

from .config import Settings
from .session import SessionError, TradingSession

try:
    from mcp.server.fastmcp import FastMCP
except ImportError as exc:  # pragma: no cover - optional dep
    raise SystemExit(
        "The 'mcp' package is required to run the server.\n"
        "Install it with:  pip install \"mcp[cli]\"\n"
        "(The mock demo and tests run without it: python examples/demo_cli.py)"
    ) from exc


settings = Settings.from_env()
session = TradingSession(settings)
session.connect()

mcp = FastMCP(
    "ibkr",
    instructions=(
        "Tools for an Interactive Brokers account. To trade you MUST call "
        "preview_order first, read back the risk decision and estimated cost to "
        "the user, and only then call place_order with the returned "
        "confirmation_token. Never invent a token. If trading_enabled is false, "
        "the account is read-only and orders cannot be placed."
    ),
)


def _wrap(fn):
    """Turn SessionError / BrokerError into a structured error payload instead of
    a raw traceback, so the model gets something it can act on."""
    try:
        return fn()
    except (SessionError, Exception) as exc:  # noqa: BLE001 - surface to the agent
        return {"error": type(exc).__name__, "message": str(exc)}


@mcp.tool()
def get_status() -> dict:
    """Return server status: backend (mock/ib), connection, whether trading is
    enabled, the account id, and the active risk limits. Call this first to
    understand what the account can and cannot do."""
    return _wrap(session.status)


@mcp.tool()
def get_account_summary() -> dict:
    """Return account net liquidation, cash, buying power and P&L."""
    return _wrap(lambda: session.broker.get_account_summary().to_dict())


@mcp.tool()
def get_positions() -> list[dict] | dict:
    """Return all open positions with quantity, average cost, market price,
    market value and unrealized P&L."""
    return _wrap(lambda: [p.to_dict() for p in session.broker.get_positions()])


@mcp.tool()
def get_quote(symbol: str) -> dict:
    """Return a current bid/ask/last/mid snapshot for a stock symbol (e.g. AAPL)."""
    return _wrap(lambda: session.broker.get_quote(symbol).to_dict())


@mcp.tool()
def get_open_orders() -> list[dict] | dict:
    """Return working (unfilled) orders currently resting at the venue."""
    return _wrap(lambda: [o.to_dict() for o in session.broker.get_open_orders()])


@mcp.tool()
def get_trades() -> list[dict] | dict:
    """Return the executions/fills for this session (the trade blotter)."""
    return _wrap(lambda: [t.to_dict() for t in session.broker.get_trades()])


@mcp.tool()
def preview_order(
    symbol: str,
    action: str,
    quantity: float,
    order_type: str = "MKT",
    limit_price: Optional[float] = None,
) -> dict:
    """STEP 1 of 2 for trading. Validate a proposed order against the risk limits
    WITHOUT sending it. Returns the live quote, estimated notional, the risk
    decision (approved + reasons), and -- only if approved AND trading is enabled
    -- a one-time `confirmation_token`. Show the user the risk decision and cost,
    then call place_order with that token.

    action: BUY or SELL. order_type: MKT or LMT (limit_price required for LMT)."""
    return _wrap(lambda: session.preview_order(
        symbol=symbol, action=action, quantity=quantity,
        order_type=order_type, limit_price=limit_price,
    ))


@mcp.tool()
def place_order(confirmation_token: str) -> dict:
    """STEP 2 of 2 for trading. Submit the order previously approved by
    preview_order, identified by its `confirmation_token`. The order is
    re-validated against risk limits at this moment before submission. Tokens are
    single-use and expire. Returns the resulting order with its fill status."""
    return _wrap(lambda: session.place_order(confirmation_token))


@mcp.tool()
def cancel_order(order_id: str) -> dict:
    """Cancel a working order by its order_id (from get_open_orders)."""
    return _wrap(lambda: session.broker.cancel_order(order_id).to_dict())


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
