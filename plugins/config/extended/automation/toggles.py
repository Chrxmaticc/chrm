"""`.auto enable|disable|cooldown|mode` -- the switches on a flow."""
from __future__ import annotations

import json
import random
import re
import shlex
import time
from types import SimpleNamespace

from discord.ext import commands

from core import api
from plugins.config.extended.automation.plugin import (
    FIRE_BUDGET,
    MATCH_MODES,
    MAX_ACTIONS,
    MAX_CONDITIONS,
    MAX_FLOWS,
    NAME,
    SCHEDULED_TYPES,
    TEMPLATES,
    TRIGGER_TYPES,
    describe_action,
    describe_condition,
    describe_trigger,
    parse_clock,
    parse_condition,
    parse_day,
    parse_duration,
    parse_id,
    slugify,
)


class AutoTogglesMixin:
    async def auto_enable(self, ctx, *, name: str = ""):
        """turn a flow on. usage: .auto enable greet · .auto enable all"""
        return await self._set_enabled(ctx, name, True)

    async def auto_disable(self, ctx, *, name: str = ""):
        """turn a flow off. usage: .auto disable greet · .auto disable all"""
        return await self._set_enabled(ctx, name, False)

    async def _set_enabled(self, ctx, name: str, enabled: bool):
        token = (name or "").strip().lower()
        if token in ("all", "everything"):
            flows = self._flows()
            if not flows:
                return await ctx.warn("no automations yet.")
            for flow in flows:
                flow["enabled"] = enabled
            await self._save_flows()
            return await ctx.approve(f"{'enabled' if enabled else 'disabled'} **{len(flows)}** flow(s).")
        flow = self._flow(token)
        if flow is None:
            return await ctx.warn(f"no flow `{name}`.")
        if enabled and not flow.get("trigger"):
            return await ctx.warn(
                f"`{flow.get('name')}` has no trigger. `.auto trigger {flow.get('name')} message <word>`"
            )
        if enabled and not flow.get("actions"):
            return await ctx.warn(
                f"`{flow.get('name')}` has no actions. `.auto action add {flow.get('name')} reply hi`"
            )
        flow["enabled"] = enabled
        flow["errors"] = 0
        await self._save_flows()
        await ctx.approve(
            f"`{flow.get('name')}` is now {'enabled' if enabled else 'disabled'} · "
            f"{describe_trigger(flow.get('trigger'))}"
        )

    async def auto_cooldown(self, ctx, name: str = "", seconds: str = ""):
        """seconds between fires for one person. usage: .auto cooldown greet 30"""
        flow = self._flow(name)
        if flow is None:
            return await ctx.warn(f"no flow `{name}`.")
        token = str(seconds or "").strip()
        if not token.isdigit():
            return await ctx.warn("usage: `.auto cooldown greet 30` (0-600)")
        flow["cooldown"] = max(0, min(600, int(token)))
        await self._save_flows()
        await ctx.approve(f"`{flow.get('name')}` cooldown is {flow['cooldown']}s.")

    async def auto_mode(self, ctx, name: str = "", mode: str = ""):
        """all or any of the conditions. usage: .auto mode greet any"""
        flow = self._flow(name)
        if flow is None:
            return await ctx.warn(f"no flow `{name}`.")
        token = (mode or "").strip().lower()
        if token not in ("all", "any", "every", "some"):
            return await ctx.warn("usage: `.auto mode greet all` or `.auto mode greet any`")
        flow["mode"] = "any" if token in ("any", "some") else "all"
        await self._save_flows()
        await ctx.approve(f"`{flow.get('name')}` needs **{flow['mode']}** condition(s).")

    # ------------------------------------------------------------ trigger
