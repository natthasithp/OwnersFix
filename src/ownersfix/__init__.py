"""OwnersFix: checks a fix an AI made by itself before the fix may go in."""
__version__ = "0.3.0"

from .config import Config, ConfigError  # noqa: E402
from .guard import Finding, Verdict, check  # noqa: E402

__all__ = ["Config", "ConfigError", "Finding", "Verdict", "check", "__version__"]
