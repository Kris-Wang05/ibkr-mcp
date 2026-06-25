"""Pre-trade risk engine.

This is deliberately a standalone, side-effect-free unit: given an order intent
and the current account state, it returns an approve/deny decision with reasons.
Keeping it pure makes it trivially testable and means the same checks run
identically against the mock backend and a live IBKR account.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .config import RiskLimits
from .models import OrderAction


@dataclass(slots=True)
class RiskDecision:
    approved: bool
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"approved": self.approved, "reasons": self.reasons}


class RiskEngine:
    def __init__(self, limits: RiskLimits) -> None:
        self.limits = limits

    def evaluate(
        self,
        *,
        action: OrderAction,
        symbol: str,
        quantity: float,
        ref_price: float,
        current_position_qty: float,
        orders_today: int,
    ) -> RiskDecision:
        reasons: list[str] = []
        L = self.limits
        symbol = symbol.upper()

        if quantity <= 0:
            reasons.append("Quantity must be positive.")
        if ref_price <= 0:
            reasons.append("No valid reference price for the symbol.")

        if L.symbol_whitelist is not None and symbol not in L.symbol_whitelist:
            reasons.append(
                f"{symbol} is not on the symbol whitelist "
                f"({', '.join(sorted(L.symbol_whitelist))})."
            )

        if quantity > L.max_order_quantity:
            reasons.append(
                f"Order quantity {quantity:g} exceeds per-order cap "
                f"{L.max_order_quantity:g}."
            )

        order_notional = quantity * ref_price
        if order_notional > L.max_order_notional:
            reasons.append(
                f"Order notional ${order_notional:,.0f} exceeds per-order cap "
                f"${L.max_order_notional:,.0f}."
            )

        # Resulting signed position after this fill.
        signed_delta = quantity if action == OrderAction.BUY else -quantity
        resulting_qty = current_position_qty + signed_delta

        if resulting_qty < 0 and not L.allow_short:
            reasons.append(
                f"Order would result in a short position ({resulting_qty:g} shares) "
                "and shorting is disabled."
            )

        resulting_notional = abs(resulting_qty) * ref_price
        if resulting_notional > L.max_position_notional:
            reasons.append(
                f"Resulting position notional ${resulting_notional:,.0f} exceeds "
                f"position cap ${L.max_position_notional:,.0f}."
            )

        if orders_today >= L.daily_max_orders:
            reasons.append(
                f"Daily order count {orders_today} has reached the cap "
                f"{L.daily_max_orders}."
            )

        return RiskDecision(approved=not reasons, reasons=reasons)
