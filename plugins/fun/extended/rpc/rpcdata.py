"""Pieces around the builder: types, statuses, units and asset keys."""
from datetime import datetime, timedelta, timezone

import discord
from discord.http import Route

#: image ids a client can already resolve (a raw url is not one of them)
PREFIXED = ("mp:", "spotify:", "twitch:", "youtube:")

#: mode names from the JS config
TYPES = {
    "playing": discord.ActivityType.playing,
    "listening": discord.ActivityType.listening,
    "watching": discord.ActivityType.watching,
    "competing": discord.ActivityType.competing,
    "streaming": discord.ActivityType.streaming,
    "custom": discord.ActivityType.custom,
}

#: status word -> status; "offline" is what people mean by invisible
STATUSES = {
    "online": discord.Status.online,
    "idle": discord.Status.idle,
    "dnd": discord.Status.dnd,
    "invisible": discord.Status.invisible,
    "offline": discord.Status.invisible,
}


def parse_amount(text):
    """'30m' / '90s' / '2h' / '45' -> seconds (0 when it is not a number)."""
    text = (text or "").strip().lower()
    unit = {"s": 1, "m": 60, "h": 3600, "d": 86400}.get(text[-1:])
    if unit and text[:-1].strip().isdigit():
        return int(text[:-1]) * unit
    return int(text) if text.isdigit() else 0


def moment(text, now):
    """A stamp from '+30m', a unix second value or a millisecond value."""
    text = (text or "").strip()
    if text.startswith("+"):
        return now + timedelta(seconds=parse_amount(text[1:]))
    if text.isdigit():
        value = int(text)
        return datetime.fromtimestamp(value / 1000 if value > 10 ** 11 else value, timezone.utc)
    return None


async def application_assets(bot, app_id):
    """Asset key -> asset id for one application, the JS ``getImage`` step."""
    found = {}
    if not app_id:
        return found
    try:
        data = await bot.http.request(
            Route("GET", "/applications/{application_id}/assets", application_id=int(app_id))
        )
    except Exception:
        return found
    for item in data or []:
        if isinstance(item, dict) and item.get("id"):
            found[item["id"].lower()] = item["id"]
            if item.get("name"):
                found[str(item["name"]).lower()] = item["id"]
    return found
