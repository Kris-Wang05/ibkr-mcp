"""Session + mock-broker integration tests: the preview -> place safety flow."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ibkr_mcp.config import RiskLimits, Settings
from ibkr_mcp.models import OrderStatus
from ibkr_mcp.session import SessionError, TradingSession


def make_session(trading_enabled=True, **risk_kwargs):
    risk = RiskLimits(
        max_order_quantity=500,
        max_order_notional=20_000,
        max_position_notional=60_000,
        daily_max_orders=10,
        allow_short=False,
        **risk_kwargs,
    )
    s = Settings(backend="mock", trading_enabled=trading_enabled,
                 account_id="DU1", risk=risk)
    sess = TradingSession(s)
    sess.connect()
    return sess


def test_preview_returns_token_when_enabled():
    sess = make_session()
    p = sess.preview_order(symbol="NVDA", action="BUY", quantity=10)
    assert p["risk"]["approved"]
    assert p["confirmation_token"]


def test_read_only_mode_yields_no_token():
    sess = make_session(trading_enabled=False)
    p = sess.preview_order(symbol="NVDA", action="BUY", quantity=10)
    assert p["risk"]["approved"]
    assert p["confirmation_token"] is None
    # And placement is hard-blocked even if a token were guessed.
    try:
        sess.place_order("anything")
        assert False, "expected SessionError"
    except SessionError:
        pass


def test_place_order_fills_and_updates_blotter():
    sess = make_session()
    p = sess.preview_order(symbol="NVDA", action="BUY", quantity=10)
    fill = sess.place_order(p["confirmation_token"])
    assert fill["status"] == OrderStatus.FILLED.value
    assert fill["filled_quantity"] == 10
    assert len(sess.broker.get_trades()) == 1
    assert sess.broker.get_position_qty("NVDA") == 10


def test_token_is_single_use():
    sess = make_session()
    p = sess.preview_order(symbol="NVDA", action="BUY", quantity=10)
    token = p["confirmation_token"]
    sess.place_order(token)
    try:
        sess.place_order(token)
        assert False, "expected SessionError on reuse"
    except SessionError:
        pass


def test_rejected_order_has_no_token():
    sess = make_session()
    # 400 * ~$248 TSLA price is well over the 20k notional cap.
    p = sess.preview_order(symbol="TSLA", action="BUY", quantity=400)
    assert not p["risk"]["approved"]
    assert p["confirmation_token"] is None


def test_sell_more_than_owned_blocked_without_short():
    sess = make_session()
    # We own 100 AAPL from the seed portfolio; selling 200 would go short.
    p = sess.preview_order(symbol="AAPL", action="SELL", quantity=200)
    assert not p["risk"]["approved"]
    assert any("short" in r.lower() for r in p["risk"]["reasons"])


def _run_all():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"  PASS {fn.__name__}")
    print(f"session: {len(fns)} passed")


if __name__ == "__main__":
    _run_all()
