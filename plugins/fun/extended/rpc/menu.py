"""``.rpcmenu`` -- the rpc builder as a conversation, because buttons do not draw.

A user account cannot receive component interactions, so the old button menu
drew nothing or answered "This interaction failed". This asks one question per
message and reads the answer from the same channel: say ``stream`` and the next
question is the stream link.

Only a message with text in it counts as an answer, sent by the user after the
question. A picture on its own, a message this client sent, or another command
typed while the menu waits is not taken as the answer, so a question can never
look answered with something the user did not type.

Every answer becomes the same argument line ``.presence`` takes, so the result is
saved in ``features.presence`` and comes back after a reconnect. Question order
and parsing live in :mod:`plugins.fun.extended.rpc.menu_flow`.
"""
import asyncio

from discord.ext import commands

from core.ratelimit_hook import was_sent_by_bot

from .menu_flow import Closed, collect
from .presence_build import build
from .rpcgen import STATUSES

#: how long one question waits before the menu says it closed
ANSWER_TIMEOUT = 120


class RPCMenuMixin:
    """The text wizard behind ``.rpcmenu``."""

    def _is_command(self, content):
        """Whether this text is one of the bot's commands, not an answer."""
        prefixes = getattr(self.bot, "command_prefix", None)
        get_command = getattr(self.bot, "get_command", None)
        if not prefixes or get_command is None:
            return False
        if isinstance(prefixes, str):
            prefixes = [prefixes]
        for prefix in prefixes or ():
            if not prefix or not content.startswith(prefix):
                continue
            words = content[len(prefix):].split(maxsplit=1)
            if words and get_command(words[0]):
                return True
        return False

    async def _ask(self, ctx, step, total, question, hint=""):
        """Send one question and wait for this user's next message with text.

        ``total`` is 0 while it is not known yet -- the first answer decides how
        many questions there are -- so the banner has no fraction until then.
        """
        header = f"### rpc menu · {step}/{total}" if total else "### rpc menu"
        text = f"{header}\n{question}"
        if hint:
            text += f"\n*{hint}*"
        sent = await ctx.send(text)
        asked = getattr(sent, "id", 0)

        def check(reply):
            if reply.author.id != ctx.author.id or reply.channel.id != ctx.channel.id:
                return False
            if was_sent_by_bot(self.bot, getattr(reply, "id", 0)):
                return False  # our own reply, not the user typing
            # a message older than the question is the command itself
            return not (asked and getattr(reply, "id", 0) and reply.id <= asked)

        while True:
            try:
                reply = await self.bot.wait_for("message", check=check, timeout=ANSWER_TIMEOUT)
            except asyncio.TimeoutError:
                raise Closed("no answer in time, so the menu closed. run `.rpcmenu` again.")
            content = (reply.content or "").strip()
            if self._is_command(content):
                raise Closed("menu closed: you sent another command.")
            if content:
                return content
            # a picture, a sticker or an empty send is not an answer: ask again
            await ctx.send("### rpc menu\nthat message had no text. type the answer, or `cancel`.")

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
