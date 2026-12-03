"""`.auto action remove|clear|list` -- trimming a flow back down."""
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


class AutoActionEditMixin:
    async def auto_action_remove(self, ctx, name: str = "", index: str = ""):
        """drop action N. usage: .auto action remove greet 2"""
        flow = self._flow(name)
        if flow is None:
            return await ctx.warn(f"no flow `{name}`.")
        actions = flow.get("actions") or []
        if not (index or "").strip().isdigit():
            return await ctx.warn("which one? `.auto info greet` numbers them.")
        position = int(index) - 1
        if not 0 <= position < len(actions):
            return await ctx.warn(f"`{flow.get('name')}` has {len(actions)} action(s).")
        removed = actions.pop(position)
        await self._save_flows()
        await ctx.approve(f"dropped **{describe_action(removed)}**.")

    async def auto_action_clear(self, ctx, *, name: str = ""):
        """drop every action. usage: .auto action clear greet"""
        flow = self._flow(name)
        if flow is None:
            return await ctx.warn(f"no flow `{name}`.")
        flow["actions"] = []
        await self._save_flows()
        await ctx.approve(f"`{flow.get('name')}` has no actions left.")

    async def auto_action_list(self, ctx, *, name: str = ""):
        """list actions. usage: .auto action list greet"""
        flow = self._flow(name)
        if flow is None:
            return await ctx.warn(f"no flow `{name}`.")
        actions = flow.get("actions") or []
        if not actions:
            return await ctx.warn("no actions — nothing would happen.")
        lines = [f"### {flow.get('name')} · {len(actions)} action(s)"]
        for index, action in enumerate(actions, start=1):
            lines.append(f"`{index}` {describe_action(action)}")
        await ctx.send("\n".join(lines))

    # ------------------------------------------------------------ run / one-liners
    async def auto_action(self, ctx):
        """what a flow does. usage: .auto action add <flow> <type> [args]"""
        await ctx.warn(
            "types: `reply`, `send`, `dm`, `react`, `addrole`, `removerole`, `togglerole`, "
            "`delete`, `pin`, `unpin`, `log`, `embed`, `webhook`, `run`, `wait`, `nick`, `thread`"
        )

