"""``.presencedump``, ``.stream``, ``.customstatus`` and ``.clearstatus``."""
import asyncio

import aiohttp
import discord
from discord.ext import commands

from .helpers import _chunks, _probe, presence_report


class StatusCmdsMixin:
    """The small presence commands around ``.rpc``."""

    @commands.command(name="presencedump", aliases=["pd"])
    async def presencedump(self, ctx):
        """prints the exact presence payload we send, plus bar/art checks (diagnostic)"""
        activities = list(self.bot.activities)
        if not activities:
            return await ctx.send("no activity set right now. run `.spotify ...` or `.rpc ...` first.")

        urls = []
        for activity in activities:
            for value in (activity.to_dict().get("assets") or {}).values():
                if isinstance(value, str) and value.startswith(("http://", "https://")) and value not in urls:
                    urls.append(value)

        extras = []
        if urls:
            async with aiohttp.ClientSession(headers={"User-Agent": "chrm/1.0"}) as session:
                checks = await asyncio.gather(*(_probe(session, url) for url in urls))
            extras = ["", "**asset reachability**"] + list(checks)

        for chunk in _chunks(presence_report(activities, extras)):
            await ctx.send(chunk)

    @commands.command()
    async def stream(self, ctx, url: str, *, title):
        """usage: .stream https://twitch.tv/you title here"""
        if not url.startswith("http"):
            return await ctx.send(f"{self.bot.config.get_emoji('error')} invalid url.")
        self.bot.locked_presence = True
        await self.bot.change_presence(activity=discord.Streaming(name=title, url=url))
        await ctx.send(f"{self.bot.config.get_emoji('success')} now streaming: **{title}**")

    @commands.command()
    async def customstatus(self, ctx, *, text):
        """sets a custom text status"""
        self.bot.locked_presence = True
        await self.bot.change_presence(activity=discord.CustomActivity(name=text))
        await ctx.send(f"{self.bot.config.get_emoji('success')} custom status set to: {text}")

    @commands.command()
    async def clearstatus(self, ctx):
        """wipes the active rpc"""
        self.bot.locked_presence = False
        await self.bot.change_presence(activity=None)
        await ctx.send(f"{self.bot.config.get_emoji('success')} presence completely wiped.")
