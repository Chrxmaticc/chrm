import os

from discord.ext import commands


def _configured_owner():
    raw = (os.environ.get("OWNER_ID") or os.environ.get("DISCORD_ID") or "").strip()
    return int(raw) if raw.isdigit() else None


#: optional override; the logged-in local account is always allowed too
OWNER_ID = _configured_owner()


def is_owner():
    async def predicate(ctx):
        author = getattr(getattr(ctx, "author", None), "id", None)
        if not author:
            return False
        bot = getattr(ctx, "bot", None)
        own = getattr(getattr(bot, "user", None), "id", None) or getattr(bot, "user_id", None)
        if own is not None and str(author) == str(own):
            return True
        return OWNER_ID is not None and author == OWNER_ID

    return commands.check(predicate)
