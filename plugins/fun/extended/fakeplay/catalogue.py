"""The game list and the icons behind ``.fakeplay``.

Discord's own detectable catalogue is the source (see
:mod:`plugins.fun.extended.gamecatalog`): 13 MB, downloaded once per process at
startup and shared by every bot in that process, so the first ``.fakeplay``
answers at once instead of waiting on the download.

The ``/applications/<id>/rpc`` lookup stays as a fallback for entries that ship
without an icon hash.
"""
import asyncio

import aiohttp
from discord.http import Route

from plugins.fun.extended import gamecatalog

#: catalogue download/parse ceiling; a hung source must not hang the command
CATALOGUE_TIMEOUT = aiohttp.ClientTimeout(total=120)

#: parsed once per process: bots in one process share the list and the download
_GAMES = []
_TASK = None


class CatalogueMixin:
    """The startup prefetch, ``get_games`` and ``get_game_icon``."""

    async def cog_load(self):
        """Warm the list at startup, so ``.fakeplay`` does not wait for it."""
        self.games_task = asyncio.create_task(self.warm_games())

    async def warm_games(self):
        """Download the catalogue; a failure here just means a slow first use."""
        try:
            games = await self.get_games()
            print(f"[fakeplay] catalogue ready: {len(games):,} games")
        except Exception as exc:  # noqa: BLE001 - the command reports it when used
            print(f"[fakeplay] catalogue prefetch failed: {type(exc).__name__}: {exc}")

    async def get_games(self):
        """Discord's detectable-games catalogue, downloaded once per process."""
        global _GAMES, _TASK
        if self.games_cache:
            return self.games_cache
        if _GAMES:
            self.games_cache = _GAMES
            return _GAMES
        if _TASK is None:
            print("[fakeplay] downloading detectable games catalogue...")
            _TASK = asyncio.create_task(self._download_games())
        try:
            _GAMES = await _TASK
        finally:
            _TASK = None
        self.games_cache = _GAMES
        return _GAMES

    async def _download_games(self):
        """One download, shared by every caller waiting on the same task."""
        async with aiohttp.ClientSession(timeout=CATALOGUE_TIMEOUT) as session:
            return await gamecatalog.load(
                session, getattr(self, "cache_url", gamecatalog.SOURCE)
            )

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
