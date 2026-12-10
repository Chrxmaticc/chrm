"""The game list and the icons behind ``.fakeplay``.

Discord's own detectable catalogue is the source (see
:mod:`plugins.fun.extended.gamecatalog`): 13 MB, downloaded once per process, and
it carries each game's icon hash, so no per-game request is needed. The
``/applications/<id>/rpc`` lookup stays as a fallback for entries that ship
without one.
"""
import aiohttp
from discord.http import Route

from plugins.fun.extended import gamecatalog

#: catalogue download/parse ceiling; a hung source must not hang the command
CATALOGUE_TIMEOUT = aiohttp.ClientTimeout(total=120)


class CatalogueMixin:
    """``get_games`` and ``get_game_icon``, shared with ``.autobadges``."""

    async def get_games(self):
        """Discord's detectable-games catalogue, downloaded once per process."""
        if self.games_cache:
            return self.games_cache
        print("[fakeplay] downloading detectable games catalogue...")
        async with aiohttp.ClientSession(timeout=CATALOGUE_TIMEOUT) as session:
            games = await gamecatalog.load(
                session, getattr(self, "cache_url", gamecatalog.SOURCE)
            )
        self.games_cache = games
        print(f"[fakeplay] catalogue ready: {len(games):,} games")
        return games

    async def get_game_icon(self, game):
        """Icon URL for a catalogued game, cached, with the old API as fallback."""
        app_id = game.app_id
        if app_id in self.icon_cache:
            return self.icon_cache[app_id]

        icon = gamecatalog.icon_url(game)
        if not icon:
            for path in ("/applications/{application_id}/rpc", "/applications/{application_id}/public"):
                try:
                    data = await self.bot.http.request(
                        Route("GET", path, application_id=int(app_id))
                    )
                except Exception:
                    continue
                if data.get("icon"):
                    icon = gamecatalog.CDN_ICON.format(app_id=app_id, icon=data["icon"])
                    break

        self.icon_cache[app_id] = icon
        return icon
