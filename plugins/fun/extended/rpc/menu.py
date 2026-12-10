"""``.rpcmenu`` -- the rpc builder as a conversation, because buttons do not draw.

A user account cannot receive component interactions, so the old button menu
drew nothing or answered "This interaction failed". This asks one question per
message and reads the answer from the same channel: say ``stream`` and the next
question is the stream link.

Every answer becomes the same argument line ``.presence`` takes, so the result is
saved in ``features.presence`` and comes back after a reconnect. Question order
and parsing live in :mod:`plugins.fun.extended.rpc.menu_flow`.
"""
import asyncio

from discord.ext import commands

from .menu_flow import Closed, collect
from .presence_build import build
from .rpcgen import STATUSES


class RPCMenuMixin:
    """The text wizard behind ``.rpcmenu``."""

    async def _ask(self, ctx, step, total, question, hint=""):
        """Send one question and wait for this user's next message here.

        ``total`` is 0 while it is not known yet -- the first answer decides how
        many questions there are -- so the banner has no fraction until then.
        """
        header = f"### rpc menu · {step}/{total}" if total else "### rpc menu"
        text = f"{header}\n{question}"
        if hint:
            text += f"\n*{hint}*"
        await ctx.send(text)

        def check(message):
            return message.author.id == ctx.author.id and message.channel.id == ctx.channel.id

        try:
            message = await self.bot.wait_for("message", check=check, timeout=120)
        except asyncio.TimeoutError:
            return None
        return (message.content or "").strip()

    @commands.command(name="rpcmenu")
    async def rpcmenu(self, ctx):
        """builds an rpc by asking one question at a time (no buttons)."""
        error = self.bot.config.get_emoji("error")

        try:
            raw = await collect(lambda *args: self._ask(ctx, *args))
        except Closed as stop:
            return await ctx.send(f"{error} {stop}")

        activity, status_word, note = await build(self.bot, raw)
        if activity is None:
            return await ctx.send(note)
        self.bot.locked_presence = True
        await self.bot.change_presence(
            activity=activity, status=STATUSES.get(status_word) if status_word else None
        )
        await self._remember_presence(raw, status_word)
        await ctx.send(f"{note} · saved · `.presenceshow` shows it")
