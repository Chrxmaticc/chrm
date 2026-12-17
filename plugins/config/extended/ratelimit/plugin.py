"""``.ratelimit`` -- the hard send budget, and how to switch it off."""
from discord.ext import commands

from core import api
from core.quiet import is_quiet
from core.ratelimit import DEFAULT_LIMIT, WINDOW
from core.ratelimit_hook import PRESENCE_INTERVAL, install


class RateLimitMixin:
    """One command: on, off, a new limit, or the current count."""

    def _guard(self):
        guard = getattr(self.bot, "action_guard", None)
        if guard is None:
            guard = install(self.bot)
        return guard.configure((self.bot.config.data or {}).get("settings"))

    async def _save_guard(self, enabled, limit):
        await api.save_settings(self.bot, action_guard={"enabled": enabled, "limit": limit})

    @commands.command(name="ratelimit", aliases=["guard"])
    async def ratelimit(self, ctx, *, argument: str = ""):
        """caps how many actions chrm sends per minute, and stops when it is hit.

        presence updates are always spaced to Discord's limit, whatever the cap.
        usage: .ratelimit            the current count and limit
               .ratelimit on | off
               .ratelimit 15         new limit, actions per minute
               .ratelimit reset      back to the default
        """
        guard = self._guard()
        success = self.bot.config.get_emoji("success")
        error = self.bot.config.get_emoji("error")
        word = (argument or "").strip().lower()

        if word in ("", "status", "show"):
            state = "on" if guard.enabled else "off"
            worst = guard.report()
            lines = [
                "### action guard",
                f"state: **{state}**",
                f"limit: **{guard.limit}** actions / minute",
                f"used: **{guard.used()}** in the last {int(WINDOW)}s",
                f"stopped: **{guard.blocked}** since login",
            ]
            if worst:
                lines.append(
                    "worst: " + " · ".join(f"`{name}` **{count}**" for name, count in worst)
                )
            lines.append(
                f"presence: **1** update / {int(PRESENCE_INTERVAL)}s (discord's gateway limit)"
            )
            quiet_state = "on" if is_quiet(self.bot) else "off"
            lines.append(f"quiet: **{quiet_state}** (no automatic presence on login)")
            lines.append(
                "*over the limit chrm stops sending, it does not just slow down.*\n"
                "*sends, replies, reactions, edits, deletes and group renames all "
                "count. the console names each refused one.*"
            )
            return await ctx.send("\n".join(lines))

        if word in ("on", "off"):
            guard.enabled = word == "on"
            await self._save_guard(guard.enabled, guard.limit)
            if guard.enabled:
                return await ctx.send(f"{success} action guard **on** — {guard.limit}/min")
            return await ctx.send(f"{success} action guard **off** — no cap on sends")

        if word in ("reset", "default"):
            guard.limit = DEFAULT_LIMIT
            await self._save_guard(guard.enabled, DEFAULT_LIMIT)
            return await ctx.send(f"{success} action guard back to **{DEFAULT_LIMIT}/min**")

        if word.isdigit():
            guard.limit = max(1, int(word))
            await self._save_guard(guard.enabled, guard.limit)
            return await ctx.send(f"{success} action guard limit: **{guard.limit}/min**")

        return await ctx.send(
            f"{error} usage: `.ratelimit` | `.ratelimit on|off` | `.ratelimit 15`"
        )

    @commands.command(name="quiet")
    async def quiet(self, ctx, *, argument: str = ""):
        """stops automatic presence sends on login, reconnect and dashboard changes.

        usage: .quiet            shows the state
               .quiet on | off
        """
        success = self.bot.config.get_emoji("success")
        error = self.bot.config.get_emoji("error")
        word = (argument or "").strip().lower()

        if word in ("", "status", "show"):
            state = "on" if is_quiet(self.bot) else "off"
            lines = [
                "### quiet mode",
                f"state: **{state}**",
                "*on: no automatic presence on login, reconnect or dashboard change.*",
                "*commands you type still change presence.*",
                "usage: `.quiet on | off`",
            ]
            return await ctx.send("\n".join(lines))

        if word in ("on", "off"):
            value = word == "on"
            await api.save_settings(self.bot, quiet=value)
            if value:
                return await ctx.send(
                    f"{success} quiet mode **on** — no automatic presence on login"
                )
            return await ctx.send(
                f"{success} quiet mode **off** — saved presence returns on the next login"
            )

        return await ctx.send(f"{error} usage: `.quiet` | `.quiet on|off`")
