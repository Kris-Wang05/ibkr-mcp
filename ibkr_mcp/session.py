"""Trading session: the orchestration the MCP tools delegate to.

Holds the broker, the risk engine and the pending-preview store, and implements
the two-step order flow:

    preview_order(...) -> {confirmation_token, risk decision, estimated cost}
    place_order(confirmation_token) -> executes only a previously approved order

Keeping this layer free of any ``mcp`` import means the safety-critical logic is
unit-testable on its own (see tests/), and the FastMCP layer stays a thin shim.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Optional

from .broker import Broker, make_broker
from .config import Settings
from .models import OrderAction, OrderType
from .risk import RiskEngine


class SessionError(RuntimeError):
    """User-facing error (bad input, trading disabled, expired token, ...)."""


@dataclass(slots=True)
class _PendingOrder:
    symbol: str
    action: OrderAction
    quantity: float
    order_type: OrderType
    limit_price: Optional[float]
    ref_price: float
    est_notional: float
    created_at: float


class TradingSession:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.broker: Broker = make_broker(settings)
        self.risk = RiskEngine(settings.risk)
        self._pending: dict[str, _PendingOrder] = {}

    # -- lifecycle ----------------------------------------------------------

    def connect(self) -> None:
        if not self.broker.is_connected():
            self.broker.connect()

    def close(self) -> None:
        self.broker.disconnect()

    # -- read-only views ----------------------------------------------------

    def status(self) -> dict:
        return {
            "backend": self.settings.backend,
            "connected": self.broker.is_connected(),
            "trading_enabled": self.settings.trading_enabled,
            "account_id": self.settings.account_id,
            "pending_previews": len(self._pending),
            "risk_limits": self.settings.risk.to_dict(),
        }

    # -- order flow ---------------------------------------------------------

    @staticmethod
    def _parse_enums(action: str, order_type: str) -> tuple[OrderAction, OrderType]:
        try:
            act = OrderAction(action.upper())
        except ValueError:
            raise SessionError(f"Invalid action {action!r}; use BUY or SELL.")
        ot_raw = order_type.upper()
        alias = {"MARKET": "MKT", "LIMIT": "LMT", "MKT": "MKT", "LMT": "LMT"}
        if ot_raw not in alias:
            raise SessionError(f"Invalid order_type {order_type!r}; use MKT or LMT.")
        return act, OrderType(alias[ot_raw])

    def preview_order(
        self,
        *,
        symbol: str,
        action: str,
        quantity: float,
        order_type: str = "MKT",
        limit_price: Optional[float] = None,
    ) -> dict:
        act, ot = self._parse_enums(action, order_type)
        symbol = symbol.upper()
        if ot == OrderType.LIMIT and limit_price is None:
            raise SessionError("Limit orders require a limit_price.")

        quote = self.broker.get_quote(symbol)
        ref_price = limit_price if (ot == OrderType.LIMIT and limit_price) else quote.last

        decision = self.risk.evaluate(
            action=act,
            symbol=symbol,
            quantity=quantity,
            ref_price=ref_price,
            current_position_qty=self.broker.get_position_qty(symbol),
            orders_today=self.broker.orders_today(),
        )

        est_notional = round(quantity * ref_price, 2)
        result: dict = {
            "symbol": symbol,
            "action": act.value,
            "quantity": quantity,
            "order_type": ot.value,
            "limit_price": limit_price,
            "reference_price": ref_price,
            "estimated_notional": est_notional,
            "quote": quote.to_dict(),
            "risk": decision.to_dict(),
            "trading_enabled": self.settings.trading_enabled,
        }

        if not decision.approved:
            result["confirmation_token"] = None
            result["next_step"] = "Order REJECTED by risk checks; not placeable."
            return result

        if not self.settings.trading_enabled:
            result["confirmation_token"] = None
            result["next_step"] = (
                "Risk checks passed, but trading is DISABLED (read-only mode). "
                "Set IBKR_TRADING_ENABLED=true to allow placement."
            )
            return result

        token = uuid.uuid4().hex[:12]
        self._pending[token] = _PendingOrder(
            symbol=symbol, action=act, quantity=quantity, order_type=ot,
            limit_price=limit_price, ref_price=ref_price,
            est_notional=est_notional, created_at=time.time(),
        )
        result["confirmation_token"] = token
        result["token_expires_in_seconds"] = self.settings.preview_ttl_seconds
        result["next_step"] = f"Call place_order('{token}') to submit."
        return result

    def place_order(self, confirmation_token: str) -> dict:
        if not self.settings.trading_enabled:
            raise SessionError("Trading is disabled (read-only mode).")

        pending = self._pending.get(confirmation_token)
        if pending is None:
            raise SessionError(
                "Unknown or already-used confirmation token. Call preview_order first."
            )

        age = time.time() - pending.created_at
        if age > self.settings.preview_ttl_seconds:
            del self._pending[confirmation_token]
            raise SessionError(
                f"Confirmation token expired after {age:.0f}s "
                f"(limit {self.settings.preview_ttl_seconds}s). Preview again."
            )

        # Re-validate at execution time -- price or position may have moved.
        quote = self.broker.get_quote(pending.symbol)
        ref_price = pending.limit_price if pending.order_type == OrderType.LIMIT else quote.last
        decision = self.risk.evaluate(
            action=pending.action,
            symbol=pending.symbol,
            quantity=pending.quantity,
            ref_price=ref_price,
            current_position_qty=self.broker.get_position_qty(pending.symbol),
            orders_today=self.broker.orders_today(),
        )
        if not decision.approved:
            del self._pending[confirmation_token]
            raise SessionError(
                "Risk re-check failed at execution time: " + "; ".join(decision.reasons)
            )

        order = self.broker.place_order(
            symbol=pending.symbol,
            action=pending.action,
            quantity=pending.quantity,
            order_type=pending.order_type,
            limit_price=pending.limit_price,
        )
        del self._pending[confirmation_token]
        return order.to_dict()
