"""Risk-engine unit tests. Pure logic, no broker, no network."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ibkr_mcp.config import RiskLimits
from ibkr_mcp.models import OrderAction
from ibkr_mcp.risk import RiskEngine

LIMITS = RiskLimits(
    max_order_quantity=500,
    max_order_notional=20_000,
    max_position_notional=60_000,
    daily_max_orders=5,
    allow_short=False,
    symbol_whitelist=frozenset({"AAPL", "NVDA"}),
)


def engine():
    return RiskEngine(LIMITS)


def test_clean_order_approved():
    d = engine().evaluate(action=OrderAction.BUY, symbol="AAPL", quantity=50,
                          ref_price=200, current_position_qty=0, orders_today=0)
    assert d.approved, d.reasons


def test_quantity_cap():
    d = engine().evaluate(action=OrderAction.BUY, symbol="AAPL", quantity=600,
                          ref_price=10, current_position_qty=0, orders_today=0)
    assert not d.approved
    assert any("quantity" in r.lower() for r in d.reasons)


def test_notional_cap():
    d = engine().evaluate(action=OrderAction.BUY, symbol="AAPL", quantity=200,
                          ref_price=200, current_position_qty=0, orders_today=0)
    assert not d.approved
    assert any("notional" in r.lower() for r in d.reasons)


def test_position_cap():
    d = engine().evaluate(action=OrderAction.BUY, symbol="AAPL", quantity=100,
                          ref_price=190, current_position_qty=250, orders_today=0)
    assert not d.approved
    assert any("position notional" in r.lower() for r in d.reasons)


def test_short_blocked_when_disabled():
    d = engine().evaluate(action=OrderAction.SELL, symbol="AAPL", quantity=100,
                          ref_price=200, current_position_qty=10, orders_today=0)
    assert not d.approved
    assert any("short" in r.lower() for r in d.reasons)


def test_whitelist_blocks_unknown_symbol():
    d = engine().evaluate(action=OrderAction.BUY, symbol="TSLA", quantity=1,
                          ref_price=200, current_position_qty=0, orders_today=0)
    assert not d.approved
    assert any("whitelist" in r.lower() for r in d.reasons)


def test_daily_order_cap():
    d = engine().evaluate(action=OrderAction.BUY, symbol="AAPL", quantity=1,
                          ref_price=200, current_position_qty=0, orders_today=5)
    assert not d.approved
    assert any("daily" in r.lower() for r in d.reasons)


def _run_all():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"  PASS {fn.__name__}")
    print(f"risk: {len(fns)} passed")


if __name__ == "__main__":
    _run_all()
