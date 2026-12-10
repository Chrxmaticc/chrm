"""Commands that work on the saved presence: status, clear, restore, show."""
from discord.ext import commands

from .rpcgen import STATUSES


class PresenceCmdsMixin:
    """`.presencestatus`, `.presenceoff`, `.presencerestore`, `.presenceshow`."""

    @commands.command(name="presencestatus", aliases=["pstatus"])
    async def presencestatus(self, ctx, state: str = ""):
        """online / idle / dnd / invisible, keeping the current activity"""
        error = self.bot.config.get_emoji("error")
        success = self.bot.config.get_emoji("success")
        word = state.strip().lower()
        if word not in STATUSES:
            return await ctx.send(f"{error} pick one: online, idle, dnd, invisible.")
        self.bot.locked_presence = True
        await self.bot.change_presence(status=STATUSES[word], activity=self.bot.activity)
        saved = self._saved_presence()
        if saved.get("raw"):
            await self._remember_presence(saved["raw"], word)
        return await ctx.send(f"{success} status: **{word}**")

    @commands.command(name="presenceoff", aliases=["poff"])
    async def presenceoff(self, ctx):
        """clears the presence and forgets the saved one"""
        self.bot.locked_presence = False
        await self.bot.change_presence(activity=None)
        await self._forget_presence()
        return await ctx.send(f"{self.bot.config.get_emoji('success')} presence cleared.")

    @commands.command(name="presencerestore", aliases=["prestore"])
    async def presencerestore(self, ctx):
        """re-sends the saved presence now, without a restart"""
        error = self.bot.config.get_emoji("error")
        saved = self._saved_presence()
        if not saved.get("raw"):
            return await ctx.send(f"{error} nothing saved. `.presence playing name`")
        _, note = await self._apply_saved(saved["raw"], saved.get("status"))
        return await ctx.send(note)

    @commands.command(name="presenceshow", aliases=["pshow"])
    async def presenceshow(self, ctx):
        """prints the saved presence"""
        error = self.bot.config.get_emoji("error")
        saved = self._saved_presence()
        if not saved.get("raw"):
            return await ctx.send(f"{error} nothing saved. `.presence playing name | details`")
        status = saved.get("status") or "unchanged"
        return await ctx.send(f"### saved presence\n`{saved['raw']}`\nstatus: **{status}**")
