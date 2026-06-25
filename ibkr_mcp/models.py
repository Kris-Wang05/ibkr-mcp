"""Domain models shared across the broker backends and the MCP server.

Pure standard-library dataclasses so this module imports with zero third-party
dependencies -- the mock backend, the risk engine and the test-suite all rely on
it without needing ``mcp`` or ``ib_async`` installed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class OrderAction(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    MARKET = "MKT"
    LIMIT = "LMT"


class OrderStatus(str, Enum):
    PENDING = "PENDING"          # accepted locally, not yet at the venue
    SUBMITTED = "SUBMITTED"      # resting at the venue (e.g. unmarketable limit)
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


@dataclass(slots=True)
class Quote:
    symbol: str
    bid: float
    ask: float
    last: float
    time: datetime = field(default_factory=_utcnow)

    @property
    def mid(self) -> float:
        if self.bid and self.ask:
            return round((self.bid + self.ask) / 2, 4)
        return self.last

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "bid": self.bid,
            "ask": self.ask,
            "last": self.last,
            "mid": self.mid,
            "time": self.time.isoformat(),
        }


@dataclass(slots=True)
class Position:
    symbol: str
    quantity: float
    avg_cost: float
    market_price: float = 0.0

    @property
    def market_value(self) -> float:
        return round(self.quantity * self.market_price, 2)

    @property
    def unrealized_pnl(self) -> float:
        return round((self.market_price - self.avg_cost) * self.quantity, 2)

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "quantity": self.quantity,
            "avg_cost": round(self.avg_cost, 4),
            "market_price": round(self.market_price, 4),
            "market_value": self.market_value,
            "unrealized_pnl": self.unrealized_pnl,
        }


@dataclass(slots=True)
class AccountSummary:
    account_id: str
    currency: str
    net_liquidation: float
    total_cash: float
    buying_power: float
    unrealized_pnl: float = 0.0
    realized_pnl: float = 0.0

    def to_dict(self) -> dict:
        return {
            "account_id": self.account_id,
            "currency": self.currency,
            "net_liquidation": round(self.net_liquidation, 2),
            "total_cash": round(self.total_cash, 2),
            "buying_power": round(self.buying_power, 2),
            "unrealized_pnl": round(self.unrealized_pnl, 2),
            "realized_pnl": round(self.realized_pnl, 2),
        }


@dataclass(slots=True)
class Order:
    order_id: str
    symbol: str
    action: OrderAction
    quantity: float
    order_type: OrderType
    limit_price: Optional[float] = None
    status: OrderStatus = OrderStatus.PENDING
    filled_quantity: float = 0.0
    avg_fill_price: float = 0.0
    message: str = ""
    created_at: datetime = field(default_factory=_utcnow)

    def to_dict(self) -> dict:
        return {
            "order_id": self.order_id,
            "symbol": self.symbol,
            "action": self.action.value,
            "quantity": self.quantity,
            "order_type": self.order_type.value,
            "limit_price": self.limit_price,
            "status": self.status.value,
            "filled_quantity": self.filled_quantity,
            "avg_fill_price": round(self.avg_fill_price, 4),
            "message": self.message,
            "created_at": self.created_at.isoformat(),
        }


@dataclass(slots=True)
class Trade:
    exec_id: str
    order_id: str
    symbol: str
    action: OrderAction
    quantity: float
    price: float
    commission: float = 0.0
    time: datetime = field(default_factory=_utcnow)

    def to_dict(self) -> dict:
        return {
            "exec_id": self.exec_id,
            "order_id": self.order_id,
            "symbol": self.symbol,
            "action": self.action.value,
            "quantity": self.quantity,
            "price": round(self.price, 4),
            "commission": round(self.commission, 2),
            "time": self.time.isoformat(),
        }
