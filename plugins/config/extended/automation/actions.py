"""`.auto action add` -- what a flow does."""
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


class AutoActionsMixin:
    async def auto_action_add(self, ctx, name: str = "", kind: str = "", *, rest: str = ""):
        """add an action. usage: .auto action add greet reply hi {user.name}"""
        flow = self._flow(name)
        if flow is None:
            return await ctx.warn(f"no flow `{name}`.")
        actions = flow.setdefault("actions", [])
        if len(actions) >= MAX_ACTIONS:
            return await ctx.warn(f"the cap is {MAX_ACTIONS} actions.")
        try:
            action = self._build_action(ctx, (kind or "").lower(), rest)
        except ValueError as exc:
            return await ctx.warn(str(exc))
        actions.append(action)
        await self._save_flows()
        await ctx.approve(f"`{flow.get('name')}` will **{describe_action(action)}**.")
