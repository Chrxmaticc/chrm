"""`.flows` -- one command for backup, import and templates."""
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


class FlowsMixin:
    """The `.flows` dispatcher and the file-style management behind it."""

    @commands.command(name="flows", aliases=["flow"])
    async def flows(self, ctx, *, args: str = ""):
        """back up, import, rename and template whole automation flows."""
        tokens = (args or "").split()
        if not tokens:
            return await self._flows_help(ctx)
        head, rest = tokens[0].lower(), tokens[1:]
        first = rest[0] if rest else ""
        second = " ".join(rest[1:]).strip()
        if head == "export":
            return await self.flows_export(ctx, name=" ".join(rest).strip())
        if head == "import":
            return await self.flows_import(ctx, payload=" ".join(rest).strip())
        if head in ("migrate", "legacy"):
            return await self.flows_legacy(ctx)
        if head == "templates":
            return await self.flows_templates(ctx)
        if head == "from-template":
            return await self.flows_from_template(ctx, key=first, name=second)
        if head == "rename":
            return await self.flows_rename(ctx, name=first, new_name=second)
        if head in ("duplicate", "copy"):
            return await self.flows_duplicate(ctx, name=first, new_name=second)
        return await self._flows_help(ctx)

    async def _flows_help(self, ctx):
        """usage for the group."""
        await ctx.warn(
            "usage: `.flows export [name]` · `.flows import <json>` · `.flows migrate` · "
            "`.flows rename|duplicate <name> <new>` · `.flows templates`"
        )
