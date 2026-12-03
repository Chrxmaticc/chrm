"""`.auto run`, and the one-line autoreact/autorespond shortcuts."""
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


class AutoRunnerMixin:
    async def auto_run(self, ctx, *, name: str = ""):
        """fire a flow once, right here. usage: .auto run greet"""
        flow = self._flow(name)
        if flow is None:
            return await ctx.warn(f"no flow `{name}`.")
        if not flow.get("actions"):
            return await ctx.warn(f"`{flow.get('name')}` has no actions yet.")
        context = SimpleNamespace(
            message=getattr(ctx, "message", None), user=getattr(ctx, "author", None),
            member=getattr(ctx, "author", None), channel=getattr(ctx, "channel", None),
            guild=getattr(ctx, "guild", None), client=self.bot,
            reaction=None, role=None, event="manual",
        )
        attempted = await self._fire(flow, context, 0)
        await ctx.approve(f"fired `{flow.get('name')}` · {attempted} action(s) attempted.")

    async def auto_react(self, ctx, keyword: str = "", *, emoji: str = ""):
        """react to a keyword, in one line. usage: .auto react gm 🌅"""
        word = (keyword or "").strip()
        emojis = [part for part in re.split(r"[,\s]+", emoji or "") if part][:5]
        if not word or not emojis:
            return await ctx.warn("usage: `.auto react gm 🌅` (a keyword, then up to five emojis)")
        name = slugify(word, "react")
        flow = self._flow(name)
        if flow is None:
            if len(self._flows()) >= MAX_FLOWS:
                return await ctx.warn(f"the cap is {MAX_FLOWS} flows — delete one first.")
            flow = {
                "id": self._next_flow_id(), "name": name, "enabled": True,
                "trigger": {"type": "message", "keyword": word[:200], "mode": "contains"},
                "conditions": [], "mode": "all",
                "actions": [{"type": "react", "emojis": emojis}],
                "cooldown": 2,
                "channel": getattr(getattr(ctx, "channel", None), "id", None),
                "created": time.time(), "errors": 0,
            }
            self._flows().append(flow)
        else:
            flow["trigger"] = {"type": "message", "keyword": word[:200], "mode": "contains"}
            flow["actions"] = [{"type": "react", "emojis": emojis}]
            flow["enabled"] = True
        await self._save_flows()
        await ctx.approve(
            f"reacting to **{word}** with {' '.join(emojis)} · flow `{flow.get('name')}` "
            f"(`.auto disable {flow.get('name')}` stops it)"
        )

    async def auto_respond(self, ctx, keyword: str = "", *, text: str = ""):
        """reply to a keyword, in one line. usage: .auto respond laptop not now"""
        word = (keyword or "").strip()
        body = (text or "").strip()
        if not word or not body:
            return await ctx.warn("usage: `.auto respond laptop not now`")
        name = slugify(word, "reply")
        flow = self._flow(name)
        if flow is None:
            if len(self._flows()) >= MAX_FLOWS:
                return await ctx.warn(f"the cap is {MAX_FLOWS} flows — delete one first.")
            flow = {
                "id": self._next_flow_id(), "name": name, "enabled": True,
                "trigger": {"type": "message", "keyword": word[:200], "mode": "contains"},
                "conditions": [], "mode": "all",
                "actions": [{"type": "reply", "text": body[:2000]}],
                "cooldown": 5,
                "channel": getattr(getattr(ctx, "channel", None), "id", None),
                "created": time.time(), "errors": 0,
            }
            self._flows().append(flow)
        else:
            flow["trigger"] = {"type": "message", "keyword": word[:200], "mode": "contains"}
            flow["actions"] = [{"type": "reply", "text": body[:2000]}]
            flow["enabled"] = True
        await self._save_flows()
        await ctx.approve(
            f"replying to **{word}** · flow `{flow.get('name')}` "
            f"(`.auto disable {flow.get('name')}` stops it)"
        )
