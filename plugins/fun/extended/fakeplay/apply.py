"""Turning ``.fakeplay <query>`` into one presence activity.

Everything here reports into the command's message, so a failure edits the
"searching" line into the reason instead of returning early and leaving it there.
"""
import random
import re
from datetime import timedelta

import discord

from plugins.fun.extended import gamecatalog

from .formatting import apply_progress, progress_bar, short_duration

#: ``--listen`` etc. anywhere in the query picks another activity type
TYPE_RE = re.compile(r"\s*--(play|listen|watch|compete)\b", re.IGNORECASE)
TYPES = {
    "--play": (discord.ActivityType.playing, "playing"),
    "--listen": (discord.ActivityType.listening, "listening to"),
    "--watch": (discord.ActivityType.watching, "watching"),
    "--compete": (discord.ActivityType.competing, "competing in"),
}

#: ``icon=<url>`` / ``small=<url>`` override the art for one call
ICON_RE = re.compile(r"\s*(?:icon|image|large)=(\S+)", re.IGNORECASE)
SMALL_RE = re.compile(r"\s*small=(\S+)", re.IGNORECASE)

#: ``.fakeplay random`` picks one instead of searching
RANDOM_WORDS = {"random", "rng", "any"}


class ApplyMixin:
    """The one method that actually sets the fake game."""

    async def _apply_fakeplay(self, msg, game_query):
        """Resolve the query and set the presence; reports into ``msg``."""
        error = self.bot.config.get_emoji("error")
        success = self.bot.config.get_emoji("success")
        loading = self.bot.config.get_emoji("loading")

        raw = game_query.strip()

        # Flags are pulled out of the whole query so they can sit anywhere.
        activity_type, type_label = TYPES["--play"]
        found = TYPE_RE.search(raw)
        if found:
            activity_type, type_label = TYPES[f"--{found.group(1).lower()}"]
            raw = TYPE_RE.sub(" ", raw, count=1).strip()

        icon_override = None
        found = ICON_RE.search(raw)
        if found:
            icon_override = found.group(1)
            raw = ICON_RE.sub(" ", raw, count=1).strip()

        small_image = None
        found = SMALL_RE.search(raw)
        if found:
            small_image = found.group(1)
            raw = SMALL_RE.sub(" ", raw, count=1).strip()

        parts = [part.strip() for part in raw.split("|")]
        query = parts[0] or raw.strip()
        fields, percent, eta, problem = apply_progress(parts[1:4])
        if problem:
            return await self._say(msg, f"{error} {problem}.")

        details = fields[0] if len(fields) > 0 and fields[0] else None
        state = fields[1] if len(fields) > 1 and fields[1] else None

        # The first use downloads 13 MB: say so, or the command looks dead.
        if not self.games_cache:
            await self._say(msg, f"{loading} downloading the game list (first use, 13 MB)...")
        try:
            games = await self.get_games()
        except Exception as exc:  # noqa: BLE001 - show which source failed
            return await self._say(msg, f"{error} game database download failed: `{exc}`")

        if not games:
            return await self._say(msg, f"{error} the game database came back empty.")

        if query.lower() in RANDOM_WORDS:
            game = random.choice(games)
        else:
            game = gamecatalog.find(games, query)

        name = game.name if game else query
        icon = icon_override or (gamecatalog.icon_url(game) if game else None)
        if not icon and game:
            icon = await self.get_game_icon(game)

        assets = None
        if icon or small_image:
            assets = discord.ActivityAssets(
                large_image=icon,
                large_text=name if icon else None,
                small_image=small_image,
            )

        # `52% in 30m` gets an end timestamp, which is what makes the client
        # animate a bar instead of just counting up from the start.
        start = discord.utils.utcnow()
        stamps = discord.ActivityTimestamps(start=start)
        if eta:
            stamps = discord.ActivityTimestamps(start=start, end=start + timedelta(seconds=eta))

        # application_id is a snowflake: the library documents an int, and a str
        # here is what a gateway can quietly refuse.
        app_id = int(game.app_id) if game and game.app_id.isdigit() else None
        self.bot.locked_presence = True
        try:
            await self.bot.change_presence(activity=discord.Activity(
                type=activity_type,
                name=name,
                application_id=app_id,
                details=details,
                state=state,
                assets=assets,
                timestamps=stamps,
            ))
        except Exception as exc:  # noqa: BLE001 - the user must see why nothing showed
            return await self._say(msg, f"{error} presence was refused: `{type(exc).__name__}: {exc}`")

        note = "" if icon else " *(no icon found)*"
        if not game:
            note = " *(not in the catalogue, no icon)*"
        extra = f" · {progress_bar(percent)}" if percent is not None else ""
        if percent is not None and eta:
            extra += f" (ends in {short_duration(eta)})"
        await self._say(msg, f"{success} now fake {type_label}: **{name}**{note}{extra}")
        return raw  # the command saves this, so a reconnect brings the game back
