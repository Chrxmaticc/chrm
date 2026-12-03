"""`.auto stats` and `.auto recent` -- what has been firing."""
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


class AutoStatsMixin:
    async def auto_stats(self, ctx):
        """how much automation is running. usage: .auto stats"""
        flows = self._flows()
        enabled = [flow for flow in flows if flow.get("enabled")]
        triggers = {}
        for flow in flows:
            kind = (flow.get("trigger") or {}).get("type") or "none"
            triggers[kind] = triggers.get(kind, 0) + 1
        lines = [
            "### automation · stats",
            f"flows **{len(flows)}** · enabled **{len(enabled)}** · cap {MAX_FLOWS}",
            "triggers · " + (", ".join(f"{kind} {count}" for kind, count in sorted(triggers.items())) or "none"),
            f"fired this session **{len(self._auto_recent)}** · budget {FIRE_BUDGET}/min per flow",
        ]
        await ctx.send("\n".join(lines))

    async def auto_recent(self, ctx):
        """the last few fires. usage: .auto recent"""
        if not self._auto_recent:
            return await ctx.warn("nothing has fired yet this session.")
        lines = ["### automation · recent"]
        for entry in list(self._auto_recent)[-10:][::-1]:
            lines.append(
                f"<t:{int(entry['at'])}:t> **{entry['name']}** · {entry['actions']} action(s) · "
                f"<@{entry['user']}>"
            )
        await ctx.send("\n".join(lines))
