"""Broker backends and the factory that selects one from settings."""

from __future__ import annotations

from ..config import Settings
from .base import Broker, BrokerError
from .mock import MockBroker


def make_broker(settings: Settings) -> Broker:
    """Return the broker implementation named by ``settings.backend``."""
    if settings.backend == "mock":
        return MockBroker(account_id=settings.account_id)
    if settings.backend == "ib":
        from .ibkr import IBKRBroker  # lazy: avoids importing ib_async in mock mode
        return IBKRBroker(settings)
    raise BrokerError(
        f"Unknown backend {settings.backend!r}. Use 'mock' or 'ib'."
    )


__all__ = ["Broker", "BrokerError", "MockBroker", "make_broker"]
