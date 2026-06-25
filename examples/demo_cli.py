"""Offline end-to-end demo of the trading session.

Runs the exact same TradingSession the MCP tools use, against the mock backend,
with trading enabled and a tight risk profile -- so you can show the whole flow
(account -> quote -> preview -> place -> blotter -> a blocked risky order) with
no TWS, no network, no `mcp` package.

    python examples/demo_cli.py
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ibkr_mcp.config import RiskLimits, Settings
from ibkr_mcp.session import SessionError, TradingSession


def show(title: str, payload) -> None:
    print(f"\n=== {title} ===")
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def main() -> None:
    # A demo profile: mock backend, trading ON, deliberately tight caps so the
    # risk engine has something to reject.
    settings = Settings(
        backend="mock",
        trading_enabled=True,
        account_id="DU1234567",
        risk=RiskLimits(
            max_order_quantity=500,
            max_order_notional=20_000,
            max_position_notional=60_000,
            daily_max_orders=10,
            allow_short=False,
        ),
    )
    session = TradingSession(settings)
    session.connect()

    print("Claude + IBKR MCP -- offline demo (mock backend)")
    show("1. Server status", session.status())
    show("2. Account summary", session.broker.get_account_summary().to_dict())
    show("3. Current positions", [p.to_dict() for p in session.broker.get_positions()])
    show("4. Live quote: NVDA", session.broker.get_quote("NVDA").to_dict())

    # --- A valid order: preview then place -------------------------------
    preview = session.preview_order(symbol="NVDA", action="BUY", quantity=50, order_type="MKT")
    show("5. Preview BUY 50 NVDA (risk check)", preview)

    token = preview.get("confirmation_token")
    if token:
        fill = session.place_order(token)
        show("6. Place order via confirmation token", fill)

    show("7. Positions after fill", [p.to_dict() for p in session.broker.get_positions()])
    show("8. Trade blotter", [t.to_dict() for t in session.broker.get_trades()])

    # --- A risky order the engine should BLOCK ---------------------------
    blocked = session.preview_order(symbol="TSLA", action="BUY", quantity=400, order_type="MKT")
    show("9. Preview BUY 400 TSLA -- expect REJECT (over notional cap)", blocked)

    # --- Trying to place without a valid token ---------------------------
    try:
        session.place_order("deadbeefcafe")
    except SessionError as exc:
        show("10. place_order with a bogus token -> guarded", {"blocked": str(exc)})

    print("\nDemo complete. This is the same TradingSession the MCP tools call.")


if __name__ == "__main__":
    main()
