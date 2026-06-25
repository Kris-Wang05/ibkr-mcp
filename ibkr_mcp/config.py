"""Runtime configuration, loaded from environment variables.

Everything has a safe default: with no env set you get the **mock** backend with
**trading disabled** (read-only). You have to opt in, explicitly, to touch a real
account -- which is exactly the posture you want for an LLM-driven trading tool.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Optional


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    return float(raw) if raw else default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    return int(raw) if raw else default


def _env_symbols(name: str) -> Optional[frozenset[str]]:
    raw = os.getenv(name)
    if not raw:
        return None
    syms = {s.strip().upper() for s in raw.split(",") if s.strip()}
    return frozenset(syms) or None


@dataclass(frozen=True, slots=True)
class RiskLimits:
    """Hard caps enforced before any order reaches the venue."""

    max_order_quantity: float = 1_000
    max_order_notional: float = 25_000.0
    max_position_notional: float = 100_000.0
    daily_max_orders: int = 50
    allow_short: bool = False
    symbol_whitelist: Optional[frozenset[str]] = None

    @classmethod
    def from_env(cls) -> "RiskLimits":
        return cls(
            max_order_quantity=_env_float("IBKR_MAX_ORDER_QTY", 1_000),
            max_order_notional=_env_float("IBKR_MAX_ORDER_NOTIONAL", 25_000.0),
            max_position_notional=_env_float("IBKR_MAX_POSITION_NOTIONAL", 100_000.0),
            daily_max_orders=_env_int("IBKR_DAILY_MAX_ORDERS", 50),
            allow_short=_env_bool("IBKR_ALLOW_SHORT", False),
            symbol_whitelist=_env_symbols("IBKR_SYMBOL_WHITELIST"),
        )

    def to_dict(self) -> dict:
        return {
            "max_order_quantity": self.max_order_quantity,
            "max_order_notional": self.max_order_notional,
            "max_position_notional": self.max_position_notional,
            "daily_max_orders": self.daily_max_orders,
            "allow_short": self.allow_short,
            "symbol_whitelist": sorted(self.symbol_whitelist) if self.symbol_whitelist else None,
        }


@dataclass(frozen=True, slots=True)
class Settings:
    # Backend: "mock" (offline simulator) or "ib" (real ib_async -> TWS/Gateway)
    backend: str = "mock"
    # Master switch. False => orders are previewed but never placed (read-only).
    trading_enabled: bool = False
    # How long a previewed order's confirmation token stays valid.
    preview_ttl_seconds: int = 120

    # ib_async / TWS connection (only used when backend == "ib").
    ib_host: str = "127.0.0.1"
    ib_port: int = 7497            # 7497 = paper TWS, 7496 = live TWS (4002/4001 = Gateway)
    ib_client_id: int = 17
    account_id: str = "DU0000000"  # IBKR paper accounts start with "DU"

    risk: RiskLimits = field(default_factory=RiskLimits)

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            backend=os.getenv("IBKR_BACKEND", "mock").strip().lower(),
            trading_enabled=_env_bool("IBKR_TRADING_ENABLED", False),
            preview_ttl_seconds=_env_int("IBKR_PREVIEW_TTL", 120),
            ib_host=os.getenv("IBKR_HOST", "127.0.0.1"),
            ib_port=_env_int("IBKR_PORT", 7497),
            ib_client_id=_env_int("IBKR_CLIENT_ID", 17),
            account_id=os.getenv("IBKR_ACCOUNT_ID", "DU0000000"),
            risk=RiskLimits.from_env(),
        )

    def to_dict(self) -> dict:
        return {
            "backend": self.backend,
            "trading_enabled": self.trading_enabled,
            "preview_ttl_seconds": self.preview_ttl_seconds,
            "ib_host": self.ib_host,
            "ib_port": self.ib_port,
            "ib_client_id": self.ib_client_id,
            "account_id": self.account_id,
            "risk_limits": self.risk.to_dict(),
        }
