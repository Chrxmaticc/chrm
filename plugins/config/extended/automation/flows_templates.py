"""`.flows templates|from-template` -- the starters."""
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


class FlowsTemplatesMixin:
    async def flows_templates(self, ctx):
        """starter flows. usage: .auto templates"""
        lines = ["### automation · templates"]
        for key, template in TEMPLATES.items():
            lines.append(
                f"**{key}** · {describe_trigger(template['trigger'])} -> "
                f"{', '.join(describe_action(action) for action in template['actions'])}"
            )
            if template.get("needs"):
                lines.append(f"-# {template['needs']}")
        lines.append("-# `.auto from-template <key> <name>`")
        await ctx.send("\n".join(lines))

    async def flows_from_template(self, ctx, key: str = "", *, name: str = ""):
        """create a flow from a template. usage: .auto from-template autoreact gm"""
        template = TEMPLATES.get((key or "").strip().lower())
        if template is None:
            return await ctx.warn(
                "usage: `.flows from-template <key> <name>` — `.flows templates` lists them"
            )
        token = (name or key).strip().lower()
        if not NAME.match(token):
            return await ctx.warn("2-24 characters: letters, numbers, `-` or `_`.")
        if self._flow(token) is not None:
            return await ctx.warn(f"`{token}` already exists.")
        if len(self._flows()) >= MAX_FLOWS:
            return await ctx.warn(f"the cap is {MAX_FLOWS} flows — delete one first.")
        flow = {
            "id": self._next_flow_id(), "name": token, "enabled": False,
            "trigger": dict(template["trigger"]),
            "conditions": [], "mode": "all",
            "actions": json.loads(json.dumps(template["actions"])),
            "cooldown": 3,
            "channel": getattr(getattr(ctx, "channel", None), "id", None),
            "created": time.time(), "errors": 0,
        }
        self._flows().append(flow)
        await self._save_flows()
        note = f" — {template['needs']}" if template.get("needs") else ""
        await ctx.approve(f"created `{token}` from `{key}` (disabled){note}")
