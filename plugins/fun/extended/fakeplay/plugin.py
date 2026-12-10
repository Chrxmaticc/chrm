"""``.fakeplay`` -- a game activity with real art, optional lines and progress.

The games come from Discord's own detectable catalogue (see
:mod:`plugins.fun.extended.gamecatalog`), which carries each game's icon hash, so
the art no longer depends on a per-game API call. Aliases from that catalogue are
matched too, so ``cs2`` finds Counter-Strike 2.

Anything after a pipe becomes the two lines under the game name, and a line that
is only a percentage becomes a bar (``fakeplay.formatting``). The work is split
over four small modules: this one has the commands and their answers, ``apply``
builds the activity, ``catalogue`` downloads the list, ``state`` saves it.

Every failure edits the "searching" message instead of returning silently, and
the first use says it is downloading the list: a command that does nothing is
worse than one that says why.
"""
import discord
from discord.ext import commands

from .apply import ApplyMixin
from .catalogue import CatalogueMixin
from .state import FakePlayStateMixin


class FakePlayMixin(FakePlayStateMixin, CatalogueMixin, ApplyMixin):
    """Commands for this sub-cog; assembled into the package cog."""

    async def _say(self, msg, content):
        """Answer in the command's message, or in the log with none to edit."""
        if msg is None:  # the restore after ready has no message to edit
            print(f"[fakeplay] {content}")
            return
        await msg.edit(content=content)

    @commands.command(name="fakeplay")
    async def fakeplay(self, ctx, *, game_query: str):
        """fakes a game activity, kept after a reconnect.

        usage: .fakeplay <game> [| details | state | 52% [in 30m]]
               [--listen|--watch|--compete] [icon=<url>] [small=<url>]

        ``random`` picks a game, ``icon=``/``small=`` swap the art, and a
        percentage line becomes a bar (``52% in 30m`` also counts down).
        """
        loading = self.bot.config.get_emoji("loading")
        error = self.bot.config.get_emoji("error")

        msg = await ctx.send(f"{loading} searching for `{game_query.strip()}`...")
        raw = None
        try:
            raw = await self._apply_fakeplay(msg, game_query)
        except Exception as exc:  # noqa: BLE001 - the user must always get a reason
            print(f"[fakeplay] failed for {game_query!r}: {type(exc).__name__}: {exc}")
            try:
                await msg.edit(content=f"{error} fakeplay failed: `{type(exc).__name__}: {exc}`")
            except Exception:
                pass
        if raw:  # saved, so the fake game comes back when the bot logs in again
            await self._remember_fakeplay(raw)

    @commands.command()
    async def stopfakeplay(self, ctx):
        """stops the fake game, forgets the save and unlocks the rotator"""
        self.bot.locked_presence = False
        await self.bot.change_presence(activity=discord.CustomActivity(name="chrm on top"))
        await self._forget_fakeplay()
        success = self.bot.config.get_emoji("success")
        await ctx.send(f"{success} stopped fake play. rotator unlocked.")
