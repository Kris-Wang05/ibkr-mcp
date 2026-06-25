"""Live IBKR backend, backed by ib_async (the maintained successor to ib_insync).

ib_async is imported lazily inside ``connect`` so that importing this module --
and running the whole test-suite / mock demo -- never requires the dependency or
a running TWS / IB Gateway. Install with ``pip install ib_async`` and point the
settings at a paper-trading Gateway before flipping ``IBKR_BACKEND=ib``.
"""

from __future__ import annotations

from typing import Optional

from ..config import Settings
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

_STATUS_MAP = {
    "PendingSubmit": OrderStatus.PENDING,
    "PreSubmitted": OrderStatus.SUBMITTED,
    "Submitted": OrderStatus.SUBMITTED,
    "Filled": OrderStatus.FILLED,
    "Cancelled": OrderStatus.CANCELLED,
    "ApiCancelled": OrderStatus.CANCELLED,
    "Inactive": OrderStatus.REJECTED,
}


class IBKRBroker(Broker):
    name = "ib"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._ib = None  # set in connect()

    # -- lifecycle ----------------------------------------------------------

    def connect(self) -> None:
        try:
            from ib_async import IB  # type: ignore
        except ImportError as exc:  # pragma: no cover - depends on optional dep
            raise BrokerError(
                "ib_async is not installed. Run `pip install ib_async` and start "
                "TWS or IB Gateway with the API enabled."
            ) from exc

        s = self.settings
        self._ib = IB()
        try:
            self._ib.connect(s.ib_host, s.ib_port, clientId=s.ib_client_id, timeout=10)
        except Exception as exc:  # pragma: no cover - needs live gateway
            raise BrokerError(
                f"Could not connect to IBKR at {s.ib_host}:{s.ib_port} "
                f"(clientId={s.ib_client_id}): {exc}"
            ) from exc

    def disconnect(self) -> None:
        if self._ib is not None and self._ib.isConnected():
            self._ib.disconnect()

    def is_connected(self) -> bool:
        return self._ib is not None and self._ib.isConnected()

    def _require(self):
        if not self.is_connected():
            raise BrokerError("Not connected to IBKR. Call connect() first.")
        return self._ib

    def _stock(self, symbol: str):
        from ib_async import Stock  # type: ignore
        return Stock(symbol.upper(), "SMART", "USD")

    # -- market data --------------------------------------------------------

    def get_quote(self, symbol: str) -> Quote:
        ib = self._require()
        contract = self._stock(symbol)
        ib.qualifyContracts(contract)
        ticker = ib.reqMktData(contract, "", snapshot=True)
        ib.sleep(1.0)  # allow the snapshot to populate
        last = ticker.last or ticker.close or 0.0
        return Quote(
            symbol=symbol.upper(),
            bid=ticker.bid or 0.0,
            ask=ticker.ask or 0.0,
            last=last,
        )

    # -- account / positions ------------------------------------------------

    def get_account_summary(self) -> AccountSummary:
        ib = self._require()
        rows = {r.tag: r for r in ib.accountSummary(self.settings.account_id)}

        def val(tag: str) -> float:
            r = rows.get(tag)
            try:
                return float(r.value) if r else 0.0
            except (TypeError, ValueError):
                return 0.0

        return AccountSummary(
            account_id=self.settings.account_id,
            currency=(rows.get("NetLiquidation").currency if rows.get("NetLiquidation") else "USD"),
            net_liquidation=val("NetLiquidation"),
            total_cash=val("TotalCashValue"),
            buying_power=val("BuyingPower"),
            unrealized_pnl=val("UnrealizedPnL"),
            realized_pnl=val("RealizedPnL"),
        )

    def get_positions(self) -> list[Position]:
        ib = self._require()
        out: list[Position] = []
        for p in ib.positions(self.settings.account_id):
            out.append(Position(
                symbol=p.contract.symbol,
                quantity=p.position,
                avg_cost=p.avgCost,
            ))
        return out

    # -- orders -------------------------------------------------------------

    def _to_order(self, trade) -> Order:
        o, st = trade.order, trade.orderStatus
        return Order(
            order_id=str(o.orderId),
            symbol=trade.contract.symbol,
            action=OrderAction(o.action),
            quantity=o.totalQuantity,
            order_type=OrderType(o.orderType) if o.orderType in ("MKT", "LMT") else OrderType.MARKET,
            limit_price=getattr(o, "lmtPrice", None) or None,
            status=_STATUS_MAP.get(st.status, OrderStatus.PENDING),
            filled_quantity=st.filled,
            avg_fill_price=st.avgFillPrice or 0.0,
            message=st.status,
        )

    def get_open_orders(self) -> list[Order]:
        ib = self._require()
        return [self._to_order(t) for t in ib.openTrades()]

    def get_trades(self) -> list[Trade]:
        ib = self._require()
        out: list[Trade] = []
        for f in ib.fills():
            out.append(Trade(
                exec_id=f.execution.execId,
                order_id=str(f.execution.orderId),
                symbol=f.contract.symbol,
                action=OrderAction(f.execution.side.upper()) if f.execution.side.upper() in ("BUY", "SELL") else OrderAction.BUY,
                quantity=f.execution.shares,
                price=f.execution.price,
                commission=getattr(f.commissionReport, "commission", 0.0) or 0.0,
            ))
        return out

    def place_order(
        self,
        *,
        symbol: str,
        action: OrderAction,
        quantity: float,
        order_type: OrderType,
        limit_price: Optional[float] = None,
    ) -> Order:
        from ib_async import LimitOrder, MarketOrder  # type: ignore

        ib = self._require()
        contract = self._stock(symbol)
        ib.qualifyContracts(contract)

        if order_type == OrderType.LIMIT:
            if limit_price is None:
                raise BrokerError("Limit order requires a limit_price.")
            ib_order = LimitOrder(action.value, quantity, limit_price)
        else:
            ib_order = MarketOrder(action.value, quantity)
        ib_order.account = self.settings.account_id

        trade = ib.placeOrder(contract, ib_order)
        ib.sleep(1.0)  # let the status update propagate
        return self._to_order(trade)

    def cancel_order(self, order_id: str) -> Order:
        ib = self._require()
        for trade in ib.openTrades():
            if str(trade.order.orderId) == str(order_id):
                ib.cancelOrder(trade.order)
                ib.sleep(0.5)
                return self._to_order(trade)
        raise BrokerError(f"No open order with id {order_id}.")
