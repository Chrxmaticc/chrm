"""``.presence`` -- every rich-presence field on one command, saved as default.

mewzax/Discord-RPC-Selfbot drives its presence from one config object per mode
(game / twitch / spotify) and re-sends it whenever the client logs in. This is
the same complete set of fields on one command, stored under
``features.presence`` so a restart or reconnect puts it back.

``.presence off`` / ``show`` / ``restore`` handle the saved copy; the older
``.rpc*`` commands and the rotator still work unchanged.
"""
from discord.ext import commands

from .presence_build import USAGE, build
from .rpcgen import STATUSES


class PresenceMixin:
    """The full presence builder; state and extra commands are other mixins."""

    @commands.command(name="presence")
    async def presence(self, ctx, *, args: str = ""):
        """sets a full rich presence, saved for the next reconnect.

        usage: .presence playing name | details | state | large | small
               app=<id> largetext= smalltext= duration=3:45 elapsed
               start=+30m party=1/5 button=Join>https://… status=idle
               .presence spotify song | artist | album | 3:45 [track=<id>]
               .presence off | show | restore
        """
        error = self.bot.config.get_emoji("error")
        text = (args or "").strip()
        word = text.lower()

        if word in ("off", "clear", "stop"):
            self.bot.locked_presence = False
            await self.bot.change_presence(activity=None)
            await self._forget_presence()
            return await ctx.send(f"{self.bot.config.get_emoji('success')} presence cleared.")

        if word in ("show", "saved"):
            return await self.presenceshow(ctx)

        if word in ("restore", "apply"):
            saved = self._saved_presence()
            if not saved.get("raw"):
                return await ctx.send(f"{error} nothing saved yet. {USAGE}")
            _, note = await self._apply_saved(saved.get("raw"), saved.get("status"))
            return await ctx.send(note)

        activity, status, note = await build(self.bot, text)
        if activity is None:
            return await ctx.send(note)
        self.bot.locked_presence = True
        await self.bot.change_presence(
            activity=activity, status=STATUSES.get(status) if status else None
        )
        await self._remember_presence(text, status)
        await ctx.send(f"{note} · saved")
