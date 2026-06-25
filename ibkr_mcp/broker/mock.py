"""In-memory simulated broker.

Lets the entire MCP server -- and an interviewer -- run end to end with no TWS,
no IB Gateway, and no network. Prices wander deterministically from a seed so
runs are reproducible. Market orders fill immediately at the touch; marketable
limit orders fill, unmarketable ones rest as SUBMITTED.
"""

from __future__ import annotations

import itertools
import random
from typing import Optional

from ..models import (
    AccountSummary,
    Order,
    OrderAction,
    OrderStatus,
    OrderType,
    Position,
    Quote,
    Trade,
)
from .base import Broker, BrokerError

# Seed prices for the simulated universe (symbol -> last price).
_SEED_PRICES: dict[str, float] = {
    "AAPL": 212.50,
    "MSFT": 478.20,
    "NVDA": 168.40,
    "TSLA": 248.90,
    "SOFI": 14.30,
    "AMD": 142.10,
    "SPY": 612.70,
    "TEL": 158.60,
    "VST": 192.40,
}

_COMMISSION_PER_SHARE = 0.005
_MIN_COMMISSION = 1.0


class MockBroker(Broker):
    name = "mock"

    def __init__(self, account_id: str = "DU0000000", seed: int = 42) -> None:
        self.account_id = account_id
        self._rng = random.Random(seed)
        self._connected = False
        self._order_ids = itertools.count(1000)
        self._exec_ids = itertools.count(5000)

        self._prices: dict[str, float] = dict(_SEED_PRICES)
        self._positions: dict[str, Position] = {}
        self._orders: dict[str, Order] = {}
        self._trades: list[Trade] = []

        self._cash = 100_000.0
        self._realized_pnl = 0.0
        self._seed_portfolio()

    # -- lifecycle ----------------------------------------------------------

    def connect(self) -> None:
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    def is_connected(self) -> bool:
        return self._connected

    def _require_connected(self) -> None:
        if not self._connected:
            raise BrokerError("Mock broker is not connected. Call connect() first.")

    # -- seeding ------------------------------------------------------------

    def _seed_portfolio(self) -> None:
        # A couple of starting positions so reports aren't empty on first run.
        for symbol, qty, cost in (("AAPL", 100, 190.0), ("SOFI", 500, 11.20)):
            self._positions[symbol] = Position(symbol, qty, cost, self._prices[symbol])
            self._cash -= qty * cost

    # -- pricing ------------------------------------------------------------

    def _drift(self, symbol: str) -> float:
        """Nudge the price by a small random walk and return the new last."""
        base = self._prices.get(symbol)
        if base is None:
            # Unknown symbol: synthesize a plausible price so demos don't break.
            base = round(self._rng.uniform(20, 300), 2)
        move = base * self._rng.uniform(-0.004, 0.004)
        last = round(max(0.01, base + move), 2)
        self._prices[symbol] = last
        return last

    def get_quote(self, symbol: str) -> Quote:
        self._require_connected()
        symbol = symbol.upper()
        last = self._drift(symbol)
        spread = max(0.01, round(last * 0.0005, 2))
        return Quote(symbol=symbol, bid=round(last - spread, 2),
                     ask=round(last + spread, 2), last=last)

    # -- account / positions ------------------------------------------------

    def _mark_positions(self) -> None:
        for pos in self._positions.values():
            pos.market_price = self._prices.get(pos.symbol, pos.market_price)

    def get_positions(self) -> list[Position]:
        self._require_connected()
        self._mark_positions()
        return [p for p in self._positions.values() if p.quantity != 0]

    def get_account_summary(self) -> AccountSummary:
        self._require_connected()
        self._mark_positions()
        positions = self.get_positions()
        unrealized = sum(p.unrealized_pnl for p in positions)
        market_value = sum(p.market_value for p in positions)
        net_liq = self._cash + market_value
        return AccountSummary(
            account_id=self.account_id,
            currency="USD",
            net_liquidation=net_liq,
            total_cash=self._cash,
            buying_power=self._cash * 2,  # rough 2x reg-T style approximation
            unrealized_pnl=unrealized,
            realized_pnl=self._realized_pnl,
        )

    # -- orders -------------------------------------------------------------

    def get_open_orders(self) -> list[Order]:
        self._require_connected()
        return [o for o in self._orders.values()
                if o.status in (OrderStatus.PENDING, OrderStatus.SUBMITTED)]

    def get_trades(self) -> list[Trade]:
        self._require_connected()
        return list(self._trades)

    def place_order(
        self,
        *,
        symbol: str,
        action: OrderAction,
        quantity: float,
        order_type: OrderType,
        limit_price: Optional[float] = None,
    ) -> Order:
        self._require_connected()
        symbol = symbol.upper()
        order = Order(
            order_id=str(next(self._order_ids)),
            symbol=symbol,
            action=action,
            quantity=quantity,
            order_type=order_type,
            limit_price=limit_price,
        )
        self._orders[order.order_id] = order

        quote = self.get_quote(symbol)
        marketable, fill_price = self._fill_decision(action, order_type, limit_price, quote)

        if marketable:
            self._execute_fill(order, fill_price)
        else:
            order.status = OrderStatus.SUBMITTED
            order.message = "Limit price not marketable; resting at the venue."
        return order

    def _fill_decision(self, action, order_type, limit_price, quote):
        if order_type == OrderType.MARKET:
            return True, quote.ask if action == OrderAction.BUY else quote.bid
        # Limit order.
        if action == OrderAction.BUY and limit_price >= quote.ask:
            return True, quote.ask
        if action == OrderAction.SELL and limit_price <= quote.bid:
            return True, quote.bid
        return False, 0.0

    def _execute_fill(self, order: Order, fill_price: float) -> None:
        signed = order.quantity if order.action == OrderAction.BUY else -order.quantity
        commission = max(_MIN_COMMISSION, order.quantity * _COMMISSION_PER_SHARE)

        pos = self._positions.get(order.symbol)
        if pos is None:
            pos = Position(order.symbol, 0.0, 0.0, fill_price)
            self._positions[order.symbol] = pos

        new_qty = pos.quantity + signed
        if order.action == OrderAction.BUY:
            # Weighted-average cost basis.
            total_cost = pos.avg_cost * pos.quantity + fill_price * order.quantity
            pos.avg_cost = total_cost / new_qty if new_qty else 0.0
        else:
            # Realize P&L on the shares sold.
            self._realized_pnl += (fill_price - pos.avg_cost) * order.quantity
        pos.quantity = new_qty
        pos.market_price = fill_price

        self._cash -= signed * fill_price + commission

        order.status = OrderStatus.FILLED
        order.filled_quantity = order.quantity
        order.avg_fill_price = fill_price
        order.message = "Filled."

        self._trades.append(Trade(
            exec_id=str(next(self._exec_ids)),
            order_id=order.order_id,
            symbol=order.symbol,
            action=order.action,
            quantity=order.quantity,
            price=fill_price,
            commission=commission,
        ))

    def cancel_order(self, order_id: str) -> Order:
        self._require_connected()
        order = self._orders.get(order_id)
        if order is None:
            raise BrokerError(f"Unknown order id: {order_id}")
        if order.status in (OrderStatus.FILLED, OrderStatus.CANCELLED, OrderStatus.REJECTED):
            raise BrokerError(f"Order {order_id} is {order.status.value}; cannot cancel.")
        order.status = OrderStatus.CANCELLED
        order.message = "Cancelled by user."
        return order
