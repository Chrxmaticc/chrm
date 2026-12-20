"""One shared aiohttp session, plus local save helpers.

The local branch has no dashboard API. Cogs still call :func:`save_feature`,
:func:`save_settings` and :func:`patch_user` exactly as before; those helpers
now write the single account's record in ``local.json`` (see :mod:`core.local`).

``session()`` is kept for ordinary internet calls (public lookups, music
downloads, restoring a backup from a URL). Nothing here calls chrm servers.
"""
from typing import Any, Optional

import aiohttp

from core import local

DEFAULT_TIMEOUT = 10

_session: Optional[aiohttp.ClientSession] = None


def session() -> aiohttp.ClientSession:
    """The shared session, created on first use and re-created after a close."""
    global _session
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=DEFAULT_TIMEOUT))
    return _session


async def close() -> None:
    """Close the shared session. Safe to call twice, and from ``finally`` blocks."""
    global _session
    if _session is not None and not _session.closed:
        await _session.close()
    _session = None


async def patch_user(user_id: int, payload: dict, *, tag: str = "API") -> bool:
    """Save a shallow update into ``local.json`` instead of patching a dashboard."""
    ok = local.patch(payload)
    if not ok:
        print(f"[{tag}] could not save local.json")
    return ok


async def get_user(user_id: int = 0, *, tag: str = "API") -> Optional[dict]:
    """Read the local account record, or ``None`` if it cannot be read."""
    try:
        return local.get_user()
    except Exception as exc:  # noqa: BLE001 - never let storage break a command
        print(f"[{tag}] could not read local.json: {type(exc).__name__}: {exc}")
        return None


async def save_feature(bot, feature_key: str, data: Any, *, tag: str = "API") -> bool:
    """Store ``data`` under ``features[feature_key]`` and save ``local.json``."""
    if "features" not in bot.config.data:
        bot.config.data["features"] = {}
    bot.config.data["features"][feature_key] = data
    return await patch_user(
        bot.user_id,
        {"settings": {"features": bot.config.data["features"]}},
        tag=tag,
    )


async def save_settings(bot, **settings: Any) -> bool:
    """Update ``bot.config.data["settings"]`` with the given keys and save it."""
    if "settings" not in bot.config.data:
        bot.config.data["settings"] = {}
    bot.config.data["settings"].update(settings)
    return await patch_user(bot.user_id, {"settings": settings}, tag="SETTINGS")
