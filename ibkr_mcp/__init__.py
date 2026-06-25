"""ibkr-mcp: a Model Context Protocol server exposing Interactive Brokers
account, market-data and order tools to an LLM agent, with a pre-trade risk
engine and a two-step confirm-before-trade safety flow.
"""

from .config import RiskLimits, Settings
from .session import SessionError, TradingSession

__version__ = "0.1.0"
__all__ = ["Settings", "RiskLimits", "TradingSession", "SessionError", "__version__"]
