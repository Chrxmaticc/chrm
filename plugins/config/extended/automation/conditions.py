"""`.auto condition` -- narrowing a flow to some channels, roles or times."""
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


class AutoConditionsMixin:
    async def auto_condition_add(self, ctx, name: str = "", *, spec: str = ""):
        """add a condition. usage: .auto condition add greet contains gm"""
        flow = self._flow(name)
        if flow is None:
            return await ctx.warn(f"no flow `{name}`.")
        conditions = flow.setdefault("conditions", [])
        if len(conditions) >= MAX_CONDITIONS:
            return await ctx.warn(f"the cap is {MAX_CONDITIONS} conditions.")
        try:
            tokens = shlex.split(spec)
        except ValueError:
            tokens = (spec or "").split()
        try:
            condition = parse_condition(tokens)
        except ValueError as exc:
            return await ctx.warn(str(exc))
        conditions.append(condition)
        await self._save_flows()
        await ctx.approve(f"`{flow.get('name')}` now needs **{describe_condition(condition)}**.")

    async def auto_condition_remove(self, ctx, name: str = "", index: str = ""):
        """drop condition N. usage: .auto condition remove greet 2"""
        flow = self._flow(name)
        if flow is None:
            return await ctx.warn(f"no flow `{name}`.")
        conditions = flow.get("conditions") or []
        if not (index or "").strip().isdigit():
            return await ctx.warn("which one? `.auto info greet` numbers them.")
        position = int(index) - 1
        if not 0 <= position < len(conditions):
            return await ctx.warn(f"`{flow.get('name')}` has {len(conditions)} condition(s).")
        removed = conditions.pop(position)
        await self._save_flows()
        await ctx.approve(f"dropped **{describe_condition(removed)}**.")

    async def auto_condition_clear(self, ctx, *, name: str = ""):
        """drop every condition. usage: .auto condition clear greet"""
        flow = self._flow(name)
        if flow is None:
            return await ctx.warn(f"no flow `{name}`.")
        flow["conditions"] = []
        await self._save_flows()
        await ctx.approve(f"`{flow.get('name')}` runs on every trigger now.")

    async def auto_condition_list(self, ctx, *, name: str = ""):
        """list conditions. usage: .auto condition list greet"""
        flow = self._flow(name)
        if flow is None:
            return await ctx.warn(f"no flow `{name}`.")
        conditions = flow.get("conditions") or []
        if not conditions:
            return await ctx.warn("no conditions — it runs on every trigger.")
        lines = [f"### {flow.get('name')} · {flow.get('mode', 'all')} of these"]
        for index, condition in enumerate(conditions, start=1):
            lines.append(f"`{index}` {describe_condition(condition)}")
        await ctx.send("\n".join(lines))

    # ------------------------------------------------------------ actions
    async def auto_condition(self, ctx):
        """narrow a flow. usage: .auto condition add <flow> <type> [value]"""
        await ctx.warn(
            "usage: `.auto condition add <flow> channel 123` · `.auto condition add <flow> not bot` · "
            "`.auto condition clear <flow>`"
        )

