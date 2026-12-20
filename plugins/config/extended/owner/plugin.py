import os

from discord.ext import commands
import psutil

from .helpers import is_owner


class OwnerMixin:
    """Commands for this sub-cog; assembled into the package cog."""
    @commands.command()
    @is_owner()
    async def sysinfo(self, ctx):
        """shows engine stats"""
        process = psutil.Process(os.getpid())
        mem = process.memory_info().rss / 1024 / 1024 # MB
        
        text = (
            f"**engine system info**\n"
            f"**ram usage:** {mem:.2f} MB\n"
            f"**cpu usage:** {psutil.cpu_percent()}%\n"
            f"**platform:** {self.bot.ws.platform}\n"
            f"**latency:** {round(self.bot.latency * 1000)}ms"
        )

        # A plugin that failed to import has no commands, so the only symptom is
        # silence. Surface the reason here instead of only in the host logs.
        failures = getattr(self.bot, "load_errors", None)
        if failures:
            lines = [f"`{name}` -- {reason[:200]}" for name, reason in failures.items()]
            text += "\n**failed plugins:**\n" + "\n".join(lines)

        await ctx.send(text)
