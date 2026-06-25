"""Abstract broker interface.

The MCP server talks only to this interface, never to ib_async directly. That
keeps the agent-facing tool layer identical whether we are hitting a live IBKR
account or the in-memory simulator, and makes the whole thing testable offline.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from ..models import AccountSummary, Order, OrderAction, OrderType, Position, Quote, Trade


class BrokerError(RuntimeError):
    """Raised for broker-level failures (not connected, unknown symbol, etc.)."""


class Broker(ABC):
    name: str = "base"

    @abstractmethod
    def connect(self) -> None: ...

    @abstractmethod
    def disconnect(self) -> None: ...

    @abstractmethod
    def is_connected(self) -> bool: ...

    @abstractmethod
    def get_account_summary(self) -> AccountSummary: ...

    @abstractmethod
    def get_positions(self) -> list[Position]: ...

    @abstractmethod
    def get_quote(self, symbol: str) -> Quote: ...

    @abstractmethod
    def get_open_orders(self) -> list[Order]: ...

    @abstractmethod
    def get_trades(self) -> list[Trade]: ...

    @abstractmethod
    def place_order(
        self,
        *,
        symbol: str,
        action: OrderAction,
        quantity: float,
        order_type: OrderType,
        limit_price: Optional[float] = None,
    ) -> Order: ...

    @abstractmethod
    def cancel_order(self, order_id: str) -> Order: ...

    # Convenience helpers used by the risk engine / server -------------------

    def get_position_qty(self, symbol: str) -> float:
        symbol = symbol.upper()
        for p in self.get_positions():
            if p.symbol.upper() == symbol:
                return p.quantity
        return 0.0

    def orders_today(self) -> int:
        return len(self.get_trades())
