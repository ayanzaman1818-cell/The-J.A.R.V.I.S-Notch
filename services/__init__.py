"""External interface and background service modules for JARVIS."""

from __future__ import annotations

from typing import Any

__all__ = [
    "TelegramService",
    "build_telegram_app",
]


def __getattr__(name: str) -> Any:
    if name in ("TelegramService", "build_telegram_app"):
        from services import telegram as _tg

        return getattr(_tg, name)
    raise AttributeError(f"module 'services' has no attribute {name!r}")
