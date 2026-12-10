"""``.rpc`` -- one command, every presence field, and the media proxy for art."""
import os
from datetime import timedelta

import discord
from discord.ext import commands

from .helpers import format_image_url, needs_proxy, parse_duration


class RpcCommandMixin:
    """``.rpc``; the other commands live in the sibling modules."""

    @commands.command()
    async def rpc(self, ctx, activity_type: str, *, args):
        """rich presence, with icons and an optional progress bar.

        usage: .rpc playing name | details | state | image | duration=3:45 | small=<icon url>
        """
        activity_type = activity_type.lower()

        # Positional fields keep their old order; key=value tokens can sit anywhere.
        parts, options = [], {}
        for chunk in (p.strip() for p in args.split("|")):
            key, sep, value = chunk.partition("=")
            key = key.strip().lower()
            if sep and key in ("duration", "small", "icon", "elapsed"):
                options[key] = value.strip()
            elif chunk.lower() == "elapsed":
                options["elapsed"] = "1"
            else:
                parts.append(chunk)

        name = parts[0] if parts and parts[0] else "chrm"
        details = parts[1] if len(parts) > 1 and parts[1] else None
        state = parts[2] if len(parts) > 2 and parts[2] else None
        large_img = parts[3] if len(parts) > 3 and parts[3] else None

        types = {"playing": discord.ActivityType.playing, "watching": discord.ActivityType.watching, "listening": discord.ActivityType.listening, "competing": discord.ActivityType.competing}
        if activity_type not in types:
            return await ctx.send(f"{self.bot.config.get_emoji('error')} invalid type.")

        # Start *and* end is what draws the bar; start alone only counts up. Datetimes,
        # because discord.py converts them to the milliseconds the gateway expects.
        seconds = parse_duration(options.get("duration"))
        start = end = None
        if seconds:
            start = discord.utils.utcnow()
            end = start + timedelta(seconds=seconds)
        elif options.get("elapsed"):
            start = discord.utils.utcnow()
        timestamps = discord.ActivityTimestamps(start=start, end=end) if (start or end) else None

        large = format_image_url(large_img) if large_img else None
        small = format_image_url(options.get("small") or options.get("icon")) or None

        # A bare file name is not art: no client can fetch it, so say so instead
        # of sending an asset key that draws nothing.
        for value in (large, small):
            if value and not value.startswith(("http://", "https://", "mp:", "spotify:", "twitch:", "youtube:")):
                return await ctx.send(
                    f"{self.bot.config.get_emoji('error')} `{value}` is a file name, not a link, "
                    "so nothing can draw it. use an image link (`https://...`) or `spotify:<hash>`."
                )

        # With an application id, send every URL through the media proxy: mp:external/...
        # is the one form the docs say a plain gateway presence can use. Without one, the
        # library still rewrites CDN links into mp:avatars/... (fetchable, but not the
        # documented presence form) and arbitrary hosts cannot be resolved at all.
        raw = [url for url in (large, small) if url and url.startswith(("http://", "https://"))]
        app_id = (options.get("app") or os.getenv("RPC_APPLICATION_ID") or "").strip()
        if raw and app_id.isdigit():
            try:
                proxied = await self.bot.proxy_external_application_assets(int(app_id), *raw)
            except Exception as e:
                return await ctx.send(f"{self.bot.config.get_emoji('error')} media proxy failed: `{e}`")
            resolved = dict(zip(raw, proxied))
            large, small = resolved.get(large, large), resolved.get(small, small)
        elif any(needs_proxy(url) for url in raw):
            return await ctx.send(
                "that image host can't be resolved by the client. Add `RPC_APPLICATION_ID=<app id>` "
                "to `.env` (create any application at discord.com/developers/applications -> New "
                "Application, copy the Application ID) or pass `app=<app id>` in the command so it "
                "can go through Discord's media proxy."
            )

        assets = None
        if large or small:
            # ActivityAssets, not a dict: its constructor rewrites CDN links into mp:
            assets = discord.ActivityAssets(
                large_image=large, large_text=details if large else None,
                small_image=small, small_text=name if small else None,
            )

        try:
            self.bot.locked_presence = True
            await self.bot.change_presence(activity=discord.Activity(
                type=types[activity_type], name=name, details=details, state=state,
                assets=assets, timestamps=timestamps,
                application_id=int(app_id) if (raw and app_id.isdigit()) else None,
            ))
            note = ""
            if seconds:
                note = f" · bar over {options.get('duration')}"
            elif start:
                note = " · counting up"
            await ctx.send(f"{self.bot.config.get_emoji('success')} rpc updated: {activity_type} **{name}**{note}")
        except Exception as e:
            await ctx.send(f"{self.bot.config.get_emoji('error')} error: {e}")
